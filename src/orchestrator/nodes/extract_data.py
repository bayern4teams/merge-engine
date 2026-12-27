"""
extract_data node: Extracts data for all entities in dependency order.

Parses the dependency tree and target schemas to determine which tables
from which origins contain the target entity, then calls extract_data
in batches until all rows are fetched.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any

from src.mcp_server.connectors.clickhouse import ClickHouseConnector
from src.mcp_server.tools.extract_data import extract_data_impl
from src.mcp_server.tools.load_data import _get_destination_connector
from src.orchestrator.spool import RunSpool, is_handle, make_handle
from src.orchestrator.utils.dependency_sort import find_execution_groups
from src.orchestrator.utils.retry import classify_exception

logger = logging.getLogger("merge-engine.orchestrator.extract_data")

# A scoped merge's linked-entity filter is an IN (...) over every id the
# subject links to (e.g. every person who ever worked at a large company) --
# for a real company this can be tens of thousands of ids. One placeholder
# per id in the query text, repeated on every paginated batch call, is what
# blew past ClickHouse's HTTP field-size limit on a live Boeing run ("HTML
# Form Exception: Field value too long") even though each individual id is
# short. Splitting the id list into several independently-paginated queries
# keeps every request small regardless of how many ids there are.
_MAX_IN_FILTER_VALUES = 500


def _chunked_filters(
    scope_filter: dict[str, Any] | None, chunk_size: int = _MAX_IN_FILTER_VALUES
) -> list[dict[str, Any] | None]:
    """Split a single-condition ``{column: {"op": "in", "value": [...]}}``
    filter into several once its value list is large. Any other filter shape
    (``ilike``, a small ``in``, or ``None``) is returned unchanged as the only
    element — chunking only ever applies to the "many linked ids" case.
    """
    if not scope_filter:
        return [scope_filter]
    ((column, cond),) = scope_filter.items()
    values = cond.get("value")
    if cond.get("op") != "in" or not isinstance(values, list) or len(values) <= chunk_size:
        return [scope_filter]
    return [
        {column: {"op": "in", "value": values[i : i + chunk_size]}}
        for i in range(0, len(values), chunk_size)
    ]


async def _scratch_filter(
    origin_config: dict[str, Any], column: str, values: list[Any]
) -> tuple[dict[str, Any] | None, Any]:
    """Try a ClickHouse scratch-table filter for a large id list (Part 1.5 D.6).

    Returns ``(filter, cleanup)``: ``filter`` is a single
    ``{column: {"op": "in_scratch", ...}}`` covering every value in ONE
    query, replacing what would otherwise be several ``_chunked_filters``
    round-trips. ``cleanup`` is a zero-arg async callable the caller must
    invoke (in a ``finally``, on every path including failure) to drop the
    scratch table.

    Returns ``(None, None)`` — meaning "fall back to ``_chunked_filters``" —
    for any origin type other than ClickHouse, for a list small enough that
    chunking is already cheap, or if scratch-table setup itself fails for
    any reason. This must never be the thing that breaks an extraction.
    """
    if origin_config.get("type") != "clickhouse" or len(values) <= _MAX_IN_FILTER_VALUES:
        return None, None
    try:
        connector = ClickHouseConnector(origin_config.get("connection", {}))
        table_name = await connector.create_id_scratch_table(values)
    except Exception as exc:
        logger.warning(
            "Scratch-table filter setup failed for %s (%s) — falling back to chunked IN filters.",
            origin_config.get("id"),
            exc,
        )
        return None, None

    async def _cleanup() -> None:
        await connector.drop_scratch_table(table_name)
        await connector.close()

    return {column: {"op": "in_scratch", "value": table_name}}, _cleanup


def _handle_count(value: Any) -> int:
    """Row count from either a spool handle or an inline list."""
    if is_handle(value):
        return int(value.get("row_count", 0))
    return len(value or [])


async def extract_data(state: dict[str, Any]) -> dict[str, Any]:
    """Extract data for all entities in dependency order.

    Parameters
    ----------
    state : dict
        MergeState with ``extraction_order``, ``schemas``, ``origins``.

    Returns
    -------
    dict
        Update dict with ``extracted_data`` key.
    """
    logger.debug("ENTER extract_data")
    logger.debug("State keys: %s", list(state.keys()))
    extraction_order = state.get("extraction_order", [])
    schemas = state.get("schemas", {})
    origins = state.get("origins", [])
    destination = state.get("destination", {})
    extraction_config = state.get("extraction_config", {})
    entity_tables: dict[str, Any] = state.get("entity_tables", {}) or {}
    # A fresh run (new profile) or the explicit "Full re-merge" toggle: ignore
    # every tracked watermark and re-read each table in full. This is what makes
    # "delete rows from the destination, then re-merge" actually bring them back
    # — the watermark lives in the destination's tracking table, not the entity
    # tables, so an incremental run would otherwise see nothing new and load 0.
    force_full_extraction: bool = bool(state.get("force_full_extraction"))
    # Only THIS call's own errors (Phase 0 Sec 0.8) - see load_data_node's
    # identical fix for why seeding with the existing history double-counted
    # it through operator.add's reducer.
    errors: list[str] = []
    # FIX-57 A2 G-a: alternate-route union outcomes (extra row keys reached
    # only by dropped-alternate routes, and any route skipped for a missing
    # seed) — reported at the load gate, never silently dropped.
    scoped_union_report: list[str] = []
    extracted_data: dict[str, list[dict]] = dict(state.get("extracted_data", {}))
    extraction_watermarks: dict[str, Any] = dict(state.get("extraction_watermarks", {}))

    # Tables that could not be read in full. Any entry here means the merge
    # would be built on incomplete input, so the run stops at the error gate
    # rather than producing a confident partial answer.
    failed_tables: list[dict[str, Any]] = []
    # Entities with no source table at all. Split explicit-vs-inferred (2026-07-30,
    # remediation #1 in merge-engine-remediation-1-to-6, project memory): a type
    # the user actually asked for and can't be supplied is a real, reportable data
    # gap and must escalate; a type a wildcard rule merely guessed (e.g. "product"
    # for a company-only corpus) should not abort a run over a guess that didn't
    # pan out. explicit_target_entities defaults to target_entities only when the
    # KEY IS ABSENT from state (old profile/model that never set it) -- so old
    # profiles keep today's strict "everything escalates" behaviour. A present-
    # but-EMPTY list is a legitimate, distinct value ("nothing was explicit, it
    # was all wildcard-inferred") and must not be treated the same as "absent" --
    # `state.get(...) or fallback` would wrongly collapse `[]` into the fallback
    # since an empty list is falsy in Python.
    _explicit_raw = state.get("explicit_target_entities")
    explicit_target_entities: set[str] = set(
        _explicit_raw if _explicit_raw is not None else state.get("target_entities", [])
    )
    missing_entities: list[str] = []
    missing_explicit: list[str] = []
    missing_inferred: list[str] = []

    # Rows go to a per-run DuckDB file; state keeps only a handle. Holding
    # them in state meant every checkpoint — one per step, plus one per HITL
    # pause — serialised the entire source data set.
    run_id = str(state.get("run_id") or "unknown")
    spool = RunSpool(run_id)

    default_batch_size = extraction_config.get("default_batch_size", 1000)
    logger.debug("extraction_order: %s", extraction_order)
    logger.debug("default_batch_size: %d", default_batch_size)

    # Origins are read-only: incremental state lives in the destination's
    # merge_engine_extraction_state tracking table, looked up once per table.
    dest_connector = None
    try:
        dest_connector = _get_destination_connector(
            destination if isinstance(destination, dict) else None
        )
    except Exception as exc:
        logger.warning(
            "Could not create destination connector for extraction-state lookup: %s", exc
        )

    # Scoped merge ("everything about Nova"): the plan says how to restrict
    # each table. Two-phase — the subject entity (company) is matched by name
    # first, its ids collected per origin, then dependent entities (person,
    # product) are restricted to those ids. The dependency order guarantees the
    # subject entity is extracted before anything that links to it.
    scope_plan = state.get("scope_plan") or {}
    scope_entities: dict[str, Any] = scope_plan.get("entities") or {}
    merge_scope_active = bool((state.get("merge_scope") or {}).get("active"))
    subject = scope_plan.get("subject", "")
    subject_entity_name = scope_plan.get("subject_entity", "")

    # A scoped merge was requested but the plan produced nothing to restrict
    # extraction to. Silently falling through to an unscoped extraction would
    # read every table in full while reporting the run as the scoped merge
    # the user asked for — the exact "everything about Nova pulls in every
    # company" outcome scoping exists to prevent. Fail loudly instead.
    if merge_scope_active and not scope_entities:
        msg = (
            f"Scoped merge for subject {subject!r} was requested but the scope "
            "plan produced no entities to restrict extraction to. Extracting "
            "every table in full would silently defeat the requested scope, "
            "so the run stops here instead of reading unscoped data."
        )
        logger.error("extract_data failing loudly: %s", msg)
        return {
            "extracted_data": extracted_data,
            "extraction_watermarks": extraction_watermarks,
            "errors": [msg],
            "failure": {
                "node": "extract_data",
                "error": msg,
                "error_class": "DataQualityError",
                "disposition": "escalate",
                "context": {"subject": subject, "subject_entity": subject_entity_name},
            },
            "dropped_inferred_entities": [],
            "interrupt_data": None,
        }

    scope_active = merge_scope_active and bool(scope_entities)
    # Entities the scope plan named but that ended up contributing zero rows
    # purely because every candidate table was scoped out (no subject ids,
    # an empty join-path result, or no plan entry for that table) — distinct
    # from missing_entities (no source table existed anywhere) and from a
    # real extraction failure (tracked in failed_tables). Invisible before
    # this beyond an unexplained "extracted_total: 0".
    scoped_out_entities: list[str] = []
    # Every dependent entity's link_path needs a specific column captured off
    # the subject table's own rows to seed the first hop -- NOT necessarily
    # its primary key. A fan-out (parent->child) first hop's `from_column`
    # (e.g. Company.id -> Experience.companyID) happens to equal the
    # subject's own PK, but a narrow (child->parent) first hop (e.g.
    # Company.locationID -> Location.locationID) needs the subject's
    # `locationID` VALUES, not its `id` values. Collecting only the PK and
    # always treating it as "the" seed set filtered the wrong id space on
    # any narrow first hop -- proven live: a real Company.locationID ->
    # Location.locationID edge produced `Location.locationID IN <Company
    # PKs>`, near-certainly zero rows, reported as a clean scoping outcome
    # rather than the bug it was.
    required_seed_columns: dict[str, set[str]] = {}
    if scope_active:
        # F6b (I-17): the subject's own self-link columns (family closure,
        # see _close_subject_family) are seed inputs too — the ancestor
        # direction starts from the name-pass rows' parent values.
        for _entry in scope_entities.get(subject_entity_name) or []:
            if not isinstance(_entry, dict) or _entry.get("mode") != "match":
                continue
            _oid = _entry.get("origin_id")
            for _link in _entry.get("self_links") or []:
                if not isinstance(_link, dict) or not _oid:
                    continue
                for _key in ("child_column", "parent_column"):
                    _col = _link.get(_key)
                    if _col:
                        required_seed_columns.setdefault(str(_oid), set()).add(str(_col))
        for _ent, _entries in scope_entities.items():
            if _ent == subject_entity_name:
                continue
            for _entry in _entries or []:
                if not isinstance(_entry, dict) or _entry.get("enabled") is False:
                    continue
                if _entry.get("mode") != "link_path":
                    continue
                _paths = [_entry.get("path") or []]
                # FIX-57 A2 G-a: alternate routes seed from THEIR OWN first
                # hop's column — capture those values too or the union
                # silently degrades to the single best route at run time.
                _paths.extend(_entry.get("alt_paths") or [])
                _oid = _entry.get("origin_id")
                for _path in _paths:
                    if not _path:
                        continue
                    _col = (_path[0] or {}).get("from_column")
                    if _col and _oid:
                        required_seed_columns.setdefault(str(_oid), set()).add(str(_col))
    # origin_id -> column -> values collected from the subject table's own
    # rows -- the value set each dependent table's first hop is filtered
    # against. Always includes the PK (harmless superset; some callers still
    # only need it) plus whatever required_seed_columns named.
    subject_seed_values: dict[str, dict[str, list[Any]]] = {}
    if scope_active:
        logger.info(
            "Scoped extraction for subject %r (entity %r).",
            subject,
            subject_entity_name,
        )

    # Group entities that can be extracted in parallel
    dep_tree = {e: state.get("dependency_tree", {}).get(e, []) for e in extraction_order}
    execution_groups = find_execution_groups(dep_tree)
    logger.debug("Execution groups: %d groups", len(execution_groups))

    for group_idx, group in enumerate(execution_groups):
        logger.debug("Processing execution group %d: %s", group_idx, group)
        for entity_type in group:
            logger.info("Extracting entity type: %s", entity_type)

            # Determine which origin tables contain this entity. The
            # LLM-chosen, human-confirmed selection wins; the alias-name
            # heuristic is the fallback when selection produced nothing.
            table_candidates = _candidates_from_selection(entity_type, entity_tables, schemas)
            if not table_candidates:
                table_candidates = _find_entity_tables(entity_type, schemas)
            logger.debug(
                "Found %d table candidates for entity '%s'", len(table_candidates), entity_type
            )
            for tc in table_candidates:
                logger.debug("  Candidate: %s (%s)", tc["table_name"], tc["origin_id"])

            if not table_candidates:
                missing_entities.append(entity_type)
                if entity_type in explicit_target_entities:
                    # The user asked for this entity and no origin can supply
                    # it. Continuing would merge everything *except* what was
                    # asked for, and still report success.
                    msg = f"No tables found for entity '{entity_type}' in any origin."
                    logger.error(msg)
                    errors.append(msg)
                    missing_explicit.append(entity_type)
                else:
                    # A wildcard rule (e.g. "Company Wildcards") inferred this
                    # type; the user never asked for it by name, so a guess
                    # that doesn't pan out is a warning, not a run-stopping gap.
                    msg = f"Inferred entity '{entity_type}' has no source table in any origin -- skipping it, not escalating (not explicitly requested)."
                    logger.warning(msg)
                    missing_inferred.append(entity_type)
                continue

            # A fresh table per entity, so a retry after a failure does not
            # append to the rows the failed attempt already wrote.
            spool.reset_entity(entity_type)
            rows_written = 0
            # Tracked separately from missing_entities (no table existed at
            # all) and failed_tables (a real extraction error): this entity
            # had real candidate tables, none of them errored, but every one
            # was scoped out (no plan entry, no subject ids, or an empty
            # join-path result) -- an entity that quietly contributed zero
            # rows for a reason worth surfacing, not a table that never
            # existed or a batch that genuinely failed.
            is_scoped_dependent = (
                scope_active
                and entity_type in scope_entities
                and entity_type != subject_entity_name
            )
            entity_had_failure = False
            entity_had_scope_skip = False

            for candidate in table_candidates:
                origin_id = candidate["origin_id"]
                table_name = candidate["table_name"]
                columns = [c["name"] for c in candidate.get("columns", [])]
                pk_columns = [c for c in (candidate.get("primary_key") or []) if c]

                if not columns:
                    columns = ["*"]

                origin_config = next((o for o in origins if o.get("id") == origin_id), None)
                if origin_config is None:
                    msg = f"No origin config found for '{origin_id}'; skipping {table_name}."
                    logger.warning(msg)
                    errors.append(msg)
                    continue

                # Scope filter for this (entity, origin, table). A scoped merge
                # extracts ONLY planned tables — a table with no plan entry is
                # skipped rather than read in full, because reading it whole
                # would pull in every other organisation's rows.
                scope_filter = None
                entry: dict[str, Any] | None = None
                if scope_active and entity_type in scope_entities:
                    entry = _scope_entry_for(scope_entities[entity_type], origin_id, table_name)
                    if entry is None:
                        logger.info(
                            "Scoped merge: %s:%s is not in the plan for '%s' — skipping.",
                            origin_id,
                            table_name,
                            entity_type,
                        )
                        entity_had_scope_skip = True
                        continue
                    if entry.get("enabled") is False:
                        # Unchecked at the scope gate (Phase 5.1/5.2) — a
                        # human explicitly excluded this row, most often a
                        # high_fanout path defaulting unchecked. Same skip
                        # path as "not in the plan": this table contributes
                        # nothing, not "read it in full".
                        logger.info(
                            "Scoped merge: %s:%s was unchecked at the scope gate for '%s' — skipping.",
                            origin_id,
                            table_name,
                            entity_type,
                        )
                        entity_had_scope_skip = True
                        continue
                    if entry.get("mode") == "link_path":
                        # N-hop: "people who work at Nova", or deeper chains
                        # like "Nova's people's contact records" -- walk every
                        # hop but the last (the fixpoint approach: each hop's
                        # result becomes the next hop's filter), then restrict
                        # this table to the final key set. A 1-hop path (what
                        # "link" used to be) and a 2-hop path (what "link_via"
                        # used to be) are just short cases of the same walk,
                        # not separate code.
                        path = entry.get("path") or []
                        if not path:
                            logger.warning(
                                "Scoped merge: link_path entry for %s:%s has no path — skipping.",
                                origin_id,
                                table_name,
                            )
                            entity_had_scope_skip = True
                            continue
                        # The value set to seed the walk with is whatever the
                        # FIRST hop's from_column actually is -- the subject's
                        # own PK only when that hop happens to fan out from
                        # it (e.g. Company.id -> Experience.companyID). A
                        # narrow first hop (e.g. Company.locationID ->
                        # Location.locationID) needs Company's locationID
                        # values instead; required_seed_columns (built above,
                        # before extraction) guarantees this column was
                        # captured off the subject table's own rows.
                        seed_col = (path[0] or {}).get("from_column")
                        origin_seeds = subject_seed_values.get(origin_id, {})
                        if not seed_col or seed_col not in origin_seeds:
                            # The join graph verified this hop when the scope
                            # plan was built, so this column should always
                            # have been captured above; landing here means
                            # the subject table's own extraction never ran
                            # for this origin (or found no candidate table at
                            # all) -- fail loudly rather than silently
                            # falling through to a wrong-column filter.
                            msg = (
                                f"Scoped merge: link_path's seed column "
                                f"{seed_col!r} for {origin_id}:{table_name} was "
                                "never captured from the subject table's own "
                                "extraction — cannot resolve this join path."
                            )
                            logger.error(msg)
                            errors.append(msg)
                            entity_had_scope_skip = True
                            continue
                        ids_here = origin_seeds[seed_col]
                        if not ids_here:
                            logger.info(
                                "Scoped merge: no subject ids in %s — %s skipped.",
                                origin_id,
                                table_name,
                            )
                            entity_had_scope_skip = True
                            continue
                        alt_paths = entry.get("alt_paths") or []
                        if alt_paths:
                            final_keys = await _union_link_paths(
                                origin_config,
                                path,
                                [a for a in alt_paths if isinstance(a, list)],
                                origin_seeds,
                                f"{origin_id}:{table_name}",
                                scoped_union_report,
                            )
                        else:
                            final_keys = await _resolve_link_path(origin_config, path, ids_here)
                        if not final_keys:
                            logger.info(
                                "Scoped merge: %d-hop join for %s found no linked %s — %s skipped.",
                                len(path),
                                origin_id,
                                entity_type,
                                table_name,
                            )
                            entity_had_scope_skip = True
                            continue
                        scope_filter = {path[-1]["to_column"]: {"op": "in", "value": final_keys}}
                    else:
                        scope_filter, skip = _scope_filter_for(entry, subject, [])
                        if skip:
                            logger.info(
                                "Scoped merge: no subject ids for %r in origin %s "
                                "— %s contributes nothing.",
                                subject,
                                origin_id,
                                table_name,
                            )
                            entity_had_scope_skip = True
                            continue

                # Origins are read-only: incremental extraction is driven by
                # a watermark column (timestamp or monotonic PK, detected in
                # discover_schema) rather than any per-row marker on the
                # origin. No usable watermark -> full re-extraction every run.
                watermark_column = candidate.get("watermark_column")
                watermark_kind = candidate.get("watermark_kind")
                watermark = None
                tracking_key = f"{origin_id}:{table_name}"
                if force_full_extraction:
                    # Read the whole table, but still record the new high-water
                    # mark below so the NEXT (non-fresh) run can go incremental.
                    logger.info(
                        "Full re-merge: ignoring any tracked watermark for %s.",
                        tracking_key,
                    )
                elif watermark_column and dest_connector is not None:
                    try:
                        tracked_state = dest_connector.get_extraction_state(origin_id, table_name)
                    except Exception as exc:
                        logger.warning(
                            "Could not read extraction state for %s: %s", tracking_key, exc
                        )
                        tracked_state = None
                    last_value = tracked_state.get("last_value") if tracked_state else None
                    if last_value is not None:
                        # The tracking table stores last_value as TEXT; numeric
                        # watermarks must be re-typed or drivers with typed
                        # binds (asyncpg) reject the comparison outright.
                        if watermark_kind == "numeric":
                            try:
                                last_value = int(last_value)
                            except (TypeError, ValueError):
                                with contextlib.suppress(TypeError, ValueError):
                                    last_value = float(last_value)
                        watermark = {
                            "column": watermark_column,
                            "since": last_value,
                            "kind": watermark_kind,
                        }
                    logger.debug(
                        "Watermark for %s: column=%s, kind=%s, since=%s",
                        tracking_key,
                        watermark_column,
                        watermark_kind,
                        last_value,
                    )
                elif not watermark_column:
                    logger.warning(
                        "No usable watermark column for %s:%s (no timestamp or monotonic "
                        "PK found) — extracting the full table every run.",
                        origin_id,
                        table_name,
                    )

                logger.debug(
                    "Extracting from %s:%s (columns=%s, batch_size=%d)",
                    origin_id,
                    table_name,
                    columns[:5],
                    default_batch_size,
                )

                # Extract all batches. A scoped merge's linked-entity filter
                # can be a many-thousand-id IN (...) list (see
                # _chunked_filters); each chunk is paginated independently but
                # total_fetched/batch_num stay cumulative across chunks so the
                # stable-row-key ordinal fallback and failure reporting remain
                # correct for the table as a whole, not just one chunk of it.
                total_fetched = 0
                batch_num = 0
                last_watermark_value = None
                table_failed: str | None = None
                # Where this table's rows start, so a failure part-way can
                # roll them back out of the entity's spooled rows.
                rows_before_table = rows_written

                # Part 1.5 D.6: a large linked-id filter against ClickHouse
                # gets one scratch-table subquery instead of many chunked IN
                # round-trips. scratch_cleanup is called right after the loop
                # below (both the success and the table_failed paths converge
                # there — see the loop's own comments), never left dangling.
                scratch_chunk: dict[str, Any] | None = None
                scratch_cleanup = None
                if scope_filter:
                    ((_sf_col, _sf_cond),) = scope_filter.items()
                    if _sf_cond.get("op") == "in":
                        scratch_chunk, scratch_cleanup = await _scratch_filter(
                            origin_config, _sf_col, list(_sf_cond.get("value") or [])
                        )
                filter_chunks = (
                    [scratch_chunk] if scratch_chunk is not None else _chunked_filters(scope_filter)
                )

                for filter_chunk in filter_chunks:
                    cursor = None
                    while True:
                        batch_num += 1
                        try:
                            logger.debug(
                                "  Batch %d for %s:%s, cursor=%s",
                                batch_num,
                                origin_id,
                                table_name,
                                cursor,
                            )
                            result = await extract_data_impl(
                                origin_config=origin_config,
                                table_name=table_name,
                                columns=columns,
                                batch_size=default_batch_size,
                                cursor=cursor,
                                watermark=watermark,
                                pk_columns=pk_columns,
                                filter=filter_chunk,
                            )

                            batch_rows = result.get("rows", [])
                            total_fetched += len(batch_rows)
                            logger.debug(
                                "  Batch %d returned %d rows, total=%d, next_cursor=%s",
                                batch_num,
                                len(batch_rows),
                                total_fetched,
                                result.get("next_cursor"),
                            )

                            # Tag rows with origin metadata. _origin_id_row must be
                            # stable and unique: resolve/unify use
                            # "{_origin_id}:{_origin_table}:{_origin_id_row}" as the
                            # cross-node record key, and cluster ids are derived
                            # from it — so it must identify the SAME source row on
                            # every run. Prefer the real primary key; the ordinal
                            # fallback only applies to tables that have none, and
                            # is not stable across incremental runs.
                            row_base = total_fetched - len(batch_rows)
                            for row_idx, row in enumerate(batch_rows):
                                row["_origin_id"] = origin_id
                                row["_origin_table"] = table_name
                                row["_origin_id_row"] = _stable_row_key(
                                    row, pk_columns, row_base + row_idx
                                )

                            # Straight to disk. The batch is the only thing this
                            # node ever holds in memory.
                            rows_written += spool.append(entity_type, batch_rows)

                            # Phase 1: collect the subject entity's own column
                            # values so the dependent tables can be restricted
                            # to them. Captures every column any dependent's
                            # link_path first hop actually needs
                            # (required_seed_columns), not just the primary
                            # key -- a narrow first hop's from_column is some
                            # other column on the subject table, not its PK.
                            if scope_active and entity_type == subject_entity_name:
                                seed_cols = set(required_seed_columns.get(origin_id, ()))
                                if pk_columns:
                                    seed_cols.add(pk_columns[0])
                                if seed_cols:
                                    per_col = subject_seed_values.setdefault(origin_id, {})
                                    for col in seed_cols:
                                        per_col.setdefault(col, [])
                                    for row in batch_rows:
                                        for col in seed_cols:
                                            val = row.get(col)
                                            if val is not None:
                                                per_col[col].append(val)

                            # Rows are ordered ascending by the watermark column
                            # when one is pushed down, so the last row of the
                            # last non-empty batch carries the new high-water mark
                            # FOR THIS CHUNK. Chunks are independent id subsets with
                            # no ordering relationship between them, so the overall
                            # high-water mark is the max seen across every chunk.
                            if watermark_column and batch_rows:
                                candidate_wm = batch_rows[-1].get(watermark_column)
                                if last_watermark_value is None:
                                    last_watermark_value = candidate_wm
                                else:
                                    try:
                                        if (
                                            candidate_wm is not None
                                            and candidate_wm > last_watermark_value
                                        ):
                                            last_watermark_value = candidate_wm
                                    except TypeError:
                                        last_watermark_value = candidate_wm

                            cursor = result.get("next_cursor")
                            if cursor is None:
                                break

                        except Exception as exc:
                            # A batch failing part-way through a table used to
                            # `break` and keep whatever had arrived, which then
                            # merged as though the table were complete — a silent,
                            # confident, wrong answer. The partial rows are dropped
                            # and the whole run stops at the error gate instead.
                            classified = classify_exception(exc)
                            table_failed = (
                                f"{origin_id}:{table_name} failed on batch "
                                f"{batch_num} after {total_fetched} row(s): "
                                f"{type(classified).__name__}: {classified}"
                            )
                            logger.error(table_failed, exc_info=True)
                            errors.append(table_failed)
                            break

                    if table_failed:
                        break

                if scratch_cleanup is not None:
                    await scratch_cleanup()

                if table_failed:
                    # Roll the partial rows back out. No watermark is recorded
                    # either, so a later re-run re-reads this table from its
                    # last known-good position rather than skipping the rows
                    # this attempt never managed to read.
                    entity_had_failure = True
                    discarded = spool.truncate_after(entity_type, rows_before_table)
                    rows_written = rows_before_table
                    failed_tables.append(
                        {
                            "entity_type": entity_type,
                            "origin_id": origin_id,
                            "table_name": table_name,
                            "rows_discarded": discarded,
                            "detail": table_failed,
                        }
                    )
                    logger.error(
                        "Discarding %d partially-extracted row(s) from %s:%s — "
                        "a partial table cannot be merged as if it were whole.",
                        discarded,
                        origin_id,
                        table_name,
                    )
                    continue

                if watermark_column and last_watermark_value is not None:
                    extraction_watermarks[tracking_key] = {
                        "origin_id": origin_id,
                        "table_name": table_name,
                        "watermark_column": watermark_column,
                        "watermark_kind": watermark_kind,
                        "last_value": str(last_watermark_value),
                        "rows_extracted": total_fetched,
                    }

                # F6b (I-17, google_v1): family closure along the subject
                # table's graph-VERIFIED self-edges. The name pass above only
                # ever sees family members whose NAME matches the subject;
                # a parent_company_id chain is how the rest of the family —
                # and everything linked to them (the lost audit_log rows) —
                # is reached. A failing closure means the family is NOT
                # complete: treat the table like any partial read (roll
                # back, escalate), never continue on a silently-thin family.
                if (
                    scope_active
                    and entry is not None
                    and entity_type == subject_entity_name
                    and pk_columns
                    and entry.get("self_links")
                ):
                    closure_failed, family_added = await _close_subject_family(
                        origin_config=origin_config,
                        origin_id=origin_id,
                        table_name=table_name,
                        columns=columns,
                        pk_columns=pk_columns,
                        self_links=entry["self_links"],
                        spool=spool,
                        entity_type=entity_type,
                        seed_values=subject_seed_values.setdefault(origin_id, {}),
                        seed_columns=(
                            set(required_seed_columns.get(origin_id, ())) | {pk_columns[0]}
                        ),
                    )
                    if closure_failed:
                        errors.append(closure_failed)
                        entity_had_failure = True
                        discarded = spool.truncate_after(entity_type, rows_before_table)
                        rows_written = rows_before_table
                        failed_tables.append(
                            {
                                "entity_type": entity_type,
                                "origin_id": origin_id,
                                "table_name": table_name,
                                "rows_discarded": discarded,
                                "detail": closure_failed,
                            }
                        )
                        continue
                    rows_written += family_added
                    total_fetched += family_added

                logger.info(
                    "Extracted %d rows from %s:%s for entity '%s'",
                    total_fetched,
                    origin_id,
                    table_name,
                    entity_type,
                )

            if (
                is_scoped_dependent
                and rows_written == 0
                and entity_had_scope_skip
                and not entity_had_failure
            ):
                logger.warning(
                    "Scoped merge: entity '%s' had %d candidate table(s) but the scope "
                    "plan reached none of them — 0 rows is a scoping outcome, not a "
                    "missing table or a failed extraction.",
                    entity_type,
                    len(table_candidates),
                )
                scoped_out_entities.append(entity_type)

            # State gets a handle, not the rows.
            extracted_data[entity_type] = make_handle(run_id, entity_type, rows_written)
            logger.debug("Entity '%s' total rows: %d", entity_type, rows_written)

    logger.debug("Total entities in extracted_data: %d", len(extracted_data))
    for et, handle in extracted_data.items():
        logger.debug("  Entity '%s': %d rows", et, _handle_count(handle))
    logger.debug("Total errors: %d", len(errors))

    # A run built on tables that could not be read in full, or missing an
    # EXPLICITLY requested entity entirely, is not a successful run. Stop and
    # say so. A missing INFERRED entity (a wildcard guess that didn't pan out)
    # is recorded but does not escalate -- see missing_inferred above.
    failure: dict[str, Any] = {}
    if failed_tables or missing_explicit:
        parts: list[str] = []
        if failed_tables:
            parts.append(
                f"{len(failed_tables)} table(s) could not be read completely: "
                + "; ".join(f["detail"] for f in failed_tables)
            )
        if missing_explicit:
            parts.append(
                "no source table could be found for entity(s): " + ", ".join(missing_explicit)
            )
        failure = {
            "node": "extract_data",
            "error": (
                "Extraction is incomplete, so merging now would produce a "
                "partial result reported as a complete one. " + " Also, ".join(parts)
            ),
            "error_class": "DataQualityError",
            "disposition": "escalate",
            "context": {
                "failed_tables": failed_tables,
                "missing_entities": missing_explicit,
                "dropped_inferred_entities": missing_inferred,
                "scoped_out_entities": scoped_out_entities,
                "rows_kept": {e: _handle_count(h) for e, h in extracted_data.items()},
            },
        }
        logger.error("extract_data failing loudly: %s", failure["error"][:400])
    elif missing_inferred:
        logger.warning(
            "extract_data: %d inferred entity type(s) had no source table and "
            "were silently dropped (not explicitly requested): %s",
            len(missing_inferred),
            missing_inferred,
        )

    logger.debug("EXIT extract_data")

    # Only the keys this node actually computes (Phase 0 Sec 0.8) - a key it
    # omits is left untouched by LangGraph's per-key TypedDict state update,
    # not cleared.
    return {
        "extracted_data": extracted_data,
        "extraction_watermarks": extraction_watermarks,
        "errors": errors,
        "failure": failure,
        "dropped_inferred_entities": missing_inferred,
        "scoped_out_entities": scoped_out_entities,
        "scoped_union_report": scoped_union_report,
        "interrupt_data": None,
    }


def _scope_entry_for(
    entries: list[dict[str, Any]], origin_id: str, table_name: str
) -> dict[str, Any] | None:
    """Find the scope-plan entry for a specific (origin, table), or None.

    Matches on the bare table name too, since the plan may name ``companies``
    where discovery reports ``public.companies``.
    """
    bare = str(table_name).split(".")[-1]
    for e in entries or []:
        if str(e.get("origin_id")) != str(origin_id):
            continue
        et = str(e.get("table", ""))
        if et == table_name or et.split(".")[-1] == bare:
            return e
    return None


async def _union_link_paths(
    origin_config: dict[str, Any],
    path: list[dict[str, Any]],
    alt_paths: list[list[dict[str, Any]]],
    seed_values: dict[str, Any],
    label: str,
    report: list[str],
) -> list[Any]:
    """FIX-57 A2 G-a: the closure is the UNION over every verified route.

    Winner-take-all routing (only the best-ranked path executes) silently
    misses rows reachable exclusively via a dropped alternate route — the
    G-a defect. Every alternate route the planner attached is resolved here
    and unioned in; routes whose seed column was never captured are skipped
    LOUDLY (named in the report, never silently dropped), and the count of
    keys only the alternates reached is reported, as the design requires.
    """
    first_col = (path[0] or {}).get("from_column")
    seed: list[Any] = list(seed_values.get(str(first_col), [])) if first_col else []
    base = await _resolve_link_path(origin_config, path, seed)
    union: set[Any] = set(base)
    extra = 0
    for alt in alt_paths:
        if not alt:
            continue
        alt_seed = (alt[0] or {}).get("from_column")
        if not alt_seed or alt_seed not in seed_values:
            msg = (
                f"{label}: alternate route needs seed column {alt_seed!r} "
                "which was never captured — route skipped (loudly)."
            )
            logger.warning("Scoped merge: %s", msg)
            report.append(msg)
            continue
        alt_keys = await _resolve_link_path(origin_config, alt, list(seed_values[alt_seed]))
        new = set(alt_keys) - union
        if new:
            extra += len(new)
            union |= new
    if extra:
        msg = (
            f"{label}: +{extra} row keys reached ONLY by alternate verified "
            "routes (unioned into the scope)."
        )
        logger.info("Scoped merge: %s", msg)
        report.append(msg)
    return sorted(union, key=str)


async def _resolve_link_path(
    origin_config: dict[str, Any],
    path: list[dict[str, Any]],
    subject_ids: list[Any],
) -> list[Any]:
    """Walk an N-hop join path, returning the final entity-side key set.

    The fixpoint approach the plan's Phase 4.4 spec describes (from the
    USPTO subsetting patents): at each hop but the last, the known key set
    filters `hop["to_table"]` on `hop["to_column"]`, and the column the
    FOLLOWING hop will filter on (`path[i+1]["from_column"]`) is projected
    out to become the next known key set. A 1-hop path (what "link" used to
    be) never enters the loop at all — `subject_ids` already IS the value
    set for the single hop's `from_column`, so nothing is queried here and
    the caller filters the entity table directly. A 2-hop path (what
    "link_via" used to be) makes exactly one junction query. Longer chains
    ("people who work at Nova, then their contact records" — 3 hops) are
    simply more iterations of the same loop, not a separate code path.

    The LAST hop is deliberately never queried here: its `to_table` is the
    entity table itself, which the caller extracts separately with its full
    column list, filtered on `path[-1]["to_column"]` against whatever this
    function returns.
    """
    known_values: list[Any] = list(subject_ids)
    for i in range(len(path) - 1):
        hop = path[i]
        filter_col = hop.get("to_column")
        to_table = hop.get("to_table")
        project_col = (path[i + 1] or {}).get("from_column")
        if not (filter_col and to_table and project_col) or not known_values:
            return []
        # A broad scope match can produce many subject ids (e.g. every
        # company matching a common name); chunk here too rather than
        # assume the known-value set is always small. Part 1.5 D.6: for
        # ClickHouse, a large id list gets one scratch-table subquery
        # instead of many chunked round-trips.
        scratch_chunk, scratch_cleanup = await _scratch_filter(
            origin_config, filter_col, list(known_values)
        )
        filter_chunks = (
            [scratch_chunk]
            if scratch_chunk is not None
            else _chunked_filters({filter_col: {"op": "in", "value": list(known_values)}})
        )
        next_values: list[Any] = []
        try:
            for filter_chunk in filter_chunks:
                cursor = None
                while True:
                    result = await extract_data_impl(
                        origin_config=origin_config,
                        table_name=to_table,
                        columns=[project_col],
                        batch_size=2000,
                        cursor=cursor,
                        filter=filter_chunk,
                    )
                    for row in result.get("rows", []):
                        val = row.get(project_col)
                        if val is not None:
                            next_values.append(val)
                    cursor = result.get("next_cursor")
                    if cursor is None:
                        break
        finally:
            if scratch_cleanup is not None:
                await scratch_cleanup()
        known_values = list(dict.fromkeys(next_values))
        if not known_values:
            return []
    return known_values


async def _fetch_in_filtered(
    origin_config: dict[str, Any],
    table_name: str,
    columns: list[str],
    filter_column: str,
    values: set[Any],
    pk_columns: list[str],
) -> list[dict[str, Any]]:
    """Fetch rows WHERE filter_column IN values, chunked like every other
    scoped fetch (a big family is many ids, not one unbounded IN)."""
    rows: list[dict[str, Any]] = []
    for filter_chunk in _chunked_filters({filter_column: {"op": "in", "value": list(values)}}):
        cursor = None
        while True:
            result = await extract_data_impl(
                origin_config=origin_config,
                table_name=table_name,
                columns=columns,
                batch_size=2000,
                cursor=cursor,
                pk_columns=pk_columns,
                filter=filter_chunk,
            )
            rows.extend(result.get("rows", []))
            cursor = result.get("next_cursor")
            if cursor is None:
                break
    return rows


async def _close_subject_family(
    *,
    origin_config: dict[str, Any],
    origin_id: str,
    table_name: str,
    columns: list[str],
    pk_columns: list[str],
    self_links: list[dict[str, Any]],
    spool: Any,
    entity_type: str,
    seed_values: dict[str, list[Any]],
    seed_columns: set[str],
) -> tuple[str | None, int]:
    """Transitive family closure along the subject table's self-edges (F6b).

    The subject name-match pass only reaches family members whose NAME
    matches (google_v1: 2/10 family companies, and the audit_log rows of
    the other 8 were filtered out with them). Both directions close to a
    fixpoint: CHILD rows (self-column IN known pks) and PARENT rows
    (pk IN known self-column values) — so ancestors of a seed, descendants,
    and descendants-of-ancestors (the full family) all arrive. Only rows
    connected through the verified self-edge are ever pulled: an unrelated
    company stays out of scope, exactly as before. Family key values are
    appended to ``seed_values`` so dependent link-paths fire from the WHOLE
    family. Returns ``(error, rows_added)``: any query failure is reported,
    never swallowed into a silently-thin family.
    """
    pk_col = pk_columns[0]
    seed_pks = {v for v in seed_values.get(pk_col, ()) if v is not None}
    pairs = [
        (str(link.get("child_column")), str(link.get("parent_column")))
        for link in self_links or []
        if isinstance(link, dict) and link.get("child_column") and link.get("parent_column")
    ]
    if not seed_pks or not pairs:
        return None, 0
    known = set(seed_pks)
    family: dict[Any, dict[str, Any]] = {}
    child_frontier: set[Any] = set(seed_pks)
    parent_pending: list[set[Any]] = [
        {v for v in seed_values.get(child_col, ()) if v is not None} - known
        for child_col, _parent_col in pairs
    ]
    try:
        while child_frontier or any(parent_pending):
            new_pks: set[Any] = set()
            for i, (child_col, parent_col) in enumerate(pairs):
                if child_frontier:
                    for row in await _fetch_in_filtered(
                        origin_config, table_name, columns, child_col, child_frontier, pk_columns
                    ):
                        pk = row.get(pk_col)
                        if pk is None or pk in known or pk in family:
                            continue
                        family[pk] = row
                        new_pks.add(pk)
                        val = row.get(child_col)
                        if val is not None:
                            parent_pending[i].add(val)
                if parent_pending[i]:
                    queried = set(parent_pending[i])
                    parent_pending[i] = set()  # consumed whether or not a row answers
                    for row in await _fetch_in_filtered(
                        origin_config,
                        table_name,
                        columns,
                        parent_col,
                        queried,
                        pk_columns,
                    ):
                        pk = row.get(pk_col)
                        if pk is None or pk in known or pk in family:
                            continue
                        family[pk] = row
                        new_pks.add(pk)
                        val = row.get(child_col)
                        if val is not None:
                            parent_pending[i].add(val)
            for pending in parent_pending:
                pending -= known
                pending -= set(family)
            known |= new_pks
            child_frontier = new_pks
    except Exception as exc:
        classified = classify_exception(exc)
        return (
            f"{origin_id}:{table_name} subject family closure failed after "
            f"{len(family)} family row(s) found: {type(classified).__name__}: {classified} "
            "— a partial family is a wrong scope, not a thin one",
            0,
        )

    rows_to_add = list(family.values())
    if rows_to_add:
        for offset, row in enumerate(rows_to_add):
            row["_origin_id"] = origin_id
            row["_origin_table"] = table_name.split(".")[-1]
            row["_origin_id_row"] = _stable_row_key(row, pk_columns, offset)
        spool.append(entity_type, rows_to_add)
        for col in seed_columns:
            per_col = seed_values.setdefault(col, [])
            seen_vals = set(per_col)
            for row in rows_to_add:
                val = row.get(col)
                if val is not None and val not in seen_vals:
                    per_col.append(val)
                    seen_vals.add(val)
    logger.info(
        "Scoped merge: subject family closure added %d row(s) to %s:%s (self-links: %s).",
        len(rows_to_add),
        origin_id,
        table_name,
        ", ".join(f"{c}->{p}" for c, p in pairs),
    )
    return None, len(rows_to_add)


def _scope_filter_for(
    entry: dict[str, Any], subject: str, subject_ids: list[Any]
) -> tuple[dict[str, Any] | None, bool]:
    """Turn a `match`-mode scope-plan entry into an extraction filter.

    `link_path` entries (every dependent-entity case, including what used to
    be `link`/`link_via`) are resolved separately via `_resolve_link_path` —
    this only ever handles the subject entity's own `match` filter now.
    Returns ``(filter, skip)``; ``skip`` is always False here since a
    `match` entry always has a subject value to filter on.
    """
    columns = entry.get("columns") or []
    if not columns:
        return None, True
    return {columns[0]: {"op": "ilike", "value": subject}}, False


def _candidates_from_selection(
    entity_type: str,
    entity_tables: dict[str, Any],
    schemas: dict[str, Any],
) -> list[dict[str, Any]]:
    """Turn the confirmed entity->table selection into extraction candidates.

    Looks each selected (origin, table) back up in the discovered schema so
    columns, primary key and watermark column come from the real metadata
    rather than from whatever the selection payload happened to carry.
    """
    selected = entity_tables.get(entity_type) or []
    if not selected:
        return []

    # Index the discovered schema once, by both full and bare table name.
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for origin_id, schema_data in (schemas or {}).items():
        for table in schema_data.get("tables", []):
            name = table.get("name", "")
            full_name = table.get("full_name", name)
            for key in {full_name, name, full_name.split(".")[-1]}:
                if key:
                    index.setdefault((origin_id, key), (table, full_name))

    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in selected:
        origin_id = str(item.get("origin_id") or "")
        table_name = str(item.get("table") or "")
        found = index.get((origin_id, table_name)) or index.get(
            (origin_id, table_name.split(".")[-1])
        )
        if found is None:
            logger.warning(
                "Selected table %s:%s for entity '%s' is not in the discovered "
                "schema — skipping it.",
                origin_id,
                table_name,
                entity_type,
            )
            continue
        table, full_name = found
        if (origin_id, full_name) in seen:
            continue
        seen.add((origin_id, full_name))
        candidates.append(
            {
                "origin_id": origin_id,
                "table_name": full_name,
                "columns": table.get("columns", []),
                "foreign_keys": table.get("foreign_keys", []),
                "primary_key": table.get("primary_key", []),
                "watermark_column": table.get("watermark_column"),
                "watermark_kind": table.get("watermark_kind"),
                "selection_reason": item.get("reason", ""),
                "selection_source": item.get("source", ""),
            }
        )
    return candidates


def _stable_row_key(row: dict[str, Any], pk_columns: list[str], ordinal: int) -> str:
    """Identify a source row the same way on every run.

    Uses the table's primary key when the extracted columns include it (the
    common case), so a row keeps its identity across incremental runs and
    cluster ids stay stable. Falls back to the batch ordinal for tables with
    no primary key — correct within a run, but not across runs; such tables
    also have no watermark, so they are fully re-extracted each time.
    """
    if pk_columns:
        values = [row.get(c) for c in pk_columns]
        if all(v is not None for v in values):
            return "|".join(str(v) for v in values)
    for fallback in ("id", "_id"):
        if row.get(fallback) is not None:
            return str(row[fallback])
    return f"#{ordinal}"


def _find_entity_tables(entity_type: str, schemas: dict[str, Any]) -> list[dict[str, Any]]:
    """Find tables that plausibly contain the given entity type.

    Returns list of {origin_id, table_name, columns, full_name}.
    """
    candidates: list[dict[str, Any]] = []

    for origin_id, schema_data in schemas.items():
        for table in schema_data.get("tables", []):
            table_name = table.get("name", "")
            full_name = table.get("full_name", table_name)

            if _table_matches_entity(table_name, full_name, entity_type):
                candidates.append(
                    {
                        "origin_id": origin_id,
                        "table_name": full_name,
                        "columns": table.get("columns", []),
                        "foreign_keys": table.get("foreign_keys", []),
                        "primary_key": table.get("primary_key", []),
                        "watermark_column": table.get("watermark_column"),
                        "watermark_kind": table.get("watermark_kind"),
                    }
                )

    return candidates


def _table_matches_entity(table_name: str, full_name: str, entity_type: str) -> bool:
    """Does a table name match an entity concept?

    Uses the shared alias groups so canonical singular concepts from the
    LLM ("company", "person") match irregular plurals and synonyms across
    origins ("companies", "organizations", "people", "persons").

    Tables whose full name isn't a known concept (e.g. "person_data",
    "customer_addresses") fall back to per-token matching, so entity-prefixed
    satellite tables are still discovered. Tables that ARE a known concept
    (e.g. "org_founders" -> founder group) never token-match, so they can't
    leak into a different entity ("company") via a shared token ("org").
    """
    from src.orchestrator.utils.entity_aliases import _group_of, concept_matches

    for name in (table_name, full_name):
        if concept_matches(entity_type, name):
            return True

    bare = full_name.lower().split(".")[-1].strip() or table_name.lower().strip()
    if _group_of(bare) is not None:
        return False
    return any(concept_matches(entity_type, token) for token in bare.split("_") if token)
