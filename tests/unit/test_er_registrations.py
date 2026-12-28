"""B3 registration store — mocked tier.

The store speaks real SQL, so the fake below is a faithful in-memory
`er_registration`: INSERT/UPDATE/SELECT are pattern-matched over a dict and
JSONB params are actually parsed (a sloppy param would surface as a
mismatched row, not a silent pass). Live semantics (real Postgres, real
connector, ledger bootstrap in the served DB) are proven in the live tier.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import pytest

import src.orchestrator.er_registrations as reg


class FakeCentral:
    def __init__(self) -> None:
        self._er_schema = "itest"
        self.rows: dict[str, dict[str, Any]] = {}

    def execute_sql(self, sql: str, params: Any = ()) -> list[Any]:
        params = tuple(params or ())
        head = sql.lstrip().upper()
        if head.startswith("CREATE") or head.startswith("ALTER"):
            return []
        if head.startswith("INSERT"):
            row = {
                "registration_id": str(params[0]),
                "name": str(params[1]),
                "client_kind": str(params[2]),
                "connection_env": json.loads(params[3]),
                "api_key_sha256": str(params[4]),
                "enabled": bool(params[5]),
                "limits": json.loads(params[6]),
                "health": str(params[7]),
                "conformance": json.loads(params[8]) if params[8] else None,
            }
            self.rows[row["registration_id"]] = row
            return []
        if head.startswith("UPDATE"):
            # both UPDATE shapes carry (SET..., WHERE registration_id = last)
            rid = str(params[-1])
            row = self.rows[rid]
            if "api_key_sha256 = %s" in sql:
                row["api_key_sha256"] = str(params[0])
            elif "enabled = %s" in sql:
                row["enabled"] = bool(params[0])
            elif "health = %s" in sql:
                row["health"] = str(params[0])
            elif "conformance = %s" in sql:
                row["conformance"] = json.loads(params[0])
            elif "limits = %s" in sql:
                row["limits"] = json.loads(params[0])
            return []
        if head.startswith("SELECT"):
            if "registration_id = %s OR name = %s" in sql:
                ident = str(params[0])
                return [
                    (
                        r["registration_id"],
                        r["name"],
                        r["client_kind"],
                        r["connection_env"],
                        r["api_key_sha256"],
                        r["enabled"],
                        r["limits"],
                        r["health"],
                        r["conformance"],
                        r.get("mapping"),
                    )
                    for r in self.rows.values()
                    if r["registration_id"] == ident or r["name"] == ident
                ]
            return [
                (
                    r["registration_id"],
                    r["name"],
                    r["client_kind"],
                    r["connection_env"],
                    r["api_key_sha256"],
                    r["enabled"],
                    r["limits"],
                    r["health"],
                    r["conformance"],
                    r.get("mapping"),
                )
                for r in sorted(self.rows.values(), key=lambda x: x["name"])
            ]
        raise AssertionError(f"unexpected SQL on the fake: {sql[:120]}")


class FakeServed:
    """The registered DB as seen by the probe: connect OK unless told,
    bootstrap lands here, tables listed here."""

    def __init__(self, config: dict[str, Any], tables: set[str], fail: bool = False) -> None:
        self._config = config
        self._schema = config.get("schema", "public")
        self._er_schema = config.get("er_schema", "er")
        self.tables = tables
        self.fail = fail
        self.connected = False
        self.bootstrapped = False

    def _ensure_connection(self) -> None:
        if self.fail:
            raise RuntimeError("connection refused")
        self.connected = True

    def ensure_er_side_tables(self) -> None:
        self.bootstrapped = True

    def close(self) -> None:
        return None

    def execute_sql(self, sql: str, params: Any = ()) -> list[Any]:
        if "information_schema.tables" in sql:
            return [(t,) for t in sorted(self.tables)]
        return []


def _factory(served: FakeServed) -> Any:
    return lambda config: served


UNIFIED = {"companies": {"table": "companies"}, "people": {"table": "people"}}


@pytest.fixture
def central() -> FakeCentral:
    c = FakeCentral()
    reg.ensure_registration_table(c)
    return c


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACME_DB_HOST", "h1")
    monkeypatch.setenv("ACME_DB_PORT", "5433")
    monkeypatch.setenv("ACME_DB_USER", "u")
    monkeypatch.setenv("ACME_DB_PASSWORD", "x")
    monkeypatch.setenv("ACME_DB_NAME", "d")


ENV_MAP = {
    "host": "ACME_DB_HOST",
    "port": "ACME_DB_PORT",
    "user": "ACME_DB_USER",
    "password": "ACME_DB_PASSWORD",
    "database": "ACME_DB_NAME",
    "er_schema": "er",
}


def test_register_activates_after_live_verification(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    assert served.connected  # verified BEFORE activation
    assert served.bootstrapped
    assert row["enabled"] is True
    assert row["health"] == "ok"
    assert row["conformance"]["ok"] is True
    assert row["api_key"]
    digest = hashlib.sha256(row["api_key"].encode("utf-8")).hexdigest()
    stored = central.rows[row["registration_id"]]["api_key_sha256"]
    assert stored == digest  # clear key never stored
    assert reg.verify_key(row, row["api_key"])
    assert not reg.verify_key(row, "wrong")
    assert not reg.verify_key(row, None)


def test_connect_failure_stores_report_and_stays_disabled(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies"}, fail=True)
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    assert row["enabled"] is False
    assert row["health"] == "down"
    assert "connect_error" in (row["conformance"] or {})
    assert row["api_key"] == ""


def test_conformance_floor_missing_table_blocks_activation(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies"})  # people missing
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    assert row["enabled"] is False
    assert row["conformance"]["missing_tables"] == ["people"]


def test_connection_env_names_only_and_env_expansion(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    captured: dict[str, Any] = {}

    def factory(config: dict[str, Any]) -> FakeServed:
        captured.update(config)
        served._config = config
        return served

    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=factory,
        unified_types=UNIFIED,
    )
    assert captured["host"] == "h1"  # expanded at register
    assert captured["port"] == 5433
    stored_env = central.rows[row["registration_id"]]["connection_env"]
    assert stored_env["host"] == "ACME_DB_HOST"  # NAMES stored, never values
    assert "h1" not in json.dumps(central.rows)


def test_values_are_never_accepted_in_connection_env(central: FakeCentral, env: None) -> None:
    with pytest.raises(reg.RegistrationError) as raised:
        reg.register(
            central,
            name="acme",
            connection_env={**ENV_MAP, "password": "hunter2"},
            connector_factory=_factory(FakeServed({}, tables=set())),
            unified_types=UNIFIED,
        )
    assert raised.value.status == 422
    assert "ENV-VAR NAMES" in raised.value.message


def test_missing_env_names_fail_typed_without_leaking(
    central: FakeCentral, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACME_DB_HOST", "h1")
    # port/user/password/database unset on purpose
    with pytest.raises(reg.RegistrationError) as raised:
        reg.register(
            central,
            name="acme",
            connection_env=ENV_MAP,
            connector_factory=_factory(FakeServed({}, tables=set())),
            unified_types=UNIFIED,
        )
    assert raised.value.status == 503
    assert raised.value.code == "REGISTRATION_ENV_MISSING"
    body = json.dumps(raised.value.body())
    assert "ACME_DB_USER" in body  # names are the report
    assert "h1" not in body  # values never ride the error


def test_disable_enable_rotate_key_revokes_old(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    old_key = row["api_key"]
    off = reg.set_enabled(central, "acme", False)
    assert off["enabled"] is False
    on = reg.set_enabled(central, row["registration_id"], True)
    assert on["enabled"] is True
    rotated, new_key = reg.rotate_key(central, "acme")
    assert reg.verify_key(rotated, new_key)
    assert not reg.verify_key(rotated, old_key)  # rotation IS revocation


def test_limits_default_and_b5_clamp_override(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    assert row["limits"]["max_item_bytes"] == 65536  # B5 ratified default
    assert row["limits"]["rate_rps"] is None  # ships OFF until measured
    updated = reg.set_limits(central, "acme", {"max_item_bytes": 131072, "rate_rps": 20})
    assert updated["limits"]["max_item_bytes"] == 131072
    assert updated["limits"]["rate_rps"] == 20
    with pytest.raises(reg.RegistrationError):
        reg.set_limits(central, "acme", {"max_item_bytes": 0})


def test_selector_lookup_by_id_or_name_and_unknown_is_typed(
    central: FakeCentral, env: None
) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    row = reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    by_name = reg.get(central, "acme")
    by_id = reg.get(central, row["registration_id"])
    assert by_name is not None
    assert by_name["registration_id"] == row["registration_id"]
    assert by_id is not None
    assert by_id["name"] == "acme"
    assert reg.get(central, "nope") is None
    with pytest.raises(reg.RegistrationError) as raised:
        reg.rotate_key(central, "nope")
    assert raised.value.status == 404


def test_duplicate_name_is_typed_conflict(central: FakeCentral, env: None) -> None:
    served = FakeServed({}, tables={"companies", "people"})
    reg.register(
        central,
        name="acme",
        connection_env=ENV_MAP,
        connector_factory=_factory(served),
        unified_types=UNIFIED,
    )
    with pytest.raises(reg.RegistrationError) as raised:
        reg.register(
            central,
            name="acme",
            connection_env=ENV_MAP,
            connector_factory=_factory(served),
            unified_types=UNIFIED,
        )
    assert raised.value.status == 409


def test_registration_name_shape_is_enforced(central: FakeCentral, env: None) -> None:
    with pytest.raises(reg.RegistrationError) as raised:
        reg.register(
            central,
            name="Acme Corp!",
            connection_env=ENV_MAP,
            connector_factory=_factory(FakeServed({}, tables=set())),
            unified_types=UNIFIED,
        )
    assert raised.value.status == 422
    assert re.match(r"^[a-z0-9][a-z0-9_-]{0,63}$", "acme-corp_1")
