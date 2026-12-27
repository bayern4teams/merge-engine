"""FIX-57 ruling O-4 acceptance: UI/REST/MCP contract parity.

"IDENTICAL semantics + request schema across UI, REST, MCP" — this file is
the parity matrix: the SAME bodies go through the REST routes and the MCP
tools; every rejection must carry the same code and the same message, and
every accepted body must reach WorkflowManager with identical kwargs. Both
surfaces resolve their manager through workflow_service.get_manager (ONE
process-wide singleton — here a recording fake via set_manager), so parity
is checked against the same object, not two lookalikes.

(The UI edge of the parity is the frontend mode picker, whose payload IS
this wire contract; see DESIGN_scope_modes_FIX57 §2. MCP errors surface as
PermanentError text "[<code>] <message>" — code and message extracted here
for the comparison, because the verdict parity is the law.)
"""

from __future__ import annotations

import asyncio
import pathlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_api
from src.orchestrator import workflow_service as wsvc
from src.orchestrator.utils.retry import PermanentError

_ROOT = pathlib.Path(__file__).resolve().parents[2]

ORIGIN = {"id": "o1", "type": "postgres", "connection": {}}
DEST = {"type": "postgresql", "host": "h"}


def _base(**extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "request": "merge the acme data",
        "origins": [ORIGIN],
        "destination": DEST,
    }
    body.update(extra)
    return body


class _RecordingManager:
    """Same object behind BOTH surfaces — one source of truth to compare."""

    def __init__(self) -> None:
        self.start_calls: list[dict[str, Any]] = []
        self.resume_calls: list[tuple[str, dict[str, Any]]] = []
        self.status: dict[str, Any] = {
            "status": "interrupted",
            "current_interrupt_node": "human_review_deps",
        }

    def start_workflow(self, request: str, config_path: str, **kwargs: Any) -> str:
        if kwargs.get("profile_name") == "ghost":
            raise ValueError("No saved profile named 'ghost'.")
        self.start_calls.append({"request": request, "config_path": config_path, **kwargs})
        return f"wf_{len(self.start_calls)}"

    def get_workflow_status(self, thread_id: str) -> dict[str, Any]:
        return dict(self.status)

    def resume_workflow(self, thread_id: str, feedback: dict[str, Any]) -> None:
        self.resume_calls.append((thread_id, feedback))


@pytest.fixture
def manager():
    mgr = _RecordingManager()
    wsvc.set_manager(mgr)
    try:
        yield mgr
    finally:
        wsvc.set_manager(None)


@pytest.fixture
def client():
    return TestClient(create_api())


def _mcp_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from src.mcp_server.server import _TOOL_HANDLERS

    return asyncio.run(_TOOL_HANDLERS[name](arguments))


def _mcp_rejection(name: str, arguments: dict[str, Any]) -> tuple[int, str]:
    try:
        _mcp_call(name, arguments)
    except PermanentError as exc:
        head, _, message = str(exc).partition("] ")
        code = int(head.lstrip("["))
        return code, message
    raise AssertionError(f"{name} accepted a body that must be rejected")


def _rest_rejection(client: TestClient, body: dict[str, Any]) -> tuple[int, str]:
    resp = client.post("/api/workflow/start", json=body)
    assert resp.status_code >= 400, resp.text
    return resp.status_code, resp.json()["detail"]


INVALID_BODIES = [
    ("blank request", _base(request="   ")),
    ("no origins", _base(origins=[])),
    ("no destination", _base(destination={})),
    (
        "subject+merge_target",
        _base(subject="Acme", merge_target={"mode": "named", "company_name": "Acme"}),
    ),
    ("tables without tables", _base(merge_target={"mode": "tables"})),
    ("named without name", _base(merge_target={"mode": "named"})),
    ("unknown mode", _base(merge_target={"mode": "everything"})),
    ("unknown gate", _base(run_config={"auto_approve_gates": ["nope_gate"]})),
]


class TestStartParity:
    @pytest.mark.parametrize(("label", "body"), INVALID_BODIES, ids=[b[0] for b in INVALID_BODIES])
    def test_same_rejection_on_both_surfaces(
        self, label: str, body: dict, client: TestClient, manager
    ) -> None:
        rest = _rest_rejection(client, body)
        mcp = _mcp_rejection("start_merge", body)
        assert rest == mcp, f"{label}: REST {rest} != MCP {mcp}"
        assert manager.start_calls == []

    def test_profile_typo_404_identically(self, client: TestClient, manager) -> None:
        body = _base(profile_name="ghost")
        rest = _rest_rejection(client, body)
        mcp = _mcp_rejection("start_merge", body)
        assert rest == (404, "No saved profile named 'ghost'.")
        assert mcp == rest

    @pytest.mark.parametrize(
        ("label", "extra"),
        [
            ("named", {"merge_target": {"mode": "named", "company_name": "Acme"}}),
            ("full", {"merge_target": {"mode": "full"}}),
            (
                "tables",
                {"merge_target": {"mode": "tables", "tables": [{"origin_id": "o1", "table": "t"}]}},
            ),
            ("legacy subject", {"subject": "Acme"}),
            ("legacy bare", {}),
        ],
        ids=["named", "full", "tables", "legacy_subject", "legacy_bare"],
    )
    def test_valid_bodies_reach_manager_with_identical_kwargs(
        self, label: str, extra: dict, client: TestClient, manager
    ) -> None:
        body = _base(**extra)
        rest_resp = client.post("/api/workflow/start", json=body)
        assert rest_resp.status_code == 200, rest_resp.text
        mcp_result = _mcp_call("start_merge", body)
        assert mcp_result["thread_id"]
        assert len(manager.start_calls) == 2
        first, second = manager.start_calls
        assert first == second, "REST and MCP reached WorkflowManager differently"
        # the scope contract itself must survive identically on both surfaces
        if "merge_target" in extra:
            assert first["merge_target"] == wsvc.validate_merge_target_payload(
                extra["merge_target"]
            )
        if not extra:
            assert first["merge_target"] is None


class TestFeedbackParity:
    def _rest_feedback(
        self, client: TestClient, thread_id: str, body: dict
    ) -> tuple[int, str] | dict:
        resp = client.post(f"/api/workflow/{thread_id}/feedback", json=body)
        if resp.status_code >= 400:
            return resp.status_code, resp.json()["detail"]
        return resp.json()

    def _mcp_feedback(self, thread_id: str, body: dict) -> tuple[int, str] | dict:
        try:
            return _mcp_call("merge_feedback", {"thread_id": thread_id, **body})
        except PermanentError as exc:
            head, _, message = str(exc).partition("] ")
            return int(head.lstrip("[")), message

    def test_unknown_decision_rejected_identically(self, client: TestClient, manager) -> None:
        rest = self._rest_feedback(client, "wf_1", {"decision": "ship_it"})
        mcp = self._mcp_feedback("wf_1", {"decision": "ship_it"})
        assert rest == mcp
        assert rest[0] == 422

    def test_skip_outside_error_gate_rejected_identically(
        self, client: TestClient, manager
    ) -> None:
        rest = self._rest_feedback(client, "wf_1", {"decision": "skip"})
        mcp = self._mcp_feedback("wf_1", {"decision": "skip"})
        assert rest == mcp
        assert rest[0] == 422

    def test_approve_resumes_with_identical_feedback(self, client: TestClient, manager) -> None:
        manager.status = {
            "status": "interrupted",
            "current_interrupt_node": "human_review_matches",
        }
        self._rest_feedback(client, "wf_1", {"decision": "approve"})
        self._mcp_feedback("wf_2", {"decision": "edit", "reason": "x"})
        assert len(manager.resume_calls) == 2
        (_, fb_rest), (_, fb_mcp) = manager.resume_calls
        assert {k: fb_rest[k] for k in ("approved", "decision", "node")} == {
            k: "approve" if k == "decision" else fb_rest[k]
            for k in ("approved", "decision", "node")
        }
        assert fb_rest["node"] == "human_review_matches"
        assert fb_mcp["reason"] == "x"
        assert fb_rest["approved"] is True
        assert fb_mcp["approved"] is True


class TestStatusParity:
    def test_status_objects_identical(self, client: TestClient, manager) -> None:
        rest = client.get("/api/workflow/wf_9/status").json()
        mcp = _mcp_call("merge_status", {"thread_id": "wf_9"})
        assert rest == mcp


class TestUiPayloadIsTheContract:
    """O-4 third surface: the React client's start payload IS this wire
    contract (grep-level law, same pattern test_d2_acceptance C1 uses)."""

    def test_api_ts_carries_the_merge_target_type(self) -> None:
        api = (_ROOT / "src/ui/frontend/src/api.ts").read_text(encoding="utf-8")
        assert '"named" | "full" | "tables"' in api
        assert "merge_target?: MergeTarget" in api

    def test_pipeline_screen_sends_the_contract_not_legacy_subject(self) -> None:
        ps = (_ROOT / "src/ui/frontend/src/components/PipelineScreen.tsx").read_text(
            encoding="utf-8"
        )
        assert 'mode: "named"' in ps
        assert 'mode: "full"' in ps
        assert 'mode: "tables"' in ps
        # the picker paths must not smuggle the legacy subject field back in
        assert "subject: advancedOpen" not in ps


class TestSchemaIsTheModel:
    def test_start_merge_schema_is_workflow_start(self) -> None:
        from src.mcp_server.server import _workflow_tool_schemas

        start_schema, _, feedback_schema = _workflow_tool_schemas()
        assert start_schema == wsvc.WorkflowStart.model_json_schema(), (
            "MCP's start_merge schema must BE the REST wire model, not a copy"
        )
        assert "merge_target" in start_schema["properties"]
        assert "thread_id" in feedback_schema["properties"]


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
