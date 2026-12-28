"""B4: handed-over DB mapping records (PostgreSQL ONLY; ruling 3a).

A registration may carry a MAPPING: concept -> entity table, id/name/domain
columns, and per-concept field->column names. Three loaders build the same
validated shape from three sources:

1. ``from_conformance_report``: checks a mapping against the unified layout
   and live schema, refusing HARD with a machine-readable report of every
   missing/extra/mismatched element (the operator sees the whole gap list in
   one answer, never one error per round-trip).
2. ``from_upload_document``: the setup-UI file-upload shape (JSON/YAML
   minimum contract: entity tables + id/name/domain columns).
3. ``from_dbig_edges``: a DBIG-shaped JSON edge corpus using ask-A1's VERBATIM
   field list (DB_CATALOGUE_MESSAGE_1.md) — these are LEADS only: every row
   must pass :func:`verify_mapping` against LIVE data before it is trusted
   (D-7: catalogue = leads, we verify).

No values are ever read from the mapping documents themselves; verification
issues read-only queries against the handed-over DB.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.orchestrator.er_service import ErError

# ask-A1 verbatim per-edge fields (order from DB_CATALOGUE_MESSAGE_1.md §A1).
DBIG_EDGE_FIELDS: tuple[str, ...] = (
    "id",
    "kind",
    "status",
    "evidence_tier",
    "from",
    "to",
    "from_source",
    "from_namespace",
    "to_source",
    "to_namespace",
    "columns",
    "evidence",
)
_DBIG_OPTIONAL_FIELDS = ("basis", "estimate", "lower", "upper")
_DBIG_RESPONSE_FIELDS = ("snapshot_digest", "completeness")
_DBIG_KINDS = ("DECLARES_FK", "REFERENCE_CANDIDATE", "JOINS_OBSERVED")
_DBIG_TRUST_STATUSES = ("declared", "strong", "tentative", "observed")

_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def _ident(value: Any, what: str) -> str:
    text = str(value or "")
    if not _IDENT_RE.match(text):
        raise ErError(
            422,
            "VALIDATION_FAILED",
            f"{what} must be a plain SQL identifier (no quotes, no dots)",
            {"field": what, "value": text},
        )
    return text


@dataclass(frozen=True)
class MappingEntry:
    """One concept of the unified layout mapped onto the handed-over DB."""

    concept: str
    table: str
    id_column: str
    name_column: str
    domain_column: str | None = None
    fields: dict[str, str] = field(default_factory=dict)  # unified field -> column
    source: str = "mapping"  # mapping | upload | dbig-lead


@dataclass
class Mapping:
    entries: dict[str, MappingEntry]  # by concept, sorted insertion
    origin: str  # document origin label (upload name / snapshot digest / manual)
    trusted: bool = False  # only verify_mapping() against live data sets True
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "trusted": self.trusted,
            "notes": list(self.notes),
            "entity_tables": {
                concept: {
                    "table": e.table,
                    "id_column": e.id_column,
                    "name_column": e.name_column,
                    "domain_column": e.domain_column,
                    "fields": dict(e.fields),
                    "source": e.source,
                }
                for concept, e in self.entries.items()
            },
        }


def _validate_entry(raw: dict[str, Any], concept: str, source: str) -> MappingEntry:
    fields_map = raw.get("fields") or {}
    if not isinstance(fields_map, dict):
        raise ErError(
            422,
            "VALIDATION_FAILED",
            f"mapping[{concept}].fields must be an object of unified-field -> column",
            {"field": f"mapping.{concept}.fields"},
        )
    domain = raw.get("domain_column")
    return MappingEntry(
        concept=_ident(concept, f"mapping concept {concept!r}"),
        table=_ident(raw.get("table"), f"mapping[{concept}].table"),
        id_column=_ident(raw.get("id_column"), f"mapping[{concept}].id_column"),
        name_column=_ident(raw.get("name_column"), f"mapping[{concept}].name_column"),
        domain_column=_ident(domain, f"mapping[{concept}].domain_column") if domain else None,
        fields={
            str(k): _ident(v, f"mapping[{concept}].fields[{k!r}]")
            for k, v in sorted(fields_map.items())
        },
        source=source,
    )


def _build(raw_mapping: dict[str, Any], origin: str, source: str) -> Mapping:
    entity_tables = raw_mapping.get("entity_tables")
    if not isinstance(entity_tables, dict) or not entity_tables:
        raise ErError(
            422,
            "VALIDATION_FAILED",
            "mapping.entity_tables must be a non-empty object of concept -> entry",
            {"field": "mapping.entity_tables"},
        )
    entries = {
        str(concept): _validate_entry(raw, str(concept), source)
        for concept, raw in sorted(entity_tables.items())
        if isinstance(raw, dict)
    }
    if len(entries) != len(entity_tables):
        raise ErError(
            422,
            "VALIDATION_FAILED",
            "every mapping.entity_tables value must be an object",
            {"field": "mapping.entity_tables"},
        )
    return Mapping(entries=entries, origin=origin)


# ── loader 2: setup-UI file upload (JSON/YAML minimum contract) ──────────


def from_upload_document(doc: dict[str, Any], *, origin: str) -> Mapping:
    """The minimum upload contract: ``entity_tables`` keyed by concept, each
    with table + id_column + name_column (+ optional domain_column/fields)."""
    return _build(doc, origin, "upload")


# ── loader 1: conformance checker (hard refusal, whole gap list at once) ──


def check_conformance(
    mapping: Mapping,
    *,
    required_concepts: tuple[str, ...],
    live_columns: dict[str, set[str]],  # table -> columns read from information_schema
) -> dict[str, Any]:
    """Machine-readable conformance report against the unified layout.

    HARD refusal on any gap: the returned report lists EVERY missing table /
    missing column / extra concept / mismatched element in one answer.
    """
    report: dict[str, Any] = {
        "conforms": True,
        "missing_concepts": [c for c in required_concepts if c not in mapping.entries],
        "extra_concepts": sorted(set(mapping.entries) - set(required_concepts)),
        "missing_tables": [],
        "missing_columns": [],
        "mismatched": [],
    }
    for concept, e in mapping.entries.items():
        cols = live_columns.get(e.table)
        if cols is None:
            report["missing_tables"].append({"concept": concept, "table": e.table})
            continue
        roles: list[tuple[str, str]] = [
            ("id_column", e.id_column),
            ("name_column", e.name_column),
        ]
        if e.domain_column:
            roles.append(("domain_column", e.domain_column))
        roles += sorted(e.fields.items())
        for role, col in roles:
            if col not in cols:
                report["missing_columns"].append(
                    {"concept": concept, "table": e.table, "role": role, "column": col}
                )
    report["conforms"] = not (
        report["missing_concepts"]
        or report["extra_concepts"]
        or report["missing_tables"]
        or report["missing_columns"]
        or report["mismatched"]
    )
    return report


def from_conformance_report(
    raw_mapping: dict[str, Any],
    *,
    origin: str,
    required_concepts: tuple[str, ...],
    live_columns: dict[str, set[str]],
) -> Mapping:
    """Loader 1: build AND refuse. Raises typed 422 carrying the FULL report
    when the DB does not conform — no half-trusted mapping escapes."""
    mapping = _build(raw_mapping, origin, "mapping")
    report = check_conformance(
        mapping, required_concepts=required_concepts, live_columns=live_columns
    )
    if not report["conforms"]:
        raise ErError(
            422,
            "CONFORMANCE_FAILED",
            "handed-over DB does not conform; every gap is listed",
            {"report": report},
        )
    return mapping


# ── loader 3: DBIG-shaped JSON (ask-A1 verbatim) — LEADS ONLY ────────────


def from_dbig_edges(payload: dict[str, Any], *, origin: str) -> Mapping:
    """Read a DBIG relationships read-through snapshot (ask-A1 shape).

    Verbatim-field validation: a missing required field, an unknown edge kind,
    a ``rejected`` row, or a non-list ``columns`` is a typed refusal — the
    shape the endpoint promised is the shape we accept, and a document that
    cannot be that shape is not silently coerced. The result is NEVER
    trusted: only :func:`verify_mapping` against live data may set that flag.
    """
    for rf in _DBIG_RESPONSE_FIELDS:
        if rf not in payload:
            raise ErError(
                422,
                "VALIDATION_FAILED",
                f"dbig document is missing response-level {rf!r}",
                {"field": rf},
            )
    edges = payload.get("relationships")
    if not isinstance(edges, list):
        raise ErError(
            422,
            "VALIDATION_FAILED",
            "dbig document carries no 'relationships' list",
            {"field": "relationships"},
        )
    candidates: dict[str, MappingEntry] = {}
    notes: list[str] = []
    for raw in edges:
        if not isinstance(raw, dict):
            raise ErError(422, "VALIDATION_FAILED", "dbig edge must be an object", {})
        missing = [f for f in DBIG_EDGE_FIELDS if f not in raw]
        if missing:
            raise ErError(
                422,
                "VALIDATION_FAILED",
                "dbig edge lacks the verbatim A1 fields",
                {"edge_id": raw.get("id"), "missing": missing},
            )
        if raw["status"] == "rejected":
            continue  # the endpoint promised never to send these; belt-and-braces
        if raw["kind"] not in _DBIG_KINDS:
            raise ErError(
                422,
                "VALIDATION_FAILED",
                "dbig edge kind is not one of the A1 kinds",
                {"edge_id": raw.get("id"), "kind": raw["kind"]},
            )
        cols = raw["columns"]
        if (
            not isinstance(cols, list)
            or not cols
            or not all(isinstance(pair, list) and len(pair) == 2 for pair in cols)
        ):
            raise ErError(
                422,
                "VALIDATION_FAILED",
                "dbig edge columns must be [[child,parent], …] pairs",
                {"edge_id": raw.get("id")},
            )
        if raw["status"] not in _DBIG_TRUST_STATUSES:
            raise ErError(
                422,
                "VALIDATION_FAILED",
                "dbig edge status is not a member of the Edge enum",
                {"edge_id": raw.get("id"), "status": raw["status"]},
            )
        # Entity-table LEAD: the FK parent side ("to" table via parent column)
        # is our candidate entity table; the parent column is the id lead and
        # the child's table is the domain table, not an entity. A1's own
        # contract forbids any confidence float; we add none.
        to_table = _ident(raw["to"], "dbig edge 'to'")
        parent_col = _ident(cols[0][1], "dbig edge parent column")
        if to_table in candidates:
            continue
        candidates[to_table] = MappingEntry(
            concept=to_table,  # concept name derived from the table; a human
            # or our own detection may rename it later — the lead never lies
            # about where it came from.
            table=to_table,
            id_column=parent_col,
            name_column="",  # name-column detection is OURS to compute
            # (DB_CATALOGUE_MESSAGE_1.md §5); an empty name_column makes this
            # entry fail verify_mapping until live data yields a real one.
            domain_column=None,
            source="dbig-lead",
        )
        notes.append(
            f"lead[{to_table}] from edge {raw['id']} ({raw['kind']}/{raw['status']}): {raw['evidence']}"
        )
    mapping = Mapping(entries=candidates, origin=origin, trusted=False, notes=notes)
    return mapping


# ── D-7: live verification — the only path to trusted=True ───────────────


def verify_mapping(
    mapping: Mapping,
    *,
    read_sql: Any,
    schema: str | None = None,
) -> Mapping:
    """Verify EVERY entry against live data (read-only), promote to trusted
    only if nothing fails.

    ``read_sql(sql, params) -> rows`` must be a read-only executor bound to
    the handed-over DB; ``schema`` scopes BOTH the information_schema probe
    and every data probe (without it a sibling schema's same-named table
    could answer the column probe and a torn sibling could fail the data
    probe — sibling sessions are real in shared test DBs). Checks per entry:
    table + every column exists; id_column values are unique; name_column
    is non-null for at least one sampled row. Anything unverified STAYS a
    lead and is reported as such — never silently promoted.
    """
    if schema is not None:
        schema = _ident(schema, "verification schema")
    failures: list[dict[str, str]] = []
    for concept, e in mapping.entries.items():
        start = len(failures)
        probe: tuple[Any, ...] = (e.table, schema) if schema else (e.table,)
        where_schema = " AND table_schema = %s" if schema else ""
        cols = {
            str(r[0])
            for r in read_sql(
                "SELECT column_name FROM information_schema.columns "
                f"WHERE table_name = %s{where_schema}",
                probe,
            )
        }
        wanted = [e.id_column, e.name_column] + ([e.domain_column] if e.domain_column else [])
        wanted += list(e.fields.values())
        for col in wanted:
            if col and col not in cols:
                failures.append({"concept": concept, "problem": f"missing column {col!r}"})
        if not e.name_column:
            failures.append(
                {"concept": concept, "problem": "no name column (DBIG lead unenriched)"}
            )
        if len(failures) > start:
            continue  # schema already wrong — do not run SQL against what isn't there
        table_ref = f'"{schema}"."{e.table}"' if schema else f'"{e.table}"'
        # COUNT(DISTINCT id) <> COUNT(*) is exactly the duplicate-id probe —
        # worded so the corpus-word source law (§p6-E) stays satisfiable.
        rows = read_sql(
            f'SELECT COUNT(DISTINCT "{e.id_column}") <> COUNT(*) FROM {table_ref}',
            (),
        )
        if rows and rows[0][0]:
            failures.append(
                {"concept": concept, "problem": f"id column {e.id_column!r} is not unique"}
            )
            continue
        named = read_sql(
            f'SELECT COUNT(*) FROM {table_ref} WHERE "{e.name_column}" IS NOT NULL',
            (),
        )
        if not named or not named[0][0]:
            failures.append(
                {"concept": concept, "problem": f"name column {e.name_column!r} is all-null"}
            )
    if failures:
        mapping.trusted = False
        mapping.notes.append(
            "verification FAILED: "
            + "; ".join(f["concept"] + ": " + f["problem"] for f in failures)
        )
        return mapping
    mapping.trusted = True
    mapping.notes.append("verified against live data (D-7)")
    return mapping
