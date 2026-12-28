"""B3/B5 acceptance: the X-Registration selector + B5 admission, over HTTP.

Ruling 1c's "request-selected registration" and B5's typed 429 are proven
here against the real router. The central store is the p21 fake (registrations
ride its er_registration-shaped dict via the real store code); the SERVED
service is swapped in the per-registration cache so route-side semantics can
be asserted without a second database — the served-connector construction
itself (env expansion, live bootstrap) is proven in the store tier and the
live tier.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

import src.api.er_routes as er_routes
from src.api.main import create_api
from src.orchestrator import er_registrations as reg
from src.orchestrator.er_limits import Admission
from src.orchestrator.er_service import ErService
from tests.part1.test_p21_acceptance import (
    COMPANIES,
    FakeErConn,
    FakeMongo,
    make_service,
)


@pytest.fixture
def central_service(monkeypatch: pytest.MonkeyPatch) -> Any:
    er_routes.reset_service()
    conn = RegConn()
    conn.rows["companies"]["c-1"] = {
        "id": "c-1",
        "name": "Acme Industries LLC",
        "country": "DE",
        "notes": None,
    }
    conn.versions["c-1"] = 1
    svc = ErService(
        conn,
        entity_types_provider=lambda: {"companies": dict(COMPANIES)},
        mongo_db=FakeMongo(),
    )
    monkeypatch.setenv("ER_API_KEY", "global-key")
    monkeypatch.setattr(er_routes, "_service", svc)
    return svc


@pytest.fixture
def client(central_service: Any) -> Iterator[TestClient]:
    yield TestClient(create_api())
    er_routes.reset_service()


class RegConn(FakeErConn):
    """The p21 fake + the registration store SQL (INSERT/UPDATE/SELECT on a
    dict) so the REAL store code runs over it."""

    def __init__(self) -> None:
        super().__init__()
        self.regs: dict[str, dict[str, Any]] = {}

    def _query(self, sql: str, params: Any) -> list[Any]:
        params = tuple(params or ())
        if "er_registration" in sql:
            self.executed.append(sql.split("\n", 1)[0].strip()[:120])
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
                    "mapping": json.loads(params[9]) if len(params) > 9 and params[9] else None,
                }
                self.regs[row["registration_id"]] = row
                return []
            if head.startswith("UPDATE"):
                rid = str(params[-1])
                row = self.regs[rid]
                if "api_key_sha256 = %s" in sql:
                    row["api_key_sha256"] = str(params[0])
                elif "enabled = %s" in sql:
                    row["enabled"] = bool(params[0])
                elif "health = %s" in sql:
                    row["health"] = str(params[0])
                elif "limits = " in sql:
                    row["limits"] = json.loads(params[0])
                elif "conformance = " in sql:
                    row["conformance"] = json.loads(params[0]) if params[0] else None
                elif "mapping = " in sql:
                    row["mapping"] = json.loads(params[0]) if params[0] else None
                return []
            if head.startswith("SELECT"):
                if not params:  # full-list read (B6 list route/MCP tool)
                    rows = list(self.regs.values())
                else:
                    ident = str(params[0])
                    rows = [
                        r
                        for r in self.regs.values()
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
                    for r in rows
                ]
        return super()._query(sql, params)


class _Probe:
    """Honest-enough served-DB probe for the activation path: connect OK,
    bootstrap lands, the unified tables are present — the full store tier
    owns probe semantics; here we only need a legitimately ENABLED row."""

    _schema = "public"
    _er_schema = "er"

    def _ensure_connection(self) -> None:
        return None

    def ensure_er_side_tables(self) -> None:
        return None

    def close(self) -> None:
        return None

    def execute_sql(self, sql: str, params: Any = ()) -> list[Any]:
        if "information_schema.tables" in sql:
            return [("companies",)]
        return []


def _install_registration(
    central: Any, monkeypatch: pytest.MonkeyPatch, served: Any, limits: dict[str, Any] | None = None
) -> tuple[dict[str, Any], str]:
    monkeypatch.setenv("ACME_H", "h")
    monkeypatch.setenv("ACME_U", "u")
    monkeypatch.setenv("ACME_P", "p")
    monkeypatch.setenv("ACME_D", "d")
    env_map = {"host": "ACME_H", "user": "ACME_U", "password": "ACME_P", "database": "ACME_D"}
    row = reg.register(
        central.conn,
        name="acme",
        connection_env=env_map,
        limits=limits or {},
        connector_factory=lambda config: _Probe(),
        unified_types={"companies": {"table": "companies"}},
    )
    assert row["enabled"] is True  # activated through the REAL lifecycle
    return row, row["api_key"]


def _swap_served(rid: str, served_svc: Any, admission: Admission | None = None) -> None:
    er_routes._services[rid] = (served_svc, admission or Admission({}))


def _install_served_connector(
    monkeypatch: pytest.MonkeyPatch, conn: Any, mongo: Any = None
) -> None:
    """Make the REAL per-registration build path (er_routes factory ->
    ErService) resolve over `conn`, so tests hit production wiring instead
    of pre-seeding the service cache. The factory returns a CONNECTOR (the
    production seam); the service type is bound with the test catalog."""

    def fake_factory(config: dict[str, Any]) -> Any:
        return conn

    monkeypatch.setattr(er_routes, "default_connector_factory", fake_factory)
    monkeypatch.setattr(
        er_routes,
        "ErService",
        functools.partial(ErService, entity_types_provider=lambda: {"companies": dict(COMPANIES)}),
    )
    if mongo is not None:
        monkeypatch.setattr(er_routes, "_shared_mongo_db", lambda: mongo)


def test_selector_absent_is_exactly_todays_behavior(
    client: TestClient, central_service: Any
) -> None:
    r = client.get("/v1/entity-types", headers={"X-API-Key": "global-key"})
    assert r.status_code == 200
    entries = {e["entity_type"] for e in r.json()["entity_types"]}
    assert "companies" in entries  # served by the CENTRAL fake
    assert er_routes._services == {}  # no registration machinery touched


def test_selector_unknown_404_disabled_403_wrong_key_401(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = make_service(mongo=FakeMongo())
    row, key = _install_registration(central_service, monkeypatch, served)
    _swap_served(row["registration_id"], served)

    _install_served_connector(monkeypatch, served.conn)
    r = client.get(
        "/v1/entity-types",
        headers={"X-API-Key": key, "X-Registration": "ghost"},
    )
    assert r.status_code == 404

    reg.set_enabled(central_service.conn, "acme", False)
    r = client.get(
        "/v1/entity-types",
        headers={"X-API-Key": key, "X-Registration": "acme"},
    )
    assert r.status_code == 403
    reg.set_enabled(central_service.conn, "acme", True)

    r = client.get(
        "/v1/entities/companies/c-1",
        headers={"X-API-Key": "global-key", "X-Registration": "acme"},
    )
    # the GLOBAL key never opens a registration's surface (no fallback)
    assert r.status_code == 401


def test_selector_routes_to_the_registration_service(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = make_service(mongo=FakeMongo())
    served.conn.rows["companies"]["served-only"] = {
        "id": "served-only",
        "name": "Served Co",
        "country": "FR",
        "notes": None,
    }
    served.conn.versions["served-only"] = 4
    row, key = _install_registration(central_service, monkeypatch, served)
    _install_served_connector(monkeypatch, served.conn, FakeMongo())

    r = client.get(
        "/v1/entities/companies/served-only", headers={"X-API-Key": key, "X-Registration": "acme"}
    )
    assert r.status_code == 200
    assert r.json()["attributes"]["name"] == "Served Co"
    assert r.headers["etag"] == '"4"'  # version came from the SERVED store
    # central untouched for this read beyond the registry lookup
    assert central_service.conn.rows["companies"].get("served-only") is None


def test_selector_absent_key_still_fail_closed(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ER_API_KEY", raising=False)
    r = client.get("/v1/health", headers={"X-API-Key": "whatever"})
    assert r.status_code == 503


def test_b5_typed_429_with_retry_after(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = make_service(mongo=FakeMongo())
    row, key = _install_registration(
        central_service, monkeypatch, served, limits={"concurrency": 1}
    )
    held: dict[str, Any] = {}

    class HoldAdmission(Admission):
        def enter(self) -> str | None:
            if held.get("busy"):
                from src.orchestrator.er_limits import RateLimited

                raise RateLimited(7.0)
            held["busy"] = True
            return "c"

        def exit(self, token: str | None) -> None:
            held["busy"] = False

    _swap_served(row["registration_id"], served, HoldAdmission({}))
    headers = {"X-API-Key": key, "X-Registration": "acme"}
    ok = client.get("/v1/health", headers=headers)
    assert ok.status_code == 200  # admission released after the first call

    held["busy"] = True
    busy = client.get("/v1/health", headers=headers)
    assert busy.status_code == 429
    assert busy.json()["error"] == "RATE_LIMITED"
    assert busy.headers["retry-after"] == "7"


def test_b5_limits_are_per_registration_not_global(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = make_service(mongo=FakeMongo())
    row, key = _install_registration(central_service, monkeypatch, served)
    admission = Admission({"concurrency": 1})
    _swap_served(row["registration_id"], served, admission)
    held = admission.enter()  # occupy the single slot OUTSIDE a request
    r = client.get("/v1/entity-types", headers={"X-API-Key": key, "X-Registration": "acme"})
    assert r.status_code == 429
    assert r.headers["retry-after"]
    admission.exit(held)
    # the GLOBAL surface is unaffected: UNLIMITED admission, no rate object
    g = client.get("/v1/entity-types", headers={"X-API-Key": "global-key"})
    assert g.status_code == 200


def test_registration_lookup_touches_registry_only_on_central(
    client: TestClient, central_service: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = make_service(mongo=FakeMongo())
    row, key = _install_registration(central_service, monkeypatch, served)
    _install_served_connector(monkeypatch, served.conn)
    central_service.conn.executed.clear()
    r = client.get(
        "/v1/entities/companies/c-1", headers={"X-API-Key": key, "X-Registration": "acme"}
    )
    assert r.status_code == 200
    # the fake truncates recorded SQL at 120 chars — the registry SELECT's
    # column list is its unique prefix
    assert any("registration_id, name, client_kind" in sql for sql in central_service.conn.executed)
    assert not any("SELECT * FROM" in sql for sql in central_service.conn.executed)
