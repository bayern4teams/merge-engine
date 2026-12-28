"""B3 live tier: registration lifecycle against a REAL second Postgres DB.

Proves, end over real psycopg2: the registry DDL, env-NAME expansion, the
real default connector factory building a live served connection, the
conformance floor against real `information_schema`, activation, and that
the served ledger tables land in the SERVED er schema (not the central one).

Skips wholesale unless MERGE_ENGINE_LIVE_DB=1 (same gate as the ER live tier).
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest

from src.orchestrator import er_registrations as reg
from tests.part1.p21_live_harness import live_only

pytestmark = [live_only]

_LIVE_ENV = {
    "host": "B3_LIVE_H",
    "port": "B3_LIVE_PORT",
    "user": "B3_LIVE_U",
    "password": "B3_LIVE_P",
    "database": "B3_LIVE_D",
}


def _point_env_at_live_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """Copy the live stack's own connection env into registration env NAMES
    (values never printed; they stay in the environment)."""
    src_map = {
        "B3_LIVE_H": "ER_TEST_PG_HOST",
        "B3_LIVE_PORT": "ER_TEST_PG_PORT",
        "B3_LIVE_U": "ER_TEST_PG_USER",
        "B3_LIVE_P": "ER_TEST_PG_PASSWORD",
        "B3_LIVE_D": "ER_TEST_PG_DB",
    }
    for target, source in src_map.items():
        value = os.environ.get(source, "")
        assert value, f"live harness env {source} must exist"
        monkeypatch.setenv(target, value)


def test_b3_registration_lifecycle_on_real_postgres(
    seeded: Any,  # the harness fixture that actually CREATES the companies table
    dest: Any,
    sql: Any,
    itest_schema: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _point_env_at_live_db(monkeypatch)
    reg.ensure_registration_table(dest)
    # registry table exists in the central er schema
    sql.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
        (dest._er_schema, reg.REG_TABLE),
    )
    assert sql.fetchall(), "registry DDL did not land in the central er schema"

    name = f"livecheck-{uuid.uuid4().hex[:8]}"
    served_env = dict(_LIVE_ENV)
    # literal schema names (non-secrets, identifier-validated): the harness'
    # isolated schema doubles as the served schema AND its ledger schema —
    # the test role is not entitled to CREATE SCHEMA on this DB.
    served_env["schema"] = itest_schema
    served_env["er_schema"] = itest_schema
    row = reg.register(
        dest,
        name=name,
        connection_env=served_env,
        # NO connector_factory: the real default factory must connect+bootstrap
        unified_types={"companies": {"table": "companies"}},
    )
    assert row["enabled"] is True, f"activation must pass live: {row['health']}"
    assert row["health"] == "ok"
    key = row["api_key"]
    assert key, "activation returns the clear key exactly once"

    # key material: digest stored, clear key verified, wrong key rejected
    fetched = reg.get(dest, name)
    assert fetched is not None
    assert fetched["api_key_sha256"] != key
    assert reg.verify_key(fetched, key) is True
    assert reg.verify_key(fetched, f"{key}x") is False

    # conformance report: the served DB answered information_schema itself
    conf = row["conformance"]
    assert conf["ok"] is True
    assert conf["missing_tables"] == []

    # rotation invalidates the old key, live
    _, new_key = reg.rotate_key(dest, name)
    after = reg.get(dest, name)
    assert after is not None
    assert reg.verify_key(after, key) is False
    assert reg.verify_key(after, new_key) is True

    # env expansion is typed: an unset name is a loud 503, not a silent half-config
    monkeypatch.delenv("B3_LIVE_D", raising=False)
    with pytest.raises(reg.RegistrationError) as raised:
        reg.expand_connection(fetched)
    assert raised.value.code == "REGISTRATION_ENV_MISSING"
    assert "B3_LIVE_D" in raised.value.fields["missing_env_names"]

    # served ledger bootstrap: er side tables now exist in the SERVED schema
    sql.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
        (itest_schema, "er_idempotency"),
    )
    assert sql.fetchall(), "activation must bootstrap the served DB's er schema"

    reg.set_enabled(dest, name, False)
    off = reg.get(dest, name)
    assert off is not None
    assert off["enabled"] is False


def test_b4_mapping_live_verified_on_real_postgres(
    seeded: Any,
    dest: Any,
    sql: Any,
    itest_schema: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-7 on live data: a conforming mapping comes back TRUSTED; a mapping
    naming a column the served DB does not have stays a lead — activation
    never promotes it, and nothing half-verified is stored as trusted."""
    _point_env_at_live_db(monkeypatch)
    reg.ensure_registration_table(dest)

    # live verification reads LIVE rows — seed one so the name-column probe
    # has something honest to find (an empty table is a real verification
    # failure, and the test must not pretend otherwise).
    sql.execute(
        f'INSERT INTO "{itest_schema}".companies (id, name, country) VALUES (%s, %s, %s)',
        (f"b4-{uuid.uuid4().hex}", "B4 Verification Co", "NL"),
    )

    conforming = {
        "entity_tables": {
            "companies": {
                "table": "companies",
                "id_column": "id",
                "name_column": "name",
                "fields": {"country": "country"},
            }
        }
    }
    name_ok = f"b4map-{uuid.uuid4().hex[:8]}"
    env = dict(_LIVE_ENV)
    env["schema"] = itest_schema
    env["er_schema"] = itest_schema
    row = reg.register(
        dest,
        name=name_ok,
        connection_env=env,
        unified_types={"companies": {"table": "companies"}},
        mapping=conforming,
    )
    assert row["enabled"] is True, f"{row['health']} {row['conformance']}"
    mapping = row["mapping"]
    assert mapping is not None
    assert mapping["trusted"] is True, f"D-7 live verify must pass: {mapping['notes']}"

    broken = {
        "entity_tables": {
            "companies": {
                "table": "companies",
                "id_column": "id",
                "name_column": "legal_name_not_here",
            }
        }
    }
    name_bad = f"b4map-{uuid.uuid4().hex[:8]}"
    row_bad = reg.register(
        dest,
        name=name_bad,
        connection_env=env,
        unified_types={"companies": {"table": "companies"}},
        mapping=broken,
    )
    assert row_bad["mapping"]["trusted"] is False
    assert any("legal_name_not_here" in n for n in row_bad["mapping"]["notes"])
