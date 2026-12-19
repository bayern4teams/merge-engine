# Issue #10 — UI cannot re-attach to an interrupted workflow after reload (owner hit this live)
**Symptom (2026-12-19 15:1x)**: owner approved nothing yet at human_final_approval; browser tab crashed /
he refreshed; UI now shows fresh Setup wizard; paused run invisible; Approve unclickable.

**Server side is healthy (machine-proven)**:
- GET /api/workflow/wf_c45822d1/status -> interrupted @ human_final_approval, full interrupt_data present.
- GET /api/workflow/active -> [{thread_id: wf_c45822d1, status: interrupted, node: human_final_approval}].
- POST /api/workflow/{id}/feedback {decision:'approve'} would resume correctly (race-guard built in,
  src/api/main.py:748-780).

**Root cause (frontend)**: the fetch wrapper for /api/workflow/active EXISTS (api.ts:417) but **zero
components call it** (grep over src/ui/frontend/src: no call sites). App mount always renders the Setup
wizard; the gate view lives only in the page-session memory that started the run. A reload/crash orients
the operator to the run exactly nowhere. Second facet: while a resumed run works server-side, a detached
UI shows no progress at all (no attach = no poll).

**Fix direction (fixer, UI only)**: on mount, poll /api/workflow/active; if any workflow is
interrupted/running, render its gate card (data already available via status); show run id + node;
provide abort/approve exactly like inline gates. Acceptance: reload the page mid-gate -> gate re-renders
with same payload; approve works from the re-attached view.

**Operator workaround (owner-side)**: approve by CLI: curl -X POST
http://127.0.0.1:7881/api/workflow/wf_c45822d1/feedback -H 'Content-Type: application/json' -d
'{"decision":"approve"}' — same code path the button uses (manager.resume_workflow).
