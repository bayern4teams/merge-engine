"""
map_fields tool implementation.

Maps unified fields to destination columns with a hybrid pipeline:

1. Exact / normalized heuristic matching handles the cheap, confident
   cases (score >= 0.85).
2. Everything the heuristic can't confidently place (weak substring
   matches, aliases, unknowns) goes to the LLM in one call per entity
   type, with sample values and the full destination schema. The LLM
   decides per field: map onto an existing column or skip.
3. On LLM failure (or when disabled via ``llm.field_mapping_enabled``),
   the original heuristic fallback tiers apply — mapping still works,
   just with less semantic insight.

Called both by MCP server dispatch and directly by orchestrator nodes.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any

logger = logging.getLogger("merge-engine.tools.map_fields")


# Heuristic scores >= this are accepted without consulting the LLM.
_HEURISTIC_ACCEPT = 0.85

# Destination columns the merge engine populates itself (the generated
# identity and the provenance list) — never a mapping target. Without this,
# an origin-local surrogate key like the subject's camelCase ``SubjectID``
# heuristically matches `id` via plain substring containment at 0.8 confidence,
# and the low-confidence fallback tier (>=0.5) accepts it: an origin's
# random hex string would land directly in the destination's own primary
# key, bypassing `_transform_records`' `id is None` autogeneration and
# corrupting the upsert key. Found live while verifying Bug A/B.
_RESERVED_DEST_COLUMNS = {"id", "_source_ids"}


# FIX-20 (D-9, issue #7 class 2): id-space separation. Origin ids and
# destination ids live in DIFFERENT spaces — an origin's 16-hex surrogate id
# mapped onto a foreign table's UUID endpoint either aborts the FK cast or,
# on the rare collision, silently links the wrong row. So a destination
# column that LOOKS like an id/UUID endpoint and is NOT an introspected
# foreign key can never be an LLM/heuristic mapping target: the loader's
# FK machinery (_translate_foreign_keys / child-row fk_column) is the only
# writer allowed to put ids into id-shaped columns, and every FK column it
# manages is ANNOTATED (pipeline_managed_link) instead of left to look like
# an ordinary value column. A polymorphic endpoint (relation_ship
# .source_entity_id — id-named, no FK constraint to translate it) is
# exactly what this excludes; a real FK (finance.company_id -> company.id)
# stays mappable BECAUSE the loader can and will rewrite its value.
def _load_id_last_tokens() -> frozenset[str]:
    """The id-family suffix tokens live in config/vocab/id_family_tokens.yaml
    (plan-2.4 law: no hardcoded word lists in this module). A missing or
    broken file warns loudly and yields NO id-family detection — the affected
    columns then map like ordinary values, which the review gate sees, rather
    than silently corrupting anything."""
    import os
    from pathlib import Path

    override = os.environ.get("MERGE_ENGINE_ID_TOKENS")
    path = (
        Path(override)
        if override
        else Path(__file__).resolve().parents[3] / "config/vocab/id_family_tokens.yaml"
    )
    try:
        import yaml  # type: ignore[import-untyped]  # C5: reason=PyYAML ships no type stubs; approved=owner (fix-wave 2026-12), 2026-12-20; review=2027-12-20

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return frozenset(str(t).casefold() for t in raw.get("id_last_tokens") or [])
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "id-family token vocab %s unavailable (%s); id columns will map as ordinary values",
            path,
            exc,
        )
        return frozenset()


_ID_LAST_TOKENS = _load_id_last_tokens()


def _snake_tokens(name: str) -> list[str]:
    import re as _re

    snake = _re.sub(r"(?<!^)(?=[A-Z])", "_", str(name)).lower()
    return [t for t in snake.replace("-", "_").split("_") if t]


def _id_tail_tokens(tokens: list[str]) -> list[str] | None:
    """The identifier suffix within ``tokens``, or None. Camel-splitting
    turns camel subject ids (``...ID``/``...Guid``) into single-letter fragments
    (``company_i_d``), so the check runs over the LAST 1-4 tokens joined —
    joined text, not substrings: ``paid``/``uuidish`` never join to an id
    token, ``i_d`` does."""
    for k in (4, 3, 2, 1):
        if len(tokens) >= k and "".join(tokens[-k:]) in _ID_LAST_TOKENS:
            return tokens[-k:]
    return None


# Concept equivalence (companies == company) lives one layer UP, in
# src.orchestrator.utils.entity_aliases -- this module must not reach up
# there (arch gate: no reverse layer import). The node injects the matcher
# once (FIX-21); without injection the origin-id check degrades gracefully
# to exact token equality, still catching the common exact-name case.
_CONCEPT_MATCHER: Any = None


def configure_concept_matcher(matcher: Callable[[str, str], bool] | None) -> None:
    """Inject ``concept_matches(concept_a, concept_b) -> bool`` (FIX-21)."""
    global _CONCEPT_MATCHER
    _CONCEPT_MATCHER = matcher


def _is_id_family_column(name: str) -> bool:
    """True for ``id``, ``uuid``, ``*_id``, camel ``...ID``/``...Guid`` tails
    — names whose tail names an identifier."""
    return _id_tail_tokens(_snake_tokens(name)) is not None


def _origin_own_id_field(field: str, primary_table: str) -> bool:
    """A source field that is the entity's OWN origin id (camel/hex subject id
    on the company entity). The loader generates the destination identity
    from cluster membership; the origin's own id is provenance (ledger-only,
    ``_source_ids``), never a destination value. Cross-reference ids
    (a foreign-key id pointing at another entity's row) are NOT caught here — they name a DIFFERENT
    concept and are legitimate FK-column feeders rewritten at load."""
    tokens = _snake_tokens(field)
    tail = _id_tail_tokens(tokens)
    if tail is None or len(tokens) <= len(tail):
        return False
    concept = "_".join(tokens[: -len(tail)])
    if _CONCEPT_MATCHER is not None:
        return bool(_CONCEPT_MATCHER(primary_table, concept))
    return concept == "_".join(_snake_tokens(primary_table))


def _enum_labels(col_info: dict[str, Any] | None) -> list[str]:
    return list((col_info or {}).get("enum_values") or [])


def _is_enum_type(col_info: dict[str, Any] | None) -> bool:
    t = str((col_info or {}).get("type", "")).upper()
    return "USER-DEFINED" in t or "ENUM" in t


async def map_fields_impl(
    entity_type: str,
    unified_schema: dict[str, Any],
    destination_schema: dict[str, Any],
    llm_config: dict[str, Any] | None = None,
    family_schemas: list[dict[str, Any]] | None = None,
    connector: Any | None = None,
) -> dict[str, Any]:
    """Map unified fields to destination columns.

    Parameters
    ----------
    entity_type : str
        The entity type being mapped.
    unified_schema : dict
        {field_name: {"type": str, "sample_value": any,
                      "sample_values": [any, ...], ...}, ...}
        Field names and sample values from unified records.
    destination_schema : dict
        {table: str, columns: [{"name": str, "type": str, ...}, ...]}
        The entity's own (primary) destination table.
    llm_config : dict, optional
        LLM configuration. When present (and ``field_mapping_enabled``
        is not False), fields the heuristic can't confidently place are
        decided by the LLM.
    family_schemas : list[dict], optional
        Sibling destination tables (same shape as ``destination_schema``)
        reachable from the primary table via a real FK — e.g. ``finance``
        or ``contact_email`` for a ``company`` entity, from
        ``dest_family.build_family_map``. A source field with no home on
        the primary table but a genuine home on a family table (Company
        ``totalInvestment`` -> ``finance.amount``) is mapped there instead
        of being dropped. Every phase below scores candidates from the
        primary table AND every family table, with the primary table's
        columns inserted first so an exact tie always prefers staying on
        the entity's own table — cross-table is the fallback, not the
        default.
    connector : optional
        B.3.1 (audit §14.2). A live connector exposing
        ``sample_distinct_values(table, column, limit=...)`` (origin
        connectors, or ``PostgreSQLDestinationConnector`` — B.1.3's
        addition). When given, Phase 0 runs Valentine (ADR 0005) over
        already-collected source sample values vs. sampled destination
        values, catching fields Phase 1/2's name-based tiers can't (zero
        name overlap, real value overlap — e.g. ``homepage`` -> ``website``).
        ``None`` (the default) skips Phase 0 entirely — every existing
        caller is unaffected unless it opts in.

    Returns
    -------
    dict
        {
            "entity_type": str,
            "field_mapping": {
                "source_field": {"dest_column": str, "dest_table": str,
                                  "confidence": float}
            },
            "unmapped_fields": [{"field": str, "reason": str}],
            "schema_changes": [{"column": str, "data_type": str, "table": str}],
            "ambiguous_splits": [{"field": str, "reason": str, "candidates": [str]}],
        }
    """
    logger.debug(
        "ENTER map_fields_impl: entity_type=%s, source_fields=%d, dest_columns=%d, family_tables=%d",
        entity_type,
        len(unified_schema),
        len(destination_schema.get("columns", [])),
        len(family_schemas or []),
    )

    source_fields = list(unified_schema.keys())
    primary_table = destination_schema.get("table", entity_type)

    # Candidate destination columns, keyed by (table, column_name) and
    # ordered with the primary table first. Dict insertion order is what
    # makes every `score > best_score` (strict greater-than) comparison
    # below prefer the primary table on a tie, without any extra
    # tie-breaking logic — the first candidate seen at the top score wins.
    #
    # F1 (2026-12-02): the primary table's OWN primary key joins the
    # reserved set however it is named. `_RESERVED_DEST_COLUMNS` only
    # recognizes the literal "id"; a contract naming the cluster-id column
    # `entity_id` (gleif/pagila/diffbot-style DDL) let the substring
    # heuristic score `reg_authority_entity_id` -> `entity_id` at 0.8 ("
    # entity_id" is a substring) and a real run landed the crosswalk-
    # carrying registry key ON the destination's primary key (measured:
    # registration_number NULL in all 7,848 gleif destination rows —
    # .handoff/GLEIF.xw-diag.md item 4). The loader generates that column
    # itself, so no source field may claim it — same rule as "id", read
    # from the live schema instead of a name list.
    _pk = destination_schema.get("primary_key")
    _pk_names = (
        {_pk} if isinstance(_pk, str) else set(_pk or []) if isinstance(_pk, list) else set()
    )

    def _fk_map_of(schema: dict[str, Any]) -> dict[str, str]:
        fks = schema.get("foreign_keys")
        return dict(fks) if isinstance(fks, dict) else {}

    # FIX-20: FK columns are pipeline-managed links (annotated below);
    # id-named NON-FK columns are excluded from the candidate space entirely.
    primary_fks = _fk_map_of(destination_schema)
    excluded_id_endpoints: list[str] = []
    dest_candidates: dict[tuple[str, str], Any] = {}
    for col in destination_schema.get("columns", []):
        name = col.get("name")
        if not name or name in _RESERVED_DEST_COLUMNS or name in _pk_names:
            continue
        col_info = col
        if name in primary_fks:
            col_info = {**col, "pipeline_managed_link": primary_fks[name]}
        elif _is_id_family_column(name):
            excluded_id_endpoints.append(f"{primary_table}.{name}")
            continue
        dest_candidates.setdefault((primary_table, name), col_info)
    for fam in family_schemas or []:
        fam_table = fam.get("table")
        if not fam_table or fam_table == primary_table:
            continue
        fam_fks = _fk_map_of(fam)
        for col in fam.get("columns", []) or []:
            name = col.get("name")
            if not name or name in _RESERVED_DEST_COLUMNS:
                continue
            if name in fam_fks:
                col_info = {**col, "pipeline_managed_link": fam_fks[name]}
            elif _is_id_family_column(name):
                excluded_id_endpoints.append(f"{fam_table}.{name}")
                continue
            else:
                col_info = col
            dest_candidates.setdefault((fam_table, name), col_info)
    if excluded_id_endpoints:
        logger.info(
            "FIX-20 id-space separation: excluded %d id-named destination "
            "endpoint(s) with no FK constraint (no loader can rewrite their "
            "value, so a raw origin id would land in them): %s",
            len(excluded_id_endpoints),
            ", ".join(sorted(excluded_id_endpoints)[:12]),
        )

    # FIX-24 (map-side ghost guard): a column name the family table shares
    # with the PRIMARY table is the parent's own payload shape — a value
    # cross-mapped there copies the parent into a ghost child row
    # (company.summary -> experience.summary materialised a company tagline
    # as a fake job-history row, issue #7 class A). A field belongs on its
    # parent's own column or a family column that is NOT a copy of one.
    primary_col_names = {
        str(c.get("name", "")).lower() for c in destination_schema.get("columns", []) or []
    }

    def _is_ghost_copy(cand_key: tuple[str, str]) -> bool:
        return cand_key[0] != primary_table and str(cand_key[1]).lower() in primary_col_names

    # Name -> first (primary-preferred) candidate key, for the O(1) exact
    # match phase below.
    by_name: dict[str, tuple[str, str]] = {}
    for candidate_key in dest_candidates:
        by_name.setdefault(candidate_key[1], candidate_key)

    logger.debug(
        "Source fields: %d, Destination candidates: %d (primary table: %s)",
        len(source_fields),
        len(dest_candidates),
        primary_table,
    )

    field_mapping: dict[str, dict[str, Any]] = {}
    unmapped_fields: list[dict[str, Any]] = []
    schema_changes: list[dict[str, str]] = []

    # FIX-20 source side: the entity's OWN origin id never enters the
    # candidate space (neither heuristics nor LLM ever see it) — origin ids
    # stay in the ledger (_source_ids provenance), never destination values.
    own_id_fields = {f for f in source_fields if _origin_own_id_field(f, primary_table)}
    for field in sorted(own_id_fields):
        unmapped_fields.append(
            {
                "field": field,
                "confidence": 0.0,
                "suggested_column": None,
                "reason": (
                    f"'{field}' is this entity's own origin id — origin ids are "
                    f"provenance (kept in the load ledger), never destination values."
                ),
            }
        )
    eligible_fields = [f for f in source_fields if f not in own_id_fields]

    # ── Phase 0: Valentine (ADR 0005), behind the existing safety gates ──
    # B.3.1 / audit §14.2: a working, tested schema matcher that was never
    # called from the production mapping path. Runs first (not gated on
    # "undecided" — nothing is decided yet) so a field Phase 1/2's
    # name-based tiers would never even consider (zero name overlap, real
    # value overlap) gets a real chance. Every accept still goes through
    # the SAME `_incompatible_with_column` + `taken` guards Phase 1/2/3
    # already use — Valentine's top pick is a candidate, never a bypass.
    if connector is not None and dest_candidates:
        try:
            valentine_matches = await _run_valentine_phase0(
                unified_schema, dest_candidates, connector
            )
        except Exception as exc:
            logger.warning(
                "Phase 0 (Valentine) failed for entity '%s' (%s); falling through "
                "to the existing heuristic/LLM tiers unchanged.",
                entity_type,
                exc,
            )
            valentine_matches = {}
        valentine_taken: set[tuple[str, str]] = set()
        for field, (v_key, score) in valentine_matches.items():
            if score < _HEURISTIC_ACCEPT or v_key in valentine_taken:
                continue
            if field in own_id_fields:
                continue  # FIX-20: own origin id decided already (unmapped)
            if _is_ghost_copy(v_key):
                logger.info(
                    "FIX-24 ghost guard: refusing Valentine's cross-table "
                    "pick %s.%s for '%s' — the primary table '%s' has a "
                    "column of that name; copying the parent's own payload "
                    "into a sibling row would fabricate a ghost row.",
                    v_key[0],
                    v_key[1],
                    field,
                    primary_table,
                )
                continue
            incompatible, reason = _incompatible_with_column(
                field, dest_candidates.get(v_key), unified_schema
            )
            if incompatible:
                # Refused, not bypassed — falls through to Phase 1/2/3
                # exactly as if Valentine had never proposed it.
                logger.debug(
                    "Phase 0: Valentine's top pick for '%s' (%s.%s) refused: %s",
                    field,
                    v_key[0],
                    v_key[1],
                    reason,
                )
                continue
            entry: dict[str, Any] = {
                "dest_column": v_key[1],
                "dest_table": v_key[0],
                "confidence": score,
                "mapped_by": "valentine",
            }
            _annotate_pipeline_managed(entry, dest_candidates.get(v_key))
            field_mapping[field] = entry
            valentine_taken.add(v_key)
        if valentine_taken:
            logger.info(
                "Phase 0 (Valentine): %d field(s) mapped for entity '%s'",
                len(valentine_taken),
                entity_type,
            )

    # ── Phase 1: Exact name matching ─────────────────────────────────
    logger.debug("Phase 1: Exact name matching")
    exact_matches = 0
    for field in eligible_fields:
        if field in field_mapping:
            # Already decided by Phase 0 — never overwritten.
            continue
        key = by_name.get(field)
        if key is not None:
            if _is_ghost_copy(key):
                continue  # FIX-24 ghost guard
            incompatible, reason = _incompatible_with_column(
                field, dest_candidates[key], unified_schema
            )
            if incompatible:
                _refuse_incompatible(field, reason, unmapped_fields)
                continue
            entry = {"dest_column": key[1], "dest_table": key[0], "confidence": 1.0}
            _annotate_pipeline_managed(entry, dest_candidates[key])
            field_mapping[field] = entry
            exact_matches += 1
    logger.debug("Phase 1 complete: %d exact matches", exact_matches)

    # ── Phase 1b (P4): a field named like a dimension table is that table's text ──
    # Repeated text on a row is a dimension row plus a link, not a value for the
    # column that links to it: the loader materialises one row per distinct text
    # (load_data._materialise_dimensions) and sets the link itself, so the field
    # must land on the dimension table, never on the primary table's own
    # reference column. Name evidence only (a field vs a TABLE name, same tiers as
    # `_heuristic_match`); no column is created. A field any PRIMARY column would
    # take (the tiers below) is never touched.
    # ponytail: a field whose name differs from the table's, or a dimension whose
    # label is not its first usable column, still reaches the tiers below and the
    # mapping gate; without FK information (direct callers) the reference is read
    # off column names (report P4 Ceiling).
    for field in eligible_fields:
        if field in field_mapping or any(
            _heuristic_match(field, k[1]) >= _HEURISTIC_ACCEPT
            for k in dest_candidates
            if k[0] == primary_table
        ):
            continue
        label = _dimension_label(
            field,
            dest_candidates,
            primary_table,
            destination_schema,
            family_schemas,
            field_mapping,
            unified_schema,
        )
        if label is not None:
            field_mapping[field] = {
                "dest_column": label[1],
                "dest_table": label[0],
                "confidence": _heuristic_match(field, label[0]),
                "mapped_by": "dimension",
            }

    # ── Phase 2: Confident heuristic matching (>= _HEURISTIC_ACCEPT) ──
    remaining_fields = [f for f in eligible_fields if f not in field_mapping]
    taken: set[tuple[str, str]] = {
        (m["dest_table"], m["dest_column"]) for m in field_mapping.values()
    }
    heuristic_scores: dict[str, tuple[tuple[str, str] | None, float]] = {}
    # Best match ignoring `taken` — feeds the Phase 3 coalesce check below
    # (a field whose only strong candidate is a column another field
    # already claimed, e.g. `entityName` once `name` is taken).
    heuristic_scores_any: dict[str, tuple[tuple[str, str] | None, float]] = {}

    vocabulary = _destination_vocabulary(dest_candidates)
    heuristic_matches = 0
    for field in remaining_fields:
        best_key: tuple[str, str] | None = None
        best_score = 0.0
        best_key_any: tuple[str, str] | None = None
        best_score_any = 0.0
        for key in dest_candidates:
            if _is_ghost_copy(key):
                continue  # FIX-24 ghost guard
            score = _heuristic_match(field, key[1], vocabulary)
            if score > best_score_any:
                best_score_any = score
                best_key_any = key
            if key in taken:
                continue
            if score > best_score:
                best_score = score
                best_key = key
        heuristic_scores[field] = (best_key, best_score)
        heuristic_scores_any[field] = (best_key_any, best_score_any)
        if best_key and best_score >= _HEURISTIC_ACCEPT:
            incompatible, reason = _incompatible_with_column(
                field, dest_candidates[best_key], unified_schema
            )
            if incompatible:
                _refuse_incompatible(field, reason, unmapped_fields)
                continue
            entry = {
                "dest_column": best_key[1],
                "dest_table": best_key[0],
                "confidence": best_score,
            }
            _annotate_pipeline_managed(entry, dest_candidates[best_key])
            field_mapping[field] = entry
            taken.add(best_key)
            heuristic_matches += 1
    logger.debug("Phase 2 complete: %d confident heuristic matches", heuristic_matches)

    # ── Phase 2b (F1): value evidence — alignment measured on values, not names ──
    # The name tiers (and the English-hint vocabularies everywhere else) cannot
    # cross a language boundary: measured on gleif_norway (s2gleifn,
    # 20261201-1229), the field-mapping LLM timed out twice (llm_decided=0),
    # every Norwegian column fell to the name tiers, and all died "No matching
    # destination column found" — which is what starves the cross-origin
    # comparison projection (.handoff/GLEIF.xw-diag.md: 100% empty cross
    # intersections, xw recall 0/5052). The values already state the alignment:
    # `navn` carries the SAME company-name strings as the exact-mapped
    # `legal_name`. A field whose sampled values agree (case-insensitively, and
    # up to identifier separator formatting — "810 392 312" == "810392312")
    # with an already-mapped field's values lands on that field's destination
    # column (coalesced — load_data._transform_records prefers the non-null
    # source per record). Evidence bar reuses _HEURISTIC_ACCEPT: no new
    # constants; the anchor set is the fields already decided above, so a wrong
    # anchor can propagate but an undecided field can never bootstrap itself.
    value_evidence_mapped = _apply_value_evidence_phase(
        remaining_fields, field_mapping, unified_schema, dest_candidates
    )
    if value_evidence_mapped:
        logger.info(
            "Phase 2b (value evidence): %d field(s) mapped for entity '%s' by "
            "sample-value agreement (no name match, LLM not consulted)",
            value_evidence_mapped,
            entity_type,
        )

    # ── Phase 3: LLM decision for everything the heuristic couldn't place ──
    undecided = [f for f in remaining_fields if f not in field_mapping]
    llm_enabled = bool(llm_config) and llm_config.get("field_mapping_enabled", True)
    llm_decisions: dict[str, dict[str, Any]] | None = None
    if undecided and llm_enabled:
        logger.info(
            "Sending %d undecided fields for entity '%s' to LLM mapping",
            len(undecided),
            entity_type,
        )
        llm_decisions = await _decide_fields_with_llm(
            entity_type=entity_type,
            fields=undecided,
            unified_schema=unified_schema,
            dest_candidates=dest_candidates,
            primary_table=primary_table,
            llm_config=llm_config,
        )
    elif undecided:
        logger.info(
            "LLM field mapping disabled/unavailable; using heuristic tiers for %d fields",
            len(undecided),
        )

    llm_mapped = 0
    for field in undecided:
        decision = (llm_decisions or {}).get(field)
        if decision is not None:
            applied = _apply_llm_decision(
                field,
                decision,
                dest_candidates,
                taken,
                unified_schema,
                field_mapping,
                unmapped_fields,
                primary_table=primary_table,
                primary_col_names=primary_col_names,
            )
            if applied:
                llm_mapped += 1
                continue
            # Invalid decision — fall through to heuristic tiers below
        _apply_heuristic_tier(
            field,
            heuristic_scores.get(field, (None, 0.0)),
            heuristic_scores_any.get(field, (None, 0.0)),
            unified_schema,
            field_mapping,
            unmapped_fields,
            taken,
            dest_candidates,
            vocabulary,
        )

    # Enrich mapping results with origin metadata and coalesced flag
    dest_counts: dict[tuple[str, str], int] = {}
    for entry in field_mapping.values():
        dcol = entry.get("dest_column")
        dtable = entry.get("dest_table")
        if dcol and dtable:
            key = (dtable, dcol)
            dest_counts[key] = dest_counts.get(key, 0) + 1

    for field, entry in field_mapping.items():
        meta = unified_schema.get(field, {})
        if meta.get("origin_id"):
            entry["origin_id"] = meta.get("origin_id")
        if meta.get("table"):
            entry["table"] = meta.get("table")
        if meta.get("source_field"):
            entry["source_field"] = meta.get("source_field")
        dcol = entry.get("dest_column")
        dtable = entry.get("dest_table")
        entry["is_coalesced"] = bool(dcol and dtable and dest_counts.get((dtable, dcol), 0) > 1)

    for item in unmapped_fields:
        field = item.get("field", "")
        meta = unified_schema.get(field, {})
        if meta.get("origin_id"):
            item["origin_id"] = meta.get("origin_id")
        if meta.get("table"):
            item["table"] = meta.get("table")
        if meta.get("source_field"):
            item["source_field"] = meta.get("source_field")

    logger.debug(
        "Phase 3 complete: llm_decided=%d, unmapped=%d, schema_changes=%d",
        llm_mapped,
        len(unmapped_fields),
        len(schema_changes),
    )
    logger.debug(
        "EXIT map_fields_impl: total_mappings=%d, unmapped=%d, schema_changes=%d",
        len(field_mapping),
        len(unmapped_fields),
        len(schema_changes),
    )
    # Ambiguous splits are reported, never guessed (report P1, "Ceiling").
    ambiguous = [
        {
            "field": f,
            "reason": "ambiguous split, left unsplit: " + " or ".join(splits),
            "candidates": splits,
        }
        for f in source_fields
        if f not in field_mapping and (splits := _ambiguous_splits(f, vocabulary))
    ]
    return {
        "entity_type": entity_type,
        "field_mapping": field_mapping,
        "unmapped_fields": unmapped_fields,
        "schema_changes": schema_changes,
        "ambiguous_splits": ambiguous,
    }


def _dimension_label(
    field: str,
    dest_candidates: dict[tuple[str, str], Any],
    primary_table: str,
    destination_schema: dict[str, Any],
    family_schemas: list[dict[str, Any]] | None,
    field_mapping: dict[str, dict[str, Any]],
    unified_schema: dict[str, Any],
) -> tuple[str, str] | None:
    """The (dimension table, label column) a text field belongs on, or None.

    A dimension is a family table the primary REFERENCES and that does not
    reference the primary back (FK information: ``foreign_keys`` on the schemas,
    ``{column: referenced_table}``; without it, a column named after the other table). The label is a
    non-provenance, non-key, non-FK column not already taken, that the samples
    fit; only text samples qualify (numbers are ids/codes, not repeated text).
    """
    info = unified_schema.get(field, {})
    samples = info.get("sample_values") or [info.get("sample_value")]
    if not samples or not all(isinstance(v, str) for v in samples):
        return None
    primary_fks = destination_schema.get("foreign_keys")
    taken = {(m["dest_table"], m["dest_column"]) for m in field_mapping.values()}

    def _named_like(columns: list[dict[str, Any]], table_name: str) -> bool:
        return any(_heuristic_match(str(c.get("name", "")), table_name) > 0 for c in columns)

    for fam in family_schemas or []:
        table = fam.get("table")
        fam_fks = fam.get("foreign_keys")
        if (
            not table
            or table == primary_table
            or _heuristic_match(field, table) < _HEURISTIC_ACCEPT
        ):
            continue
        # primary REFERENCES it / it does not reference the primary back: from FK info when
        # given, else (ponytail) from a column named after the other table.
        if primary_fks is not None:
            if table not in primary_fks.values():
                continue
        elif not _named_like(destination_schema.get("columns", []), table):
            continue
        if fam_fks is not None:
            if primary_table in fam_fks.values():
                continue
        elif _named_like(fam.get("columns", []), primary_table):
            continue
        for key in dest_candidates:
            if (
                key[0] == table
                and not key[1].startswith("_")
                and key[1] not in (fam_fks or {})
                and key[1] != fam.get("primary_key")
                and key not in taken
                and not _incompatible_with_column(field, dest_candidates[key], unified_schema)[0]
            ):
                return key
    return None


def _value_samples(info: dict[str, Any]) -> list[str]:
    """Distinct non-empty sample values of a unified-schema field, as
    casefolded strings (deduplicated, order-stable)."""
    values = info.get("sample_values") or []
    if not values:
        sv = info.get("sample_value")
        values = [sv] if sv is not None else []
    out: list[str] = []
    seen: set[str] = set()
    for v in values:
        if v is None:
            continue
        s = str(v).strip().casefold()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _sample_values_agree(a: str, b: str) -> bool:
    """Do two sampled values name the same thing (F1 Phase 2b agreement).

    Casefolded equality, plus the identifier class: a letter-free atomic
    value agrees with its separator-stripped form ("810 392 312" ==
    "810392312" — measured agreement on 5052/5052 of the gleif truth cross
    pairs). Deliberately the SAME gate as ``_same_value_ignoring_separators``
    in resolve_entities (imported, one concept, one place): free text keeps
    today's fuzzy comparison everywhere else; exact agreement is all this
    phase needs to declare two fields value-equivalent.
    """
    if a == b:
        return True
    from src.mcp_server.tools.resolve_entities import _same_value_ignoring_separators

    return _same_value_ignoring_separators(a, b)


def _apply_value_evidence_phase(
    remaining_fields: list[str],
    field_mapping: dict[str, dict[str, Any]],
    unified_schema: dict[str, Any],
    dest_candidates: dict[tuple[str, str], Any],
) -> int:
    """Map undecided fields onto the destination column of the already-mapped
    field whose sampled values they agree with (Phase 2b, F1). Returns the
    number mapped.

    Anchors are only the fields decided by Phases 0-2 (the snapshot taken
    before this loop — accepted additions never anchor further additions, so
    one wrong anchor cannot chain). Agreement = containment: the fraction of
    the undecided field's distinct samples that match some sample of the
    anchor, accepted at ``_HEURISTIC_ACCEPT``. Containment (not symmetric
    Jaccard) is deliberate: an origin carrying a richer value set than the
    anchor is still the same attribute; a field carrying only a subset
    ("NO") of a genuinely different attribute cannot reach the bar unless
    its WHOLE value set is that attribute's — in which case the samples
    give no evidence against the mapping. The anchor's destination column
    is usually ``taken`` — that is the point: multiple sources per
    destination column is what ``is_coalesced`` + the loader already
    support. The type-compatibility guard runs before every accept, the
    same as every other tier.
    """
    anchors: list[tuple[str, tuple[str, str], list[str]]] = []
    for anchor_field, entry in field_mapping.items():
        table, column = entry.get("dest_table"), entry.get("dest_column")
        if not table or not column:
            continue
        key = (str(table), str(column))
        if key not in dest_candidates:
            continue
        samples = _value_samples(unified_schema.get(anchor_field, {}))
        if len(samples) >= 2:
            anchors.append((anchor_field, key, samples))
    if not anchors:
        logger.warning(
            "Value evidence phase: no anchors — no already-mapped column carries at "
            "least two sample values, so %d undecided field(s) get no value-evidence "
            "attempt (the sampling window carried no values for the destination-side "
            "columns)",
            len([f for f in remaining_fields if f not in field_mapping]),
        )
        return 0

    mapped = 0
    mapped_names: list[str] = []
    for field in remaining_fields:
        if field in field_mapping:
            continue
        samples = _value_samples(unified_schema.get(field, {}))
        if not samples:
            continue
        overlaps = []
        for _anchor_field, key, anchor_samples in anchors:
            hits = sum(
                1 for s in samples if any(_sample_values_agree(s, a) for a in anchor_samples)
            )
            overlaps.append((hits / len(samples), key))
        best_overlap = max((o for o, _k in overlaps), default=0.0)
        if best_overlap < _HEURISTIC_ACCEPT:
            continue
        # The evidence must be UNIQUE: agreement with the best anchor is only
        # evidence when no anchor pointing at a DIFFERENT destination column
        # agrees equally well. Value-identical anchors on different columns
        # (synthetic corpora hand every field the same samples — pinned by
        # the P1 planted-negative fixture) carry no information about WHICH
        # column is right, so this phase abstains and the name tiers + gate
        # decide as before. Ties onto the same column are fine (coalesce).
        winners = {key for overlap, key in overlaps if overlap == best_overlap}
        if len(winners) != 1:
            continue
        best_key = winners.pop()
        incompatible, reason = _incompatible_with_column(
            field, dest_candidates.get(best_key), unified_schema
        )
        if incompatible:
            logger.debug(
                "Phase 2b: value evidence for '%s' -> %s.%s refused: %s",
                field,
                best_key[0],
                best_key[1],
                reason,
            )
            continue
        field_mapping[field] = {
            "dest_column": best_key[1],
            "dest_table": best_key[0],
            "confidence": best_overlap,
            "mapped_by": "value_evidence",
        }
        mapped += 1
        mapped_names.append(field)
    if mapped:
        logger.info(
            "Value evidence mapped %d field(s) by agreement with anchored destination columns: %s",
            mapped,
            ", ".join(mapped_names),
        )
    else:
        logger.warning(
            "Value evidence mapped 0 field(s): no undecided field's samples reached "
            "the acceptance overlap against any anchor (or the best evidence was not "
            "unique to one destination column); name tiers and the mapping gate decide "
            "the rest",
        )
    return mapped


async def _run_valentine_phase0(
    unified_schema: dict[str, Any],
    dest_candidates: dict[tuple[str, str], Any],
    connector: Any,
    limit: int = 200,
) -> dict[str, tuple[tuple[str, str], float]]:
    """Phase 0 (B.3.1): each source field's single best Valentine
    candidate, as ``{field: ((dest_table, dest_column), score)}``.

    The caller (``map_fields_impl``) still runs every accept through
    ``_incompatible_with_column`` + the ``taken`` guard — this only picks
    the candidate, never decides whether it's safe to use.
    """
    source_df, target_df, column_to_key = await _build_valentine_frames(
        unified_schema, dest_candidates, connector, limit
    )
    if source_df.empty or target_df.empty:
        return {}

    from src.mcp_server.tools.schema_matching import run_valentine_candidates

    by_source = run_valentine_candidates(source_df, target_df)
    result: dict[str, tuple[tuple[str, str], float]] = {}
    for field, candidates in by_source.items():
        if not candidates:
            continue
        top = candidates[0]  # run_valentine_candidates sorts descending
        key = column_to_key.get(top["target_column"])
        if key is not None:
            result[field] = (key, float(top["score"]))
    return result


async def _build_valentine_frames(
    unified_schema: dict[str, Any],
    dest_candidates: dict[tuple[str, str], Any],
    connector: Any,
    limit: int,
) -> tuple[Any, Any, dict[str, tuple[str, str]]]:
    """Build Valentine's source/target DataFrames for Phase 0.

    ``source_df``: one column per unified-schema field, from its
    already-collected ``sample_values`` — no new sampling on the source
    side. ``target_df``: one column per destination candidate, sampled via
    ``connector.sample_distinct_values`` — the same bounded-random-sample
    primitive ``join_graph._verify_inclusion`` already uses, never an
    independently invented sampling strategy. Also returns
    ``column_to_key``: Valentine only sees flat column names, so a name
    shared by two destination tables keeps its first (primary-table-
    preferred, per ``dest_candidates``' own insertion order) entry.
    """
    import pandas as pd

    source_data: dict[str, list[Any]] = {}
    for field, info in unified_schema.items():
        values = info.get("sample_values") or []
        if not values:
            sv = info.get("sample_value")
            values = [sv] if sv is not None else []
        if values:
            source_data[field] = values

    target_data: dict[str, list[Any]] = {}
    column_to_key: dict[str, tuple[str, str]] = {}
    for key in dest_candidates:
        table, column = key
        if column in column_to_key:
            continue
        column_to_key[column] = key
        try:
            values = await connector.sample_distinct_values(table, column, limit=limit)
        except Exception as exc:
            logger.debug("Phase 0: target sampling failed for %s.%s: %s", table, column, exc)
            values = []
        if values:
            target_data[column] = values

    if not source_data or not target_data:
        return pd.DataFrame(), pd.DataFrame(), column_to_key

    source_df = pd.DataFrame({k: pd.Series(v) for k, v in source_data.items()})
    target_df = pd.DataFrame({k: pd.Series(v) for k, v in target_data.items()})
    return source_df, target_df, column_to_key


def _annotate_pipeline_managed(entry: dict[str, Any], col_info: dict[str, Any] | None) -> None:
    """FIX-20: a mapping whose target column is an introspected foreign key
    is a PIPELINE-MANAGED link — the loader rewrites its value to the
    referenced row's destination id at load (_translate_foreign_keys), so
    the gate and the run report must see it AS one, not as a plain value
    column the operator believes they are mapping raw data into."""
    if isinstance(col_info, dict) and col_info.get("pipeline_managed_link"):
        entry["pipeline_managed_link"] = col_info["pipeline_managed_link"]


def _enum_domain_check(samples: list[Any], col_info: dict[str, Any] | None) -> tuple[bool, str]:
    """FIX-21 (G-10, issue #7 class 3): an enum/domain column accepts ONLY
    values inside its declared domain, and a boolean is never inside one
    (ispublic->ownership_type was accepted by a gate that had refused
    isnonprofit on exactly those enum grounds — a self-contradiction).

    Returns (incompatible, reason). When the column is enum-typed but the
    domain could not be introspected (non-Postgres connector, label lookup
    failed), the boolean case is still decidable and refused; the rest
    degrades to the existing type check rather than refusing everything —
    the guard never guesses a domain, and never invents a permissive one.
    """
    if not col_info:
        return False, ""
    labels = _enum_labels(col_info)
    is_enum = _is_enum_type(col_info)
    if not is_enum and not labels:
        return False, ""
    for v in samples:
        if isinstance(v, bool):
            return True, (
                f"{v!r} is a boolean; an enum/domain column has no boolean "
                f"equivalent (its labels are {labels or 'unknown — not introspected'})"
            )
    if labels:
        domain = {str(lbl).casefold() for lbl in labels}
        for v in samples:
            if str(v).casefold() not in domain:
                return True, (
                    f"{v!r} is outside the enum domain {sorted(labels)} — "
                    f"only domain-confirmed values may map onto this column"
                )
    return False, ""


def _incompatible_with_column(
    field: str,
    col_info: dict[str, Any] | None,
    unified_schema: dict[str, Any],
) -> tuple[bool, str]:
    """Would mapping ``field`` onto this destination column crash the load?

    Checked before EVERY existing-column mapping is accepted (exact-name,
    confident-heuristic, low-confidence-heuristic, and LLM "map") — the
    fastest of the three crash classes fixed here (Fix #3) is a single bad
    row aborting the whole atomic load with no warning until then.
    """
    from src.utils.value_coercion import is_compatible

    col_type = str((col_info or {}).get("type", ""))
    info = unified_schema.get(field, {})
    samples = info.get("sample_values") or []
    if not samples and "sample_value" in info:
        samples = [info["sample_value"]]
    samples = [v for v in samples if v is not None]
    # FIX-21 (G-10): enum/domain awareness — checked FIRST, because a
    # USER-DEFINED column type is invisible to the generic coercion check
    # (it passes everything through to "the DB decides") and issue #7
    # class 3 is exactly what the DB then does NOT accept mid-batch.
    enum_bad, enum_reason = _enum_domain_check(samples, col_info)
    if enum_bad:
        return True, enum_reason
    if not col_type:
        return False, ""
    ok, reason = is_compatible(samples, col_type)
    return (not ok), reason


def _refuse_incompatible(
    field: str,
    reason: str,
    unmapped_fields: list[dict[str, Any]],
) -> None:
    """Refuse a mapping whose sample values would crash the load.

    Previously the value was preserved by inventing a ``<field>_raw`` TEXT
    column. The destination schema is a fixed contract, so the field is left
    unmapped and surfaced at the ``human_review_mappings`` gate instead.
    """
    unmapped_fields.append(
        {
            "field": field,
            "confidence": 0.0,
            "suggested_column": None,
            "reason": reason,
        }
    )
    logger.info(
        "Field '%s' incompatible with destination column type; left unmapped (%s)",
        field,
        reason,
    )


def _resolve_candidate_key(
    raw: str,
    dest_candidates: dict[tuple[str, str], Any],
) -> tuple[str, str] | None:
    """Resolve an LLM-returned ``dest_column`` to a ``(table, name)`` key.

    Accepts either a bare column name (resolved against the primary table
    first, since that is the first-inserted match in ``dest_candidates``)
    or a ``table.column`` qualified name for a family-table candidate the
    prompt offered under that exact label.
    """
    raw = raw.strip()
    if not raw:
        return None
    if "." in raw:
        table, _, name = raw.rpartition(".")
        key = (table, name)
        if key in dest_candidates:
            return key
        raw = name  # fall back to bare-name resolution below
    for key in dest_candidates:
        if key[1] == raw:
            return key
    return None


def _apply_llm_decision(
    field: str,
    decision: dict[str, Any],
    dest_candidates: dict[tuple[str, str], Any],
    taken: set[tuple[str, str]],
    unified_schema: dict[str, Any],
    field_mapping: dict[str, dict[str, Any]],
    unmapped_fields: list[dict[str, Any]],
    *,
    primary_table: str = "",
    primary_col_names: set[str] | None = None,
) -> bool:
    """Apply one validated LLM decision. Returns False if invalid."""
    action = decision.get("action")

    def _ghost(cand_key: tuple[str, str]) -> bool:
        # FIX-24 ghost guard (see map_fields_impl's _is_ghost_copy).
        names = primary_col_names
        return (
            names is not None and cand_key[0] != primary_table and str(cand_key[1]).lower() in names
        )

    if action == "map":
        raw = decision.get("dest_column")
        key = _resolve_candidate_key(str(raw), dest_candidates) if raw else None
        if key is None:
            logger.warning(
                "LLM mapped '%s' to nonexistent column '%s'; ignoring",
                field,
                raw,
            )
            return False
        if _ghost(key):
            logger.warning(
                "LLM mapped '%s' -> '%s.%s' but that column name is the "
                "primary table's own column — a cross-table copy of the "
                "parent's payload fabricates ghost child rows (FIX-24); "
                "ignoring the decision.",
                field,
                key[0],
                key[1],
            )
            return False
        incompatible, reason = _incompatible_with_column(
            field, dest_candidates[key], unified_schema
        )
        if incompatible:
            logger.warning(
                "LLM mapped '%s' -> '%s' but the sample values are "
                "incompatible with that column's type (%s); leaving it "
                "unmapped instead of letting the load crash on it.",
                field,
                key[1],
                reason,
            )
            _refuse_incompatible(field, reason, unmapped_fields)
            return True
        entry = {
            "dest_column": key[1],
            "dest_table": key[0],
            "confidence": 0.9,
            "mapped_by": "llm",
        }
        _annotate_pipeline_managed(entry, dest_candidates[key])
        field_mapping[field] = entry
        taken.add(key)
        logger.info("LLM mapped field '%s' -> %s.%s", field, key[0], key[1])
        return True

    if action == "new_column":
        # Phase 0.0 BUG A FIX: destination schema is authoritative.
        # LLM should never propose new columns — log and reject.
        logger.warning(
            "LLM proposed new_column for field '%s' but destination schema is authoritative; "
            "rejecting (this field will fall through to heuristic tiers or be unmapped)",
            field,
        )
        return False

    if action == "skip":
        # Skips still surface at the review gate so a human can override.
        unmapped_fields.append(
            {
                "field": field,
                "confidence": 0.0,
                "suggested_column": None,
                "reason": f"LLM proposed skipping: {decision.get('reason', 'no reason given')}",
            }
        )
        logger.info("LLM proposed skipping field '%s': %s", field, decision.get("reason"))
        return True

    logger.warning("LLM returned unknown action %r for field '%s'", action, field)
    return False


def _apply_heuristic_tier(
    field: str,
    best: tuple[tuple[str, str] | None, float],
    best_any: tuple[tuple[str, str] | None, float],
    unified_schema: dict[str, Any],
    field_mapping: dict[str, dict[str, Any]],
    unmapped_fields: list[dict[str, Any]],
    taken: set[tuple[str, str]],
    dest_candidates: dict[tuple[str, str], Any] | None = None,
    vocabulary: Any = None,
) -> None:
    """Original heuristic fallback tiers for a single field."""
    dest_candidates = dest_candidates or {}
    best_key, best_score = best
    if best_key and best_key in taken:
        best_key, best_score = None, 0.0

    if best_key and best_score >= 0.5:
        incompatible, reason = _incompatible_with_column(
            field, dest_candidates.get(best_key), unified_schema
        )
        if incompatible:
            _refuse_incompatible(field, reason, unmapped_fields)
            return
        entry = {"dest_column": best_key[1], "dest_table": best_key[0], "confidence": best_score}
        _annotate_pipeline_managed(entry, dest_candidates.get(best_key))
        field_mapping[field] = entry
        taken.add(best_key)
        return

    # Coalesce: this field's strongest candidate is a column a different
    # field already claimed (e.g. `entityName` once `name` is taken by a
    # literal `name` field from another origin). Rather than drop it, record
    # it as an additional source for that column — `_transform_records`
    # (load_data.py) already coalesces multiple sources per record,
    # preferring whichever is non-null, so this only needs to stop dropping
    # the mapping here.
    #
    # Gated on `_safe_coalesce_target`, NOT on score alone: `entityName` and
    # `fullName` both score identically well against `name` by plain string
    # similarity (both trivially contain the substring "name"), but they are
    # different concepts — `fullName` means `legal_name` (see the
    # field_mapping prompt's worked example). Coalescing on score alone was
    # tried and reproduced exactly this corruption live: `fullName`'s legal
    # name silently overwrote the correct `name` value. The qualifier
    # allowlist only trusts unambiguous scope-narrowing prefixes.
    any_key, any_score = best_any
    if any_key and any_key in taken and _safe_coalesce_target(field, any_key[1], vocabulary):
        incompatible, reason = _incompatible_with_column(
            field, dest_candidates.get(any_key), unified_schema
        )
        if not incompatible:
            entry = {
                "dest_column": any_key[1],
                "dest_table": any_key[0],
                "confidence": any_score,
                "mapped_by": "coalesce",
            }
            _annotate_pipeline_managed(entry, dest_candidates.get(any_key))
            field_mapping[field] = entry
            return

    if best_score >= 0.3:
        # Low confidence — flag as unmapped for human review
        unmapped_fields.append(
            {
                "field": field,
                "confidence": best_score,
                "suggested_column": best_key[1] if best_key else None,
                "reason": "Low confidence match; requires human review",
            }
        )
    else:
        # No match found — BUG A FIX: destination schema is authoritative.
        # Do not create new columns; mark as unmapped instead.
        unmapped_fields.append(
            {
                "field": field,
                "confidence": 0.0,
                "suggested_column": None,
                "reason": "No matching destination column found; destination schema is authoritative",
            }
        )


# ── LLM decision call ────────────────────────────────────────────────


def _format_source_fields_block(
    fields: list[str],
    unified_schema: dict[str, Any],
) -> str:
    """Format the undecided source fields (with samples) for the prompt."""
    lines: list[str] = []
    for field in fields:
        info = unified_schema.get(field, {})
        samples = info.get("sample_values")
        if not samples:
            sample = info.get("sample_value")
            samples = [sample] if sample is not None else []
        samples_str = ", ".join(json.dumps(s, ensure_ascii=False, default=str) for s in samples[:3])
        lines.append(
            f"- {field} (type: {info.get('type', 'unknown')}; "
            f"sample values: {samples_str or 'none'})"
        )
    return "\n".join(lines)


async def _decide_fields_with_llm(
    entity_type: str,
    fields: list[str],
    unified_schema: dict[str, Any],
    dest_candidates: dict[tuple[str, str], Any],
    primary_table: str,
    llm_config: dict[str, Any],
) -> dict[str, dict[str, Any]] | None:
    """One batched LLM call deciding all undecided fields.

    ``dest_candidates`` carries the primary table's columns plus every
    family table's, already de-duplicated and reserved-column-filtered by
    the caller — the single source of truth, so the prompt never offers a
    column the resolver in ``_apply_llm_decision`` wouldn't recognise.

    Returns {field: decision} or None on failure (caller falls back to
    heuristic tiers — the run never blocks on the LLM).
    """
    from src.llm import PROMPT_TEMPLATES, LLMClient

    try:
        prompts = PROMPT_TEMPLATES.get("field_mapping", {})
        system_prompt = prompts.get("system", "")
        human_template = prompts.get("human", "")
        if not system_prompt or not human_template:
            logger.warning("field_mapping prompts missing; using heuristic tiers")
            return None

        def _col_suffix(col: dict[str, Any] | None) -> str:
            # FIX-21: the LLM must SEE the enum domain (labels) to respect
            # it — a column listed as bare USER-DEFINED invited exactly the
            # ispublic->ownership_type guess the guard now refuses.
            col = col or {}
            suffix = ""
            labels = col.get("enum_values")
            if labels:
                shown = "|".join(str(lbl) for lbl in labels[:20])
                suffix += (
                    f"; allowed values: {shown} (enum domain — values outside it will be refused)"
                )
            if col.get("pipeline_managed_link"):
                suffix += (
                    f"; pipeline-managed link to {col['pipeline_managed_link']} — "
                    "the loader rewrites its value to the linked row's "
                    "destination id, map the ORIGIN id of the linked entity "
                    "here only if that is genuinely the field's meaning"
                )
            return suffix

        dest_table = primary_table
        primary_lines = [
            f"- {name} ({(col or {}).get('type', 'unknown')}){_col_suffix(col)}"
            for (table, name), col in dest_candidates.items()
            if table == primary_table
        ]
        family_by_table: dict[str, list[str]] = {}
        for (table, name), col in dest_candidates.items():
            if table == primary_table:
                continue
            family_by_table.setdefault(table, []).append(
                f"- {table}.{name} ({(col or {}).get('type', 'unknown')}){_col_suffix(col)}"
            )

        dest_cols_str = "\n".join(primary_lines)
        if family_by_table:
            blocks = [dest_cols_str]
            for fam_table, lines in family_by_table.items():
                blocks.append(
                    f"\n### Related table: {fam_table} (only if no column above "
                    f'fits; answer with dest_column="{fam_table}.<column>")'
                )
                blocks.extend(lines)
            dest_cols_str = "\n".join(blocks)

        # One prompt for every undecided field is how a whole mapping
        # phase dies on a slow endpoint (measured: 29 fields in one prompt,
        # two 60 s timeouts, llm_decided=0 — everything lost at once).
        # Batch instead: sqrt(n)-sized batches (size DERIVED from the field
        # count, no new tuning constant; `field_mapping_batch_size` in the
        # run config overrides), each batch answered independently, and at
        # most two failed calls phase-wide — partial decisions survive, a
        # dead endpoint is given up on quickly, and the fallback is LOUD.
        batch = (llm_config or {}).get("field_mapping_batch_size")
        per_call = (
            batch if isinstance(batch, int) and batch > 1 else max(2, math.isqrt(len(fields)))
        )
        chunks = [fields[i : i + per_call] for i in range(0, len(fields), per_call)]
        client = LLMClient(llm_config)
        decisions: dict[str, dict[str, Any]] = {}
        failures = 0
        for chunk in chunks:
            if failures >= 2:
                break
            user_prompt = (
                human_template.replace("{entity_type}", entity_type)
                .replace("{dest_table}", str(dest_table))
                .replace("{destination_schema}", dest_cols_str)
                .replace(
                    "{source_fields_block}", _format_source_fields_block(chunk, unified_schema)
                )
            )
            # Set when a reviewer sent the mappings gate back for rework.
            hint = str((llm_config or {}).get("retry_hint") or "").strip()
            if hint:
                user_prompt = (
                    f"{user_prompt}\n\n--- REVIEWER FEEDBACK ON YOUR PREVIOUS ANSWER ---\n"
                    f"A human reviewed your previous output for this exact task and rejected "
                    f"it for the reason below. Produce a different answer that addresses it "
                    f"directly. Do not repeat the previous answer.\n\nReason: {hint}\n"
                )
            try:
                result = await client.call_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                )
                if not isinstance(result, dict):
                    raise TypeError(f"non-dict result of type {type(result).__name__}")
            except Exception as exc:
                failures += 1
                logger.warning(
                    "LLM field-mapping batch of %d fields for entity '%s' failed (%s); "
                    "%d failed call(s) left before the remaining fields fall back to "
                    "heuristic tiers",
                    len(chunk),
                    entity_type,
                    exc,
                    2 - failures,
                )
                continue
            for field, dec in result.items():
                if field in chunk and isinstance(dec, dict):
                    decisions[field] = dec

        missed = len(fields) - len(decisions)
        if not decisions:
            logger.warning(
                "LLM field-mapping decided 0 of %d fields for entity '%s'; ALL fields "
                "fall back to heuristic tiers (failed LLM calls: %d)",
                len(fields),
                entity_type,
                failures,
            )
            return None
        if failures or missed:
            logger.warning(
                "LLM field-mapping decided %d of %d fields for entity '%s'; %d field(s) "
                "fall back to heuristic tiers (failed LLM calls: %d)",
                len(decisions),
                len(fields),
                entity_type,
                missed,
                failures,
            )
        else:
            logger.info(
                "LLM decided %d/%d undecided fields for entity '%s'",
                len(decisions),
                len(fields),
                entity_type,
            )
        return decisions

    except Exception as exc:
        logger.warning(
            "LLM field-mapping failed (%s); using heuristic tiers for %d fields",
            exc,
            len(fields),
        )
        return None


_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _vocab_splits(token: str, vocabulary: Any) -> list[tuple[str, ...]]:
    """Every fewest-words split of ``token`` into words the vocabulary knows.

    A segment is known when it equals a vocabulary word or, via ``_stem``,
    differs from one only by inflection (``founding`` ~ ``founded``) -- the
    same equivalence ``_token_overlap`` already scores with, so no word or
    suffix list is added here. ``[]`` = no complete split; more than one
    entry = genuinely ambiguous (``barton`` = bar|ton or bart|on).

    ponytail: ceiling (report P1) -- a dictionary split cannot resolve real
    ambiguity (``presspoint`` is not ``press|point`` in every schema), so ties
    are returned for the caller to REPORT, never to pick from.
    ponytail: debt -- a 1-letter vocabulary word (from e.g. ``x_coord``) can
    yield absurd unique splits (``idea`` -> id|e|a). A minimum segment length
    would be a fitted constant; not added. Pay it if such a vocabulary appears.
    """
    if not isinstance(vocabulary, frozenset):
        vocabulary = frozenset(vocabulary)
    return list(_cached_vocab_splits(token, vocabulary))


# Called for every (source field, destination column) pair, so the split of
# one token against one run's vocabulary is computed once. Pure function.
@lru_cache(maxsize=4096)
def _cached_vocab_splits(token: str, vocabulary: frozenset[str]) -> list[tuple[str, ...]]:
    stems = {_stem(w) for w in vocabulary}
    # Iterative right-to-left DP (no recursion, so any token length is safe):
    # best[i] = every fewest-words split of token[i:], [] if none.
    best: list[list[tuple[str, ...]]] = [[] for _ in range(len(token))] + [[()]]
    for i in range(len(token) - 1, -1, -1):
        found = [
            (token[i:j], *rest)
            for j in range(i + 1, len(token) + 1)
            if best[j] and _stem(token[i:j]) in stems
            for rest in best[j]
        ]
        fewest = min(map(len, found), default=0)
        best[i] = [f for f in found if len(f) == fewest]
    return best[0]


def _tokenize_field(name: str, vocabulary: Any = None) -> list[str]:
    """Split a field name into lowercase words, camelCase included.

    ``foundingDate`` -> ``["founding", "date"]``, so it can be compared with
    the destination's ``founded_date``. Raw string comparison could not see
    those as the same concept, which is how origin1's camelCase names ended
    up unmapped.

    ``vocabulary`` (words observed in the destination schema at runtime)
    additionally splits a no-delimiter word -- ``postalcode`` ->
    ``["postal", "code"]`` -- when exactly one split exists. Ambiguous or
    impossible splits leave the word whole. Without it, behaviour is unchanged.
    """
    spaced = _CAMEL_BOUNDARY_RE.sub("_", name)
    tokens = [t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t]
    if not vocabulary:
        return tokens
    out: list[str] = []
    for t in tokens:
        splits = _vocab_splits(t, vocabulary)
        out.extend(splits[0] if len(splits) == 1 else (t,))
    return out


def _destination_vocabulary(dest_candidates: dict[tuple[str, str], Any]) -> frozenset[str]:
    """Words of every destination table and column name (finite, runtime)."""
    return frozenset(
        w for table, column in dest_candidates for n in (table, column) for w in _tokenize_field(n)
    )


def _ambiguous_splits(field: str, vocabulary: Any) -> list[str]:
    """``a|b`` renderings of every competing split of ``field``'s words."""
    out: list[str] = []
    for t in _tokenize_field(field) if vocabulary else []:
        splits = _vocab_splits(t, vocabulary)
        if len(splits) > 1:
            out.extend("|".join(sp) for sp in splits)
    return out


def _stem(token: str) -> str:
    """Strip one inflectional ending so ``founded``/``founding`` agree.

    Deliberately not a general prefix match: ``descriptors`` and
    ``description`` share eight leading characters but are different
    concepts, and a prefix rule mapped the former onto the latter.
    """
    if token.endswith("ing") and len(token) > 5:
        return token[:-3]
    if token.endswith("ed") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and not token.endswith("ss") and len(token) > 3:
        return token[:-1]
    return token


def _tokens_equivalent(a: str, b: str) -> bool:
    """Two word-tokens naming the same thing, allowing inflection."""
    return a == b or _stem(a) == _stem(b)


def _token_overlap(source: str, dest: str, vocabulary: Any = None) -> float:
    """Jaccard overlap of two field names' word tokens (0.0-1.0)."""
    st, dt = _tokenize_field(source, vocabulary), _tokenize_field(dest, vocabulary)
    if not st or not dt:
        return 0.0
    matched = [t for t in st if any(_tokens_equivalent(t, u) for u in dt)]
    union = len(st) + len(dt) - len(matched)
    return len(matched) / union if union else 0.0


# Generic qualifier words that only narrow SCOPE, never MEANING, of the
# concept they precede — "entityName" means the same thing as "name", just
# scoped to "this entity" explicitly. Deliberately small and conservative: a
# qualifier that changes meaning ("full", "legal", "short", "display",
# "ceo", "founder") must NOT be here, or `fullName` (which the field_mapping
# prompt already knows means `legal_name`, not `name` — see its worked
# example) would silently coalesce onto an already-correct `name` column
# and overwrite it, instead of needing the LLM/human judgment call it
# actually requires. Found live: exactly this corruption, reproduced
# against a real cross-origin Boeing pair.
_SAFE_COALESCE_QUALIFIERS = frozenset(
    {
        "entity",
        "org",
        "organization",
        "company",
        "business",
        "record",
        "source",
    }
)


def _safe_coalesce_target(field: str, dest_col: str, vocabulary: Any = None) -> bool:
    """True when ``field`` is *only* ``dest_col`` behind one safe qualifier.

    e.g. ``entityName`` -> ``name``. Heuristic string similarity cannot
    distinguish "same concept, scoped" from "different concept that happens
    to share a word" — ``entityName`` and ``fullName`` both score equally
    well against ``name`` by substring/token overlap alone. Only this
    explicit, narrow allowlist is trusted to let a field coalesce onto a
    column another field already claimed; anything else is left unmapped
    for the LLM or a human to resolve.
    """
    field_tokens = _tokenize_field(field, vocabulary)
    dest_tokens = _tokenize_field(dest_col, vocabulary)
    if len(field_tokens) != len(dest_tokens) + 1:
        return False
    # Every field token must either match a destination token, or be the
    # single allowed qualifier — two qualifiers, or a field token that
    # matches nothing at all, both fail closed.
    extra = [t for t in field_tokens if not any(_tokens_equivalent(t, d) for d in dest_tokens)]
    return len(extra) == 1 and extra[0] in _SAFE_COALESCE_QUALIFIERS


_ROLE_QUALIFIER_PREFIXES = frozenset({"ceo", "founder", "cofounder", "owner", "manager", "contact"})


def _has_unsafe_role_prefix(shorter: str, longer: str) -> bool:
    """True when ``longer`` is ``shorter`` prefixed by a role qualifier that
    names a DIFFERENT entity, not a scoped variant of the same one --
    ``ceoName`` and ``founderName`` hold a different person's name than a
    bare ``name`` column would. Checked both ways by the caller since either
    argument may be the longer string."""
    if longer == shorter or not longer.endswith(shorter):
        return False
    prefix = longer[: -len(shorter)].rstrip("_")
    return prefix in _ROLE_QUALIFIER_PREFIXES


def _heuristic_match(source: str, dest: str, vocabulary: Any = None) -> float:
    """Compute a heuristic match score between a source field and dest column.

    Returns 0.0-1.0 confidence score.
    """
    s = source.lower().replace(" ", "_").replace("-", "_")
    d = dest.lower().replace(" ", "_").replace("-", "_")

    if s == d:
        return 1.0
    if (s in d or d in s) and not (_has_unsafe_role_prefix(d, s) or _has_unsafe_role_prefix(s, d)):
        # Live-caught while building P-7's schema_matching.py (BP-B,
        # 2026-08-19; reuses this function): _heuristic_match("ceoName",
        # "name") returned 0.8 here -- an auto-accept under
        # _apply_heuristic_tier's own >= 0.5 bar -- silently contradicting
        # this very function's own worked example a few lines below
        # ("ceoName and founderName ... must NOT be mapped onto it"), which
        # the token_overlap check further down was written to guarantee but
        # never reached, because this substring shortcut returned first.
        return 0.8
    if s.replace("_", "") == d.replace("_", ""):
        return 0.85

    # Word-level comparison, so camelCase source names can reach their
    # snake_case destination column. Deliberately requires a strong overlap:
    # `ceoName` and `founderName` both share the token `name` with the `name`
    # column and must NOT be mapped onto it, so a single shared token
    # (Jaccard 0.5) stays below the bar and is left for the LLM to judge.
    overlap = _token_overlap(source, dest, vocabulary)
    if overlap >= 0.6:
        return 0.5 + 0.35 * overlap
    # Check common aliases
    aliases: dict[str, list[str]] = {
        "first_name": ["fname", "forename", "given_name"],
        "last_name": ["lname", "surname", "family_name"],
        "email": ["e_mail", "e-mail", "email_address"],
        "phone": ["telephone", "tel", "phone_number", "mobile"],
        "birth_date": ["dob", "date_of_birth", "birthday"],
    }
    # Build reverse lookup: variant -> canonical
    variant_to_canonical: dict[str, str] = {}
    for canonical, variants in aliases.items():
        for v in variants:
            variant_to_canonical[v] = canonical
        variant_to_canonical[canonical] = canonical  # canonical maps to itself
    if (
        s in variant_to_canonical
        and d in variant_to_canonical
        and variant_to_canonical[s] == variant_to_canonical[d]
    ):
        return 0.7
    return 0.0


def _map_type_generic(source_type: str) -> str:
    """Map a generic source type to a portable SQL type.

    Output feeds the destination connectors' DDL translators
    (``_pg_ddl_type`` / ``_clickhouse_type_from_string``).
    """
    type_map: dict[str, str] = {
        "STRING": "TEXT",
        "STR": "TEXT",
        "VARCHAR": "TEXT",
        "TEXT": "TEXT",
        "INT": "BIGINT",
        "INTEGER": "INTEGER",
        "BIGINT": "BIGINT",
        "SMALLINT": "INTEGER",
        "FLOAT": "DOUBLE PRECISION",
        "DECIMAL": "DOUBLE PRECISION",
        "REAL": "DOUBLE PRECISION",
        "DOUBLE": "DOUBLE PRECISION",
        "BOOL": "BOOLEAN",
        "BOOLEAN": "BOOLEAN",
        "TIMESTAMP": "TIMESTAMP",
        "TIMESTAMPTZ": "TIMESTAMP",
        "DATETIME": "TIMESTAMP",
        "DATE": "DATE",
        "TIME": "TEXT",
        "JSON": "TEXT",
        "JSONB": "TEXT",
        "UUID": "TEXT",
        "BYTEA": "TEXT",
        "OBJECT": "TEXT",
        "ARRAY": "TEXT",
        "LIST": "TEXT",
        "DICT": "TEXT",
        "NONETYPE": "TEXT",
        "UNKNOWN": "TEXT",
    }
    return type_map.get(source_type.upper(), "TEXT")


async def map_fields_handler(arguments: dict[str, Any]) -> dict[str, Any]:
    """MCP tool handler entry point."""
    logger.debug("ENTER map_fields_handler: arguments_keys=%s", list(arguments.keys()))
    return await map_fields_impl(**arguments)
