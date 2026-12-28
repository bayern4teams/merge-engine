"""FIX-57 design §4 integration on a REAL destination (ruling O-5, Option Y).

"Same contact in two scoped runs lands ONE destination row after dedup" —
run 1 (subject A) wrote person id p7; run 2 (different subject) sees the same
human from a different origin with a different source key. The lineage row
p7 joins run 2's candidate pool, ER clusters the pair, the cluster adopts the
destination's existing id, and the load UPDATES p7 instead of inserting a
second row.

Uses the local docker test stack (me_fix_wave_pg @127.0.0.1:5433, user
postgres; ER_TEST_PG_* may point at an equivalent LOCAL stack), throwaway
schema, dropped on teardown; skips cleanly when no stack is up (loud skip,
nothing demoted silently).

"""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest

from src.mcp_server.connectors.postgresql_destination import PostgreSQLDestinationConnector
from src.mcp_server.tools.load_data import load_data_impl
from src.mcp_server.tools.resolve_entities import resolve_entities_impl

PG = {
    "host": os.environ.get("ER_TEST_PG_HOST", "127.0.0.1"),
    "port": int(os.environ.get("ER_TEST_PG_PORT", "5433")),
    "user": os.environ.get("ER_TEST_PG_USER", "postgres"),
    "password": os.environ.get("ER_TEST_PG_PASSWORD", "mergetest"),
    "database": os.environ.get("ER_TEST_PG_DB", "merge_itest"),
}

_SCHEMA = f"fix57_itest_{uuid.uuid4().hex[:8]}"


def _reachable() -> bool:
    try:
        conn = PostgreSQLDestinationConnector({**PG, "schema": "information_schema"})
        conn.list_tables()
        conn.close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _reachable(),
    reason="local test Postgres not up (docker -p 127.0.0.1:5433 or set ER_TEST_PG_*)",
)


@pytest.fixture(scope="module")
def connector():
    c = PostgreSQLDestinationConnector({**PG, "schema": _SCHEMA})
    c.execute_sql(f'CREATE SCHEMA IF NOT EXISTS "{_SCHEMA}"')
    c.execute_sql(
        f'CREATE TABLE IF NOT EXISTS "{_SCHEMA}".company (id TEXT PRIMARY KEY, name TEXT)'
    )
    c.execute_sql(f'CREATE TABLE IF NOT EXISTS "{_SCHEMA}".person (id TEXT PRIMARY KEY, name TEXT)')
    # What a FIRST scoped run (subject "DISH") left behind:
    c.execute_sql(
        f'INSERT INTO "{_SCHEMA}".company (id, name) VALUES (%s, %s)', ("c1", "DISH Network")
    )
    c.execute_sql(
        f'INSERT INTO "{_SCHEMA}".person (id, name) VALUES (%s, %s)', ("p7", "John Smith")
    )
    yield c
    c.execute_sql(f'DROP SCHEMA IF EXISTS "{_SCHEMA}" CASCADE')
    c.close()


class _FakeSpool:
    def __init__(self) -> None:
        self.appended: dict[str, list[dict[str, Any]]] = {}

    def append(self, entity_type: str, rows: list[dict[str, Any]]) -> None:
        self.appended.setdefault(entity_type, []).extend(rows)

    def row_count(self, entity_type: str) -> int:
        return len(self.appended.get(entity_type, []))


@pytest.mark.asyncio
async def test_second_scoped_run_updates_instead_of_duplicating(connector, monkeypatch):
    import src.mcp_server.tools.load_data as tload
    from src.orchestrator.nodes.resolve_entities import _inject_subject_destination_rows

    # Run 2 persists run 1's issued ids (merge_engine_entity_map semantics):
    # a person record it saw before became destination id p7.
    entity_map: dict[str, dict[str, str]] = {"person": {"origin_2:people:5": "p7"}}

    monkeypatch.setattr(
        tload,
        "_get_destination_connector",
        lambda cfg: connector,
    )
    state = {
        "run_id": "fix57-live-run2",
        "merge_target": {"mode": "named", "company_name": "acme"},
        "merge_scope": {"active": True, "subject": "Globex", "scope_type": "company"},
        "destination": {**PG, "type": "postgresql", "schema": _SCHEMA},
    }
    spool = _FakeSpool()
    from src.orchestrator.spool import make_handle

    extracted = {
        "company": make_handle("r", "company", 1),
        "person": make_handle("r", "person", 1),
    }

    _inject_subject_destination_rows(state, spool, entity_map, extracted)

    # The lineage person row came back from the REAL destination...
    persons = spool.appended.get("person", [])
    assert [r["id"] for r in persons] == ["p7"], "lineage-bounded destination read"
    assert persons[0]["_origin_id"] == "__destination__"
    # ...and the engine's own company row was NOT re-seen under a foreign
    # subject (Globex mentions nothing in "DISH Network").
    assert "company" not in spool.appended

    # Run 2's closure holds the same human from a DIFFERENT origin, keyed
    # differently — exactly the fork Option Y would otherwise allow.
    incoming = {
        "_origin_id": "origin_3",
        "_origin_table": "people",
        "_origin_id_row": "9",
        "name": "John Smith",
    }
    pool = [incoming, *persons]
    result = await resolve_entities_impl(
        "person",
        pool,
        known_cluster_ids=dict(entity_map["person"]),
        subject="Globex",
    )
    clusters = [c for c in result["clusters"] if len(c.get("record_ids", [])) > 1]
    assert clusters, "ER must judge the incoming row and the destination row one person"
    cluster = clusters[0]
    assert cluster["cluster_id"] == "p7", (
        "the cluster adopts the id the destination already holds (design §4: "
        "ONE destination row for the shared contact, not a forked second one)"
    )

    # The load then UPDATES p7 in place.
    merged = {
        "id": cluster["cluster_id"],
        "_cluster_id": cluster["cluster_id"],
        "name": "John Smith",
    }
    load = await load_data_impl(
        entity_type="person",
        records=[merged],
        mapping={"name": {"dest_column": "name"}},
        table_name="person",
        connector=connector,
    )
    assert load["success"] is True
    rows = connector.execute_sql(
        f'SELECT id FROM "{_SCHEMA}".person WHERE name = %s', ("John Smith",)
    )
    assert [r[0] for r in rows] == ["p7"], (
        "two scoped runs, one contact, ONE destination row (FIX-57 §4)"
    )


@pytest.mark.asyncio
async def test_unscoped_run_reads_nothing_from_the_destination(connector, monkeypatch):
    import src.mcp_server.tools.load_data as tload
    from src.orchestrator.nodes.resolve_entities import _inject_subject_destination_rows

    calls: list[str] = []

    class _Counting:
        def __init__(self, inner):
            self._inner = inner

        def list_tables(self):
            calls.append("list_tables")
            return self._inner.list_tables()

        def read_entity_rows(self, table, limit=2000):
            calls.append(f"read:{table}")
            return self._inner.read_entity_rows(table, limit=limit)

    monkeypatch.setattr(tload, "_get_destination_connector", lambda cfg: _Counting(connector))
    state = {
        "run_id": "fix57-live-legacy",
        "merge_scope": {"active": False},
        "destination": {**PG, "type": "postgresql", "schema": _SCHEMA},
    }
    _inject_subject_destination_rows(state, _FakeSpool(), {}, {})
    assert calls == [], "an unscoped run must not touch the destination at all"
