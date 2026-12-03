"""F6(a): a failed LLM scope plan must not silently run on the heuristic plan.

Measured harm (docs/BENCH_ISSUES.md I-6/F6, google_v1 scoped): the LLM call
timed out, `plan_scope_impl` swallowed it, logged a warning, and the run
continued on the heuristic floor — which reached 2/10 companies and lost
the `audit_log` link-path. Silent continuation is banned for exactly this
class: the deps gate already surfaces its LLM-fallback via
`dependency_analysis_warning` (F2 pattern, mirror implemented here) — the
scope gate must show the same loudness:

  * plan_scope_impl returns `llm_fallback` (the failure reason) alongside
    `llm_used` on every path that attempted the LLM and did not use it —
    prompts-missing, empty-plan, and exception (incl. timeout);
  * the plan_scope node carries it into the persisted scope_plan so the
    gate payload builder (which reads STATE at the pause) sees it;
  * `_build_scope_interrupt` surfaces it as `data["warning"]`.
"""

from __future__ import annotations

import pytest

import src.llm as llm_mod
from src.mcp_server.tools.plan_scope import plan_scope_impl
from src.orchestrator.nodes.human_nodes import _build_scope_interrupt

SCHEMAS = {
    "crm": {
        "tables": [
            {
                "name": "company",
                "full_name": "company",
                "columns": [
                    {"name": "id", "type": "int"},
                    {"name": "name", "type": "text"},
                ],
            },
            {
                "name": "audit_log",
                "full_name": "audit_log",
                "columns": [
                    {"name": "id", "type": "int"},
                    {"name": "company_id", "type": "int"},
                ],
            },
        ]
    }
}
TARGETS = ["company", "audit_log"]


class _BoomClient:
    def __init__(self, *_a, **_k):
        pass

    async def call_json(self, *_a, **_k):
        raise TimeoutError("forced scope-LLM timeout")


class _EmptyClient:
    def __init__(self, *_a, **_k):
        pass

    async def call_json(self, *_a, **_k):
        return {"entities": {}, "notes": ""}


@pytest.fixture
def no_est_rows(monkeypatch):
    # The est-rows annotation reaches for live connectors; this test is
    # about the LLM-fallback flag, not row counts.
    import src.mcp_server.tools.plan_scope as ps

    async def _noop(self=None):
        return None

    monkeypatch.setattr(ps, "_annotate_est_rows", _noop, raising=False)


class TestToolFlagsTheFallback:
    async def test_exception_path_reports_llm_fallback(self, monkeypatch, no_est_rows):
        monkeypatch.setattr(llm_mod, "LLMClient", _BoomClient)
        res = await plan_scope_impl(
            subject="Nova",
            subject_entity="company",
            target_entities=TARGETS,
            schemas=SCHEMAS,
            llm_config={"model": "x"},
            origins=[],
        )
        assert res["llm_used"] is False
        assert res.get("llm_fallback"), "LLM failure must be reported, not just logged"
        assert "timeout" in str(res["llm_fallback"]).lower()

    async def test_empty_llm_plan_reports_llm_fallback(self, monkeypatch, no_est_rows):
        monkeypatch.setattr(llm_mod, "LLMClient", _EmptyClient)
        res = await plan_scope_impl(
            subject="Nova",
            subject_entity="company",
            target_entities=TARGETS,
            schemas=SCHEMAS,
            llm_config={"model": "x"},
            origins=[],
        )
        assert res["llm_used"] is False
        assert res.get("llm_fallback")

    async def test_success_has_no_fallback_flag(self, monkeypatch, no_est_rows):
        class _Good:
            def __init__(self, *_a, **_k):
                pass

            async def call_json(self, *_a, **_k):
                return {
                    "entities": {
                        "company": [
                            {
                                "origin_id": "crm",
                                "table": "company",
                                "mode": "match",
                                "columns": ["name"],
                            }
                        ]
                    },
                    "notes": "ok",
                }

        monkeypatch.setattr(llm_mod, "LLMClient", _Good)
        res = await plan_scope_impl(
            subject="Nova",
            subject_entity="company",
            target_entities=TARGETS,
            schemas=SCHEMAS,
            llm_config={"model": "x"},
            origins=[],
        )
        assert res["llm_used"] is True
        assert not res.get("llm_fallback")


class TestGateShowsItLoudly:
    def test_scope_gate_payload_carries_the_warning(self):
        payload = _build_scope_interrupt(
            {
                "subject": "Nova",
                "subject_entity": "company",
                "entities": {},
                "llm_fallback": "LLM scope planning failed: forced timeout",
            }
        )
        assert "heuristic" in payload["data"]["warning"].lower()
        assert "forced timeout" in payload["data"]["warning"]

    def test_healthy_plan_shows_no_warning(self):
        payload = _build_scope_interrupt({"subject": "Nova", "entities": {}})
        assert "warning" not in payload["data"]
