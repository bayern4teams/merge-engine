"""Shared workflow service (FIX-57 A2, ruling O-4 surface-parity law).

ONE implementation of the workflow-start and gate-feedback semantics with no
HTTP layer in it: the REST routes (src/api/main.py) and the MCP workflow
tools (`start_merge`/`merge_status`/`merge_feedback`) both call it, so a body
that fails on one surface fails identically on every surface, and a body
that passes reaches WorkflowManager with identical kwargs. HTTP status codes
ride on WorkflowRejected; the REST adapter maps them to HTTPException and
the MCP adapter to a typed tool error carrying the SAME message.

The wire models (WorkflowStart/RunConfig/Feedback) live here as the single
source; src/api/main.py imports them back so FastAPI keeps generating the
same OpenAPI schema it did before the move.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from src.orchestrator.graph import REVIEW_GATES
from src.orchestrator.profiles import build_profile, save_profile
from src.orchestrator.scope_modes import validate_merge_target_payload
from src.orchestrator.workflow_manager import WorkflowManager

logger = logging.getLogger("merge-engine.workflow_service")

_DECISIONS = {"approve", "edit", "retry", "reject", "abort", "skip"}

# FIX-33 (issue #11): the final gate refused approve + the guardrail then
# killed the run "unrecoverably" — the operator must be able to override, but
# only loudly. The words below are what the UI shows and what the backend
# accepts; keep in sync with PRELOAD_OVERRIDE_ACK in src/ui/frontend/src/api.ts.
_PRELOAD_OVERRIDE_ACK = "I ACKNOWLEDGE THE RISK AND LOAD ANYWAY"


class RunConfig(BaseModel):
    """Part 1.6.A: run-by-run overrides, set in the UI's Advanced panel.

    Applied on top of config.yaml for this run only — takes effect
    immediately, no restart, and never touches the config file. A field left
    ``None`` leaves the file-loaded value untouched (see
    ``graph._apply_run_config_overrides``), so submitting only one override
    can't silently reset the rest to a default.
    """

    model: str | None = None
    fallback_models: list[str] | None = None
    temperature: float | None = None
    entity_resolution_enabled: bool | None = None
    field_mapping_enabled: bool | None = None
    batch_size: int | None = None
    # Gate names (from REVIEW_GATES) to resume through automatically instead
    # of pausing for human review. Empty (the default) pauses at every gate,
    # same as today. Validated against REVIEW_GATES in
    # WorkflowManager.start_workflow — "handle_error" can never be one of
    # these, its resume semantics aren't a plain approve.
    auto_approve_gates: list[str] = Field(default_factory=list)
    # P12: per-run override of the detected catalog/metadata classification,
    # the top of the three layers (detected -> per-origin -> per-run). Shape:
    # see src/mcp_server/tools/metadata_classification.py.
    metadata_overrides: dict[str, Any] | None = None


class WorkflowStart(BaseModel):
    request: str
    # Subject-first mode (Phase 3.3 of the fix-bugs follow-up plan): when
    # set, merge_scope is derived directly from this name instead of asking
    # the LLM to extract a subject from `request`'s free text. `request`
    # still carries some text — parse_request's LLM call still needs it for
    # entity-group naming and explicit-vs-inferred classification, which are
    # independent of scope extraction.
    subject: str | None = None
    origins: list[dict[str, Any]]
    destination: dict[str, Any]
    # Replay a saved profile's pinned decisions instead of re-deriving them.
    profile_name: str | None = None
    # Write this run's decisions back to that profile when it completes.
    save_as_profile: str | None = None
    # Ignore any tracked watermark and re-extract every table in full. Needed
    # when the destination was edited (rows deleted) and the user wants them
    # back — an incremental run would see nothing new and load 0.
    full_remerge: bool = False
    # Per-field survivorship override for this run (Phase 5, O.3), e.g.
    # {"revenue": ["numeric_max"], "_default": ["priority", "recency"]}.
    # Takes effect ahead of a saved profile's pinned conflict_policy.
    conflict_policy: dict[str, Any] | None = None
    # Per-entity matching override for this run (O.2 / Part 1.6.A), keyed by
    # entity type with an optional "_default" entry applied when no
    # per-entity type is known yet (target_entities isn't derived until
    # after parse_request runs). Takes effect ahead of a saved profile's
    # pinned matching_rules.
    matching_rules: dict[str, Any] | None = None
    # Part 1.6.A Advanced-panel overrides for this run only.
    run_config: RunConfig | None = None
    # FIX-57 A2 (DESIGN_scope_modes_FIX57 §2): the explicit scope contract.
    # ABSENT => exactly today's semantics (subject/request paths stay byte-
    # compatible). Present => parse_request derives scope from this payload
    # and the LLM scope branch is inert for the run. `subject` mechanically
    # deprecates: subject-only bodies keep their shipped subject-first
    # behavior (which IS mode=named semantics); sending both is a 422 —
    # silent precedence between two scope mechanisms is exactly the
    # hazard this field exists to kill.
    merge_target: dict[str, Any] | None = None


class Feedback(BaseModel):
    """A decision at one HITL gate.

    ``decision`` is one of:

    ``approve``  continue with what the pipeline produced
    ``edit``     continue, applying the edits carried in this payload
    ``retry``    send the work back to the node that produced it, with
                 ``reason`` added to that node's prompt
    ``reject``   stop the run; nothing is written to the destination
    ``abort``    synonym for ``reject``; the natural word at the error gate
    ``skip``     error gate only: continue past a step that failed, leaving
                 the merge knowingly incomplete by that step's output
    """

    decision: str
    reason: str | None = None
    mapping_edits: list[dict[str, Any]] | None = None
    cluster_decisions: list[dict[str, Any]] | None = None
    entity_tables: dict[str, list[dict[str, Any]]] | None = None
    # Custom cross-table column dependencies added at the deps gate (Phase
    # 2.4) — {child_origin, child_table, child_column, parent_origin,
    # parent_table, parent_column, rationale}, one dict per link.
    column_dependencies: list[dict[str, Any]] | None = None
    # The edited scope plan from the scope gate (Phase 5.2) — same shape as
    # scope_plan.entities, with each row's "enabled" possibly toggled off.
    # human_review_scope's own node body replaces state["scope_plan"]
    # wholesale with this on resume; no separate merge step needed here.
    scope_plan: dict[str, Any] | None = None
    # P10: the pre-load thresholds the operator confirmed at the final gate,
    # {invariant name: number}. Untyped values on purpose: load_data fails
    # closed on anything that is not a finite number.
    thresholds: dict[str, Any] | None = None
    # P15/P9: the matches gate's per-pair answers [{entity_type, record_ids,
    # action: "merge" | "keep_separate"}] and the band the operator committed
    # {entity: {auto_match, auto_exclude}}; consumed by apply_band_decisions.
    pair_decisions: list[dict[str, Any]] | None = None
    # FIX-33 (issue #11): at the final gate, a load whose own pre_load_gate
    # payload says would_fail=True may only be approved with this exact
    # phrase (case/whitespace normalised) in this field — a typed
    # acknowledgement that the operator overrode the machine's refusal.
    threshold_override_ack: str | None = None
    band_thresholds: dict[str, Any] | None = None


class WorkflowRejected(Exception):
    """A start/feedback request the service refuses, with the HTTP-shaped
    code the REST surface would have answered. Surfaces differ in transport,
    never in verdict or message (ruling O-4)."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_manager: WorkflowManager | None = None
_manager_lock = threading.Lock()


def get_manager() -> WorkflowManager:
    """The process-wide WorkflowManager — ONE per process so a run started
    on one surface is visible and steerable from any other."""
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = WorkflowManager()
        return _manager


def set_manager(manager: WorkflowManager | None) -> None:
    """Test/embedder seam: install (or clear) the manager singleton."""
    global _manager
    with _manager_lock:
        _manager = manager


def start_from_body(
    manager: WorkflowManager, config_path: str, body: dict[str, Any]
) -> dict[str, Any]:
    """The whole start semantics, transport-free.

    The REST route and the MCP `start_merge` tool both land here; every
    rejection carries the code and message the shipped REST route answered
    with, so parity is by construction, not by duplicated tests.
    """
    request = str(body.get("request") or "")
    origins = body.get("origins") or []
    destination = body.get("destination") or {}
    run_config = body.get("run_config")
    if not request.strip():
        raise WorkflowRejected(400, "Request text is required.")
    if not origins:
        raise WorkflowRejected(400, "Configure at least one origin database.")
    if not destination:
        raise WorkflowRejected(400, "Configure the destination database.")
    if run_config and run_config.get("auto_approve_gates"):
        invalid = set(run_config["auto_approve_gates"]) - set(REVIEW_GATES)
        if invalid:
            raise WorkflowRejected(
                422,
                f"auto_approve_gates contains unknown gate(s): {sorted(invalid)}. "
                f"Valid: {REVIEW_GATES}.",
            )
    profile_name = body.get("profile_name")
    if body.get("save_as_profile"):
        # Create it up front so the run has somewhere to pin its
        # decisions when it finishes.
        try:
            save_profile(
                build_profile(
                    str(body["save_as_profile"]),
                    user_request=request,
                    origins=list(origins),
                    destination=dict(destination),
                )
            )
        except ValueError as exc:
            raise WorkflowRejected(422, str(exc)) from exc
        profile_name = body["save_as_profile"]
    merge_target_in = body.get("merge_target")
    if merge_target_in is not None:
        # Same validator the UI/MCP edges use — a body that fails
        # here fails identically on every surface (O-4 parity).
        # Validated OUTSIDE the workflow-start try so the typed error is
        # never swallowed by its catch-all into a misleading 500.
        try:
            mt = validate_merge_target_payload(merge_target_in)
        except ValueError as exc:
            raise WorkflowRejected(422, f"merge_target: {exc}") from exc
        if body.get("subject"):
            raise WorkflowRejected(
                422,
                "send subject OR merge_target, not both — subject is the "
                "legacy spelling of merge_target {mode: named}.",
            )
    else:
        mt = None
    try:
        thread_id = manager.start_workflow(
            request,
            config_path,
            origins=origins,
            destination=destination,
            profile_name=profile_name,
            full_remerge=bool(body.get("full_remerge")),
            conflict_policy=body.get("conflict_policy"),
            matching_rules=body.get("matching_rules"),
            run_config=run_config,
            subject=body.get("subject"),
            merge_target=mt,
        )
    except ValueError as exc:
        raise WorkflowRejected(404, str(exc)) from exc
    except Exception as exc:
        logger.error("start_workflow failed: %s", exc, exc_info=True)
        raise WorkflowRejected(500, f"Failed to start workflow: {exc}") from exc
    return {"thread_id": thread_id, "profile_name": profile_name}


def feedback_from_body(
    manager: WorkflowManager, thread_id: str, body: dict[str, Any]
) -> dict[str, Any]:
    """The whole gate-feedback semantics, transport-free (see
    start_from_body for the parity law)."""
    decision_raw = body.get("decision")
    decision = str(decision_raw or "").strip().lower()
    if decision not in _DECISIONS:
        raise WorkflowRejected(
            422,
            f"Unknown decision '{decision_raw}'. Expected one of: {', '.join(sorted(_DECISIONS))}.",
        )

    # Approve-race guard: re-fetch live status (with a short retry) before
    # resuming, exactly as the old Gradio submit_feedback did — the first
    # approve after an interrupt can otherwise be a silent no-op if the
    # client's cached status hadn't caught up.
    live = manager.get_workflow_status(thread_id)
    if live.get("status") != "interrupted":
        time.sleep(0.5)
        live = manager.get_workflow_status(thread_id)
    if live.get("status") != "interrupted":
        time.sleep(1.0)
        live = manager.get_workflow_status(thread_id)
    if live.get("status") != "interrupted":
        raise WorkflowRejected(
            409,
            f"Workflow is not paused (status={live.get('status')}). "
            "Please wait a moment and try again.",
        )

    node = live.get("current_interrupt_node") or "human_review_deps"

    # "skip" means "continue past a step that failed" and only the error
    # gate has a failed step to skip. Accepting it at a review gate would
    # quietly read as approval of output nobody actually approved.
    if decision == "skip" and node != "handle_error":
        raise WorkflowRejected(
            422,
            "'skip' is only valid at the error gate; this run is paused "
            f"at '{node}'. Use approve, edit, retry, or reject.",
        )

    feedback: dict[str, Any] = {
        # "approved" is what the older node bodies and the final-approval
        # guard read; "edit" is an approval that also carries changes.
        "approved": decision in ("approve", "edit"),
        "decision": decision,
        "node": node,
    }
    for key in (
        "reason",
        "mapping_edits",
        "cluster_decisions",
        "entity_tables",
        "column_dependencies",
        "scope_plan",
        "thresholds",
        "pair_decisions",
        "band_thresholds",
    ):
        if body.get(key) is not None:
            feedback[key] = body[key]

    # FIX-33 (issue #11): this run's own pre_load_gate said would_fail=True
    # and the gate still accepted a plain approve — the guardrail then
    # killed the run "unrecoverably" five seconds later. A run the machine
    # already knows will be refused cannot be waved through by the same
    # click that trips the guardrail; the only way past is a typed
    # acknowledgement, and that ack is recorded into the run's feedback
    # (and thus the run report) so the override is auditable.
    # The refusal is keyed on the payload the operator was SHOWN, so a
    # mid-air gate payload can never silently approve a doomed load.
    if node == "human_final_approval" and decision in ("approve", "edit"):
        gate = ((live.get("interrupt_data") or {}).get("data") or {}).get("pre_load_gate") or {}
        if gate.get("would_fail"):
            violated_names = [
                name
                for name, entities in (gate.get("entities_violating") or {}).items()
                if entities
            ] + list(gate.get("unusable_edits") or [])
            violated_detail = [
                f"{name} (violating: {', '.join((gate.get('entities_violating') or {}).get(name) or []) or '-'})"
                for name in (gate.get("entities_violating") or {})
                if (gate.get("entities_violating") or {}).get(name)
            ] + [
                f"{name}: confirmed threshold is not a number"
                for name in gate.get("unusable_edits") or []
            ]
            ack = " ".join(str(body.get("threshold_override_ack") or "").split()).upper()
            if ack != _PRELOAD_OVERRIDE_ACK:
                raise WorkflowRejected(
                    409,
                    "Refused: this run's own pre-load gate says the load "
                    "would be rejected "
                    + (f"({'; '.join(violated_detail)})" if violated_detail else "")
                    + ". Approve is disabled until the invariants pass or "
                    "you acknowledge the override by sending, in "
                    "'threshold_override_ack', exactly: \"" + _PRELOAD_OVERRIDE_ACK + '"',
                )
            feedback["threshold_override"] = {
                "ack": _PRELOAD_OVERRIDE_ACK,
                "recorded_at": datetime.now(UTC).isoformat(),
                "violated_invariants": violated_names,
                "violated_detail": violated_detail,
                "confirmed_thresholds": body.get("thresholds"),
            }
            logger.warning(
                "Workflow %s: operator typed-ack override at the final gate "
                "despite would_fail=True: %s",
                thread_id,
                "; ".join(violated_detail) or "unspecified invariants",
            )

    manager.resume_workflow(thread_id, feedback)
    # Return the status right after resuming so the client can react
    # immediately (a mapping-edit validation failure re-interrupts and
    # surfaces the error in interrupt_data.data.error).
    return manager.get_workflow_status(thread_id)
