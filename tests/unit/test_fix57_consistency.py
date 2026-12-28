"""FIX-57 design §4 consistency laws (ruling O-5, Option Y all-or-nothing).

Option Y buys cheap scoped runs by reading only the closure — the price is
that two scoped runs can fork decisions over shared records. The ruling
ships the closure AND the three consistency fixes together:

1. cross-subject destination dedup: every run entity's destination LINEAGE
   rows join the candidate pool, so a shared contact adopts the id the
   destination already holds (one destination row, not two);
2. scope-aware resolve_cache key: a scoped run's decisions may never replay
   as another scope's (the hash carries the subject);
3. decision-memory replay: recorded pair decisions are reusable across runs
   keyed by the question itself.
"""

from __future__ import annotations

from typing import Any

import pytest


class _FakeConnector:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables

    def list_tables(self) -> list[str]:
        return sorted(self._tables)

    def read_entity_rows(self, table: str, limit: int = 2000) -> list[dict[str, Any]]:
        return list(self._tables.get(table, []))[:limit]

    def close(self) -> None:
        pass


class _FakeSpool:
    def __init__(self) -> None:
        self.appended: dict[str, list[dict[str, Any]]] = {}
        self.base_counts: dict[str, int] = {}

    def append(self, entity_type: str, rows: list[dict[str, Any]]) -> None:
        self.appended.setdefault(entity_type, []).extend(rows)

    def row_count(self, entity_type: str) -> int:
        return self.base_counts.get(entity_type, 0) + len(self.appended.get(entity_type, []))


def _state(active: bool = True) -> dict[str, Any]:
    return {
        "run_id": "run-test",
        # FIX-57 contract rides ONLY a scoped run: a legacy run (active
        # False) carries neither key and stays byte-identical (g1 law).
        **(
            {
                "merge_target": {"mode": "named", "company_name": "acme"},
                "merge_scope": {"active": True, "subject": "DISH", "scope_type": "company"},
            }
            if active
            else {"merge_scope": {"active": False, "subject": "DISH", "scope_type": "company"}}
        ),
        "destination": {"type": "postgresql", "host": "x"},
    }


class TestCrossSubjectDestinationDedup:
    def _run_injection(
        self,
        monkeypatch,
        entity_map: dict[str, dict[str, str]],
        active: bool = True,
    ) -> tuple[Any, dict[str, Any]]:
        import src.mcp_server.tools.load_data as tload
        from src.orchestrator.nodes.resolve_entities import (
            _inject_subject_destination_rows,
        )

        connector = _FakeConnector(
            {
                "company": [
                    {"id": "c1", "name": "DISH Network"},
                    {"id": "c2", "name": "Other Co"},
                ],
                "person": [
                    {"id": "p7", "name": "John Smith"},
                    {"id": "p99", "name": "Stranger"},
                ],
            }
        )
        monkeypatch.setattr(tload, "_get_destination_connector", lambda cfg: connector)
        spool = _FakeSpool()
        spool.base_counts = {"company": 1, "person": 1}
        extracted = {"company": {"rows": 1}, "person": {"rows": 1}}
        state = _state(active)
        _inject_subject_destination_rows(state, spool, entity_map, extracted)
        return spool, extracted

    def test_subject_rows_still_injected(self, monkeypatch) -> None:
        spool, _ = self._run_injection(monkeypatch, {})
        companies = spool.appended.get("company", [])
        assert [r["id"] for r in companies] == ["c1"]  # mention-matched only

    def test_lineage_rows_injected_for_other_entities(self, monkeypatch) -> None:
        # A previous scoped run issued destination id p7 for a person. This
        # run (different subject) holds a record that ER will judge the same
        # person — p7 must be IN the pool so the cluster adopts it (one
        # destination row, not two).
        entity_map = {"person": {"origin_2:people:5": "p7"}}
        spool, extracted = self._run_injection(monkeypatch, entity_map)
        persons = spool.appended.get("person", [])
        assert [r["id"] for r in persons] == ["p7"], "lineage-bounded injection"
        assert persons[0]["_origin_id"] == "__destination__"
        assert extracted["person"]["row_count"] == 2  # handle refreshed (1 + injected)

    def test_foreign_rows_never_pollute_the_pool(self, monkeypatch) -> None:
        # p99 was never issued by the engine — it must NOT join the pool.
        entity_map = {"person": {"origin_2:people:5": "p7"}}
        spool, _ = self._run_injection(monkeypatch, entity_map)
        assert all(r["id"] != "p99" for r in spool.appended.get("person", []))

    def test_no_lineage_no_injection(self, monkeypatch) -> None:
        spool, _ = self._run_injection(monkeypatch, {})
        assert "person" not in spool.appended

    def test_unscoped_run_is_untouched(self, monkeypatch) -> None:
        entity_map = {"person": {"origin_2:people:5": "p7"}}
        spool, _ = self._run_injection(monkeypatch, entity_map, active=False)
        assert spool.appended == {}, "knob-absent / legacy runs must stay byte-identical"

    def test_id_map_adopts_existing_destination_id(self, monkeypatch) -> None:
        import src.mcp_server.tools.load_data as tload
        from src.orchestrator.nodes.resolve_entities import (
            _inject_subject_destination_rows,
        )

        connector = _FakeConnector(
            {
                "person": [{"id": "p7", "name": "John Smith"}],
                "company": [{"id": "c1", "name": "DISH"}],
            }
        )
        monkeypatch.setattr(tload, "_get_destination_connector", lambda cfg: connector)
        entity_map: dict[str, dict[str, str]] = {"person": {"origin_2:people:5": "p7"}}
        _inject_subject_destination_rows(
            _state(), _FakeSpool(), entity_map, {"company": {"rows": 1}, "person": {"rows": 1}}
        )
        assert entity_map["person"]["__destination__:person:p7"] == "p7", (
            "a cluster containing the injected row adopts the EXISTING id"
        )


class TestScopeAwareResolveCacheKey:
    def test_subject_is_part_of_the_key(self) -> None:
        from src.mcp_server.tools import resolve_cache

        records = [{"id": "1", "name": "John Smith"}]
        k_a = resolve_cache.content_hash("person", records, None, "DISH", None, False)
        k_b = resolve_cache.content_hash("person", records, None, "ACME", None, False)
        assert k_a != k_b, (
            "a scoped run's matching result must never replay as another "
            "scope's (design §4: the cache key includes the scope)"
        )

    def test_unscoped_shape_unchanged(self) -> None:
        from src.mcp_server.tools import resolve_cache

        records = [{"id": "1", "name": "John Smith"}]
        k1 = resolve_cache.content_hash("person", records, None, None, None, False)
        k2 = resolve_cache.content_hash("person", records, None, None, None, False)
        assert k1 == k2


class TestDecisionMemoryReplay:
    def test_pair_decision_replays_across_runs(self, tmp_path) -> None:
        from src.orchestrator.decision_memory import DecisionMemory

        path = tmp_path / "memory.json"
        question = {"entity_type": "person", "a": "origin_1:people:1", "b": "origin_2:people:2"}
        run1 = DecisionMemory(path)
        run1.record(question, "keep_separate")

        run2 = DecisionMemory(path)  # a fresh run over the same file
        assert run2.lookup(question) == "keep_separate", (
            "a second scoped run must replay the first run's decision, "
            "not re-litigate it and fork a different cluster"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
