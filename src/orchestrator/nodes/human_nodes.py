"""
Human-in-the-loop interrupt nodes for merge-engine.

These nodes pause the graph and collect user feedback via the Gradio UI.
They use LangGraph's interrupt mechanism.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from src.orchestrator.nodes.load_data import (
    pre_load_gate,
    preview_destination_defects,
    preview_destination_tables,
)
from src.orchestrator.nodes.resolve_entities import apply_band_decisions, resolves_band
from src.orchestrator.spool import (
    clusters_for,
    entity_records_by_id,
    store_clusters,
    unified_for,
)
from src.orchestrator.utils.cluster_edits import apply_cluster_decisions

# Imported lazily inside the function that needs it — graph.py imports this
# module, so a module-level import would be circular.

logger = logging.getLogger("merge-engine.orchestrator.human_nodes")


def _build_origin_schemas(schemas: dict[str, Any]) -> dict[str, Any]:
    """Restructure per-origin discovery results into {origin: {table: [cols]}}.

    The ``schemas`` state key holds ``{origin_id: {"tables": [{"name", "columns":
    [{"name", ...}]}]}}`` from the ``discover_schemas`` node. The dependency-gate
    UI needs a table->columns map per origin to power cascading dropdowns for the
    Add-Custom-Dependency-Link form, so we flatten it here.
    """
    out: dict[str, Any] = {}
    for origin_id, schema_data in (schemas or {}).items():
        tables: dict[str, Any] = {}
        for table in (schema_data or {}).get("tables", []) or []:
            tname = (table or {}).get("name", "")
            if not tname:
                continue
            tables[tname] = [c.get("name") for c in (table.get("columns") or []) if c.get("name")]
        if tables:
            out[origin_id] = tables
    return out


def _build_deps_interrupt(state: dict[str, Any]) -> dict[str, Any]:
    """The payload the dependency gate shows. Shared with the workflow
    manager, since interrupt_before means this node's body has not run at
    the pause — see _build_scope_interrupt / build_error_interrupt for the
    same pattern, and Phase 2.1 of the fix-bugs follow-up plan for why this
    one had to be split out: the workflow manager's own copy omitted
    origin_schemas and column_dependencies entirely, so the "Add Custom
    Dependency Link" cascading dropdowns were always empty and the button
    permanently disabled at the live gate."""
    dependency_tree = state.get("dependency_tree", {})
    extraction_order = state.get("extraction_order", [])
    column_dependencies = state.get("column_dependencies", [])

    interrupt_data: dict[str, Any] = {
        "node": "human_review_deps",
        "title": "Review Dependency Tree",
        "data": {
            "dependency_tree": dependency_tree,
            "extraction_order": extraction_order,
            "column_dependencies": column_dependencies,
            "entity_tables": state.get("entity_tables", {}),
            "origin_schemas": _build_origin_schemas(state.get("schemas", {})),
            "table_selection_notes": state.get("table_selection_notes", ""),
            # P4: proposed table roles ({junction: [...], weak: [...]}), read from STATE
            # because this body does not run at the pause (interrupt_before). Shown for
            # confirmation only; nothing downstream acts on them (report P4 Ceiling).
            "table_roles": state.get("table_roles") or {},
            # P7: a cyclic hierarchy is reported here, never silently broken.
            "relationship_cycles": (state.get("relationship_edges") or {}).get("cycles") or [],
            # FIX-57 A2 mode=tables (O-2): dependency parents the run added
            # beyond the user's selection — labeled HERE, at the gate, so a
            # human approves the closure, not a surprise.
            "auto_included": state.get("scope_auto_included") or {},
        },
    }
    warning = state.get("dependency_analysis_warning", "")
    if warning:
        interrupt_data["data"]["warning"] = warning
    return interrupt_data


async def human_review_deps(state: dict[str, Any]) -> dict[str, Any]:
    """Interrupt: Show dependency tree for human review.

    The graph pauses here. The UI renders the tree and collects
    user modifications. On resume, human_feedback contains the
    user's approved/modified dependency tree.
    """
    logger.debug("ENTER human_review_deps")
    logger.debug("State keys: %s", list(state.keys()))
    logger.debug("dependency_tree: %s", state.get("dependency_tree", {}))
    logger.debug("extraction_order: %s", state.get("extraction_order", []))

    interrupt_data = _build_deps_interrupt(state)

    # Check if user has already provided feedback (on resume)
    human_feedback = state.get("human_feedback")
    if human_feedback and "dependency_tree" in human_feedback:
        logger.info("Human approved/modified dependency tree")
        logger.debug("Feedback keys: %s", list(human_feedback.keys()))
        res: dict[str, Any] = {
            "dependency_tree": human_feedback["dependency_tree"],
        }
        if "column_dependencies" in human_feedback:
            res["column_dependencies"] = human_feedback["column_dependencies"]
        return res

    # Interrupt the graph
    logger.debug("Interrupting at human_review_deps checkpoint")
    logger.debug("EXIT human_review_deps (interrupt)")
    return {"interrupt_data": interrupt_data}


async def human_review_scope(state: dict[str, Any]) -> dict[str, Any]:
    """Interrupt: confirm which subject the scoped merge targets, and how.

    Only reached for a scoped merge ("all information about Nova"). Shows the
    subject, the candidate rows the match found (so a human can tell Nova Labs
    from Novatech), and the per-entity join plan that will pull in that
    subject's people and products. On resume the user may replace the plan
    (edit-then-continue) — e.g. after narrowing to one specific company.
    """
    logger.debug("ENTER human_review_scope")
    scope_plan = state.get("scope_plan", {}) or {}

    interrupt_data = _build_scope_interrupt(scope_plan)

    human_feedback = state.get("human_feedback")
    if human_feedback and "scope_plan" in human_feedback:
        logger.info("Human confirmed/edited the merge scope")
        return {
            "scope_plan": human_feedback["scope_plan"],
        }

    logger.debug("Interrupting at human_review_scope checkpoint")
    logger.debug("EXIT human_review_scope (interrupt)")
    return {"interrupt_data": interrupt_data}


def _build_scope_interrupt(scope_plan: dict[str, Any]) -> dict[str, Any]:
    """The payload the scope gate shows. Shared with the workflow manager,
    since interrupt_before means this node's body has not run at the pause."""
    entities = scope_plan.get("entities", {}) or {}
    all_origins = sorted(
        list(
            {
                e.get("origin_id")
                for entries in entities.values()
                for e in entries
                if e.get("origin_id")
            }
        )
    )
    plan_rows: list[dict[str, Any]] = []
    for entity, entries in entities.items():
        covered = {e.get("origin_id") for e in entries if e.get("origin_id")}
        for e in entries:
            # Forward every field the entry actually has (mode, columns,
            # path/hops/confidence for link_path, reason, ...) rather than a
            # hand-picked subset — the edited plan the human sends back on
            # approve (Phase 5.2) is this same shape round-tripped, so
            # dropping a field here would silently lose it on resume.
            # "enabled" defaults True: every row is checked unless a real
            # path.high_fanout (or an explicit human edit) says otherwise.
            row = {**e, "entity_type": entity}
            row.setdefault("enabled", True)
            plan_rows.append(row)
        for oid in all_origins:
            if oid not in covered:
                plan_rows.append(
                    {
                        "entity_type": entity,
                        "origin_id": oid,
                        "table": "—",
                        "mode": "not_found",
                        "columns": [],
                        "reason": f"No matching or linked {entity} table found in {oid}",
                    }
                )
    payload: dict[str, Any] = {
        "node": "human_review_scope",
        "title": "Confirm merge scope",
        "data": {
            "subject": scope_plan.get("subject", ""),
            "subject_entity": scope_plan.get("subject_entity", "company"),
            "candidates": scope_plan.get("candidates", []),
            "plan": plan_rows,
            # FIX-57 A2 G-c: related data that lives in origins the join
            # closure cannot traverse — loud on the gate, never a silent
            # omission from the plan.
            "cross_origin_unreached": scope_plan.get("cross_origin_unreached") or {},
        },
    }
    # F6(a): a heuristic plan that an LLM was supposed to build must not
    # pass the gate silently — the reviewer is told WHY it may be thin
    # (mirrors the deps gate's `warning`, same ban on silent fallbacks).
    fallback = scope_plan.get("llm_fallback")
    if fallback:
        payload["data"]["warning"] = (
            f"Scope-planning LLM did not build this plan ({fallback}). It is "
            "the HEURISTIC fallback — expect missing link-paths and check "
            "every origin before approving."
        )
    return payload


def _auto_match_stats(state: dict[str, Any]) -> dict[str, int]:
    """Aggregate per-entity resolution stats into pipeline-wide counts.

    Shared with the workflow manager (Phase 2.1) — the two independent
    copies were identical in logic but kept as separate functions, which is
    exactly the setup that let the match gate's payload drift in the first
    place (see _build_matches_interrupt below).
    """
    stats = state.get("resolution_stats") or {}
    return {
        "auto_matched_pairs": sum(s.get("auto_matched", 0) for s in stats.values()),
        "auto_excluded_pairs": sum(s.get("auto_excluded", 0) for s in stats.values()),
        "llm_scored_pairs": sum(s.get("llm_scored", 0) for s in stats.values()),
    }


def _cluster_anomaly_rows(
    entity_type: str,
    clusters: list[dict[str, Any]],
    records_by_id: dict[str, dict[str, Any]],
    stats: dict[str, Any],
) -> list[dict[str, Any]]:
    """FIX-08: the anomaly table the matches gate opens with.

    Review must START from anomalies, not scroll to them: every multi-record
    cluster of this entity, largest share first, with the mechanism labels
    that built it (evidence methods + the §C adjudication rules recorded on
    the run) and the flag state from the same label-free quality signals the
    pre-load gate computes. Share uses the pre-load definition —
    ``(size-1) / (clustered-1)`` — so the two gates' numbers agree.

    Display-only: nothing here steers the engine, so it carries no decision
    threshold of its own.
    """
    from src.mcp_server.tools.cluster_quality import quality_signals

    multi = [c for c in clusters or [] if len(c.get("record_ids") or []) > 1]
    if not multi:
        return []
    names = {
        rid: str((records_by_id.get(rid) or {}).get("name") or "") or None
        for rid in (r for c in clusters or [] for r in (c.get("record_ids") or []))
    }
    flagged = set(quality_signals(clusters or [], names).get("flagged_clusters") or [])
    clustered = sum(len(c.get("record_ids") or []) for c in clusters or [])
    adjudications = stats.get("pair_adjudications") or {}
    rows: list[dict[str, Any]] = []
    for cluster in multi:
        record_ids = [str(r) for r in cluster.get("record_ids") or []]
        evidence_pairs = (cluster.get("match_evidence") or {}).get("pairs") or []
        methods = sorted(
            {
                str(p.get("method") or "").strip()
                for p in evidence_pairs
                if str(p.get("method") or "").strip()
            }
        )
        members = set(record_ids)
        rules = sorted(
            {
                str(v.get("rule") or "")
                for k, v in adjudications.items()
                if isinstance(v, dict)
                and v.get("rule")
                and (
                    (isinstance(k, (list, tuple)) and bool(k) and all(m in members for m in k))
                    or (
                        isinstance(k, str)
                        and "|" in k
                        and k.split("|", 1)[0] in members
                        and k.split("|", 1)[1] in members
                    )
                )
            }
        )
        linkages = [
            p.get("confidence")
            for p in evidence_pairs
            if isinstance(p.get("confidence"), (int, float))
        ]
        size = len(record_ids)
        rows.append(
            {
                "entity_type": entity_type,
                "cluster_id": cluster.get("cluster_id", ""),
                "size": size,
                "share": (size - 1) / (clustered - 1) if clustered > 1 else 0.0,
                "avg_linkage": (sum(linkages) / len(linkages)) if linkages else None,
                "mechanisms": methods,
                "adjudication_rules": rules,
                "flagged": str(cluster.get("cluster_id") or "") in flagged,
            }
        )
    rows.sort(key=lambda r: (-r["size"], r["cluster_id"]))
    return rows


def _invalidate_pending_after_splits(
    materialised: dict[str, list[dict[str, Any]]],
    decisions: list[dict[str, Any]],
    resolution_stats: dict[str, Any],
) -> dict[str, Any]:
    """FIX-14: a split makes pending band pairs about the old cluster moot.

    ``resolution_stats[entity]['pending_merge_candidates']`` is the source of
    truth the gate and unify read. When a reviewer splits a cluster, every
    pending pair touching a member of that cluster is either already settled
    (both sides landed in one new partition) or now crosses a boundary the
    reviewer drew — either way it must be invalidated at the source, never
    re-offered. The per-entity count lands on the stats as
    ``pending_invalidated_by_splits`` so the next payload shows the bookkeeping.
    """
    from src.orchestrator.utils.cluster_edits import _KEEP, _SPLIT

    by_cid: dict[str, dict[str, Any]] = {}
    for entry in decisions or []:
        if isinstance(entry, dict) and str(entry.get("cluster_id") or "").strip():
            by_cid[str(entry["cluster_id"]).strip()] = entry
    if not by_cid:
        return resolution_stats or {}

    new_stats: dict[str, Any] = dict(resolution_stats or {})
    for entity_type, clusters in (materialised or {}).items():
        touched: set[str] = set()
        for cluster in clusters or []:
            decision = by_cid.get(str(cluster.get("cluster_id") or "").strip())
            if decision is None:
                continue
            action = str(decision.get("action") or "").strip().lower()
            if action in _SPLIT or action not in _KEEP:
                # unknown actions split too (cluster_edits' non-recoverable-merge rule)
                touched.update(str(r) for r in cluster.get("record_ids") or [])
        stats = new_stats.get(entity_type)
        if not isinstance(stats, dict) or not touched:
            continue
        candidates = stats.get("pending_merge_candidates") or []
        survivors, dropped = [], 0
        for pair in candidates:
            ids = {str(r) for r in pair.get("record_ids") or []}
            if ids & touched:
                dropped += 1
            else:
                survivors.append(pair)
        if dropped:
            new_stats[entity_type] = {
                **stats,
                "pending_merge_candidates": survivors,
                "pending_invalidated_by_splits": (
                    int(stats.get("pending_invalidated_by_splits") or 0) + dropped
                ),
            }
    return new_stats


def _build_matches_interrupt(state: dict[str, Any]) -> dict[str, Any]:
    """The payload the match gate shows. Shared with the workflow manager
    (Phase 2.1 of the fix-bugs follow-up plan) — this node's own body used
    to build only {low_confidence_clusters, total_clustering_decisions},
    while the workflow manager's independent copy additionally computed
    per-record field previews, auto_match_stats, and pending_merge_candidates
    (uncertain-band pairs that were scored but left unmerged, which would
    otherwise be invisible to the reviewer). Since interrupt_before means
    this function's caller's body never runs before the pause, the live gate
    only ever showed the richer workflow-manager version — but a caller that
    resumes without ever hitting the manager's synth path (a direct
    resume_workflow call, as some tests do) would have seen the poorer one.
    One function now, so there is only one payload to drift.
    """
    entity_clusters = state.get("entity_clusters", {})
    low_conf: list[dict[str, Any]] = []
    for entity_type in entity_clusters:
        clusters = clusters_for(state, entity_type)
        # Fetch only the records the gate actually shows, not every
        # extracted row — see the identical comment on the workflow
        # manager's history of this function for why that matters at scale.
        needed = [
            rid
            for cluster in clusters
            if cluster.get("required_human_review", False)
            for rid in cluster.get("record_ids", [])
        ]
        records_by_id = entity_records_by_id(state, entity_type, needed)
        for cluster in clusters:
            if cluster.get("required_human_review", False):
                record_ids = cluster.get("record_ids", [])
                # Surface the actual field values (not just the opaque
                # internal record key) so a human reviewer can tell WHY two
                # records look alike instead of guessing from an id like
                # "origin_1:companies:42".
                records_preview = []
                for rid in record_ids:
                    rec = records_by_id.get(rid, {})
                    fields = {
                        k: v
                        for k, v in rec.items()
                        if not k.startswith("_") and v not in (None, "")
                    }
                    records_preview.append({"record_id": rid, "fields": fields})
                low_conf.append(
                    {
                        "entity_type": entity_type,
                        "cluster_id": cluster.get("cluster_id", ""),
                        "record_ids": record_ids,
                        "records": records_preview,
                        "confidence": cluster.get("match_confidence", 0),
                    }
                )

    # Pairs scored in the uncertain band and therefore NOT merged. They form
    # no cluster, so they would otherwise be invisible — the reviewer would
    # never learn the system had hesitated.
    pending: list[dict[str, Any]] = []
    # D15: the list is capped per entity; the band's size says how many it leaves out.
    shown: dict[str, dict[str, int]] = {}
    for entity_type, stats in (state.get("resolution_stats") or {}).items():
        candidates = stats.get("pending_merge_candidates") or []
        band = ((stats.get("band_summary") or {}).get("predicted_counts") or {}).get("possible")
        if candidates or band:
            listed = len(candidates)
            total = band if isinstance(band, int) and band > listed else listed
            shown[entity_type] = {"listed": listed, "total": total}
        records_by_id = entity_records_by_id(
            state, entity_type, [rid for c in candidates for rid in c.get("record_ids", [])]
        )
        for candidate in candidates:
            preview = []
            for rid in candidate.get("record_ids", []):
                rec = records_by_id.get(rid, {})
                preview.append(
                    {
                        "record_id": rid,
                        "fields": {
                            k: v
                            for k, v in rec.items()
                            if not k.startswith("_") and v not in (None, "")
                        },
                    }
                )
            pending.append(
                {
                    "entity_type": entity_type,
                    "record_ids": candidate.get("record_ids", []),
                    "records": preview,
                    "confidence": candidate.get("confidence", 0),
                }
            )

    # P15: per entity, the thresholds in force, predicted pair counts per band
    # and the score distribution, so the operator commits the band knowingly
    # (feedback "pair_decisions" / "band_thresholds", applied by
    # nodes.resolve_entities.apply_band_decisions).
    band_summary = {
        entity_type: stats["band_summary"]
        for entity_type, stats in (state.get("resolution_stats") or {}).items()
        if stats.get("band_summary")
    }

    # FIX-08: the anomaly table — review starts here, at the clusters most
    # likely wrong (size, share, avg linkage, mechanisms), not at page 10.
    cluster_anomalies: list[dict[str, Any]] = []
    for entity_type in entity_clusters:
        clusters = clusters_for(state, entity_type)
        multi_ids = [
            rid for c in clusters if len(c.get("record_ids") or []) > 1 for rid in c["record_ids"]
        ]
        if not multi_ids:
            continue
        records_by_id = entity_records_by_id(state, entity_type, multi_ids)
        cluster_anomalies.extend(
            _cluster_anomaly_rows(
                entity_type,
                clusters,
                records_by_id,
                (state.get("resolution_stats") or {}).get(entity_type) or {},
            )
        )
    cluster_anomalies.sort(key=lambda r: (-r["size"], r["entity_type"], r["cluster_id"]))

    # FIX-14: pending pairs invalidated by applied cluster splits, at the
    # source of truth — surfaced so the reviewer sees the bookkeeping.
    invalidated_by_splits = {
        entity_type: int(stats["pending_invalidated_by_splits"])
        for entity_type, stats in (state.get("resolution_stats") or {}).items()
        if isinstance(stats, dict) and stats.get("pending_invalidated_by_splits")
    }

    # FIX-36: decision memory bookkeeping (opt-in; default off). Hits are the
    # pairs a previous run's human already answered, applied without asking;
    # misses are the band pairs still pending for THIS gate. The block is
    # present only when memory is enabled, so an off run shows nothing.
    memory_enabled = bool(
        state.get("decision_memory_path") or os.environ.get("MERGE_ENGINE_DECISION_MEMORY")
    )
    decision_memory: dict[str, Any] | None = None
    if memory_enabled:
        hits = sum(
            int((stats or {}).get("decisions_from_memory") or 0)
            for stats in (state.get("resolution_stats") or {}).values()
            if isinstance(stats, dict)
        )
        misses = sum(
            len((stats or {}).get("pending_merge_candidates") or [])
            for stats in (state.get("resolution_stats") or {}).values()
            if isinstance(stats, dict)
        )
        decision_memory = {"enabled": True, "hits": hits, "misses": misses}

    # F4 (I-10): entities whose scores did NOT come from a fitted match
    # model (degenerate fit discarded, or too little data to fit at all).
    # The reviewer of this gate must see that a fallback scored the pairs —
    # silent scoring fallbacks are banned.
    scoring_fallbacks = {
        entity_type: stats["match_model_status"]
        for entity_type, stats in (state.get("resolution_stats") or {}).items()
        if stats.get("match_model_status") not in (None, "fitted")
    }

    listed = sum(v["listed"] for v in shown.values())
    total = sum(v["total"] for v in shown.values())
    return {
        "node": "human_review_matches",
        "title": "Review Entity Matches",
        "data": {
            "low_confidence_clusters": low_conf,
            "total_clustering_decisions": len(low_conf),
            "auto_match_stats": _auto_match_stats(state),
            "pending_merge_candidates": pending,
            "pending_merge_shown": {"per_entity": shown, "listed": listed, "total": total},
            "pending_merge_note": (
                (
                    f"{listed} of {total} pair(s) in the review band are listed here, "
                    "strongest first. "
                    if total > listed
                    else f"{listed} pair(s) "
                )
                + (
                    "looked similar but not similar enough to merge automatically. Merge "
                    "or keep each one apart; any left undecided stay separate when you approve."
                )
            )
            if pending
            else "",
            "band_summary": band_summary,
            "scoring_fallbacks": scoring_fallbacks,
            "cluster_anomalies": cluster_anomalies,
            "pending_invalidated_by_splits": invalidated_by_splits,
            "decision_memory": decision_memory,
        },
    }


async def human_review_matches(state: dict[str, Any]) -> dict[str, Any]:
    """Interrupt: Show low-confidence entity matches for review.

    The UI displays ambiguous clusters side-by-side. User confirms,
    rejects, or splits clusters.
    """
    logger.debug("ENTER human_review_matches")
    logger.debug("State keys: %s", list(state.keys()))

    interrupt_data = _build_matches_interrupt(state)
    logger.debug(
        "Found %d low-confidence clusters", len(interrupt_data["data"]["low_confidence_clusters"])
    )

    human_feedback = state.get("human_feedback")
    if human_feedback and resolves_band(human_feedback):
        update: dict[str, Any] = {}
        if "cluster_decisions" in human_feedback:
            update = await human_review_matches(
                {
                    **state,
                    "human_feedback": {"cluster_decisions": human_feedback["cluster_decisions"]},
                }
            )
        update.update(apply_band_decisions({**state, **update}, human_feedback))
        return update
    if human_feedback and "cluster_decisions" in human_feedback:
        logger.info("Human reviewed entity matches")
        logger.debug("Feedback keys: %s", list(human_feedback.keys()))
        # Clusters live in the spool, so materialise them, apply the
        # user's splits, and write the result back as a handle.
        run_id = str(state.get("run_id") or "unknown")
        materialised = {e: clusters_for(state, e) for e in state.get("entity_clusters", {})}
        rebuilt, stats, split_pairs = apply_cluster_decisions(
            materialised, human_feedback["cluster_decisions"]
        )
        # FIX-14: pairs pending in the review band that touched a split
        # cluster are moot at the source of truth now — invalidate them before
        # anything downstream (gate rebuild, unify, next payload) can re-offer
        # them as merge candidates for members the reviewer just pulled apart.
        resolution_stats = _invalidate_pending_after_splits(
            materialised,
            human_feedback["cluster_decisions"],
            state.get("resolution_stats") or {},
        )
        rebuilt = {
            e: store_clusters(
                run_id,
                e,
                cs,
                needs_review=sum(1 for c in cs if c.get("required_human_review")),
                multi_record=sum(1 for c in cs if len(c.get("record_ids", [])) > 1),
            )
            for e, cs in rebuilt.items()
        }
        logger.info("Cluster decisions applied: %s", stats)
        update = {
            "entity_clusters": rebuilt,
            # Phase 7.2: preserved so a human split is queryable in
            # merge_engine_merge_audit like any other merge decision, instead
            # of the evidence vanishing with the torn-apart cluster. Just the
            # NEW pairs -- human_split_pairs' operator.add reducer appends
            # this to the existing accumulated list.
            "human_split_pairs": split_pairs,
        }
        if resolution_stats != (state.get("resolution_stats") or {}):
            update["resolution_stats"] = resolution_stats
        return update

    logger.debug("Interrupting at human_review_matches checkpoint")
    logger.debug("EXIT human_review_matches (interrupt)")
    return {"interrupt_data": interrupt_data}


def _build_field_provenance(
    state: dict[str, Any],
) -> dict[str, dict[str, list[dict[str, str]]]]:
    """Map each source field to EVERY (origin_id, table) that supplies it.

    ``map_fields_impl`` attaches ``origin_id``/``table``/``source_field`` to a
    mapping row only when the field reached mapping via the discovered-schema
    path. When fields come straight off unified records (no per-field source
    tag), those keys are empty, so the UI's Origin / Source Table columns render
    "—". Backfill here from the discovered schemas restricted to the entity's
    chosen tables, keyed by column name. F1 (the multi-origin mapping issue):
    one column can be supplied by MANY origins (the entire point of an ER engine) — the old
    first-origin-wins scalar made the gate report only one origin's row and
    every sibling origin's identical column read UNMAPPED to the box scorer.
    Returns ``{entity_type: {column_name: [{"origin_id", "table"}, ...]}}``
    in schema-iteration order, de-duplicated on (origin_id, table).
    """
    schemas: dict[str, Any] = state.get("schemas", {}) or {}
    entity_tables: dict[str, Any] = state.get("entity_tables", {}) or {}
    entity_names = set(entity_tables) | set(state.get("field_mappings", {}) or {})
    provenance: dict[str, dict[str, list[dict[str, str]]]] = {}
    for entity in sorted(entity_names):
        chosen = entity_tables.get(entity, [])
        chosen_by_origin: dict[str, set[str]] = {}
        for et in chosen or []:
            oid = str(et.get("origin_id", "")).strip()
            tbl = str(et.get("table", "")).strip()
            if oid and tbl:
                chosen_by_origin.setdefault(oid, set()).add(tbl.lower())
        field_map: dict[str, list[dict[str, str]]] = {}
        for origin_id, schema_data in schemas.items():
            for table in (schema_data or {}).get("tables", []) or []:
                tname = (table or {}).get("name", "")
                full = (table or {}).get("full_name") or tname
                allowed = chosen_by_origin.get(origin_id)
                if (
                    allowed is not None
                    and tname.lower() not in allowed
                    and str(full).lower() not in allowed
                ):
                    continue
                for col in (table.get("columns") or []) or []:
                    cname = (col or {}).get("name", "")
                    if not cname or cname.startswith("_"):
                        continue
                    entry = {"origin_id": origin_id, "table": full or tname}
                    entries = field_map.setdefault(cname, [])
                    if entry not in entries:
                        entries.append(entry)
        provenance[entity] = field_map
    return provenance


def _backfill_mapping_provenance(
    mapping_rows: list[dict[str, Any]],
    provenance: dict[str, dict[str, list[dict[str, str]]]],
) -> None:
    """Fill empty origin_id/table on mapping rows from discovered provenance.

    Skip rows keep the first supplying origin (the display contract predating
    this fix — a skip is a statement about the unified field, and the scorer reads
    absent rows as UNMAPPED). MAPPED rows are fully expanded per supplying
    origin in ``_build_mapping_rows`` and never need this backfill.
    """
    for row in mapping_rows:
        if row.get("origin_id") and row.get("table"):
            continue
        src = (provenance.get(row.get("entity_type", "")) or {}).get(row.get("source_field", ""))
        if src:
            first = src[0]
            if not row.get("origin_id"):
                row["origin_id"] = first["origin_id"]
            if not row.get("table"):
                row["table"] = first["table"]


def _build_mapping_rows(state: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build the complete per-field mapping table, with provenance backfilled.

    Shared with the workflow manager (Phase 2.1 of the fix-bugs follow-up
    plan). The workflow manager used to keep an independent copy of this
    logic that never set ``origin_id``/``table``/``is_coalesced`` at all, so
    the Origin / Source Table columns rendered "—" at the live gate
    regardless of the backfill logic below — that logic ran, but only on
    this function's body, which ``interrupt_before`` means never executes
    before the pause. Emits one row for every field in field_mappings
    (auto-mapped fields included — the reviewer must see everything, not
    just the subset needing attention) plus one skip-row per unmapped field,
    with the richer ``unmapped_fields`` list (confidence/suggested_column/
    reason) that a plain filter over ``mapping_rows`` alone cannot
    reconstruct, since a skip-row never carries those fields itself.
    """
    field_mappings = state.get("field_mappings", {})
    unmapped_fields_by_entity: dict[str, list[dict[str, Any]]] = state.get("unmapped_fields", {})
    provenance = _build_field_provenance(state)

    mapping_rows: list[dict[str, Any]] = []
    for entity_type, mappings in field_mappings.items():
        prov_for_entity = provenance.get(entity_type) or {}
        for source_field, info in mappings.items():
            dest_col = (
                info.get("dest_column", source_field) if isinstance(info, dict) else str(info)
            )
            conf = info.get("confidence", 1.0) if isinstance(info, dict) else 1.0
            oid = info.get("origin_id", "") if isinstance(info, dict) else ""
            tbl = info.get("table", "") if isinstance(info, dict) else ""
            sfield = (
                info.get("source_field", source_field) if isinstance(info, dict) else source_field
            )
            coalesced = info.get("is_coalesced", False) if isinstance(info, dict) else False
            # Phase 6.2: map_fields_impl's widened family search tags a
            # cross-table mapping with its real destination table; a plain
            # same-table mapping has none, so it defaults to the entity's
            # own table -- unchanged behaviour for every mapping before 6.2.
            dtable = info.get("dest_table", entity_type) if isinstance(info, dict) else entity_type

            row = {
                "entity_type": entity_type,
                "source_field": sfield,
                "action": "map",
                "dest_column": dest_col,
                "dest_table": dtable,
                "confidence": conf,
                "origin_id": oid,
                "table": tbl,
                "is_coalesced": coalesced,
            }
            # I-9 (F1): the mapping decision is per UNIFIED field, but the
            # destination column receives that field from EVERY origin that
            # supplies it — one row per (origin, table), not one per column
            # name. The old single row (whose origin tag was first-writer-
            # wins here, last-writer-wins upstream, and therefore arbitrary)
            # made every sibling origin's identical column read UNMAPPED to
            # the box scorer, and the P10 per-entity mapping coverage read
            # 0 on multi-origin entities for the same reason.
            entries = list(prov_for_entity.get(sfield) or prov_for_entity.get(source_field) or [])
            if (
                oid
                and tbl
                and not any(e["origin_id"] == oid and e["table"] == tbl for e in entries)
            ):
                entries.append({"origin_id": oid, "table": tbl})
            if not entries:
                mapping_rows.append(row)
                continue
            for entry in entries:
                expanded = dict(row)
                expanded["origin_id"] = entry["origin_id"]
                expanded["table"] = entry["table"]
                mapping_rows.append(expanded)

    unmapped: list[dict[str, Any]] = []
    for entity_type, fields in unmapped_fields_by_entity.items():
        for field_info in fields:
            sfield = field_info.get("source_field") or field_info.get("field", "")
            oid = field_info.get("origin_id", "")
            tbl = field_info.get("table", "")
            unmapped.append(
                {
                    "entity_type": entity_type,
                    "source_field": sfield,
                    "confidence": field_info.get("confidence"),
                    "suggested_column": field_info.get("suggested_column"),
                    "reason": field_info.get("reason"),
                }
            )
            mapping_rows.append(
                {
                    "entity_type": entity_type,
                    "source_field": sfield,
                    "action": "skip",
                    # Not actually used (action is skip), but shown as a
                    # preview of what the mapper considered before giving up
                    # on it — useful context, not a live value.
                    "dest_column": field_info.get("suggested_column") or "",
                    "confidence": field_info.get("confidence", 0.0),
                    "origin_id": oid,
                    "table": tbl,
                    "is_coalesced": False,
                    # Phase 2.3: carried onto the row itself (not just the
                    # separate unmapped_fields list) so the gate's Reason
                    # column can explain a skip without a second lookup.
                    "reason": field_info.get("reason") or "",
                }
            )

    # Bug #4: mapping rows built from unified records carry no origin_id/table
    # (only the discovered-schema upfront path tags them) — backfill both the
    # mapped rows and the skip rows from the origin schemas so the UI's Origin
    # / Source Table columns stop showing "—".
    _backfill_mapping_provenance(mapping_rows, provenance)

    return mapping_rows, unmapped


async def human_review_mappings(state: dict[str, Any]) -> dict[str, Any]:
    """Interrupt: Show field mappings and schema changes for review."""
    logger.debug("ENTER human_review_mappings")
    logger.debug("State keys: %s", list(state.keys()))
    pending_schema_changes = state.get("pending_schema_changes", [])

    mapping_rows, unmapped = _build_mapping_rows(state)
    logger.debug("Mapping rows: %d, Unmapped fields: %d", len(mapping_rows), len(unmapped))

    interrupt_data = {
        "node": "human_review_mappings",
        "title": "Review Field Mappings",
        "data": {
            "mapping_rows": mapping_rows,
            "unmapped_fields": unmapped,
            "pending_schema_changes": pending_schema_changes,
        },
    }

    human_feedback = state.get("human_feedback")
    if human_feedback and ("mapping_decisions" in human_feedback or "approved" in human_feedback):
        logger.info("Human reviewed field mappings")
        return {
            "pending_schema_changes": human_feedback.get("schema_changes", pending_schema_changes),
        }

    logger.debug("Interrupting at human_review_mappings checkpoint")
    logger.debug("EXIT human_review_mappings (interrupt)")
    return {"interrupt_data": interrupt_data}


async def human_final_approval(state: dict[str, Any]) -> dict[str, Any]:
    """Interrupt: Final summary and approval gate.

    Shows a summary of all work done and awaits explicit user approval
    before proceeding with data loading.
    """
    logger.debug("ENTER human_final_approval")
    logger.debug("State keys: %s", list(state.keys()))
    unified_entities = state.get("unified_entities", {})
    pending_schema_changes = state.get("pending_schema_changes", [])
    errors = state.get("errors", [])

    # Build summary
    summary: dict[str, Any] = {
        "total_entities": len(unified_entities),
        "entity_counts": {},
        "total_conflicts": 0,
        "schema_changes": len(pending_schema_changes),
        "errors": len(errors),
    }

    for entity_type in unified_entities:
        records = unified_for(state, entity_type)
        summary["entity_counts"][entity_type] = len(records)
        for rec in records:
            conflicts = rec.get("_conflicts", rec.get("_conflicts", []))
            if isinstance(conflicts, list):
                summary["total_conflicts"] += len(conflicts)

    logger.debug("Summary: %s", summary)

    interrupt_data = {
        "node": "human_final_approval",
        "title": "Final Approval",
        "data": {
            "summary": summary,
            "pending_schema_changes": pending_schema_changes,
            # P17 (same key as WorkflowManager's payload): tables left empty, no DDL.
            "destination_defects": preview_destination_defects(state),
            # P10 (same key as WorkflowManager's payload): the invariants the load is
            # refused on, with the thresholds this run proposes for the operator to confirm.
            "pre_load_gate": pre_load_gate(
                state, contract_tables=preview_destination_tables(state)
            ),
            # FIX-57 A2 G-a: alternate-route union outcomes (extra row keys
            # reached only by alternates, routes skipped for a missing seed)
            # — the design's "reported missed-row count", on the approval gate.
            "scoped_union_report": list(state.get("scoped_union_report") or []),
        },
    }

    # Only honor feedback addressed to this node — feedback left over from
    # an earlier checkpoint (e.g. approving mappings) must not auto-approve
    # the final load. Feedback without a "node" key is accepted for
    # backward compatibility.
    human_feedback = state.get("human_feedback")
    feedback_node = (human_feedback or {}).get("node")
    if (
        human_feedback
        and human_feedback.get("approved")
        and feedback_node in (None, "human_final_approval")
    ):
        logger.info("Human approved final load")
        logger.debug("EXIT human_final_approval (approved)")
        return {"load_approval": True}

    logger.debug("Interrupting at human_final_approval checkpoint")
    logger.debug("EXIT human_final_approval (interrupt)")
    return {"interrupt_data": interrupt_data}


def build_error_interrupt(state: dict[str, Any]) -> dict[str, Any]:
    """The payload the error gate shows: what failed, where, and how often.

    Shared with ``WorkflowManager._build_interrupt_data`` because with
    ``interrupt_before`` the node body has not run when the graph pauses.
    """
    from src.orchestrator.graph import NODE_SUCCESSOR

    failure = state.get("failure") or {}
    failed_node = failure.get("node") or "unknown"
    attempts = (state.get("retry_counts") or {}).get(failed_node, 0)
    successor = NODE_SUCCESSOR.get(failed_node, "")

    return {
        "node": "handle_error",
        "title": f"Problem in step '{failed_node}'",
        "data": {
            "failed_node": failed_node,
            "error": failure.get("error", ""),
            "error_class": failure.get("error_class", ""),
            "disposition": failure.get("disposition", "escalate"),
            "context": failure.get("context", {}),
            "attempts": attempts,
            # Spelled out because "skip" sounds harmless and is not: it
            # continues the merge with this step's output missing.
            "options": [
                {
                    "decision": "retry",
                    "label": f"Retry '{failed_node}'",
                    "detail": "Run the failed step again from the same state.",
                },
                {
                    "decision": "skip",
                    "label": "Skip and continue",
                    "detail": (
                        f"Continue at '{successor}' without this step's "
                        "output. The merge will be knowingly incomplete."
                    )
                    if successor
                    else "Continue without this step's output.",
                },
                {
                    "decision": "abort",
                    "label": "Abort the run",
                    "detail": "Stop here. Nothing further is written.",
                },
            ],
            "recent_errors": [str(e) for e in (state.get("errors") or [])[-5:]],
        },
    }


async def handle_error(state: dict[str, Any]) -> dict[str, Any]:
    """Error escalation gate: stop, show a human what broke, take a decision.

    In the normal resume path this body does NOT run: ``resume_workflow``
    calls ``update_state(as_node="handle_error")``, which tells LangGraph the
    node has already executed, so the decision is recorded there instead.
    This is the fallback for any path that reaches the node directly, and it
    is written to be idempotent with that one — an already-cleared
    ``failure`` makes it a no-op rather than a second audit entry.
    """
    logger.debug("ENTER handle_error")
    failure = state.get("failure") or {}
    if not failure:
        logger.debug("EXIT handle_error (nothing to handle)")
        return {}

    feedback = state.get("human_feedback") or {}
    decision = str(feedback.get("decision") or "abort").strip().lower()
    failed_node = failure.get("node") or "unknown"

    retry_counts = dict(state.get("retry_counts") or {})
    if decision == "retry":
        retry_counts[failed_node] = retry_counts.get(failed_node, 0) + 1

    logger.warning(
        "Error gate: user chose '%s' for failure in '%s' (%s)",
        decision,
        failed_node,
        str(failure.get("error", ""))[:200],
    )
    logger.debug("EXIT handle_error (decision=%s)", decision)

    return {
        # Cleared so the failing node's router lets it through on a retry,
        # and so a skipped failure does not re-trigger the gate.
        "failure": {},
        "handled_failures": [{**failure, "decision": decision}],
        "retry_counts": retry_counts,
    }
