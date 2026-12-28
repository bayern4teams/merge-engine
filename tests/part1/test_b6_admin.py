"""B6 acceptance: the ER-service setup/admin surface over REST, and its
PROVEN parity with the MCP door (law O-4 — same validator, same messages).

The store lifecycle (live verify, activation, key secrecy) is owned by the
store tier and the live tier (`test_b3_live.py`); this file proves the
WIRING: guard law (global key only, X-Registration refused), one-shot key
responses, digest secrecy on every response, body validation identical on
both doors, and the conformance probe answering without storing anything.
"""

from __future__ import annotations

import asyncio
import pathlib
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

import src.api.er_routes as er_routes
import src.orchestrator.er_registrations as reg
from src.api.main import create_api
from src.orchestrator.er_service import ErService
from src.orchestrator.utils.retry import PermanentError
from tests.part1.test_b3_selector import RegConn, _Probe
from tests.part1.test_p21_acceptance import COMPANIES, FakeMongo


class _Probe2(_Probe):
    """_Probe + schema introspection so the route-side register() can build
    the entity-type catalog itself (the store tier passes one explicitly)."""

    def list_tables(self) -> list[str]:
        return ["companies"]

    def get_table_schema(self, table: str) -> dict[str, Any]:
        return {
            "columns": [{"name": "id", "type": "text"}, {"name": "name", "type": "text"}],
            "primary_key": "id",
        }

    def get_foreign_keys(self, table: str) -> dict[str, str]:
        return {}


ENV_BODY = {
    "host": "B6_H",
    "port": "B6_PORT",
    "user": "B6_U",
    "password": "B6_P",
    "database": "B6_D",
}


@pytest.fixture
def env_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("B6_H", "h")
    monkeypatch.setenv("B6_PORT", "5432")
    monkeypatch.setenv("B6_U", "u")
    monkeypatch.setenv("B6_P", "p")
    monkeypatch.setenv("B6_D", "d")


@pytest.fixture
def factories(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reg, "default_connector_factory", lambda config: _Probe2())
    monkeypatch.setattr(er_routes, "default_connector_factory", lambda config: _Probe2())


@pytest.fixture
def central_service(monkeypatch: pytest.MonkeyPatch) -> Any:
    er_routes.reset_service()
    conn = RegConn()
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


def _h() -> dict[str, str]:
    return {"X-API-Key": "global-key"}


# ── guard law ────────────────────────────────────────────────────────────


def test_admin_requires_global_key(client: TestClient) -> None:
    r = client.get("/v1/registrations")
    assert r.status_code == 401
    r = client.get("/v1/registrations", headers={"X-API-Key": "nope"})
    assert r.status_code == 401


def test_admin_refuses_registration_selector(
    client: TestClient, central_service: Any, env_names: None, factories: None
) -> None:
    """A per-DB key must never administer peers: the selector header is
    refused on admin routes even when the global key rides along."""
    r = client.post(
        "/v1/registrations",
        headers={**_h(), "X-Registration": "acme"},
        json={"name": "acme", "connection_env": ENV_BODY},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "ADMIN_GLOBAL_ONLY"


# ── lifecycle over HTTP ──────────────────────────────────────────────────


def test_full_admin_lifecycle_over_http(
    client: TestClient, central_service: Any, env_names: None, factories: None
) -> None:
    r = client.post(
        "/v1/registrations",
        headers=_h(),
        json={"name": "b6co", "connection_env": ENV_BODY},
    )
    assert r.status_code == 201
    row = r.json()
    assert row["enabled"] is True  # activated through the REAL lifecycle
    assert row["client_kind"] == "enrichment"  # default
    clear_key = row["api_key"]
    assert clear_key

    r = client.get("/v1/registrations", headers=_h())
    assert r.status_code == 200
    listed = r.json()["registrations"]
    assert [x["name"] for x in listed] == ["b6co"]

    r = client.get("/v1/registrations/b6co", headers=_h())
    assert r.status_code == 200

    r = client.post("/v1/registrations/b6co/rotate-key", headers=_h())
    assert r.status_code == 200
    rotated = r.json()["api_key"]
    assert rotated != clear_key
    # the OLD key must be dead: digest in store equals only the new key
    fresh = reg.get(central_service.conn, "b6co")
    import hashlib

    assert fresh is not None
    assert fresh["api_key_sha256"] == hashlib.sha256(rotated.encode()).hexdigest()

    r = client.post("/v1/registrations/b6co/disable", headers=_h())
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    r = client.post("/v1/registrations/b6co/enable", headers=_h())
    assert r.status_code == 200
    assert r.json()["enabled"] is True

    r = client.post(
        "/v1/registrations/b6co/limits",
        headers=_h(),
        json={"limits": {"concurrency": 5}},
    )
    assert r.status_code == 200
    assert r.json()["limits"]["concurrency"] == 5

    r = client.post(
        "/v1/registrations",
        headers=_h(),
        json={"name": "b6co", "connection_env": ENV_BODY},
    )
    assert r.status_code == 409  # REGISTRATION_EXISTS


def test_no_key_material_leaks_from_any_admin_read(
    client: TestClient, central_service: Any, env_names: None, factories: None
) -> None:
    r = client.post(
        "/v1/registrations",
        headers=_h(),
        json={"name": "b6co", "connection_env": ENV_BODY},
    )
    assert "api_key_sha256" not in r.text  # even the register response
    assert "api_key" in r.json()  # the clear one-time key IS here
    for req in (
        client.get("/v1/registrations", headers=_h()),
        client.get("/v1/registrations/b6co", headers=_h()),
        client.post("/v1/registrations/b6co/disable", headers=_h()),
        client.post("/v1/registrations/b6co/enable", headers=_h()),
    ):
        assert "api_key_sha256" not in req.text
        assert "api_key" not in req.json()  # only register/rotate ever show it


def test_conformance_probe_answers_without_storing(
    client: TestClient, central_service: Any, env_names: None, factories: None
) -> None:
    r = client.post(
        "/v1/registrations/conformance-test",
        headers=_h(),
        json={"name": "probe-only", "connection_env": ENV_BODY},
    )
    assert r.status_code == 200
    assert r.json()["conformance"]["ok"] is True
    assert client.get("/v1/registrations", headers=_h()).json()["registrations"] == []


# ── validation law + REST⇄MCP parity (identical rejections) ─────────────


BAD_BODIES: list[dict[str, Any]] = [
    {"connection_env": ENV_BODY},  # no name
    {"name": "b6co"},  # no connection_env
    {"name": "b6co", "connection_env": {"host": "B6_H"}},  # required keys missing
    {
        "name": "b6co",
        "connection_env": {**ENV_BODY, "extra": "X"},  # unknown key
    },
    {"name": "b6co", "connection_env": ENV_BODY, "client_kind": "wizard"},  # bad enum
]


def test_rest_rejects_bad_bodies_typed(client: TestClient) -> None:
    for body in BAD_BODIES:
        r = client.post("/v1/registrations", headers=_h(), json=body)
        assert r.status_code == 422
        assert r.json()["error"] == "VALIDATION_FAILED"


def test_mcp_rejects_the_same_bodies_with_the_same_words(
    client: TestClient, env_names: None, factories: None, central_service: Any
) -> None:
    """O-4 parity: same validator module behind both doors, so the words a
    client sees must match, not merely the status class."""
    from src.mcp_server.server import _er_register_db_handler

    for body in BAD_BODIES:
        rest = client.post("/v1/registrations", headers=_h(), json=body)
        with pytest.raises(PermanentError) as exc:
            asyncio.run(_er_register_db_handler(body))
        assert f"[{rest.status_code}] er_register_db: {rest.json()['message']}" in str(exc.value)


# ── MCP admin actions mirror REST ────────────────────────────────────────


def test_mcp_admin_actions_mirror_rest(
    central_service: Any, env_names: None, factories: None
) -> None:
    from src.mcp_server import server as mcp

    row = reg.register(
        central_service.conn,
        name="mcpco",
        connection_env=ENV_BODY,
        connector_factory=lambda config: _Probe2(),
        unified_types={"companies": {"table": "companies"}},
    )
    mcp._er_central_cache.clear()
    mcp._er_central_cache.append(central_service.conn)  # same central store, MCP door
    try:
        out = asyncio.run(mcp._er_db_admin_handler({"registration": "mcpco", "action": "disable"}))
        assert out["enabled"] is False
        out = asyncio.run(mcp._er_db_admin_handler({"registration": "mcpco", "action": "enable"}))
        assert out["enabled"] is True
        out = asyncio.run(
            mcp._er_db_admin_handler({"registration": "mcpco", "action": "rotate_key"})
        )
        assert "api_key" in out
        assert "api_key_sha256" not in out
        out = asyncio.run(
            mcp._er_db_admin_handler(
                {"registration": "mcpco", "action": "set_limits", "limits": {"timeout_s": 3}}
            )
        )
        assert out["limits"]["timeout_s"] == 3
        listing = asyncio.run(mcp._er_list_dbs_handler({}))
        assert [r["name"] for r in listing["registrations"]] == ["mcpco"]
        with pytest.raises(PermanentError):
            asyncio.run(
                mcp._er_db_admin_handler({"registration": "mcpco", "action": "delete_everything"})
            )
    finally:
        mcp._er_central_cache.clear()


def test_frontend_mirrors_the_admin_contract() -> None:
    """O-4's third door: the UI's TypeScript mirror must name the same
    required connection_env fields as the shared validator — a rename on one
    side without the other is a contract bug, caught here mechanically."""
    from src.orchestrator.er_admin_contract import _OPTIONAL_ENV_KEYS, _REQUIRED_ENV_KEYS

    api_ts = (
        pathlib.Path(__file__).resolve().parents[2]
        / "src"
        / "ui"
        / "frontend"
        / "src"
        / "components"
        / "ErRegistrationsCard.tsx"
    ).read_text(encoding="utf-8")
    listed = api_ts.split("const ENV_FIELDS = [")[1].split("] as const")[0]
    for field in _REQUIRED_ENV_KEYS:
        assert f'"{field}"' in listed, f"UI register form is missing required field '{field}'"
    for field in _OPTIONAL_ENV_KEYS:
        assert field in api_ts, f"UI register form is missing optional field '{field}'"
