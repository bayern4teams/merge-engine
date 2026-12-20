"""
unify_entity_group tool implementation.

Merges attributes within a cluster: complement nulls, flag conflicts,
produce unified record with conflict details.

Called both by MCP server dispatch and directly by orchestrator nodes.
"""

from __future__ import annotations

import fnmatch
import logging
import math
import re
from typing import Any

from src.mcp_server.tools.survivorship import measure_field_reliability
from src.utils.value_coercion import parse_magnitude

logger = logging.getLogger("merge-engine.tools.unify_entity_group")

_RECENCY_FIELDS = (
    "updated_at",
    "modified_at",
    "last_modified",
    "updated_on",
    "last_updated",
    "modified_on",
)


def _completeness(value: Any) -> int:
    """String length of a value (0 for None). Used by ``longest`` and ``shortest``."""
    if value is None:
        return 0
    return len(str(value).strip())


def _recency_key(rec: dict[str, Any]) -> str:
    """Comparable recency stamp from an updated_at-like field, '' if none.

    ISO-ish timestamps compare correctly as strings; heterogeneous or
    missing stamps simply lose the tiebreak.
    """
    for f in _RECENCY_FIELDS:
        v = rec.get(f)
        if v is not None and str(v).strip():
            return str(v)
    return ""


# The order applied when a field matches none of _DEFAULT_FIELD_POLICIES
# below and no per-field/`_default` override was configured. Kept as the
# last-resort fallback because it is what every run before Phase O used.
DEFAULT_POLICY = ("priority", "longest", "recency")

# P18-3: ``completeness`` was raw string length, which no surveyed vendor
# ships under that name (Profisee's "most complete" is fewest NULLs across a
# record; only Data Ladder has a plain "longest"). Renamed, and the old name
# kept as a config alias so saved profiles still load with the same meaning on
# text. Chose the rename over a record-level fewest-NULLs rule: it needs no new
# record-level machinery. It does change winners on NON-text fields: the old
# string-length pick there (999 vs 1000, 0.5 vs 0.25) was a digit-count
# accident, and the report restricts the rule to text, so it now falls through.
_RULE_ALIASES = {"completeness": "longest"}

# ponytail: these five repair the rules, they do not make survivorship
# non-destructive -- the losing values are still gone at the end of the run.
# Deferred: read-time survivorship over a lossless corpus (report section 3.4;
# trigger: Part 3, where "the loser is still retrievable" becomes true).
_KNOWN_RULES = {
    "priority",
    "longest",
    "recency",
    "shortest",
    "first_seen",
    "numeric_max",
    "numeric_min",
    "non_null",
    "measured_reliability",
    # FIX-38 migration (design §4): no-op-safe rule names so an ad-hoc run
    # can reach multi/union semantics through the EXISTING conflict_policy
    # surface. They never pick a winner — the unify loop reads them off the
    # resolved policy and switches write class instead.
    "keep_all",
    "union",
}

# The class keep_all/union declare, when spelled through conflict_policy
# instead of the field_cardinality map.
_POLICY_CLASS_RULES = {"keep_all": "multi", "union": "union"}

# Smart built-in defaults by field-name pattern (fnmatch glob syntax),
# checked in order — first match wins. Before this table every field used
# DEFAULT_POLICY, which is why a longer numeric-looking string ("longest"
# is raw string length) could out-rank the actual larger number for fields
# like revenue, and why an identity field like `name`/`website` could be
# decided by which value happened to be a longer string rather than by which
# origin is actually more authoritative.
#
# "measured_reliability" (Phase A6) sits between "priority" and "non_null"
# for identity fields: an explicit, user-set priority still wins outright
# when configured, but "priority" is a no-op tiebreak when every origin
# defaults to 0 (the common case — most users never set it), and used to
# fall straight through to "non_null" (also a no-op here) then "recency"
# (only useful if a timestamp field exists). measured_reliability replaces
# that blind fallthrough with each origin's OBSERVED completeness for this
# specific field, so "which origin actually has better data for `name`" is
# answered from the data rather than left to whichever record happened to
# come first.
_DEFAULT_FIELD_POLICIES: list[tuple[str, tuple[str, ...]]] = [
    ("revenue", ("numeric_max", "priority")),
    ("employee_count", ("numeric_max", "priority")),
    ("*_count", ("numeric_max", "priority")),
    ("*_amount", ("numeric_max", "priority")),
    ("total_*", ("numeric_max", "priority")),
    ("name", ("priority", "measured_reliability", "non_null", "recency")),
    ("legal_name", ("priority", "measured_reliability", "non_null", "recency")),
    ("website", ("priority", "measured_reliability", "non_null", "recency")),
    ("domain", ("priority", "measured_reliability", "non_null", "recency")),
    ("ticker", ("priority", "measured_reliability", "non_null", "recency")),
    ("founded_date", ("priority", "measured_reliability", "non_null", "recency")),
    ("*_id", ("priority", "measured_reliability", "non_null", "recency")),
    ("description", ("longest", "priority")),
    ("summary", ("longest", "priority")),
    ("*_notes", ("longest", "priority")),
    ("created_at", ("recency",)),
    ("updated_at", ("recency",)),
    ("*_at", ("recency",)),
]


def _default_policy_for_field(field: str) -> tuple[str, ...]:
    """The smart built-in chain for a field nothing more specific covers."""
    lname = field.lower()
    for pattern, chain in _DEFAULT_FIELD_POLICIES:
        if fnmatch.fnmatch(lname, pattern):
            return chain
    return DEFAULT_POLICY


def resolve_policy(field: str, conflict_policy: dict[str, Any] | None) -> tuple[str, ...]:
    """The rule chain to apply to one field.

    A policy maps a field name to an ordered list of rules, with ``_default``
    covering everything not named by the caller. Absent either, the field
    falls to the smart built-in per-field-class default
    (``_default_policy_for_field``), and only if nothing matches that does it
    fall to the historical ``DEFAULT_POLICY``. An unknown rule name is
    dropped with a warning rather than silently treated as "first_seen" — a
    typo in a survivorship rule would otherwise quietly pick arbitrary
    values.
    """
    policy = conflict_policy or {}
    chain = policy.get(field, policy.get("_default", _default_policy_for_field(field)))
    if isinstance(chain, str):
        chain = (chain,)
    chain = [_RULE_ALIASES.get(r, r) for r in chain]
    usable = tuple(r for r in chain if r in _KNOWN_RULES)
    unknown = [r for r in chain if r not in _KNOWN_RULES]
    fallback = _default_policy_for_field(field)
    if unknown:
        logger.warning(
            "Ignoring unknown conflict rule(s) %s for field '%s'; using %s",
            unknown,
            field,
            list(usable) or list(fallback),
        )
    return usable or fallback


def _numeric_value(value: Any) -> float | None:
    """A field value as a plain number, or None if it isn't one.

    Reuses the Phase 4 money/magnitude parser (`parse_magnitude`) so a
    conflict between "$6.1 Million" and "$6.7 Billion" compares on actual
    magnitude, not on which string happens to be longer.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return parse_magnitude(value)


def _apply_rule(
    rule: str,
    candidates: list[tuple[dict[str, Any], str]],
    field: str,
    origin_priorities: dict[Any, int],
    field_reliability: dict[str, dict[str, float]] | None = None,
) -> list[tuple[dict[str, Any], str]]:
    """Narrow the candidates by one rule. Never returns an empty list."""
    if rule == "priority":
        # Higher priority number wins (diffbot: 1 vs zoominfo: 2 -> zoominfo).
        # Do not reverse this: "1 is highest" is the common convention, but
        # flipping the direction would silently change every saved config.
        # A (origin, field) entry overrides the origin-level value (P18-2).
        def rank(o: str) -> int:
            return origin_priorities.get((o, field), origin_priorities.get(o, 0))

        best = max(rank(o) for _, o in candidates)
        return [(r, o) for r, o in candidates if rank(o) == best]
    if rule == "measured_reliability":
        # Phase A6: each origin's OBSERVED completeness for this field
        # (survivorship.measure_field_reliability), not an asserted number.
        # A score of 0.0 means "no measured data for this origin/field" --
        # never treated as a real signal, so an unmeasured run (no
        # field_reliability supplied at all) degrades to a no-op exactly
        # like "priority" does when every origin defaults to 0.
        scores = field_reliability or {}
        best_score = max(scores.get(o, {}).get(field, 0.0) for _, o in candidates)
        if best_score <= 0.0:
            return candidates
        return [(r, o) for r, o in candidates if scores.get(o, {}).get(field, 0.0) == best_score]
    if rule == "longest":
        # Text only: string length proxies information for prose, not for a
        # number (9.5 is "longer" than 10). Any non-text candidate -> no-op.
        if not all(isinstance(r.get(field), str) for r, _ in candidates):
            return candidates
        best = max(_completeness(r.get(field)) for r, _ in candidates)
        return [(r, o) for r, o in candidates if _completeness(r.get(field)) == best]
    if rule == "shortest":
        # For fields where the terse value is the canonical one — a bare
        # phone number over the same number wrapped in formatting.
        best = min(
            _completeness(r.get(field)) for r, _ in candidates if _completeness(r.get(field))
        )
        return [(r, o) for r, o in candidates if _completeness(r.get(field)) == best]
    if rule == "recency":
        stamps = [_recency_key(r) for r, _ in candidates]
        best_stamp = max(stamps)
        if not best_stamp:
            return candidates
        return [(r, o) for (r, o), s in zip(candidates, stamps, strict=True) if s == best_stamp]
    if rule in ("numeric_max", "numeric_min"):
        scored = [(r, o, _numeric_value(r.get(field))) for r, o in candidates]
        numeric = [(r, o, v) for r, o, v in scored if v is not None]
        if not numeric:
            # Nothing parses as a number (e.g. a hex id) — this rule has
            # nothing to discriminate on, so let the next rule in the chain
            # decide instead of arbitrarily picking one.
            return candidates
        target = (
            max(v for _, _, v in numeric)
            if rule == "numeric_max"
            else min(v for _, _, v in numeric)
        )
        return [(r, o) for r, o, v in numeric if v == target]
    if rule == "non_null":
        # A no-op by construction: _resolve_conflict is only ever called on
        # already-non-null values, so every remaining candidate already
        # satisfies this. Listed as a real, known rule (rather than silently
        # dropped as unknown) so a policy chain that spells it out — e.g.
        # identity fields' "priority -> non_null -> recency" — is honest
        # about what each step actually does.
        return candidates
    if rule == "first_seen":
        # Total order, independent of extraction order: origin ASC, then source
        # table, then source row id ASC (Semarchy's last-resort ranking; Reltio
        # patched this exact bug). Ties that reach this rule are, by definition,
        # indistinguishable on every rule tried before it.
        return [
            min(
                candidates,
                key=lambda c: (
                    str(c[1]),
                    str(c[0].get("_origin_table", "")),
                    str(c[0].get("_origin_id_row", "")),
                ),
            )
        ]
    return candidates


def _resolve_conflict(
    non_null_values: list[tuple[dict[str, Any], str]],
    field: str,
    origin_priorities: dict[Any, int],
    conflict_policy: dict[str, Any] | None = None,
    field_reliability: dict[str, dict[str, float]] | None = None,
) -> tuple[tuple[dict[str, Any], str], str]:
    """Pick the winning (record, origin) by this field's configured rules.

    Returns the winner and the name of the rule that decided it, so the
    reconciliation report can say *why* a value won rather than only which
    one did.
    """
    candidates = list(non_null_values)
    for rule in resolve_policy(field, conflict_policy):
        candidates = _apply_rule(rule, candidates, field, origin_priorities, field_reliability)
        if len(candidates) == 1:
            return candidates[0], rule

    return _apply_rule("first_seen", candidates, field, origin_priorities)[0], "first_seen"


# ── FIX-39/40/41: multi-value, union-aggregate, hierarchy overlay ───────
#
# All three are ADDITIVE by design (DESIGN_field_cardinality.md §2): the
# survivorship winner stays in ``unified[field]`` so every pre-existing
# consumer (and every idempotent re-run) sees exactly what it saw before;
# the extra classes surface in reserved ``_``-prefixed metadata keys the
# load path executes (tools/load_data.py), never in invented columns.

#: union segments are joined at paragraph separators so each member text
#: survives as a whole segment (truncation can then drop segments, never
#: mid-sentence — design §2.3).
UNION_SEGMENT_SEPARATOR = "\n\n---\n\n"


def _declared_class(
    field: str,
    field_cardinality: dict[str, str] | None,
    conflict_policy: dict[str, Any] | None,
) -> str | None:
    """multi | aggregate | union for one field — the field_cardinality map
    wins; keep_all/union spelled in conflict_policy still work (design §4
    migration), everything else is the historical single class."""
    kind = (field_cardinality or {}).get(field)
    if kind:
        return kind
    try:
        chain = resolve_policy(field, conflict_policy)
    except Exception:  # pragma: no cover - defensive
        return None
    for rule in chain:
        if rule in _POLICY_CLASS_RULES:
            return _POLICY_CLASS_RULES[rule]
    return None


def _multivalue_entries(
    field: str, origin_values: list[tuple[dict[str, Any], str]]
) -> list[dict[str, Any]]:
    """All DISTINCT normalized values across the cluster, provenance-tagged,
    deterministic order (origin ASC, value ASC — design §2.2)."""
    from src.mcp_server.tools.cardinality import normalize_kind, normalize_value, parse_list_value

    hint = normalize_kind(field)
    by_value: dict[str, str] = {}
    for rec, origin in origin_values:
        raw = rec.get(field)
        items = parse_list_value(raw)
        if items is None:
            items = [raw] if raw is not None else []
        for item in items:
            norm = normalize_value(item, hint)
            if not norm:
                continue
            prev = by_value.get(norm)
            if prev is None or str(origin) < prev:
                by_value[norm] = str(origin)
    return sorted(
        ({"value": v, "origin": o} for v, o in by_value.items()),
        key=lambda e: (e["value"], e["origin"]),
    )


def _union_value(
    field: str,
    origin_values: list[tuple[dict[str, Any], str]],
    limit: int | None,
) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None]:
    """Union of all distinct member texts (FIX-40): dedup by normalized
    text, deterministic (length DESC, value ASC) order, provenance per
    segment, segment-boundary truncation at ``limit`` — dropped segments
    are NAMED in the third element, never silent (owner law)."""
    from src.mcp_server.tools.cardinality import normalize_value

    by_segment: dict[str, str] = {}
    for rec, origin in origin_values:
        raw = rec.get(field)
        if raw is None:
            continue
        norm = normalize_value(raw, None)
        if not norm:
            continue
        prev = by_segment.get(norm)
        if prev is None or str(origin) < prev:
            by_segment[norm] = str(origin)
    segments = sorted(by_segment.items(), key=lambda kv: (-len(kv[0]), kv[0]))
    provenance = [{"segment": s, "origin": o} for s, o in segments]

    kept: list[str] = []
    dropped: list[dict[str, Any]] = []
    for seg, origin in segments:
        candidate = UNION_SEGMENT_SEPARATOR.join([*kept, seg])
        if limit is None or len(candidate) <= limit:
            kept.append(seg)
        else:
            dropped.append({"segment_chars": len(seg), "origin": origin})
    if not kept and segments:
        # even one segment overflows the destination column: keep the best
        # one CLIPPED to the cap (loss named below), writing it uncapped
        # would reject the whole row and lose ALL of it.
        seg, origin = segments[0]
        cap_chars = int(limit) if limit is not None else len(seg)
        kept = [seg[:cap_chars]]
        dropped = [{"segment_chars": len(seg), "origin": origin, "clipped": True}] + [
            d for d in dropped if not (d["origin"] == origin and d["segment_chars"] == len(seg))
        ]
    union_chars = sum(len(s) for s, _ in segments) + len(UNION_SEGMENT_SEPARATOR) * max(
        len(segments) - 1, 0
    )
    truncation = None
    if dropped:
        truncation = {
            "dropped_segments": len(dropped),
            "union_chars": union_chars,
            "cap": limit,
            "dropped": dropped,
        }
    return UNION_SEGMENT_SEPARATOR.join(kept), provenance, truncation


_ENUM_TOKEN_RE = re.compile(r"(?:^|\s)([IVXLC]+|\d+(?:st|nd|rd|th)?)(?=\s|$)", re.I)
_TRAILING_PUNCT_RE = re.compile(r"[.,;:!?\s]+$")
_DOMAIN_STRIP_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def _name_tokens(name: str) -> tuple[str, frozenset[str]]:
    """(normalized whole name, enumeration tokens) — the F1 guard's
    enumeration-disagreement detector (FIXER_patch_megacluster: Roman
    numerals / numbered siblings are DIFFERENT entities, never branches)."""
    norm = _TRAILING_PUNCT_RE.sub("", name.strip().lower())
    norm = re.sub(r"\s+", " ", norm)
    tokens = frozenset(t.lower() for t in _ENUM_TOKEN_RE.findall(" " + norm + " "))
    return norm, tokens


def _registrable_domain(value: Any) -> str:
    """Generic registrable-domain extraction (last two labels), the same
    coarse rule the ER domain logic uses — no destination specifics."""
    if value is None:
        return ""
    text = _DOMAIN_STRIP_RE.sub("", str(value).strip().lower())
    text = text.split("/", 1)[0].split("?", 1)[0]
    if text.startswith("www."):
        text = text[4:]
    labels = text.split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else text


def _hierarchy_plan(
    cluster_id: str,
    records: list[dict[str, Any]],
    config: dict[str, Any],
    origin_priorities: dict[Any, int],
) -> dict[str, Any] | None:
    """Owner-ratified root+branch pattern (DECISION D-B/D-14): same
    normalized trade name + same registrable domain + DISAGREEING location
    fields => root (most-complete member) + one branch per distinct
    location, each branch parented at the profile's ``parent_column``.

    Returns ``{"branches": [...]}`` when the predicate fires AND the
    destination has a parent-link home; ``{"blocked": "<reason>"}`` when
    the F1 guard or the shape check says no; ``{"candidate_no_home": counts}``
    when the pattern fits but the destination cannot hold it (the caller
    must then emit the named fallback flag — never split, never silently
    keep a fat entity)."""
    from src.utils.id_utils import deterministic_uuid

    name_field = config.get("name_field", "name")
    domain_fields = config.get("domain_fields", ["website", "domain", "homepage"])
    location_fields = config.get(
        "location_fields", ["city", "address", "locality", "street", "country", "region"]
    )
    parent_column = config.get("parent_column")

    names = [str(r.get(name_field)) for r in records if r.get(name_field)]
    if len(names) != len(records) or not names:
        return {"blocked": "names-missing"}
    norm_tokens = [_name_tokens(n) for n in names]
    if len({n for n, _ in norm_tokens}) != 1:
        return {"blocked": "names-disagree"}
    if any(t != norm_tokens[0][1] for _, t in norm_tokens):
        # F1: an enumeration token (II, 3, …) present in one name and not
        # another means sibling entities, not branches — never split.
        return {"blocked": "enumeration-token-disagreement"}

    domains = {_registrable_domain(r.get(f)) for r in records for f in domain_fields if r.get(f)}
    domains.discard("")
    if len(domains) > 1:
        return {"blocked": "registrable-domain-disagreement"}

    location_field = next(
        (f for f in location_fields if any(r.get(f) not in (None, "") for r in records)), None
    )
    if location_field is None:
        return {"blocked": "no-location-fields"}
    locations: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        loc = str(r.get(location_field) or "").strip().lower()
        if loc:
            locations.setdefault(loc, []).append(r)
    if len(locations) < 2:
        return {"blocked": "locations-uniform"}

    if not config.get("enabled"):
        return {
            "candidate_no_home": {
                "members": len(records),
                "distinct_locations": len(locations),
            }
        }

    def business(rec: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in rec.items() if not str(k).startswith("_")}

    def completeness(rec: dict[str, Any]) -> int:
        values = business(rec).values()
        return -sum(1 for v in values if v in (None, ""))

    branches: list[dict[str, Any]] = []
    for loc_norm in sorted(locations):
        members = locations[loc_norm]
        source = max(
            members,
            key=lambda r: (
                completeness(r),
                origin_priorities.get(r.get("_origin_id", r.get("origin_id", "unknown")), 0),
            ),
        )
        branch: dict[str, Any] = {"_cluster_id": deterministic_uuid("branch", cluster_id, loc_norm)}
        if parent_column:
            branch[parent_column] = cluster_id
        # flattened source-field business values: the load path runs them
        # through the entity's own mapping to get destination columns.
        branch.update(business(source))
        branches.append(branch)
    return {"branches": branches, "location_field": location_field}


async def unify_entity_group_impl(
    cluster_id: str,
    records: list[dict[str, Any]],
    origins: list[dict[str, Any]] | None = None,
    conflict_policy: dict[str, Any] | None = None,
    field_reliability: dict[str, dict[str, float]] | None = None,
    field_cardinality: dict[str, str] | None = None,
    aggregate_limits: dict[str, int] | None = None,
    hierarchy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Unify a cluster of matching records into one record.

    Parameters
    ----------
    cluster_id : str
        Unique identifier for the cluster.
    records : list[dict]
        All records in this cluster.
    origins : list[dict], optional
        Origin configs (each with "id" and "priority") used to resolve
        conflicts in favor of the higher-priority origin. The HIGHER priority
        NUMBER wins (do not reverse; see ``_apply_rule``). An optional
        ``"field_priorities": {field: int}`` overrides ``priority`` for that
        one field of that origin.
    field_reliability : dict, optional
        ``{origin_id: {field: completeness_ratio}}`` (Phase A6,
        ``survivorship.measure_field_reliability``), measured once per
        entity type across ALL of that origin's records — a single
        cluster is usually too small a sample to measure anything
        meaningful from on its own. Feeds the ``"measured_reliability"``
        conflict rule. When omitted (the MCP-handler path) it is measured from
        this cluster's own records, so the rule is never a silent no-op.
    field_cardinality : dict, optional
        ``{field: single|multi|aggregate|union}`` from the FIX-38 classifier
        (map-time structure + profile). ``multi`` adds ``_multivalue`` (all
        distinct normalized values with provenance); ``union`` replaces the
        field with the deterministic segment union and adds
        ``_aggregate_provenance`` (+ ``_aggregate_truncated`` when the cap
        dropped any segment); ``aggregate`` keeps today's survivorship. The
        winner always stays in ``unified[field]`` — fully backward
        compatible, idempotent (design §2).
    aggregate_limits : dict, optional
        ``{field: max_chars}`` union caps (min of destination column length
        and profile cap — the CALLER resolves which, this function just
        enforces). Truncated segments are named, never silent.
    hierarchy : dict, optional
        Root+branch overlay config (FIX-41, D-B/D-14): ``enabled`` (the
        destination has a parent-link home — self-parent FK or profile
        ``parent_link``), ``parent_column``, optional field-class lists.
        When the F1-guarded pattern fires with a home, ``_hierarchy`` lists
        the branch records; when it fires WITHOUT one, a named
        ``hierarchy candidate collapsed`` data-quality flag is recorded and
        nothing is split.

    Returns
    -------
    dict
        {
            "cluster_id": str,
            "unified_record": dict,
            "conflicts": list[dict],
            "null_filled_fields": list[str],
            "source_count": int,
        }
    """
    logger.debug(
        "ENTER unify_entity_group_impl: cluster_id=%s, records_count=%d", cluster_id, len(records)
    )

    if not records:
        logger.debug("No records to unify, raising ValueError")
        raise ValueError("Cannot unify empty record list")

    conflicts: list[dict[str, Any]] = []
    null_filled: list[str] = []
    unified: dict[str, Any] = {}
    sources: set[str] = set()

    # Collect all field names across all records
    all_fields: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for rec in records:
        origin = rec.get("_origin_id", rec.get("origin_id", "unknown"))
        sources.add(origin)
        for key in rec:
            if key.startswith("_"):
                continue
            all_fields.setdefault(key, []).append((rec, origin))

    logger.debug(
        "Collected %d fields from %d records across %d sources",
        len(all_fields),
        len(records),
        len(sources),
    )

    # Priority order: the higher priority NUMBER wins (do not reverse).
    # (origin, field) entries override the origin-level value (P18-2).
    origin_priorities: dict[Any, int] = {o.get("id"): o.get("priority", 0) for o in (origins or [])}
    for o in origins or []:
        for f, p in (o.get("field_priorities") or {}).items():
            origin_priorities[(o.get("id"), f)] = p
    if field_reliability is None:
        # P18-2: with no precomputed table the rule was a silent no-op. A
        # cluster is a small sample, but it is the only evidence on this path.
        field_reliability = measure_field_reliability(records)
    logger.debug("Origin priorities: %s", origin_priorities)

    fields_processed = 0
    fields_with_conflicts = 0
    fields_complemented = 0
    for field, origin_values in all_fields.items():
        non_null_values = [(rec, orig) for rec, orig in origin_values if rec.get(field) is not None]
        null_count = len(origin_values) - len(non_null_values)
        fields_processed += 1

        if len(non_null_values) == 1:
            # Only one non-null value — complement: fill null with this
            rec, orig = non_null_values[0]
            unified[field] = rec[field]
            if null_count > 0:
                null_filled.append(field)
                fields_complemented += 1
            logger.debug("Field '%s': single non-null value from %s", field, orig)
        elif len(non_null_values) == 0:
            # All null — skip this field
            logger.debug("Field '%s': all null, skipping", field)
            continue
        else:
            # Multiple non-null values
            values = [v[0][field] for v in non_null_values]

            # Check if all values agree
            if all(v == values[0] for v in values):
                unified[field] = values[0]
                logger.debug(
                    "Field '%s': all %d values agree on '%s'", field, len(values), values[0]
                )
            else:
                # Conflict! priority → completeness → recency tiebreaks
                fields_with_conflicts += 1
                best, rule = _resolve_conflict(
                    non_null_values, field, origin_priorities, conflict_policy, field_reliability
                )
                unified[field] = best[0][field]

                conflict_record: dict[str, Any] = {
                    "field": field,
                    "values": [
                        {"origin": orig, "value": rec[field]} for rec, orig in non_null_values
                    ],
                    "selected_origin": best[1],
                    "selected_value": best[0][field],
                    "winning_rule": rule,
                }
                if rule in ("numeric_max", "numeric_min"):
                    # P18-5: still resolved above, but two sources disagreeing
                    # on a number is a data-quality alert, not just a tiebreak.
                    nums = [
                        v
                        for v in (_numeric_value(r[field]) for r, _ in non_null_values)
                        if v is not None and math.isfinite(v)
                    ]
                    spread = max(nums) - min(nums) if nums else 0.0
                    if spread > 0:  # one parseable value is not a disagreement
                        peak = max(abs(v) for v in nums)
                        conflict_record["numeric_disagreement"] = {
                            "min": min(nums),
                            "max": max(nums),
                            "spread": spread,
                            "relative_spread": spread / peak,
                        }
                if rule == "measured_reliability" and field_reliability:
                    # The actual evidence, not just the rule name -- what
                    # makes "name taken from origin_1" into "name taken
                    # from origin_1 (98% complete vs 41%)" at the gate.
                    conflict_record["reliability_scores"] = {
                        orig: field_reliability.get(orig, {}).get(field, 0.0)
                        for _, orig in non_null_values
                    }
                conflicts.append(conflict_record)
                logger.debug(
                    "Field '%s': CONFLICT! %d values, selected %s from %s (rule=%s)",
                    field,
                    len(values),
                    best[0][field],
                    best[1],
                    rule,
                )

    # ── FIX-39/40/41 instantiation (additive; winner stays as above) ───
    multivalue: dict[str, list[dict[str, Any]]] = {}
    aggregate_provenance: dict[str, list[dict[str, Any]]] = {}
    aggregate_truncated: dict[str, dict[str, Any]] = {}
    for field_name, origin_values in all_fields.items():
        kind = _declared_class(field_name, field_cardinality, conflict_policy)
        if kind == "multi":
            entries = _multivalue_entries(field_name, origin_values)
            if entries:
                multivalue[field_name] = entries
        elif kind == "union":
            union_text, provenance, truncation = _union_value(
                field_name, origin_values, (aggregate_limits or {}).get(field_name)
            )
            if union_text:
                unified[field_name] = union_text
                aggregate_provenance[field_name] = provenance
                if truncation:
                    aggregate_truncated[field_name] = truncation
                    logger.warning(
                        "Union of '%s' truncated at cap %s: %d segment(s) dropped "
                        "(named, and they remain in field history).",
                        field_name,
                        truncation["cap"],
                        truncation["dropped_segments"],
                    )
    if multivalue:
        unified["_multivalue"] = multivalue
    if aggregate_provenance:
        unified["_aggregate_provenance"] = aggregate_provenance
    if aggregate_truncated:
        unified["_aggregate_truncated"] = aggregate_truncated

    if hierarchy:
        plan = _hierarchy_plan(cluster_id, records, hierarchy, origin_priorities)
        if plan and "branches" in plan:
            unified["_hierarchy"] = {
                "root": cluster_id,
                "parent_column": hierarchy.get("parent_column"),
                "branches": plan["branches"],
            }
        elif plan and "candidate_no_home" in plan:
            counts = plan["candidate_no_home"]
            flag = (
                "hierarchy candidate collapsed (no parent link home): "
                f"{counts['members']} members, {counts['distinct_locations']} distinct locations"
            )
            unified.setdefault("_data_quality_flags", []).append(flag)
            logger.warning(
                "Cluster %s: %s — kept as one entity; add a profile parent_link to split.",
                cluster_id,
                flag,
            )

    # Preserve cluster-level metadata
    unified["_cluster_id"] = cluster_id
    unified["_source_count"] = len(sources)

    logger.debug(
        "EXIT unify_entity_group_impl: cluster_id=%s, unified_fields=%d, conflicts=%d, null_filled=%d, sources=%d",
        cluster_id,
        len(unified),
        len(conflicts),
        len(null_filled),
        len(sources),
    )
    return {
        "cluster_id": cluster_id,
        "unified_record": unified,
        "conflicts": conflicts,
        "null_filled_fields": null_filled,
        "source_count": len(sources),
    }


async def unify_entity_group_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """MCP tool handler entry point."""
    logger.debug("ENTER unify_entity_group_handler: arguments_keys=%s", list(arguments.keys()))
    return await unify_entity_group_impl(**arguments)
