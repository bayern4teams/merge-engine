"""FIX-57 ``merge_target`` wire contract — the single source of truth.

Ratified design: ``.handoff/DESIGN_scope_modes_FIX57.md`` (owner rulings
O-1..O-5; O-5 — extraction-time closure, "Option Y" — SUPERSEDES O-1). The
owner law behind this module is O-4: UI, REST API and MCP must offer
**identical** options, so all three surfaces validate the payload through
THIS model and derive scope state through ``initial_merge_scope()``. A body
that means one thing on one surface can then never mean another thing on a
second one (the parity tests replay the same JSON through all three).

Modes (design §2-§3):
  named   — one company by name; extraction-time closure over the
            value-verified join graph (the shipped plan_scope machinery,
            hardened per design §3 G-a/G-b/G-c).
  full    — declared-none scope: the WHOLE database merges. Distinct from
            today's *accidentally* inactive scope: with an explicit
            ``full`` the LLM scope branch in parse_request is provably
            suppressed — the free-text re-scope hazard
            (DECISION_whole_database_er_mode.md §8 fact 1) cannot recur
            silently on a declared-full run.
  tables  — a chosen set of tables; dependency parents are auto-included
            and labeled at the gate (O-2), deselections never silently
            resurrect via alias resolution, and out-of-scope domains are
            reported as ``out_of_chosen_scope``, never as withholding.

ABSENT ``merge_target`` means exactly today's semantics (the ``subject``
and free-text ``request`` paths stay byte-compatible; legacy ``subject``
deprecates mechanically into ``mode=named`` at the API edge).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, model_validator

ScopeMode = Literal["named", "full", "tables"]


class MergeTargetTable(BaseModel):
    """One chosen table, addressed by origin — design §2's shape."""

    origin_id: str
    table: str


class MergeTarget(BaseModel):
    mode: ScopeMode
    company_name: str | None = None
    tables: list[MergeTargetTable] | None = None

    @model_validator(mode="after")
    def _validate_per_mode(self) -> MergeTarget:
        if self.mode == "named" and not (self.company_name or "").strip():
            raise ValueError("merge_target.mode=named requires a non-empty company_name")
        if self.mode == "tables" and not self.tables:
            raise ValueError("merge_target.mode=tables requires a non-empty tables list")
        if self.mode == "full" and ((self.company_name or "").strip() or self.tables):
            raise ValueError("merge_target.mode=full declares no company_name and no tables")
        return self

    def initial_merge_scope(self) -> dict[str, Any]:
        """The ``merge_scope`` state this contract seeds at run start.

        ``named`` is byte-equivalent to the shipped subject-first seed in
        ``graph.get_initial_state`` (that path is NOT re-implemented here —
        the caller keeps using it; this method exists so MCP/validation
        surfaces agree on the same shape). ``full`` is declared-none:
        active=False like today's inert scope, plus the ``declared`` marker
        that makes the LLM-branch suppression auditable. ``tables`` rides
        the selection inside merge_scope so the scope plan, the deps gate
        and the final gate all read it from one place.
        """
        if self.mode == "named":
            return {
                "active": True,
                "subject": (self.company_name or "").strip(),
                "scope_type": "company",
                "declared": "named",
            }
        if self.mode == "full":
            return {"active": False, "subject": "", "scope_type": "none", "declared": "full"}
        return {
            "active": False,
            "subject": "",
            "scope_type": "none",
            "declared": "tables",
            "selected_tables": [t.model_dump() for t in self.tables or []],
        }


def validate_merge_target_payload(payload: Any) -> dict[str, Any]:
    """Validate a raw wire dict (REST body field, MCP tool argument, UI
    payload) and return the canonical dump. Raises pydantic.ValidationError
    with per-mode messages — every surface fails the SAME way on the SAME
    body, which is what the parity tests assert."""
    return MergeTarget.model_validate(payload).model_dump(exclude_none=True)


def merge_target_from_state(state: dict[str, Any]) -> MergeTarget | None:
    """Read ``state['merge_target']`` back into the validated model, or
    None when absent/unknowable (absent == legacy semantics, byte-
    identical). A malformed in-state payload is a BUG (it entered through
    one validated edge), so it raises loudly instead of being ignored."""
    raw = state.get("merge_target")
    if raw is None:
        return None
    return MergeTarget.model_validate(raw)
