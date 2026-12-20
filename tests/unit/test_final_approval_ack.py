"""FIX-33 (issue #11): the final-approval gate must REFUSE a plain approve when
its own payload says ``pre_load_gate.would_fail`` is True, and only proceed on a
typed-ack override that is RECORDED into the run's feedback payload.

FIX-35 contract pin: ``cluster_decisions`` sent from the matches gate must ride
through to ``resume_workflow`` untouched (the split/evict control's payload).

FIX-32 contract pin: ``GET /api/workflow/active`` (the mount-time re-attach
poll) delegates to the manager and exposes ``current_interrupt_node``.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_api

# Must match src/api/main.py's _PRELOAD_OVERRIDE_ACK and the frontend's
# PRELOAD_OVERRIDE_ACK in src/ui/frontend/src/api.ts.
ACK_PHRASE = "I ACKNOWLEDGE THE RISK AND LOAD ANYWAY"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_api())


@pytest.fixture
def mock_manager():
    mgr = MagicMock()
    with patch("src.api.main.get_manager", return_value=mgr):
        yield mgr


def _final_approval_status(would_fail: bool) -> dict:
    gate = {
        "invariants": {
            "largest_cluster_share": {
                "measured": 0.135,
                "threshold": 0.0157,
                "violated": would_fail,
            },
            "mapping_coverage": {
                "measured": 0.9,
                "threshold": 0.5,
                "violated": False,
            },
        },
        "entities_at_worst": {"largest_cluster_share": ["company"]},
        "entities_violating": {"largest_cluster_share": ["company"] if would_fail else []},
        "coverage_exempt": {},
        "unusable_edits": [],
        "would_fail": would_fail,
    }
    return {
        "status": "interrupted",
        "current_interrupt_node": "human_final_approval",
        "interrupt_data": {
            "node": "human_final_approval",
            "title": "Final Approval",
            "data": {"pre_load_gate": gate},
        },
    }


# ── FIX-33: refuse plain approve on would_fail ──────────────────────────────


def test_final_approval_refuses_plain_approve_when_would_fail(client, mock_manager):
    mock_manager.get_workflow_status.return_value = _final_approval_status(True)
    resp = client.post("/api/workflow/wf_1/feedback", json={"decision": "approve"})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert "largest_cluster_share" in detail
    assert ACK_PHRASE in detail, "refusal must name the exact override phrase the UI shows"
    mock_manager.resume_workflow.assert_not_called()


def test_final_approval_refuses_wrong_ack_phrase(client, mock_manager):
    mock_manager.get_workflow_status.return_value = _final_approval_status(True)
    resp = client.post(
        "/api/workflow/wf_1/feedback",
        json={"decision": "approve", "threshold_override_ack": "i approve anyway"},
    )
    assert resp.status_code == 409
    mock_manager.resume_workflow.assert_not_called()


def test_final_approval_accepts_typed_ack_and_records_override(client, mock_manager):
    mock_manager.get_workflow_status.return_value = _final_approval_status(True)
    resp = client.post(
        "/api/workflow/wf_1/feedback",
        # case/whitespace are normalised; the WORDS must be exact
        json={"decision": "approve", "threshold_override_ack": f"  {ACK_PHRASE.lower()} "},
    )
    assert resp.status_code == 200
    mock_manager.resume_workflow.assert_called_once()
    _, feedback = mock_manager.resume_workflow.call_args[0]
    override = feedback.get("threshold_override")
    assert isinstance(override, dict), "approve must record the typed ack into the feedback payload"
    assert override["ack"] == ACK_PHRASE
    assert "largest_cluster_share" in override["violated_invariants"]
    assert override["recorded_at"], "override record needs a timestamp"
    assert feedback["approved"] is True


def test_final_approval_clean_approve_unchanged(client, mock_manager):
    mock_manager.get_workflow_status.return_value = _final_approval_status(False)
    resp = client.post("/api/workflow/wf_1/feedback", json={"decision": "approve"})
    assert resp.status_code == 200
    _, feedback = mock_manager.resume_workflow.call_args[0]
    assert "threshold_override" not in feedback


def test_final_approval_guardrail_absent_payload_still_passes(client, mock_manager):
    """A gate payload without a pre_load_gate (older runs) must not be blocked."""
    mock_manager.get_workflow_status.return_value = {
        "status": "interrupted",
        "current_interrupt_node": "human_final_approval",
        "interrupt_data": {"node": "human_final_approval", "title": "t", "data": {}},
    }
    resp = client.post("/api/workflow/wf_1/feedback", json={"decision": "approve"})
    assert resp.status_code == 200
    mock_manager.resume_workflow.assert_called_once()


def test_reject_is_never_blocked_by_the_guard(client, mock_manager):
    mock_manager.get_workflow_status.return_value = _final_approval_status(True)
    resp = client.post("/api/workflow/wf_1/feedback", json={"decision": "reject"})
    assert resp.status_code == 200
    mock_manager.resume_workflow.assert_called_once()


# ── FIX-35 contract: cluster_decisions ride through ─────────────────────────


def test_feedback_passes_cluster_decisions(client, mock_manager):
    mock_manager.get_workflow_status.return_value = {
        "status": "interrupted",
        "current_interrupt_node": "human_review_matches",
    }
    decisions = [
        {
            "cluster_id": "c-1",
            "entity_type": "company",
            "action": "split",
            "groups": [["r1", "r2"], ["r3"]],
        }
    ]
    resp = client.post(
        "/api/workflow/wf_1/feedback",
        json={"decision": "approve", "cluster_decisions": decisions},
    )
    assert resp.status_code == 200
    _, feedback = mock_manager.resume_workflow.call_args[0]
    assert feedback["cluster_decisions"] == decisions


# ── FIX-32 contract: the active-workflows poll shape ────────────────────────


def test_active_exposes_interrupt_node(client, mock_manager):
    mock_manager.list_active_workflows.return_value = [
        {
            "thread_id": "wf_9",
            "status": "interrupted",
            "current_interrupt_node": "human_final_approval",
        }
    ]
    resp = client.get("/api/workflow/active")
    assert resp.status_code == 200
    entry = resp.json()["active"][0]
    assert entry["thread_id"] == "wf_9"
    assert entry["current_interrupt_node"] == "human_final_approval"
