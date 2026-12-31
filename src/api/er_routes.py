"""/v1 ER-service routes (P21h) — the contract surface of docs/er_contract_v13.

Mount is deliberately dumb: auth, JSON plumbing, status codes. All
mechanics live in :mod:`src.orchestrator.er_service` so the live acceptance
tests can drive the same code without HTTP.

Auth (contract §3): every request carries ``X-API-Key``; missing/wrong → 401
before any DB touch. The key comes ONLY from the environment
(``ER_API_KEY``, .env-expansion like every other secret — it never enters a
tracked file). The matching read-only DB role snippet lives in
``docs/er_readonly_role.sql``; the service itself connects as the app role
because it WRITES (idempotency, ledger, history).

B3 (round 4) adds the OPTIONAL ``X-Registration`` selector: with the header
absent, every route behaves EXACTLY as before (global key, configured
destination — the knob-off shape). With it, the request authenticates
against that registration's key, runs against that registration's DB, and
passes B5 admission (typed 429 + Retry-After). A selector NEVER falls back
to the global key — silent topology confusion would be worse than a 401.
"""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from src.orchestrator.er_admin_contract import (
    parse_admin_action,
    parse_conformance_body,
    parse_register_body,
)
from src.orchestrator.er_limits import UNLIMITED, Admission, RateLimited
from src.orchestrator.er_registrations import (
    RegistrationError,
    default_connector_factory,
    ensure_registration_table,
    expand_connection,
)
from src.orchestrator.er_registrations import get as registration_get
from src.orchestrator.er_registrations import list_registrations as registration_list
from src.orchestrator.er_registrations import register as registration_register
from src.orchestrator.er_registrations import rotate_key as registration_rotate_key
from src.orchestrator.er_registrations import set_enabled as registration_set_enabled
from src.orchestrator.er_registrations import set_limits as registration_set_limits
from src.orchestrator.er_registrations import verify_key as registration_verify_key
from src.orchestrator.er_service import ErError, ErService, MongoUnavailable, WritePaused

logger = logging.getLogger("merge-engine.er_routes")

# Built once per process; reset via reset_service() for tests.
_service: ErService | None = None
# registration_id -> (service, admission): one live service per served DB.
_services: dict[str, tuple[ErService, Admission]] = {}


def get_service() -> ErService:
    global _service
    if _service is None:
        _service = build_service()
    return _service


def reset_service() -> None:
    global _service
    _service = None
    _services.clear()


def _shared_mongo_db() -> Any:
    """The extension Entity Store (contract §3.2) is OURS, not per-registered:
    every topology shares it. Mongo absence is NOT an error at build time:
    D-62 isolation means a missing/unreachable extension store degrades only
    extension-type operations at request time."""
    uri = os.environ.get("ER_ENRICHMENT_MONGO_URI", "")
    if not uri:
        return None
    try:
        import pymongo

        client: Any = pymongo.MongoClient(uri, serverSelectionTimeoutMS=2000)
        db_name = os.environ.get("ER_ENRICHMENT_MONGO_DB", "enrichment_entities")
        return client[db_name]
    except Exception as exc:
        logger.warning("extension Mongo unavailable at startup: %s", exc)
        return None


def _scale_knobs() -> dict[str, Any]:
    """FIX-60 destination-scale knobs from config `er_scale:` (ABSENT => all
    OFF => byte-identical pre-FIX-60 behavior; the deploy overlay sets
    gate-measured values only).

    Reads the RAW merged dict (base + platform overlay), not the Pydantic
    Config: `er_scale:` is deliberately unmodelled there, and the validated
    model exposes no mapping API — E2E on the deployed app caught this
    (v0.1.3 500: AttributeError 'Config' object has no attribute 'get').
    """
    try:
        from src.utils.config_loader import load_raw_config_dict

        cfg = load_raw_config_dict()
    except Exception as exc:
        logger.warning("scale/tier knobs unavailable (config unreadable): %s", exc)
        return {}
    if not isinstance(cfg, dict):
        return {}
    s = cfg.get("er_scale") or {}
    out: dict[str, Any] = {}
    for cfg_key, ctor in (
        ("df_stop_fraction", "blocking_df_stop_fraction"),
        ("min_df", "blocking_min_df"),
        ("max_candidates", "blocking_max_candidates"),
        ("freshness_probe", "index_freshness_probe"),
        ("max_age_s", "index_max_age_s"),
        ("human_path", "human_merge_path"),
    ):
        if cfg_key in s:
            out[ctor] = s[cfg_key]
    # audit-tier knobs (appcheck 2026-12-31): live under `matching:` — the
    # section the deployed overlay already uses for rerank thresholds.
    m = cfg.get("matching") or {}
    if m.get("er_exact_match_prepass"):
        out["exact_match_prepass"] = True
    rv = m.get("er_rerank_verify")
    if isinstance(rv, dict) and rv:
        out["rerank_verify"] = {
            "client_config": cfg.get("reranker") or {},
            "auto_merge": rv.get("auto_merge"),
            "max_pairs": rv.get("max_pairs"),
        }
    return out


def build_service() -> ErService:
    """Destination connector from the app config + their Mongo from env."""
    from src.mcp_server.tools.load_data import _get_destination_connector

    connector = _get_destination_connector({})
    ensure = getattr(connector, "ensure_er_side_tables", None)
    if ensure is not None:
        ensure()
    # B3 registry lives ONLY in the central owned schema (D-11): served DBs
    # own their ledger side tables, never the registry.
    ensure_registration_table(connector)
    return ErService(connector, mongo_db=_shared_mongo_db(), **_scale_knobs())


def _check_api_key(x_api_key: str | None) -> None:
    expected = os.environ.get("ER_API_KEY", "")
    if not expected:
        # Fail closed: a deployment that forgot the key must not ship an
        # open write endpoint to the network.
        raise HTTPException(status_code=503, detail="ER service not configured (ER_API_KEY)")
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="missing or invalid X-API-Key")


def _registration_service(
    request: Request, x_api_key: str | None
) -> tuple[ErService, Admission, str]:
    """X-Registration path: typed auth/lookup, per-registration service +
    B5 admission. NO fallback to the global key, ever."""
    ident = request.headers.get("x-registration") or ""
    reg = registration_get(get_service().conn, ident)
    if reg is None:
        raise HTTPException(status_code=404, detail=f"no registration '{ident}'")
    if not reg["enabled"]:
        raise HTTPException(status_code=403, detail="registration is disabled")
    if not registration_verify_key(reg, x_api_key):
        # Same text as the global path: a wrong key is a wrong key.
        raise HTTPException(status_code=401, detail="missing or invalid X-API-Key")
    cached = _services.get(str(reg["registration_id"]))
    if cached is not None:
        return cached[0], cached[1], str(reg["client_kind"])
    try:
        config = expand_connection(reg)
    except RegistrationError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    connector = default_connector_factory(config)
    svc = ErService(connector, mongo_db=_shared_mongo_db(), **_scale_knobs())
    admission = Admission(reg["limits"])
    _services[str(reg["registration_id"])] = (svc, admission)
    return svc, admission, str(reg["client_kind"])


def _target(request: Request, x_api_key: str | None) -> tuple[ErService, Admission, str]:
    """Every route's single entry: (service, admission, client_kind). The
    global/unregistered surface IS the enrichment deployment (contract
    counterpart) — B2 tickets are for other client kinds only."""
    if request.headers.get("x-registration"):
        return _registration_service(request, x_api_key)
    _check_api_key(x_api_key)
    return get_service(), UNLIMITED, "enrichment"


def _call(request: Request, x_api_key: str | None, fn: Callable[[ErService, str], Any]) -> Any:
    """Auth + B5 admission + one call; admission releases no matter what
    ``fn`` does. Rate/concurrency saturation answers typed 429 +
    Retry-After — the client's documented retry loop IS the queue."""
    try:
        svc, admission, client_kind = _target(request, x_api_key)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    token: str | None = None
    try:
        token = admission.enter()
    except RateLimited as rl:
        return JSONResponse(
            status_code=429,
            content={"error": "RATE_LIMITED", "message": str(rl)},
            headers={"Retry-After": str(int(rl.retry_after_s))},
        )
    try:
        return fn(svc, client_kind)
    finally:
        admission.exit(token)


def _service_errors() -> tuple[type[Exception], ...]:
    return (ErError,)


def _error_response(exc: ErError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.body())


def build_er_router() -> APIRouter:
    router = APIRouter(prefix="/v1")

    def _guard(svc: ErService, fn: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            status, payload = fn(*args, **kwargs)
        except ErError as exc:
            return _error_response(exc)
        return JSONResponse(status_code=status, content=payload)

    @router.get("/health")
    def health(request: Request, x_api_key: str | None = Header(default=None)) -> Any:
        return _call(request, x_api_key, lambda svc, kind: {"status": "ok"})

    @router.get("/entity-types")
    def entity_types(request: Request, x_api_key: str | None = Header(default=None)) -> Any:
        def body(svc: ErService, kind: str) -> Any:
            try:
                return svc.entity_types_payload()
            except ErError as exc:
                return _error_response(exc)

        return _call(request, x_api_key, body)

    @router.put("/entity-types/{entity_type}")
    def register_type(
        entity_type: str,
        body: dict[str, Any],
        request: Request,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        return _call(
            request,
            x_api_key,
            lambda svc, kind: _guard(svc, svc.register_extension_type, entity_type, body),
        )

    @router.post("/entities:search")
    def search(
        body: dict[str, Any], request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run(svc: ErService, kind: str) -> Any:
            try:
                status, payload = svc.run_search(body)
            except MongoUnavailable as exc:
                return JSONResponse(
                    status_code=503,
                    content={"error": "EXTENSION_STORE_DOWN", "message": str(exc)},
                )
            except ErError as exc:
                return _error_response(exc)
            return JSONResponse(status_code=status, content=payload)

        return _call(request, x_api_key, run)

    @router.post("/entities:resolve")
    def resolve(
        body: dict[str, Any], request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run(svc: ErService, kind: str) -> Any:
            try:
                status, payload = svc.run_resolve(body, client_kind=kind)
            except MongoUnavailable as exc:
                return JSONResponse(
                    status_code=503,
                    content={"error": "EXTENSION_STORE_DOWN", "message": str(exc)},
                    headers={"Retry-After": "30"},
                )
            except ErError as exc:
                return _error_response(exc)
            # D-49: tell them WHEN to resend the whole batch.
            headers = {"Retry-After": "30"} if status == 503 else None
            return JSONResponse(status_code=status, content=payload, headers=headers)

        return _call(request, x_api_key, run)

    @router.get("/reviews/{ticket}")
    def review(ticket: str, request: Request, x_api_key: str | None = Header(default=None)) -> Any:
        def run(svc: ErService, kind: str) -> Any:
            try:
                return svc.get_review(ticket)
            except ErError as exc:
                return _error_response(exc)

        return _call(request, x_api_key, run)

    @router.get("/entities/{entity_type}/{entity_id}")
    def get_entity(
        entity_type: str,
        entity_id: str,
        request: Request,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run(svc: ErService, kind: str) -> Any:
            try:
                result = svc.get_entity(entity_type, entity_id)
            except ErError as exc:
                return _error_response(exc)
            return JSONResponse(
                status_code=int(result.pop("_status", 200)),
                content=result,
                headers={"ETag": f'"{result.get("version", 1)}"'},
            )

        return _call(request, x_api_key, run)

    @router.get("/entities/{entity_type}/{entity_id}/history")
    def history(
        entity_type: str,
        entity_id: str,
        request: Request,
        since_version: int | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run(svc: ErService, kind: str) -> Any:
            try:
                return svc.get_history(entity_type, entity_id, since_version)
            except ErError as exc:
                return _error_response(exc)

        return _call(request, x_api_key, run)

    @router.patch("/entities/{entity_type}/{entity_id}")
    def patch_entity(
        entity_type: str,
        entity_id: str,
        body: dict[str, Any],
        request: Request,
        x_api_key: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Any:
        raw_match = request.headers.get("if-match")
        if_match = None
        if raw_match is not None:
            try:
                if_match = int(raw_match.strip('"'))
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"error": "VALIDATION_FAILED", "message": "If-Match must be an int"},
                )

        def run(svc: ErService, kind: str) -> Any:
            # A PATCH is a write: same pause discipline as resolve (D-49).
            try:
                svc.acquire_write_locks({entity_type})
            except WritePaused:
                return JSONResponse(
                    status_code=503,
                    content={"error": "LOAD_RUNNING", "message": "a batch load is running"},
                    headers={"Retry-After": "30"},
                )
            try:
                try:
                    if idempotency_key:
                        # B1 (§9 guarantee 4): a seen key replays the stored
                        # answer WITHOUT re-applying; same key + different
                        # body answers 409. No header = apply once, as v1.2
                        # did — the guarantee is on the client to send it,
                        # the server never invents a key; old clients are
                        # unaffected.
                        result = svc.patch_entity_idempotent(
                            entity_type, entity_id, body, if_match, idempotency_key
                        )
                    else:
                        result = svc.patch_entity(entity_type, entity_id, body, if_match)
                except MongoUnavailable as exc:
                    return JSONResponse(
                        status_code=503,
                        content={"error": "EXTENSION_STORE_DOWN", "message": str(exc)},
                        headers={"Retry-After": "30"},
                    )
            except ErError as exc:
                return _error_response(exc)
            finally:
                svc.release_write_locks()
            status = int(result.pop("_status", 200))
            headers = {"ETag": f'"{result.get("version", 1)}"'}
            return JSONResponse(status_code=status, content=result, headers=headers)

        return _call(request, x_api_key, run)

    # ── B6: ER-service registration ADMIN surface ───────────────────────
    # Global-key only (X-Registration is rejected here on purpose: a
    # per-DB key must never be able to create, disable, or rotate peers).
    # Bodies run through the SAME validator the MCP tools and the UI use
    # (er_admin_contract, A2 parity law O-4).

    def _admin_guard(request: Request, x_api_key: str | None, fn: Callable[[], Any]) -> Any:
        if request.headers.get("x-registration"):
            return JSONResponse(
                status_code=400,
                content={
                    "error": "ADMIN_GLOBAL_ONLY",
                    "message": "registration admin runs on the service-admin key only",
                },
            )
        try:
            _check_api_key(x_api_key)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        try:
            return fn()
        except (ErError, RegistrationError) as exc:
            return JSONResponse(status_code=exc.status, content=exc.body())

    def _public_row(row: dict[str, Any]) -> dict[str, Any]:
        # key material NEVER leaves the admin surface except as the clear
        # one-time 'api_key' on register/rotate responses.
        out = {k: v for k, v in row.items() if k != "api_key_sha256"}
        return out

    @router.post("/registrations")
    def create_registration(
        body: dict[str, Any], request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run() -> Any:
            kwargs = parse_register_body(body)
            row = registration_register(get_service().conn, **kwargs)
            return JSONResponse(status_code=201, content=_public_row(row))

        return _admin_guard(request, x_api_key, run)

    @router.get("/registrations")
    def list_registrations_route(
        request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run() -> Any:
            rows = registration_list(get_service().conn)
            return {"registrations": [_public_row(r) for r in rows]}

        return _admin_guard(request, x_api_key, run)

    @router.get("/registrations/{ident}")
    def get_registration_route(
        ident: str, request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run() -> Any:
            row = registration_get(get_service().conn, ident)
            if row is None:
                return JSONResponse(
                    status_code=404, content={"error": "NOT_FOUND", "message": ident}
                )
            return _public_row(row)

        return _admin_guard(request, x_api_key, run)

    @router.post("/registrations/{ident}/disable")
    def disable_registration_route(
        ident: str,
        request: Request,
        body: dict[str, Any] | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run() -> Any:
            parse_admin_action(body, name="disable")
            row = registration_set_enabled(get_service().conn, ident, False)
            _services.pop(str(row["registration_id"]), None)
            return _public_row(row)

        return _admin_guard(request, x_api_key, run)

    @router.post("/registrations/{ident}/enable")
    def enable_registration_route(
        ident: str,
        request: Request,
        body: dict[str, Any] | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run() -> Any:
            parse_admin_action(body, name="enable")
            row = registration_set_enabled(get_service().conn, ident, True)
            _services.pop(str(row["registration_id"]), None)
            return _public_row(row)

        return _admin_guard(request, x_api_key, run)

    @router.post("/registrations/{ident}/rotate-key")
    def rotate_key_route(
        ident: str,
        request: Request,
        body: dict[str, Any] | None = None,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run() -> Any:
            parse_admin_action(body, name="rotate-key")
            row, clear_key = registration_rotate_key(get_service().conn, ident)
            _services.pop(str(row["registration_id"]), None)
            out = _public_row(row)
            out["api_key"] = clear_key  # returned exactly once, right here
            return out

        return _admin_guard(request, x_api_key, run)

    @router.post("/registrations/{ident}/limits")
    def set_limits_route(
        ident: str,
        body: dict[str, Any],
        request: Request,
        x_api_key: str | None = Header(default=None),
    ) -> Any:
        def run() -> Any:
            if not isinstance(body.get("limits"), dict):
                raise ErError(422, "VALIDATION_FAILED", "body.limits must be an object", {})
            row = registration_set_limits(get_service().conn, ident, dict(body["limits"]))
            _services.pop(str(row["registration_id"]), None)  # admission rebuilt from new caps
            return _public_row(row)

        return _admin_guard(request, x_api_key, run)

    @router.post("/registrations/conformance-test")
    def conformance_test_route(
        body: dict[str, Any], request: Request, x_api_key: str | None = Header(default=None)
    ) -> Any:
        def run() -> Any:
            from src.orchestrator.er_registrations import conformance_floor
            from src.orchestrator.er_service import build_entity_type_catalog

            kwargs = parse_conformance_body(body)
            conn = default_connector_factory(
                expand_connection({"connection_env": kwargs["connection_env"]})
            )
            try:
                conn._ensure_connection()
                types = build_entity_type_catalog(conn)
                verdict = conformance_floor(conn, types)
                return {"conformance": verdict}
            finally:
                conn.close()

        return _admin_guard(request, x_api_key, run)

    return router


__all__ = ["build_er_router", "build_service", "get_service", "reset_service"]
