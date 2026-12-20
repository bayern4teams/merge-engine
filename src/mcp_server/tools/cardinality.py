"""FIX-38: field-cardinality classification (DESIGN_field_cardinality.md §1).

Per merged entity field, decide the write behavior:

* ``single``    — one winner via survivorship, losers in the conflict
                  record + field history (today's behavior, the DEFAULT);
* ``multi``     — a set: every distinct value becomes a junction row;
* ``aggregate`` — a scalar text home holding a combined value, decided by
                  the field's survivorship chain (prose defaults to longest);
* ``union``     — an aggregate whose profile explicitly declares union:
                  all distinct member texts concatenated, capped.

Three phases, each where the values are still reachable: structure at
map/load time (S1 introspection + S3 profile), source shape at unify,
execution at load — LOAD never re-classifies. No LLM in here: the gate
human is the escape hatch.

The cardinal rule (owner law): when the destination's constraints cannot be
read, NEVER guess multi. Default single + a loud, named flag.

The class names in ``kind`` are load-bearing for consumers, but nothing
here may contain a destination-specific literal — structure signals come
from introspection, declarations come from the profile dict
(``src.utils.destination_profiles``).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("merge-engine.tools.cardinality")

#: Which value-normalization fold registry is in force. Wrong normalization =
#: silent value duplication, so it is versioned config, not ad-hoc (design §2.2).
NORMALIZATION_VERSION = "v1"

KIND_SINGLE = "single"
KIND_MULTI = "multi"
KIND_AGGREGATE = "aggregate"
KIND_UNION = "union"

# Chains that mark a field as identity/measure class: no amount of
# set-shaped source data turns these into multi (founded_date, revenue...).
# Detection is by the field's own survivorship chain, not a name list.
_MEASURE_CHAIN_MARKERS = ("numeric_max",)


@dataclass
class CardinalityDecision:
    kind: str
    #: which signal decided: profile | junction+source | junction | union
    #: | aggregate | default-single | mismatch-single | constraint-unknown
    signal: str
    #: human-readable, gate-visible anomalies (never silent)
    flags: list[str] = field(default_factory=list)


# ── S1: destination structure (generic introspection) ────────────────────


def _connector_has(connector: Any, method: str) -> bool:
    return connector is not None and callable(getattr(connector, method, None))


def junction_set(connector: Any, dest_table: str, parent_table: str) -> bool:
    """True when ``dest_table`` is a set home for ``parent_table``: its FK
    points at the parent, its PK is the surrogate id, and NO UNIQUE
    constraint scopes a value column to the parent FK (that shape means
    "at most one satellite row per parent", i.e. not a set).

    Unknown UNIQUE capability => False (never guess multi)."""
    if not _connector_has(connector, "get_foreign_keys"):
        return False
    try:
        fks = connector.get_foreign_keys(dest_table) or {}
    except Exception:
        logger.debug("FK introspection failed for %s", dest_table, exc_info=True)
        return False
    if parent_table not in fks.values():
        return False
    if _connector_has(connector, "get_unique_constraints"):
        try:
            uniques = connector.get_unique_constraints(dest_table) or []
        except Exception:
            logger.warning(
                "cardinality: UNIQUE constraints unreadable for %r — treating as "
                "constraint-unknown (single is the safe default, never guess multi).",
                dest_table,
            )
            return False
        parent_fk_cols = {col for col, ref in fks.items() if ref == parent_table}
        for cols in uniques:
            cols = set(cols)
            if cols & parent_fk_cols and len(cols - parent_fk_cols) > 0:
                return False  # UNIQUE(parent_fk, value_col): satellite, not set
    else:
        logger.warning(
            "cardinality: destination connector exposes no UNIQUE introspection; "
            "set-homes cannot be confirmed for %r — fields stay single with a "
            "named flag (never guess).",
            dest_table,
        )
        return False
    return True


def constraint_capability_unknown(connector: Any) -> bool:
    return not _connector_has(connector, "get_unique_constraints")


def self_parent(connector: Any, table: str) -> bool:
    """Structural hierarchy capability: the table FK-references itself."""
    if not _connector_has(connector, "get_foreign_keys"):
        return False
    try:
        return table in (connector.get_foreign_keys(table) or {}).values()
    except Exception:
        return False


def scalar_limit(connector: Any, table: str, column: str) -> int | None:
    """``character_maximum_length`` for a column (None when unbounded or
    unreadable). Aggregate caps need it (design S1)."""
    if not _connector_has(connector, "get_table_schema"):
        return None
    try:
        schema = connector.get_table_schema(table) or {}
    except Exception:
        return None
    for col in schema.get("columns", []):
        if col.get("name") == column:
            length = col.get("length")
            return int(length) if isinstance(length, int) else None
    return None


# ── value normalization registry (single, versioned) ─────────────────────

_WS_RE = re.compile(r"\s+")
_URL_PREFIX_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def normalize_value(value: Any, hint: str | None = None) -> str:
    """Canonical comparison form for dedup/fan-out (never the written value —
    the destination receives what was written, this decides *equality*)."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    if hint == "phone":
        digits = re.sub(r"\D", "", text)
        # Iran trunk forms fold onto the international 98 form (design §2.2);
        # generic: strip a leading 00.
        if digits.startswith("00"):
            digits = digits[2:]
        if digits.startswith("0") and len(digits) > 10:
            digits = digits[1:]
        return digits
    if hint == "email":
        return text.strip().lower()
    if hint == "url":
        t = _URL_PREFIX_RE.sub("", text.strip().lower())
        if t.startswith("www."):
            t = t[4:]
        return t.rstrip("/")
    return _WS_RE.sub(" ", text).strip()


def normalize_kind(field_name: str) -> str | None:
    """Generic field-name-class hints for the fold registry (categories, not
    destination names)."""
    lname = field_name.lower()
    if "phone" in lname or "tel" in lname or "fax" in lname or "mobile" in lname:
        return "phone"
    if "email" in lname:
        return "email"
    if "url" in lname or "website" in lname or "site" in lname or "homepage" in lname:
        return "url"
    return None


# ── S2: source shape (computed from the cluster's member values) ─────────


def parse_list_value(value: Any) -> list[str] | None:
    """A stored JSON array (or a string that json-parses to one) as a list."""
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("[") and s.endswith("]"):
            try:
                parsed = json.loads(s)
            except (json.JSONDecodeError, TypeError):
                return None
            if isinstance(parsed, list):
                return [str(v) for v in parsed]
    return None


def distinct_values(field: str, member_values: list[dict[str, Any]]) -> list[str]:
    hint = normalize_kind(field)
    seen: dict[str, None] = {}
    for rec in member_values:
        value = rec.get(field)
        listed = parse_list_value(value)
        if listed is not None:
            for item in listed:
                seen.setdefault(normalize_value(item, hint), None)
        elif value is not None:
            seen.setdefault(normalize_value(value, hint), None)
    return list(seen)


def _is_measure_or_identity(field: str) -> bool:
    """Identity/measure field classes stay single no matter the source shape
    (design S2): decided through unify's own default-policy table so the two
    modules cannot drift apart."""
    try:
        from src.mcp_server.tools.unify_entity_group import _default_policy_for_field

        chain = _default_policy_for_field(field)
    except Exception:  # pragma: no cover - defensive import guard
        return False
    return any(marker in chain for marker in _MEASURE_CHAIN_MARKERS) or (
        "measured_reliability" in chain and "longest" not in chain
    )


def _is_prose_field(field: str) -> bool:
    try:
        from src.mcp_server.tools.unify_entity_group import _default_policy_for_field

        chain = _default_policy_for_field(field)
    except Exception:  # pragma: no cover
        return False
    return chain[0] == "longest" if chain else False


# ── the decision procedure (deterministic, ordered) ──────────────────────


def classify_field(
    connector: Any,
    *,
    parent_table: str,
    dest_table: str,
    dest_column: str,
    member_values: list[dict[str, Any]],
    field: str,
    profile: dict[str, Any] | None = None,
) -> CardinalityDecision:
    """One (entity field -> destination column) decision, in design §1 order:

    1. profile declaration wins (S3);
    2. hierarchy is an orthogonal overlay (decided at unify, not here);
    3. junction home + any set-shaped source signal => multi;
    4. prose field + set shape into a scalar TEXT home => aggregate;
    5. else single (S4), with a named flag when the shapes disagreed.

    Constraint-unknown never guesses: single + flag."""
    from src.utils.destination_profiles import cardinality_kind

    declared = cardinality_kind(profile, dest_table, dest_column)
    if declared is not None:
        return CardinalityDecision(kind=declared, signal="profile")

    if parent_table == dest_table:
        # writing onto the entity's own table: scalar columns only
        is_junction = False
    else:
        is_junction = junction_set(connector, dest_table, parent_table)

    values = distinct_values(field, member_values)
    list_shaped = any(parse_list_value(rec.get(field)) is not None for rec in member_values)
    set_shaped = len(values) > 1
    unknown = constraint_capability_unknown(connector)

    if is_junction and (list_shaped or set_shaped):
        return CardinalityDecision(kind=KIND_MULTI, signal="junction+source")

    if not is_junction and (list_shaped or (set_shaped and not _is_measure_or_identity(field))):
        if unknown and parent_table != dest_table:
            flag = (
                f"cardinality constraint unknown for {dest_table}.{dest_column}: "
                f"{len(values)} distinct value(s) for '{field}' collapsed to single "
                "(never guessed)"
            )
            logger.warning(flag)
            return CardinalityDecision(kind=KIND_SINGLE, signal="constraint-unknown", flags=[flag])
        if _is_prose_field(field):
            return CardinalityDecision(kind=KIND_AGGREGATE, signal="aggregate")
        if set_shaped or list_shaped:
            flag = (
                f"cardinality mismatch: {field} has {len(values)} distinct value(s) "
                f"but {dest_table}.{dest_column} is a scalar home — single winner kept, "
                "losers stay in field history"
            )
            logger.warning(flag)
            return CardinalityDecision(kind=KIND_SINGLE, signal="mismatch-single", flags=[flag])

    return CardinalityDecision(kind=KIND_SINGLE, signal="default-single")


def union_field_names(profile: dict[str, Any] | None) -> dict[str, list[str]]:
    """``{dest_table: [columns...]}`` the profile declares ``union`` — the
    unify node passes this so aggregation fires without connector access."""
    out: dict[str, list[str]] = {}
    fc = (profile or {}).get("field_cardinality") or {}
    for target, kind in fc.items():
        if kind != KIND_UNION:
            continue
        table, _, column = target.partition(".")
        out.setdefault(table, []).append(column or "*")
    return out


__all__ = [
    "NORMALIZATION_VERSION",
    "CardinalityDecision",
    "classify_field",
    "constraint_capability_unknown",
    "distinct_values",
    "junction_set",
    "normalize_kind",
    "normalize_value",
    "parse_list_value",
    "scalar_limit",
    "self_parent",
    "union_field_names",
]
