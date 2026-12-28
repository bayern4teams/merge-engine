"""ER registrations (round 4 / B3): one service, many handed-over DBs.

Before this module the ER service knew exactly ONE destination (the app's
configured destination + one global ``ER_API_KEY``). Enrichment asked for
their *unified* databases to be served as-is (contract v13 + ruling 1c):
both topologies must work —

* config-driven, one instance per DB (today's shape, untouched: no
  registration involved, byte-identical), AND
* one service, many DBs: a request names a registration and authenticates
  with THAT registration's key. The selector rides the existing v13 routes
  as an optional ``X-Registration`` header — the endpoint list is the
  contract's nine, nothing added.

A registration row stores connection params as ENV-VAR NAMES only (values
expand at connect time and never enter a table, a log line, or a commit —
prompt law). The per-registration API key is stored as a SHA-256 digest and
returned in clear exactly once, at activation.

Lifecycle is activation-before-trust: registration performs LIVE
verification — connect, table-level conformance floor (the full conformance
reporter is B4 and replaces :func:`conformance_floor`), and the ledger
side-table bootstrap INSIDE the registered DB (D-11: the side tables live
in the DB they serve) — and only then flips ``enabled``. A failed
verification stores the loud report and leaves the registration disabled;
there is no half-live registration.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any

logger = logging.getLogger("merge-engine.er_registrations")

REG_TABLE = "er_registration"

#: B5's limits package, per registration. Defaults are the ratified ones from
#: the round-4 work order — item-size clamp 64 KB; rate limit ships OFF for
#: unregistered/global traffic and defaults per-registration to the values
#: below until the measured curves (B5 benchmark) re-tune them.
DEFAULT_LIMITS: MappingProxyType[str, Any] = MappingProxyType(
    {
        "max_item_bytes": 65536,
        "rate_rps": None,
        "concurrency": None,
        "timeout_s": 10,
    }
)

CLIENT_KINDS = ("enrichment", "other")

_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_SCHEMA_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class RegistrationError(Exception):
    """Typed registration failure: HTTP status + machine-readable body, same
    shape as the ER service's ErError so the routes map it uniformly."""

    def __init__(self, status: int, code: str, message: str, fields: dict[str, Any] | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields or {}

    def body(self) -> dict[str, Any]:
        return {"error": self.code, "message": self.message, "fields": self.fields}


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


def ensure_registration_table(conn: Any) -> None:
    """Create the registry table inside the merge-engine-owned schema (D-11
    — the CENTRAL service DB owns registrations; each served DB still owns
    its own ledger side tables via ensure_er_side_tables there)."""
    s = conn._er_schema
    conn.execute_sql(
        f"""
        CREATE TABLE IF NOT EXISTS "{s}".{REG_TABLE} (
            registration_id TEXT PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            client_kind TEXT NOT NULL DEFAULT 'enrichment'
                CHECK (client_kind IN ('enrichment','other')),
            connection_env JSONB NOT NULL,
            api_key_sha256 TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT FALSE,
            limits JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            health TEXT NOT NULL DEFAULT 'unknown',
            conformance JSONB,
            mapping JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    # B4: registries created before mappings existed get the column added —
    # idempotent, so re-running ensure on an old deployment is a no-op.
    conn.execute_sql(f'ALTER TABLE "{s}".{REG_TABLE} ADD COLUMN IF NOT EXISTS mapping JSONB')


def _row_cols() -> str:
    return (
        "registration_id, name, client_kind, connection_env, api_key_sha256, "
        "enabled, limits, health, conformance, mapping"
    )


def _as_row(t: tuple[Any, ...]) -> dict[str, Any]:
    (
        registration_id,
        name,
        client_kind,
        connection_env,
        api_key_sha256,
        enabled,
        limits,
        health,
        conformance,
        mapping,
    ) = t
    return {
        "registration_id": registration_id,
        "name": name,
        "client_kind": client_kind,
        "connection_env": connection_env or {},
        "api_key_sha256": api_key_sha256,
        "enabled": bool(enabled),
        "limits": {**dict(DEFAULT_LIMITS), **(limits or {})},
        "health": health,
        "conformance": conformance,
        "mapping": mapping,
    }


def get(central: Any, ident: str) -> dict[str, Any] | None:
    """Fetch by registration_id OR name (both accepted by the selector)."""
    rows = central.execute_sql(
        f'SELECT {_row_cols()} FROM "{central._er_schema}".{REG_TABLE} '
        "WHERE registration_id = %s OR name = %s",
        (ident, ident),
    )
    return _as_row(rows[0]) if rows else None


def list_registrations(central: Any) -> list[dict[str, Any]]:
    rows = central.execute_sql(
        f'SELECT {_row_cols()} FROM "{central._er_schema}".{REG_TABLE} ORDER BY name'
    )
    return [_as_row(r) for r in rows]


def expand_connection(record: dict[str, Any]) -> dict[str, Any]:
    """Env-NAME mapping -> connector config. Missing names fail loud and
    typed; values are never stored, only read at connect time."""
    env_map = record["connection_env"]
    out: dict[str, Any] = {}
    missing: list[str] = []
    for field, env_name in sorted(env_map.items()):
        if field in ("er_schema", "schema"):
            out[field] = str(env_name)  # literal schema names, not secrets
            continue
        value = os.environ.get(str(env_name), "")
        if not value:
            missing.append(str(env_name))
            continue
        out[field] = int(value) if field == "port" else value
    if missing:
        raise RegistrationError(
            503,
            "REGISTRATION_ENV_MISSING",
            "registration connection env vars are not set in this deployment",
            {"missing_env_names": missing},
        )
    if not all(k in out for k in ("host", "user", "database")):
        raise RegistrationError(
            500,
            "REGISTRATION_INCOMPLETE",
            "registration connection_env must define host, user and database",
        )
    out.setdefault("port", 5432)
    return out


def verify_key(record: dict[str, Any], presented: str | None) -> bool:
    if not presented:
        return False
    digest = hashlib.sha256(presented.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, str(record["api_key_sha256"]))


def conformance_floor(served_conn: Any, unified_types: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Table-level conformance floor (B4 replaces this with the full
    machine-readable element report; the shape stays stable)."""
    expected = {str(tdef["table"]) for tdef in unified_types.values() if tdef.get("table")}
    rows = served_conn.execute_sql(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = %s AND table_type = 'BASE TABLE'",
        (served_conn._schema,),
    )
    # The catalog's table names are schema-qualified (`_qualify`), the probe
    # rows are bare — compare in ONE normalized space or every route-side
    # registration reports phantom-missing tables (found by the B6 wiring
    # test; store-tier callers pass bare names, so BOTH shapes normalize).
    schema = str(getattr(served_conn, "_schema", "public"))

    def _q(name: str) -> str:
        return name if "." in name else f"{schema}.{name}"

    present = {_q(str(r[0])) for r in rows}
    ledger = {
        _q(t) for t in (REG_TABLE, "er_idempotency", "er_review", "er_model", "er_field_history")
    }
    # report missing tables in the CALLER's naming space (bare in, bare out;
    # qualified in, qualified out) — normalization is for comparing, not for
    # changing what the verdict says.
    missing = sorted(e for e in expected if _q(e) not in present)
    extra = sorted(present - {_q(e) for e in expected} - ledger)
    return {
        "ok": not missing,
        "missing_tables": missing,
        "unknown_tables": extra,
        "ledger_note": "er_* side tables are ER-owned and never flagged",
        "checked_at": utcnow_iso(),
    }


def _read_sql_of(connector: Any) -> Callable[[str, Any], list[Any]]:
    """Read-only executor over a live connector (D-7 verification path)."""

    def _read(sql: str, params: Any) -> list[Any]:
        with connector._ensure_connection().cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    return _read


def register(
    central: Any,
    *,
    name: str,
    connection_env: dict[str, str],
    client_kind: str = "enrichment",
    limits: dict[str, Any] | None = None,
    connector_factory: Callable[[dict[str, Any]], Any] | None = None,
    unified_types: dict[str, dict[str, Any]] | None = None,
    mapping: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create + LIVE-verify + activate. Returns the row plus the clear API
    key — the single time it ever exists in clear."""
    if not _NAME_RE.match(name):
        raise RegistrationError(
            422,
            "VALIDATION_FAILED",
            "name must match ^[a-z0-9][a-z0-9_-]{0,63}$",
            {"name": name},
        )
    if client_kind not in CLIENT_KINDS:
        raise RegistrationError(
            422,
            "VALIDATION_FAILED",
            f"client_kind must be one of {CLIENT_KINDS}",
            {"client_kind": client_kind},
        )
    for field, env_name in sorted((connection_env or {}).items()):
        if field in ("er_schema", "schema"):
            # literal schema names are not secrets — but they interpolate
            # into the connector's SQL, so identifier shape is mandatory
            if not _SCHEMA_NAME_RE.match(str(env_name)):
                raise RegistrationError(
                    422,
                    "VALIDATION_FAILED",
                    "schema names must be plain SQL identifiers ([a-z_][a-z0-9_]*; no quotes)",
                    {field: str(env_name)},
                )
            continue
        if not _ENV_NAME_RE.match(str(env_name)):
            raise RegistrationError(
                422,
                "VALIDATION_FAILED",
                "connection_env values must be ENV-VAR NAMES (values never stored)",
                {field: str(env_name)},
            )
    mapping_doc: dict[str, Any] | None = None
    mapping_built = None
    if mapping is not None:
        from src.orchestrator.er_mappings import from_dbig_edges, from_upload_document

        if "relationships" in mapping:
            mapping_built = from_dbig_edges(mapping, origin=f"registration:{name}")
        else:
            mapping_built = from_upload_document(mapping, origin=f"registration:{name}")
        mapping_doc = mapping_built.as_dict()
    if get(central, name) is not None:
        raise RegistrationError(409, "REGISTRATION_EXISTS", f"a registration named '{name}' exists")

    record: dict[str, Any] = {
        "registration_id": f"reg_{secrets.token_hex(6)}",
        "name": name,
        "client_kind": client_kind,
        "connection_env": dict(connection_env or {}),
        "api_key_sha256": "",
        "enabled": False,
        "limits": {**dict(DEFAULT_LIMITS), **(limits or {})},
        "health": "unknown",
        "conformance": None,
        "mapping": mapping_doc,
    }
    config = expand_connection(record)  # fails typed if env names are unset

    factory = connector_factory or default_connector_factory
    verdict: dict[str, Any]
    try:
        served = factory(config)
        served._ensure_connection()
        ensure = getattr(served, "ensure_er_side_tables", None)
        if ensure is None:
            raise RegistrationError(
                422,
                "REGISTRATION_UNSUPPORTED",
                "registered destination must support the ER ledger bootstrap",
            )
        ensure()  # D-11: ledger side tables bootstrap INSIDE the served DB
        if unified_types is None:
            from src.orchestrator.er_service import build_entity_type_catalog

            types = build_entity_type_catalog(served)
        else:
            types = unified_types
        verdict = conformance_floor(served, types)
        if mapping_built is not None:
            from src.orchestrator.er_mappings import verify_mapping

            mapping_doc = verify_mapping(
                mapping_built,
                read_sql=_read_sql_of(served),
                schema=getattr(served, "_schema", None),
            ).as_dict()
            # the STORED record must carry the post-verification state — the
            # pre-activation dict said "unverified"; trusting it is exactly
            # what D-7 forbids.
            record["mapping"] = mapping_doc
    except RegistrationError:
        raise
    except Exception as exc:  # connection/auth/DDL failure => loud, typed, NOT enabled
        verdict = {"ok": False, "connect_error": str(exc)[:300], "checked_at": utcnow_iso()}
        _store(central, record, verdict, enabled=False, health="down")
        row = get(central, record["registration_id"])
        assert row is not None
        row["api_key"] = ""
        return row
    finally:
        try:
            if "served" in locals():
                served.close()
        except Exception:
            logger.warning("registration probe connection did not close cleanly")

    plain = secrets.token_urlsafe(32)
    record["api_key_sha256"] = hashlib.sha256(plain.encode("utf-8")).hexdigest()
    _store(
        central,
        record,
        verdict,
        enabled=bool(verdict["ok"]),
        health="ok" if verdict["ok"] else "down",
    )
    row = get(central, record["registration_id"])
    assert row is not None
    row["api_key"] = plain if verdict["ok"] else ""
    if not verdict["ok"]:
        logger.warning(
            "registration %s failed conformance floor: %s", name, verdict.get("missing_tables")
        )
    return row


def _store(
    central: Any,
    record: dict[str, Any],
    verdict: dict[str, Any],
    *,
    enabled: bool,
    health: str,
) -> None:
    central.execute_sql(
        f"""
        INSERT INTO "{central._er_schema}".{REG_TABLE}
            (registration_id, name, client_kind, connection_env, api_key_sha256,
             enabled, limits, health, conformance, mapping)
        VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s::jsonb, %s, %s::jsonb, %s::jsonb)
        ON CONFLICT (registration_id) DO UPDATE SET
            api_key_sha256 = EXCLUDED.api_key_sha256,
            enabled = EXCLUDED.enabled,
            health = EXCLUDED.health,
            conformance = EXCLUDED.conformance,
            mapping = COALESCE(EXCLUDED.mapping, {REG_TABLE}.mapping),
            updated_at = now()
        """,
        (
            record["registration_id"],
            record["name"],
            record["client_kind"],
            json.dumps(record["connection_env"], default=str),
            record["api_key_sha256"],
            enabled,
            json.dumps(record["limits"], default=str),
            health,
            json.dumps(verdict, default=str),
            json.dumps(record.get("mapping"), default=str) if record.get("mapping") else None,
        ),
    )


def set_enabled(central: Any, ident: str, enabled: bool) -> dict[str, Any]:
    reg = _require(central, ident)
    central.execute_sql(
        f'UPDATE "{central._er_schema}".{REG_TABLE} '
        "SET enabled = %s, updated_at = now() WHERE registration_id = %s",
        (bool(enabled), reg["registration_id"]),
    )
    return _require(central, reg["registration_id"])


def rotate_key(central: Any, ident: str) -> tuple[dict[str, Any], str]:
    """New key, returned in clear exactly once; the old digest stops working
    on the next request (no grace — rotation is a revocation tool)."""
    reg = _require(central, ident)
    plain = secrets.token_urlsafe(32)
    central.execute_sql(
        f'UPDATE "{central._er_schema}".{REG_TABLE} '
        "SET api_key_sha256 = %s, updated_at = now() WHERE registration_id = %s",
        (hashlib.sha256(plain.encode("utf-8")).hexdigest(), reg["registration_id"]),
    )
    return _require(central, reg["registration_id"]), plain


def set_health(central: Any, ident: str, health: str) -> None:
    reg = _require(central, ident)
    central.execute_sql(
        f'UPDATE "{central._er_schema}".{REG_TABLE} '
        "SET health = %s, updated_at = now() WHERE registration_id = %s",
        (health, reg["registration_id"]),
    )


def record_conformance(central: Any, ident: str, verdict: dict[str, Any]) -> None:
    reg = _require(central, ident)
    central.execute_sql(
        f'UPDATE "{central._er_schema}".{REG_TABLE} '
        "SET conformance = %s::jsonb, updated_at = now() WHERE registration_id = %s",
        (json.dumps(verdict, default=str), reg["registration_id"]),
    )


def set_limits(central: Any, ident: str, limits: dict[str, Any]) -> dict[str, Any]:
    reg = _require(central, ident)
    merged = {**dict(DEFAULT_LIMITS), **reg["limits"], **limits}
    clamp = merged.get("max_item_bytes")
    if not isinstance(clamp, int) or clamp <= 0:
        raise RegistrationError(
            422,
            "VALIDATION_FAILED",
            "max_item_bytes must be a positive byte count (B5 default 65536)",
            {"max_item_bytes": clamp},
        )
    central.execute_sql(
        f'UPDATE "{central._er_schema}".{REG_TABLE} '
        "SET limits = %s::jsonb, updated_at = now() WHERE registration_id = %s",
        (json.dumps(merged, default=str), reg["registration_id"]),
    )
    return _require(central, reg["registration_id"])


def _require(central: Any, ident: str) -> dict[str, Any]:
    reg = get(central, ident)
    if reg is None:
        raise RegistrationError(404, "REGISTRATION_UNKNOWN", f"no registration '{ident}'")
    return reg


def default_connector_factory(config: dict[str, Any]) -> Any:
    from src.mcp_server.connectors.postgresql_destination import (
        PostgreSQLDestinationConnector,
    )

    return PostgreSQLDestinationConnector(config)
