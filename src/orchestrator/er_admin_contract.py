"""B6: the ER-service ADMIN contract — ONE validator behind every surface.

The A2 parity law (ruling O-4) applies here too: a registration body that
fails on REST must fail identically on MCP and in the UI (the frontend mirrors
these field names as TypeScript types), because a divergence between surfaces
is a contract bug, not a per-client quirk.

Nothing here touches the database; it only parses/rejects wire bodies. The
store (`er_registrations`) keeps its own defense-in-depth checks — a body
passing here is allowed to be ATTEMPTED, never guaranteed to activate
(live verification still decides, B3 law).
"""

from __future__ import annotations

from typing import Any

from src.orchestrator.er_service import ErError

# env-NAME keys the connection block must carry (values live only in env)
_REQUIRED_ENV_KEYS = ("host", "port", "user", "password", "database")
_OPTIONAL_ENV_KEYS = ("schema", "er_schema")


def _field_error(field: str, message: str) -> ErError:
    return ErError(422, "VALIDATION_FAILED", message, {"field": field})


def parse_register_body(body: Any) -> dict[str, Any]:
    """Wire shape for registration (REST POST /registrations, MCP
    er_register_db, UI register form):

      { "name": str,
        "connection_env": {"host": "ENV_NAME", ...,  # required: host/port/
                           "schema": ..., "er_schema": ...},  # user/password/database
        "client_kind": "enrichment"|"other",           # optional, default enrichment
        "limits": {...},                               # optional, B5 per-registration
        "mapping": {...} }                             # optional, B4 doc (upload/DBIG)

    Returns the kwargs for er_registrations.register() (minus central)."""
    if not isinstance(body, dict):
        raise _field_error("body", "registration body must be a JSON object")
    name = body.get("name")
    if not isinstance(name, str) or not name.strip():
        raise _field_error("name", "name is required (a short human label)")
    conn = body.get("connection_env")
    if not isinstance(conn, dict):
        raise _field_error("connection_env", "connection_env must be an object of ENV VAR NAMES")
    missing = [k for k in _REQUIRED_ENV_KEYS if not str(conn.get(k) or "").strip()]
    if missing:
        raise _field_error(
            "connection_env",
            f"connection_env must name (not value) these connection params: {missing}",
        )
    unknown = sorted(set(conn) - set(_REQUIRED_ENV_KEYS) - set(_OPTIONAL_ENV_KEYS))
    if unknown:
        raise _field_error(
            "connection_env",
            f"connection_env keys are limited to {_REQUIRED_ENV_KEYS + _OPTIONAL_ENV_KEYS}",
        )
    kind = body.get("client_kind", "enrichment")
    if kind not in ("enrichment", "other"):
        raise _field_error("client_kind", "client_kind is 'enrichment' or 'other'")
    limits = body.get("limits")
    if limits is not None and not isinstance(limits, dict):
        raise _field_error("limits", "limits must be an object when present")
    mapping = body.get("mapping")
    if mapping is not None and not isinstance(mapping, dict):
        raise _field_error("mapping", "mapping must be an object when present")
    kwargs: dict[str, Any] = {
        "name": name.strip(),
        "connection_env": {str(k): str(v) for k, v in conn.items()},
        "client_kind": kind,
    }
    if limits is not None:
        kwargs["limits"] = limits
    if mapping is not None:
        kwargs["mapping"] = mapping
    return kwargs


def parse_conformance_body(body: Any) -> dict[str, Any]:
    """Dry-run conformance probe (no registration, no activation): the same
    connection_env name block, plus an optional unified layout override and
    the optional mapping doc — enough to answer 'would this DB conform?'
    before anything is stored."""
    kwargs = parse_register_body({**_as_dict(body), "client_kind": "other"})
    return {k: v for k, v in kwargs.items() if k != "client_kind"}


def parse_admin_action(body: Any, *, name: str) -> dict[str, Any]:
    """enable/disable take no body fields beyond the path name; kept as a
    validator so every surface rejects junk identically."""
    if body not in (None, {}):
        raise _field_error("body", f"'{name}' takes no body fields")
    return {}


def _as_dict(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise _field_error("body", "body must be a JSON object")
    return dict(body)
