"""
MCP server definition and tool registration for merge-engine.

Exposes all database and LLM tools as MCP resources/tools for external
access (other AI agents, automation scripts). Tool implementations are
shared plain async functions in `src/mcp_server/tools/` that are also
called directly by LangGraph orchestrator nodes.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import mcp.types as types
from mcp.server import Server
from mcp.types import TextContent, Tool

if not hasattr(Server, "list_tools"):

    def _list_tools_decorator(self: Any) -> Any:
        def decorator(fn: Any) -> Any:
            async def _handler(req: types.ListToolsRequest) -> types.ListToolsResult:
                tools = await fn()
                return types.ListToolsResult(tools=tools)

            self.add_request_handler("tools/list", types.ListToolsRequest, _handler)
            return fn

        return decorator

    Server.list_tools = _list_tools_decorator  # type: ignore[attr-defined]  # SDK compat: added below only when the mcp build lacks it

if not hasattr(Server, "call_tool"):

    def _call_tool_decorator(self: Any) -> Any:
        def decorator(fn: Any) -> Any:
            async def _handler(req: types.CallToolRequest) -> types.CallToolResult:
                result = await fn(req.params.name, req.params.arguments or {})
                return types.CallToolResult(content=result)

            self.add_request_handler("tools/call", types.CallToolRequest, _handler)
            return fn

        return decorator

    Server.call_tool = _call_tool_decorator  # type: ignore[attr-defined]  # SDK compat: added below only when the mcp build lacks it

# Pydantic v2 models expose fields via model_fields, not as class attributes,
# so a plain `hasattr(Tool, "inputSchema")` on the class is False even when
# the field exists — checking that way installed the fallback property below
# unconditionally and shadowed the real field with one reading a nonexistent
# `input_schema` attribute (every tool then reported an empty inputSchema).
if "inputSchema" not in getattr(Tool, "model_fields", {}):
    Tool.inputSchema = property(lambda self: getattr(self, "input_schema", {}))  # type: ignore[attr-defined]  # Pydantic v2: field is not a class attr (see note above)

from src.mcp_server.connectors import create_connector

logger = logging.getLogger("merge-engine.mcp_server")

# Create the MCP server instance
app = Server("merge-engine")

# Pre-loaded config (populated on startup)
_config: dict[str, Any] | None = None


def initialize_server(config: Any) -> None:
    """Initialize the MCP server with resolved application config.

    Parameters
    ----------
    config : Config
        Validated Pydantic config from config_loader.
    """
    global _config
    _config = config


def _get_config() -> Any:
    """Get the currently loaded config."""
    if _config is None:
        raise RuntimeError("MCP server not initialized. Call initialize_server() first.")
    return _config


# ── Tool Definitions ─────────────────────────────────────────────────


@app.list_tools()  # type: ignore[attr-defined]  # SDK compat: patched above when the mcp build lacks it
async def list_tools() -> list[Tool]:
    """Return the list of tools exposed by this MCP server."""
    start_schema, status_schema, feedback_schema = _workflow_tool_schemas()
    return [
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="discover_schema",
            description=(
                "Connect to an origin database and return all tables/collections "
                "with column names, types, one sample value, and foreign keys."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "origin_id": {
                        "type": "string",
                        "description": "The origin database ID from config.",
                    },
                },
                "required": ["origin_id"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="extract_data",
            description=(
                "Extract rows from a specific origin table/entity, filtered by "
                "_imported flag or custom filter. Supports batch-oriented cursor-based "
                "pagination (SQL: OFFSET/LIMIT; MongoDB: _id-based skip)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "origin_id": {
                        "type": "string",
                        "description": "The origin database ID from config.",
                    },
                    "table_name": {
                        "type": "string",
                        "description": "Name of the table or collection to extract from.",
                    },
                    "columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Columns to extract. Use ['*'] for all.",
                    },
                    "batch_size": {
                        "type": "integer",
                        "default": 1000,
                        "description": "Maximum rows per batch.",
                    },
                    "cursor": {
                        "type": "string",
                        "nullable": True,
                        "description": "Pagination cursor for next batch.",
                    },
                    "filter": {
                        "type": "object",
                        "nullable": True,
                        "description": "Additional filter conditions.",
                    },
                },
                "required": ["origin_id", "table_name", "columns"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="resolve_entities",
            description=(
                "Given records from multiple sources for a given entity type, "
                "cluster matching ones using deterministic blocking + LLM scoring "
                "for borderline pairs. Assigns UUIDs to each cluster."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "entity_type": {
                        "type": "string",
                        "description": "The entity type to resolve, e.g. 'person'.",
                    },
                    "records": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "List of records from all origins.",
                    },
                },
                "required": ["entity_type", "records"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="unify_entity_group",
            description=(
                "Merge attributes within a cluster: complement nulls, flag "
                "conflicts, produce unified record with conflict details."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "cluster_id": {
                        "type": "string",
                        "description": "Unique identifier for the cluster.",
                    },
                    "records": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "All records in this cluster.",
                    },
                },
                "required": ["cluster_id", "records"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="map_fields",
            description=(
                "Map unified fields to destination columns using LLM. "
                "Returns mapping, confidence scores, and any schema changes needed."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "entity_type": {
                        "type": "string",
                        "description": "The entity type being mapped.",
                    },
                    "unified_schema": {
                        "type": "object",
                        "description": "Field names and sample values from unified records.",
                    },
                    "destination_schema": {
                        "type": "object",
                        "description": "Destination table column definitions.",
                    },
                },
                "required": ["entity_type", "unified_schema", "destination_schema"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="load_data",
            description=(
                "Upsert unified records into the destination table "
                "(Delta) using MERGE. Handles conflict column and provenance tracking."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "entity_type": {
                        "type": "string",
                        "description": "The entity type being loaded.",
                    },
                    "records": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "Unified records to load.",
                    },
                    "mapping": {
                        "type": "object",
                        "nullable": True,
                        "description": "Field mapping used for transformation.",
                    },
                },
                "required": ["entity_type", "records"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="extend_schema",
            description=(
                "Add new columns to one or more destination tables. "
                "Useful when unmapped fields require schema extension."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "table": {"type": "string"},
                                "column": {"type": "string"},
                                "data_type": {"type": "string"},
                            },
                            "required": ["table", "column", "data_type"],
                        },
                        "description": "List of column additions.",
                    },
                },
                "required": ["changes"],
            },
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="start_merge",
            description=(
                "Start a full merge workflow (scope modes included). The input "
                "schema IS the REST WorkflowStart model and the body executes "
                "in the same shared service the REST route calls — a body that "
                "fails here fails identically there, and a body that passes "
                "runs identically (ruling O-4 surface parity). merge_target "
                "{mode: named|full|tables} is the explicit scope contract; "
                "absent keeps the legacy subject/request semantics."
            ),
            inputSchema=start_schema,
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="merge_status",
            description=(
                "Live status of a merge run (same object as the REST status "
                "route): progress, current gate, and interrupt payload."
            ),
            inputSchema=status_schema,
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="er_register_db",
            description=(
                "Register a handed-over unified DB with the ER service "
                "(B3/B4/B6): name + connection_env (ENV VAR NAMES, never "
                "values) + optional B5 limits and B4 mapping doc (upload "
                "shape or DBIG ask-A1 edges — leads until live-verified). "
                "Runs live verification before activation; the clear "
                "per-DB API key is returned exactly once, here. Input IS "
                "the REST POST /v1/registrations body (parity law O-4)."
            ),
            inputSchema=_ER_REGISTER_SCHEMA,
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="er_list_dbs",
            description=(
                "List registered ER DBs with health + last conformance "
                "verdict (same rows the REST GET /v1/registrations route "
                "returns; key material stripped identically)."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="er_db_admin",
            description=(
                "enable | disable | rotate_key | set_limits for one "
                "registration — the same actions, guards, and responses as "
                "the REST /v1/registrations/{id}/... admin routes."
            ),
            inputSchema=_ER_ADMIN_SCHEMA,
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="er_conformance_test",
            description=(
                "Dry-run conformance probe of a candidate connection_env "
                "(nothing stored, nothing activated): the whole machine-"
                "readable gap report in one answer, identical computation "
                "to REST POST /v1/registrations/conformance-test."
            ),
            inputSchema=_ER_CONFORMANCE_SCHEMA,
        ),
        Tool(  # type: ignore[call-arg]  # mcp SDK Tool is a Pydantic model with alias kwargs mypy cannot see
            name="merge_feedback",
            description=(
                "A decision at the run's current HITL gate (approve/edit/"
                "retry/reject/abort/skip, with the same edit payloads and the "
                "same guards as the REST feedback route)."
            ),
            inputSchema=feedback_schema,
        ),
    ]


# ── ER-service admin tools (B6: REST ⇄ MCP ⇄ UI parity, law O-4) ───────────
# Same validator (er_admin_contract) and the same store functions the REST
# admin routes call; rejections carry the identical 422/409 messages with the
# bracketed code convention MCP already uses for start_merge.

_ER_REGISTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "short label, [a-z0-9-]"},
        "connection_env": {
            "type": "object",
            "description": (
                "ENV VAR NAMES for host/port/user/password/database "
                "(+ optional schema/er_schema) — never values"
            ),
        },
        "client_kind": {"type": "string", "enum": ["enrichment", "other"]},
        "limits": {"type": "object", "description": "B5 per-registration limits"},
        "mapping": {"type": "object", "description": "B4 mapping doc (upload or DBIG edges)"},
    },
    "required": ["name", "connection_env"],
}
_ER_ADMIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "registration": {"type": "string", "description": "registration id or name"},
        "action": {"type": "string", "enum": ["enable", "disable", "rotate_key", "set_limits"]},
        "limits": {"type": "object", "description": "required for set_limits only"},
    },
    "required": ["registration", "action"],
}
_ER_CONFORMANCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "ignored probe label"},
        "connection_env": {"type": "object"},
        "mapping": {"type": "object"},
    },
    "required": ["name", "connection_env"],
}

_er_central_cache: list[Any] = []


def _er_central() -> Any:
    """Central destination connector for the registry (same construction as
    the REST surface's build_service, minus the service wrapper)."""
    if not _er_central_cache:
        from src.mcp_server.tools.load_data import _get_destination_connector
        from src.orchestrator.er_registrations import ensure_registration_table

        connector = _get_destination_connector({})
        ensure = getattr(connector, "ensure_er_side_tables", None)
        if ensure is not None:
            ensure()
        ensure_registration_table(connector)
        _er_central_cache.append(connector)
    return _er_central_cache[0]


def _er_public_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "api_key_sha256"}


async def _er_register_db_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    from src.orchestrator.er_admin_contract import parse_register_body
    from src.orchestrator.er_registrations import RegistrationError, register
    from src.orchestrator.er_service import ErError
    from src.orchestrator.utils.retry import PermanentError

    try:
        kwargs = parse_register_body(arguments)
    except ErError as exc:
        raise PermanentError(f"[{exc.status}] er_register_db: {exc.message}") from exc
    try:
        row = register(_er_central(), **kwargs)
    except RegistrationError as exc:
        raise PermanentError(f"[{exc.status}] er_register_db: {exc.message}") from exc
    return _er_public_row(row)


async def _er_list_dbs_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    from src.orchestrator.er_registrations import list_registrations
    from src.orchestrator.utils.retry import PermanentError

    if arguments:
        raise PermanentError("[400] er_list_dbs: takes no arguments.")
    rows = list_registrations(_er_central())
    return {"registrations": [_er_public_row(r) for r in rows]}


async def _er_db_admin_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    from src.orchestrator.er_registrations import (
        RegistrationError,
        rotate_key,
        set_enabled,
        set_limits,
    )
    from src.orchestrator.utils.retry import PermanentError

    ident = str(arguments.get("registration") or "")
    action = str(arguments.get("action") or "")
    if not ident or action not in ("enable", "disable", "rotate_key", "set_limits"):
        raise PermanentError("[400] er_db_admin: registration + one of the four actions.")
    extra = {k: v for k, v in arguments.items() if k not in ("registration", "action", "limits")}
    if extra:
        raise PermanentError(f"[400] er_db_admin: unexpected fields {sorted(extra)}")
    central = _er_central()
    try:
        if action == "enable":
            row = set_enabled(central, ident, True)
        elif action == "disable":
            row = set_enabled(central, ident, False)
        elif action == "rotate_key":
            row, clear_key = rotate_key(central, ident)
            out = _er_public_row(row)
            out["api_key"] = clear_key  # exactly once, same as REST
            return out
        else:
            limits = arguments.get("limits")
            if not isinstance(limits, dict):
                raise PermanentError("[422] er_db_admin: set_limits needs a limits object.")
            row = set_limits(central, ident, dict(limits))
    except RegistrationError as exc:
        raise PermanentError(f"[{exc.status}] er_db_admin: {exc.message}") from exc
    return _er_public_row(row)


async def _er_conformance_test_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    from src.orchestrator.er_admin_contract import parse_conformance_body
    from src.orchestrator.er_registrations import (
        RegistrationError,
        conformance_floor,
        default_connector_factory,
        expand_connection,
    )
    from src.orchestrator.er_service import ErError, build_entity_type_catalog
    from src.orchestrator.utils.retry import PermanentError

    try:
        kwargs = parse_conformance_body(arguments)
        conn = default_connector_factory(
            expand_connection({"connection_env": kwargs["connection_env"]})
        )
    except (ErError, RegistrationError) as exc:
        raise PermanentError(f"[{exc.status}] er_conformance_test: {exc.message}") from exc
    try:
        conn._ensure_connection()
        verdict = conformance_floor(conn, build_entity_type_catalog(conn))
        return {"conformance": verdict}
    except Exception as exc:
        raise PermanentError(f"[503] er_conformance_test: {exc}") from exc
    finally:
        conn.close()


# ── Workflow-level tools (FIX-57 A2: "MCP gains workflow-start per design") ─
#
# Today MCP carried only the seven stage primitives and could not start a
# run at all — the drift ruling O-4 exists to end. start_merge's schema IS
# WorkflowStart (generated FROM the same pydantic model REST validates) and
# its body lands in the same transport-free service the REST routes call.
# Rejections surface as a typed tool error carrying the identical message
# the REST surface answers with; the bracketed number is that HTTP code.

_WORKFLOW_CONFIG_PATH = "config/config.yaml"


def _workflow_tool_schemas() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """(start, status, feedback) JSON schemas — start/feedback ARE the REST
    wire models' schemas by construction, never a hand-copied drift twin."""
    from src.orchestrator.workflow_service import Feedback, WorkflowStart

    start_schema: dict[str, Any] = WorkflowStart.model_json_schema()
    feedback_schema: dict[str, Any] = Feedback.model_json_schema()
    feedback_schema["properties"] = {
        "thread_id": {
            "type": "string",
            "description": "The run's thread_id (returned by start_merge).",
        },
        **feedback_schema.get("properties", {}),
    }
    feedback_schema["required"] = sorted({"thread_id", *feedback_schema.get("required", [])})
    status_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "thread_id": {"type": "string", "description": "The run's thread_id."},
        },
        "required": ["thread_id"],
    }
    return start_schema, status_schema, feedback_schema


async def _start_merge_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """start_merge: schema-is-WorkflowStart validation + the shared service."""
    from src.orchestrator import workflow_service as wsvc
    from src.orchestrator.utils.retry import PermanentError

    try:
        body = wsvc.WorkflowStart.model_validate(arguments)
    except Exception as exc:
        raise PermanentError(f"[422] start_merge: invalid WorkflowStart body: {exc}") from exc
    try:
        return wsvc.start_from_body(
            wsvc.get_manager(),
            _WORKFLOW_CONFIG_PATH,
            body.model_dump(exclude_none=True),
        )
    except wsvc.WorkflowRejected as exc:
        raise PermanentError(f"[{exc.code}] {exc.message}") from exc


async def _merge_status_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """merge_status: the same status object the REST status route returns."""
    from src.orchestrator import workflow_service as wsvc
    from src.orchestrator.utils.retry import PermanentError

    thread_id = str(arguments.get("thread_id") or "")
    if not thread_id:
        raise PermanentError("[400] merge_status: thread_id is required.")
    return wsvc.get_manager().get_workflow_status(thread_id)


async def _merge_feedback_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """merge_feedback: the SAME Feedback model + service as REST's route."""
    from src.orchestrator import workflow_service as wsvc
    from src.orchestrator.utils.retry import PermanentError

    thread_id = str(arguments.get("thread_id") or "")
    if not thread_id:
        raise PermanentError("[400] merge_feedback: thread_id is required.")
    body_args = {k: v for k, v in arguments.items() if k != "thread_id"}
    try:
        body = wsvc.Feedback.model_validate(body_args)
    except Exception as exc:
        raise PermanentError(f"[422] merge_feedback: invalid Feedback body: {exc}") from exc
    try:
        return wsvc.feedback_from_body(
            wsvc.get_manager(), thread_id, body.model_dump(exclude_none=True)
        )
    except wsvc.WorkflowRejected as exc:
        raise PermanentError(f"[{exc.code}] {exc.message}") from exc


# ── Tool Dispatch ─────────────────────────────────────────────────────


@app.call_tool()  # type: ignore[attr-defined]  # SDK compat: patched above when the mcp build lacks it
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    """Dispatch a tool call to the appropriate implementation.

    Parameters
    ----------
    name : str
        Tool name.
    arguments : dict
        Tool-specific input arguments.

    Returns
    -------
    list[TextContent]
        Tool result as JSON-encoded text content.
    """
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        raise ValueError(f"Unknown tool: '{name}'")

    result = await handler(arguments)
    return [TextContent(type="text", text=json.dumps(result, default=str))]


# ── Tool Handler Registry ─────────────────────────────────────────────

# Import all tool handlers and register them. Deliberately not at the top of
# the file: src.mcp_server.tools imports back from this module's package at
# import time in some tool submodules, so moving this above the handler
# functions it registers below risks a circular import (noqa: E402).
from src.mcp_server.tools import (  # noqa: E402
    discover_schema_handler,
    extract_data_handler,
    load_data_handler,
    map_fields_handler,
    resolve_entities_impl,
    unify_entity_group_handler,
)


async def _extend_schema_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """Handler for extend_schema tool."""
    from src.mcp_server.server import _get_config
    from src.orchestrator.utils.retry import PermanentError

    config = _get_config()
    dest_cfg = config.destination
    changes = arguments.get("changes", [])

    connector = None
    try:
        connector = create_connector(dest_cfg.type, dest_cfg.model_dump())
        result = await connector.extend_schema_batch(changes)
        return {
            "success": True,
            "changes_applied": result.get("added", 0),
            "changes_failed": result.get("failed", 0),
        }
    except Exception as exc:
        raise PermanentError(f"Schema extension failed: {exc}") from exc
    finally:
        if connector is not None:
            await connector.close()


_TOOL_HANDLERS: dict[str, Any] = {
    "discover_schema": discover_schema_handler,
    "extract_data": extract_data_handler,
    "resolve_entities": resolve_entities_impl,
    "unify_entity_group": unify_entity_group_handler,
    "map_fields": map_fields_handler,
    "load_data": load_data_handler,
    "extend_schema": _extend_schema_handler,
    # FIX-57 A2 workflow-level surface (O-4 parity with REST/UI).
    "start_merge": _start_merge_handler,
    "merge_status": _merge_status_handler,
    "merge_feedback": _merge_feedback_handler,
    # B6 ER-service admin surface (O-4 parity with REST/UI).
    "er_register_db": _er_register_db_handler,
    "er_list_dbs": _er_list_dbs_handler,
    "er_db_admin": _er_db_admin_handler,
    "er_conformance_test": _er_conformance_test_handler,
}


def register_tool(name: str, handler: Any) -> None:
    """Register a tool handler in the global registry."""
    _TOOL_HANDLERS[name] = handler
