"""B8 live staging tier — synthetic handed-over stores + verbatim perf record.

Prompt law: BEFORE any 'ready' claim, the live tier must run against
synthetic handed-over Postgres stores, conforming AND deliberately broken,
with p95 latency + the memory curve recorded verbatim. The broken variants
are load-bearing: each breaks a DIFFERENT gate (conformance / D-7 mapping
trust / connect-auth) and must stay a loud, typed, DISABLED (or untrusted)
outcome with no key issued where the law says so.

Stores are SYNTHETIC tables inside the harness's per-session sandbox schema
— the live contract established by the P21/B3/B4 tiers; no server-level
objects are created anywhere.

Numbers land in b8_staging_measured.json, committed verbatim — headline
stats in reports come from that artifact, never re-derived (reporting law).
"""

from __future__ import annotations

import json
import os
import platform
import time
import uuid
from pathlib import Path
from typing import Any

import pytest

from src.orchestrator import er_registrations as reg
from tests.part1.p21_live_harness import live_only

pytestmark = [live_only]

ARTIFACT = Path(__file__).parent / "b8_staging_measured.json"

_ENV_BASE = {"host": "B8_STG_H", "port": "B8_STG_PORT", "user": "B8_STG_U", "database": "B8_STG_D"}


@pytest.fixture
def env_at_live(monkeypatch: pytest.MonkeyPatch, dest: Any) -> dict[str, str]:
    """Registration env NAMES pointing at the live stack IN-SESSION (values
    copied, never printed); schema literals = the sandbox this session
    already owns. The auth-broken variant gets its own WRONG password name."""
    monkeypatch.setenv("B8_STG_H", os.environ["ER_TEST_PG_HOST"])
    monkeypatch.setenv("B8_STG_PORT", os.environ["ER_TEST_PG_PORT"])
    monkeypatch.setenv("B8_STG_U", os.environ["ER_TEST_PG_USER"])
    monkeypatch.setenv("B8_STG_P", os.environ["ER_TEST_PG_PASSWORD"])
    monkeypatch.setenv("B8_STG_D", os.environ["ER_TEST_PG_DB"])
    monkeypatch.setenv("B8_BAD_P", "wrong-password-must-fail-auth")
    return {
        **_ENV_BASE,
        "password": "B8_STG_P",
        "schema": dest._schema,
        "er_schema": dest._schema,
    }


@pytest.fixture(autouse=True)
def _registry(dest: Any) -> None:
    reg.ensure_registration_table(dest)


def _rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return -1


def _synthetic_store(
    sql: Any, dest: Any, table: str, *, rows: list[tuple[str, str]], pk: bool
) -> None:
    """A synthetic handed-over table INSIDE the session's sandbox schema."""
    pk_clause = " PRIMARY KEY" if pk else ""
    sql.execute(f'DROP TABLE IF EXISTS "{dest._schema}"."{table}"')
    sql.execute(
        f'CREATE TABLE "{dest._schema}"."{table}" ('
        f"id TEXT{pk_clause}, name TEXT NOT NULL, country TEXT, website TEXT, notes TEXT)"
    )
    for rid, name in rows:
        sql.execute(
            f'INSERT INTO "{dest._schema}"."{table}" (id, name) VALUES (%s, %s)', (rid, name)
        )


def test_b8_conforming_store_serves_end_to_end(
    dest: Any, seeded: Any, env_at_live: dict[str, str]
) -> None:
    row = reg.register(
        dest,
        name=f"b8-ok-{uuid.uuid4().hex[:8]}",
        connection_env=env_at_live,
    )
    assert row["enabled"] is True  # REAL lifecycle over real psycopg2
    assert row["api_key"]
    assert row["conformance"]["ok"] is True

    # served data path on the synthetic handed-over store
    from src.mcp_server.connectors.postgresql_destination import (
        PostgreSQLDestinationConnector,
    )
    from src.orchestrator.er_service import ErService

    served = PostgreSQLDestinationConnector(
        {**reg.expand_connection({"connection_env": env_at_live})}
    )
    served.ensure_er_side_tables()
    try:
        svc = ErService(seeded)
        tag = uuid.uuid4().hex[:6]
        item = {
            "item_id": f"b8-{tag}",
            "idempotency_key": f"b8-{tag}",
            "entity_type": "companies",
            "attributes": {"name": f"Probe {tag} GmbH"},
        }
        _status, body = svc.run_resolve({"items": [item]})
        assert body["results"][0]["decision"] == "CREATED"
        again = {**item, "item_id": f"b8-{tag}-2", "idempotency_key": f"b8-{tag}-2"}
        _status, res2 = svc.run_resolve({"items": [again]})
        assert res2["results"][0]["decision"] == "MATCHED"  # the row really persisted
    finally:
        served.close()


def test_b8_broken_variants_stay_loud(dest: Any, sql: Any, env_at_live: dict[str, str]) -> None:
    # (1) required unified table absent -> conformance floor refuses, NO key
    row = reg.register(
        dest,
        name=f"b8-miss-{uuid.uuid4().hex[:8]}",
        connection_env=env_at_live,
        unified_types={"companies": {"table": "companies_b8_absent"}},
    )
    assert row["enabled"] is False
    assert row["api_key"] == ""  # no key ever issued
    assert row["conformance"]["missing_tables"]

    # (2) duplicate ids -> D-7 verification refuses to trust the mapping,
    #     even though the table itself conforms
    dup = "companies_b8_dup"
    _synthetic_store(
        sql, dest, dup, rows=[("d-1", "Dup A"), ("d-1", "Dup B"), ("d-2", "Dup C")], pk=False
    )
    try:
        row = reg.register(
            dest,
            name=f"b8-dup-{uuid.uuid4().hex[:8]}",
            connection_env=env_at_live,
            unified_types={"companies": {"table": dup}},
            mapping={
                "entity_tables": {
                    "companies": {"table": dup, "id_column": "id", "name_column": "name"}
                }
            },
        )
        assert row["mapping"]["trusted"] is False
        assert row["mapping"]["notes"], "untrusted mapping must carry the loud reason list"
    finally:
        sql.execute(f'DROP TABLE IF EXISTS "{dest._schema}"."{dup}"')

    # (3) auth failure -> typed refusal, disabled, no key
    row = reg.register(
        dest,
        name=f"b8-auth-{uuid.uuid4().hex[:8]}",
        connection_env={**env_at_live, "password": "B8_BAD_P"},
    )
    assert row["enabled"] is False
    assert row["api_key"] == ""
    assert row["conformance"]["connect_error"] or not row["conformance"]["ok"]


def test_b8_p95_and_memory_curve_verbatim(
    dest: Any, sql: Any, seeded: Any, env_at_live: dict[str, str]
) -> None:
    """The 'ready' claim's numbers: 200 sequential resolves on the synthetic
    store, latency percentiles + RSS curve recorded VERBATIM into
    b8_staging_measured.json (committed; reports quote the artifact)."""
    from src.mcp_server.connectors.postgresql_destination import (
        PostgreSQLDestinationConnector,
    )
    from src.orchestrator.er_service import ErService

    served = PostgreSQLDestinationConnector(
        {**reg.expand_connection({"connection_env": env_at_live})}
    )
    served.ensure_er_side_tables()
    svc = ErService(seeded)
    n = 200
    latencies: list[float] = []
    rss_curve: list[dict[str, int]] = []
    try:
        for i in range(n):
            item = {
                "item_id": f"b8-perf-{i}",
                "idempotency_key": f"b8-perf-{i}",
                "entity_type": "companies",
                "attributes": {"name": f"zqx{uuid.uuid4().hex}"},
            }
            t0 = time.perf_counter()
            _status, body = svc.run_resolve({"items": [item]})
            latencies.append((time.perf_counter() - t0) * 1000.0)
            assert body["results"][0]["decision"] == "CREATED"
            if i % 25 == 24:
                rss_curve.append({"after_requests": i + 1, "rss_kb": _rss_kb()})
    finally:
        served.close()
    lat = sorted(latencies)
    sql.execute(f'SELECT count(*) FROM "{dest._schema}".companies')
    record = {
        "_law": "verbatim B8 staging measurement; headline stats quoted from HERE",
        "host": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpus": os.cpu_count(),
        },
        "requests": n,
        "store": "synthetic handed-over Postgres store (session sandbox schema, per-session seed)",
        "latency_ms": {
            "p50": round(lat[n // 2], 2),
            "p95": round(lat[int(n * 0.95) - 1], 2),
            "p99": round(lat[int(n * 0.99) - 1], 2),
            "max": round(lat[-1], 2),
            "all_ms": [round(x, 2) for x in latencies],
        },
        "rss_kb_curve": rss_curve,
        "rows_after": int(sql.fetchone()[0]),
    }
    ARTIFACT.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    # honest sanity assertions (not thresholds — the numbers ARE the report)
    assert record["rows_after"] >= n
    assert record["latency_ms"]["p95"] > 0
