"""
analyze_dependencies node: Uses LLM and programmatic coverage matrix to build entity dependency tree from schemas.

Parses the collected schemas and schema samples to identify FK relationships
and semantic dependencies between entity types.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from src.llm import PROMPT_TEMPLATES, LLMClient
from src.mcp_server.tools.join_graph import (
    _DEFAULT_SAMPLE_SIZE,
    JoinGraph,
    build_join_graph,
    derive_relationship_edges,
)
from src.mcp_server.tools.plan_scope import classify_junction_and_weak_tables
from src.orchestrator.fingerprint import origins_fingerprint, stage_fingerprint
from src.orchestrator.profiles import stage_cache_get
from src.orchestrator.utils.dependency_sort import topological_sort
from src.orchestrator.utils.entity_aliases import ALIAS_GROUPS, concept_matches
from src.orchestrator.utils.retry_hints import apply_retry_hint

logger = logging.getLogger("merge-engine.orchestrator.analyze_dependencies")

# Edge confidences the join graph itself stands behind -- "heuristic"
# (an unverified hop, e.g. one an LLM proposed in plan_scope; build_join_graph
# itself no longer emits any, its discovery being value-based) is explicitly
# NOT here; an entity resting on only heuristic edges still needs the LLM.
_VERIFIED_CONFIDENCES = ("declared", "verified", "probable")

# Evidence strength per join-graph confidence tier, for arbitrating a MUTUAL
# entity dependency (A<-B and B<-A). A value-verified IND runs both ways on
# sibling tables that share a key column (google_v1: company_master.parent_
# company_id's values sit inside contacts.company_id, so IND "proves"
# company depends on contacts against the real declared contacts->company
# FK) — APP_FINDINGS 2026-10 #2. A lower tier never outranks a higher one;
# equal tiers cancel to "unknown" (LLM + human gate decide), they do not flip
# a coin.
_TIER_RANK = {"declared": 3, "verified": 2, "probable": 1}


async def analyze_dependencies(state: dict[str, Any]) -> dict[str, Any]:
    """Analyze schemas to determine entity dependencies.

    Parameters
    ----------
    state : dict
        MergeState with ``schemas``, ``target_entities``, and ``entity_tables`` populated.

    Returns
    -------
    dict
        Update dict with ``dependency_tree`` and ``extraction_order`` keys.
    """
    logger.debug("ENTER analyze_dependencies")
    logger.debug("State keys: %s", list(state.keys()))
    target_entities = state.get("target_entities", [])
    schemas = state.get("schemas", {})
    llm_config: dict[str, Any] = state["llm_config"]
    errors: list[str] = []

    logger.debug("target_entities: %s", target_entities)
    logger.debug("schemas keys: %s", list(schemas.keys()))
    for origin_id, schema_data in schemas.items():
        table_count = len(schema_data.get("tables", []))
        logger.debug("Schema %s: %d tables", origin_id, table_count)

    if not target_entities:
        # Phase 3's deterministic entity grouping should make this
        # unreachable, but as a defensive backstop: returning {} here
        # silently used to let the run sail on to human_review_deps with an
        # empty tree, looking like a normal (if boring) merge instead of the
        # broken one it is. Set failure so _fallible_router stops the run at
        # the error gate — same disposition discover_schemas uses for "we
        # have less data than we need to proceed safely" — rather than
        # forwarding through as if nothing were wrong.
        msg = "No target entities parsed; skipping dependency analysis."
        logger.warning(msg)
        logger.debug("EXIT analyze_dependencies (no entities)")
        return {
            "dependency_tree": {},
            "extraction_order": [],
            "errors": [*errors, msg],
            "failure": {
                "node": "analyze_dependencies",
                "error": (
                    f"{msg} Merging now would produce an empty extraction "
                    "plan and silently drop every entity."
                ),
                "error_class": "PermanentError",
                "disposition": "escalate",
                "context": {"target_entities": target_entities},
            },
        }

    # Retrieve entity_tables from state (populated by parse_request or pinned profile)
    entity_tables: dict[str, Any] = state.get("entity_tables") or {}
    table_selection_notes = state.get("table_selection_notes") or ""
    origins = state.get("origins") or []

    # FIX-57 A2 mode=tables (ruling O-2): the chosen set is AUTO-CLOSED
    # over declared FK edges here — a dependency parent the user did not
    # select is ADDED, labeled (state + gate payload + selection notes),
    # never silently pulled in and never silently withheld (issue #7 /
    # G-13 law). True cycles stay the existing loud refuse path
    # (_find_cycle_edges / relationship_cycles reporting), nothing else in
    # tables mode refuses. Knob-absent (no declared=tables scope) leaves
    # every line below inert, byte-identical.
    scope_auto_included: dict[str, list[str]] = {}
    merge_scope = state.get("merge_scope") or {}
    selection_raw = (
        merge_scope.get("selected_tables") if merge_scope.get("declared") == "tables" else None
    )
    if selection_raw and entity_tables:
        wanted = {
            (str(t.get("origin_id", "")), str(t.get("table", "")))
            for t in selection_raw
            if isinstance(t, dict)
        }
        needed_parents: dict[tuple[str, str], set[str]] = {}
        for origin_id, schema_data in (schemas or {}).items():
            for table in (schema_data or {}).get("tables") or []:
                tname = str((table or {}).get("name", ""))
                if (origin_id, tname) not in wanted:
                    continue
                for fk in (table or {}).get("foreign_keys") or []:
                    ref = str(fk.get("ref_table", "") if isinstance(fk, dict) else "")
                    if not ref or ref == tname:
                        continue
                    parent_key = (origin_id, ref)
                    if parent_key in wanted:
                        continue
                    needed_parents.setdefault(parent_key, set()).add(f"{origin_id}/{tname}")
        if needed_parents:
            from src.orchestrator.utils.entity_grouping import group_tables_into_entities

            full_groups, _un = group_tables_into_entities(schemas)
            table_to_group = {
                (str(e.get("origin_id")), str(e.get("table"))): g
                for g, entries in full_groups.items()
                for e in entries
            }
            for p_origin, p_table in sorted(needed_parents):
                gkey = table_to_group.get((p_origin, p_table))
                if gkey is None:
                    continue  # parent not discovered at all — FK edge dangles; the
                    # existing dependency-matrix/coverage reporting owns that case
                entity = gkey
                if entity not in entity_tables:
                    entity_tables[entity] = full_groups[gkey]
                    target_entities = [*target_entities, entity]
                scope_auto_included[entity] = sorted(needed_parents[(p_origin, p_table)])
            table_selection_notes = " ".join(
                part
                for part in (
                    table_selection_notes,
                    *(
                        f"auto-included (dependency): {ent} — required by {', '.join(children)}"
                        for ent, children in sorted(scope_auto_included.items())
                    ),
                )
                if part
            )
            logger.info(
                "merge_target mode=tables: auto-included %d dependency parent entit%s",
                len(scope_auto_included),
                "y" if len(scope_auto_included) == 1 else "ies",
            )

    # B.3.2 / audit §14.3: FrugalGPT cascade. A fingerprint match means the
    # exact same source shape + target entities already produced a
    # dependency tree (this run's retry, or a pinned profile) -- reuse it
    # verbatim, zero LLM calls, zero join-graph rebuild. Copied from
    # parse_request.py's own entity_tables fingerprint-skip pattern.
    dep_tree_fp = stage_fingerprint(
        "dependency_tree",
        origins_fp=origins_fingerprint(origins, schemas),
        target_entities=sorted(target_entities),
    )
    cached_bundle = stage_cache_get(state.get("_profile_cache"), "dependency_tree", dep_tree_fp)
    if cached_bundle and cached_bundle.get("dependency_tree"):
        cached_tree = cached_bundle["dependency_tree"]
        logger.info(
            "Reusing dependency_tree from profile %r (fingerprint match) -- "
            "zero LLM calls, zero join-graph rebuild.",
            state.get("profile_name"),
        )
        logger.debug("EXIT analyze_dependencies (reused from profile)")
        return {
            "dependency_tree": cached_tree,
            "column_dependencies": cached_bundle.get("column_dependencies", []),
            "dependency_analysis_warning": "",
            "dependency_analysis_origin": "CACHED",
            "extraction_order": topological_sort(cached_tree) or list(target_entities),
            "entity_tables": entity_tables,
            "table_selection_notes": table_selection_notes,
            "scope_auto_included": scope_auto_included,
            "interrupt_data": None,
            "reused_stages": ["dependency_tree"],
            "_dependency_tree_fingerprint": dep_tree_fp,
        }

    # Phase A4: a graph already in THIS run's state wins first (guaranteed
    # fresh, e.g. a retry after this node failed downstream, or plan_scope
    # ran before this node for some reason) -- same reuse-then-build shape
    # plan_scope.py's own join_graph handling already uses.
    sample_size = (state.get("scope_config") or {}).get(
        "join_graph_sample_size"
    ) or _DEFAULT_SAMPLE_SIZE
    join_graph_fp = stage_fingerprint(
        "join_graph",
        origins_fp=origins_fingerprint(origins, schemas),
        sample_size=sample_size,
    )
    graph: JoinGraph | None = state.get("join_graph")
    if graph is None:
        graph = await build_join_graph(schemas, origins, sample_size=sample_size)

    # P4: junction / weak-entity roles, from the graph's FK columns + the rows'
    # own uniqueness. Proposed at the dependency gate (state["table_roles"] ->
    # _build_deps_interrupt), never acted on here: the tree below is unchanged.
    # ponytail: not recomputed when the whole tree is reused from a pinned
    # profile above (that path returns before any graph exists).
    try:
        table_roles = await classify_junction_and_weak_tables(
            graph, schemas, origins, sample_size, _VERIFIED_CONFIDENCES
        )
    except Exception as exc:  # a proposal must never fail the dependency analysis
        logger.warning("Table-role proposal failed (%s); none shown at the gate.", exc)
        table_roles = {}

    # P7: typed row edges (DIRECT_PARENT / ULTIMATE_PARENT from self-INDs, RELATED
    # from the junctions above); a cyclic hierarchy is listed in ``cycles`` and
    # shown at the dependency gate. Reported, never acted on here.
    try:
        relationship_edges = await derive_relationship_edges(
            graph, schemas, origins, sample_size=sample_size, roles=table_roles
        )
    except Exception as exc:  # a report must never fail the dependency analysis
        logger.warning("Relationship edges not derived (%s).", exc)
        relationship_edges = {"edges": [], "cycles": []}

    tree_from_graph, fully_covered, confirmed_edges = _join_graph_to_dependency_tree(
        graph, target_entities, entity_tables
    )

    if fully_covered:
        # Every target entity's position is backed by a verified edge (or
        # it's a legitimate root with no candidate relationship at all) --
        # the audit's own §14.3 bar for skipping the LLM entirely.
        column_dependencies = _extract_declared_column_dependencies(schemas) + confirmed_edges
        extraction_order = topological_sort(tree_from_graph) or list(target_entities)
        logger.info(
            "Dependency analysis complete (ALGORITHMIC, 0 LLM calls): tree=%s, order=%s",
            tree_from_graph,
            extraction_order,
        )
        return {
            "dependency_tree": tree_from_graph,
            "column_dependencies": column_dependencies,
            "dependency_analysis_warning": "",
            "dependency_analysis_origin": "ALGORITHMIC",
            "extraction_order": extraction_order,
            "entity_tables": entity_tables,
            "table_selection_notes": table_selection_notes,
            "scope_auto_included": scope_auto_included,
            "join_graph": graph,
            "table_roles": table_roles,
            "relationship_edges": relationship_edges,
            "interrupt_data": None,
            "_dependency_tree_fingerprint": dep_tree_fp,
            "_join_graph_fingerprint": join_graph_fp,
        }

    # Partial coverage: fall through to the LLM, same as before this
    # phase, but its prompt now leads with what the join graph already
    # verified -- the LLM only has to reason about the rest.
    confirmed_block = _format_confirmed_lines(confirmed_edges)

    # Build programmatic coverage matrix from schemas & entity tables
    matrix_entries = _build_coverage_matrix(schemas, entity_tables, target_entities)
    coverage_matrix_text = _format_coverage_matrix(matrix_entries)
    logger.debug("Coverage matrix built: %d entries", len(matrix_entries))

    # Build schema summary for LLM prompt
    schema_summary = _build_schema_summary(schemas, target_entities)
    logger.debug("Schema summary generated (%d chars)", len(schema_summary))

    client = LLMClient(llm_config)
    prompts = PROMPT_TEMPLATES.get("dependency_analysis", {})
    system_prompt = prompts.get("system", "")
    human_template = prompts.get("human", "")

    if not system_prompt or not human_template:
        system_prompt = system_prompt or (
            "You analyze database schemas to determine which entities must be "
            "extracted before others. Return only JSON."
        )
        human_template = human_template or (
            "Analyze these schemas and determine dependencies for entities: {target_entities}\n\n{schema_info}\n\nCoverage Matrix:\n{coverage_matrix}"
        )

    # Substitute placeholders using literal str.replace()
    user_prompt = (
        human_template.replace("{target_entities}", json.dumps(target_entities))
        .replace("{schema_info}", schema_summary)
        .replace("{coverage_matrix}", coverage_matrix_text)
    )
    if confirmed_block:
        # Leads the prompt -- the LLM should treat these as settled, not
        # re-derive or contradict them; only the remaining, unconfirmed
        # entities are actually its job here.
        user_prompt = confirmed_block + "\n\n" + user_prompt
    user_prompt = apply_retry_hint(user_prompt, state, "analyze_dependencies")
    logger.debug("LLM prompt prepared (first 300 chars): %s", user_prompt[:300])

    dependency_tree: dict[str, list[str]] = {}
    dependency_analysis_warning = ""

    def _parse_llm_tree(res: Any) -> dict[str, list[str]] | None:
        if not isinstance(res, dict) or not res:
            return None
        raw_tree = res.get("dependency_tree")
        if not isinstance(raw_tree, dict) or not raw_tree:
            return None
        # Reject raw_tree if the LLM omitted any target entity key
        if any(e not in raw_tree for e in target_entities):
            return None
        tree = {}
        for e in target_entities:
            deps = raw_tree.get(e, [])
            tree[e] = list(deps) if isinstance(deps, list) else []
        return tree

    try:
        logger.debug("Calling LLMClient.call_json for dependency analysis")
        result = await client.call_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        logger.debug("LLM response received: %s", json.dumps(result, default=str)[:500])

        parsed_tree = _parse_llm_tree(result)

        # Validation: ensure response is not empty and covers target_entities
        if parsed_tree is None:
            logger.warning(
                "LLM dependency analysis returned empty or invalid response %s; retrying once with explicit prompt",
                result,
            )
            retry_prompt = (
                user_prompt
                + "\n\nIMPORTANT: Your previous output was empty or invalid. "
                + "You MUST return a JSON dict with key 'dependency_tree' containing EVERY target entity!"
            )
            retry_result = await client.call_json(
                system_prompt=system_prompt,
                user_prompt=retry_prompt,
            )
            parsed_tree = _parse_llm_tree(retry_result)

            if parsed_tree is None:
                logger.warning(
                    "LLM retry still returned invalid dependency tree; fallback to programmatic coverage matrix",
                )
                dependency_tree = _matrix_to_dependency_tree(
                    matrix_entries, target_entities, graph=graph
                )
                dependency_tree, cut_edges = _break_fallback_cycles(dependency_tree, matrix_entries)
                dependency_analysis_warning = "LLM dependency analysis returned incomplete results; fallback to programmatic FK coverage matrix."
                if cut_edges:
                    dependency_analysis_warning += (
                        " A Circular dependency existed in the unverified fallback; "
                        "the weakest edges were cut so this order can be reviewed: "
                        + "; ".join(cut_edges)
                    )
            else:
                dependency_tree = parsed_tree
        else:
            dependency_tree = parsed_tree

        # Ensure all target entities are keys in dependency_tree
        for e in target_entities:
            if e not in dependency_tree or not isinstance(dependency_tree[e], list):
                dependency_tree[e] = []

        # Extract column-level dependencies (declared FKs + matrix entries + LLM rationales)
        column_dependencies = _extract_declared_column_dependencies(schemas)
        for m in matrix_entries:
            column_dependencies.append(
                {
                    "child_origin": m["child_origin"],
                    "child_table": m["child_table"],
                    "child_column": m["child_column"],
                    "parent_origin": m["parent_origin"],
                    "parent_table": m["parent_table"],
                    "parent_column": m["parent_column"],
                    "rationale": m["rationale"],
                }
            )

        if isinstance(result, dict):
            llm_col_deps = result.get("column_dependencies", [])
            for item in llm_col_deps:
                if isinstance(item, dict) and item.get("child_table") and item.get("parent_table"):
                    column_dependencies.append(item)

        # Compute extraction order via topological sort
        extraction_order = topological_sort(dependency_tree)
        logger.debug("Computed extraction_order: %s", extraction_order)

        logger.info(
            "Dependency analysis complete: tree=%s, order=%s, column_deps=%d",
            dependency_tree,
            extraction_order,
            len(column_dependencies),
        )

        return {
            "dependency_tree": dependency_tree,
            "column_dependencies": column_dependencies,
            "dependency_analysis_warning": dependency_analysis_warning,
            "dependency_analysis_origin": "LLM",
            "extraction_order": extraction_order,
            "entity_tables": entity_tables,
            "table_selection_notes": table_selection_notes,
            "scope_auto_included": scope_auto_included,
            "join_graph": graph,
            "table_roles": table_roles,
            "relationship_edges": relationship_edges,
            "interrupt_data": None,
            "_dependency_tree_fingerprint": dep_tree_fp,
            "_join_graph_fingerprint": join_graph_fp,
        }

    except Exception as exc:
        msg = f"Dependency analysis failed: {exc}"
        logger.error(msg, exc_info=True)
        errors.append(msg)
        # F2 (I-15): `topological_sort` used to be called bare HERE, so a
        # cycle in this UNVERIFIED fallback tree raised ValueError out of
        # the except-handler and killed the workflow before the dependency
        # gate existed to review it (3/3 I-15 handoff). Refute name guesses the
        # sampled join graph already evaluated, then break whatever cycle
        # still remains — loudly (the cut is named in the warning and the
        # original failure stays in `errors`), so the human gate decides.
        fallback_tree = _matrix_to_dependency_tree(matrix_entries, target_entities, graph=graph)
        fallback_tree, cut_edges = _break_fallback_cycles(fallback_tree, matrix_entries)
        warning = (
            "Dependency order is UNVERIFIED — the LLM analysis failed, so order fallback "
            "to programmatic FK coverage matrix heuristics. Review carefully before approving."
        )
        if cut_edges:
            warning += (
                " A Circular dependency existed in the unverified fallback; "
                "the weakest edges were cut so this order can be reviewed: " + "; ".join(cut_edges)
            )
        return {
            "dependency_tree": fallback_tree,
            "column_dependencies": _extract_declared_column_dependencies(schemas),
            "dependency_analysis_warning": warning,
            "dependency_analysis_origin": "FALLBACK",
            "extraction_order": topological_sort(fallback_tree) or list(target_entities),
            "entity_tables": entity_tables,
            "table_selection_notes": table_selection_notes,
            "scope_auto_included": scope_auto_included,
            "join_graph": graph,
            "table_roles": table_roles,
            "relationship_edges": relationship_edges,
            "errors": errors,
            "interrupt_data": None,
            "_dependency_tree_fingerprint": dep_tree_fp,
            "_join_graph_fingerprint": join_graph_fp,
        }
    finally:
        logger.debug("EXIT analyze_dependencies")


def _build_coverage_matrix(
    schemas: dict[str, Any], entity_tables: dict[str, Any], target_entities: list[str]
) -> list[dict[str, str]]:
    """Scan database schemas for foreign key column patterns and map to entity relationships."""
    entries: list[dict[str, str]] = []

    # Map table_name -> entity_name
    table_to_entity: dict[str, str] = {}
    for ent, tbls in (entity_tables or {}).items():
        if isinstance(tbls, list):
            for t in tbls:
                if isinstance(t, dict) and "table" in t:
                    table_to_entity[t["table"].lower()] = ent

    # Helper to find entity for a table name
    def find_entity_for_table(t_name: str) -> str | None:
        t_low = t_name.lower()
        if t_low in table_to_entity:
            return table_to_entity[t_low]
        for e in target_entities:
            if e.lower() in t_low or t_low in e.lower():
                return e
        return None

    # Process origins
    for origin_id, schema_data in (schemas or {}).items():
        tables = schema_data.get("tables", [])
        table_dict = {t.get("name", ""): t for t in tables if t.get("name")}

        for table_name, table_info in table_dict.items():
            child_entity = find_entity_for_table(table_name)

            # 1. Declared foreign keys
            for fk in table_info.get("foreign_keys") or []:
                ref_table = fk.get("ref_table", "")
                parent_entity = find_entity_for_table(ref_table)
                entries.append(
                    {
                        "child_origin": origin_id,
                        "child_table": table_name,
                        "child_column": fk.get("column", ""),
                        "parent_origin": origin_id,
                        "parent_table": ref_table,
                        "parent_column": fk.get("ref_column", ""),
                        "child_entity": child_entity or table_name,
                        "parent_entity": parent_entity or ref_table,
                        "rationale": f"Declared FK: {table_name}.{fk.get('column')} -> {ref_table}.{fk.get('ref_column')}",
                    }
                )

            # 2. Heuristic ID column matching (e.g. companyID, personID, hospital_id)
            cols = [c.get("name", "") for c in table_info.get("columns", []) if c.get("name")]
            for col in cols:
                col_low = col.lower()
                # Skip primary key of the same table
                if (
                    col_low == "id"
                    or col_low == f"{table_name.lower()}id"
                    or col_low == f"{table_name.lower()}_id"
                ):
                    continue

                # Check if column matches any other table in schema
                for other_table in table_dict:
                    if other_table == table_name:
                        continue
                    ot_low = other_table.lower()
                    # Phase 4.1 of the fix-bugs follow-up plan: the
                    # `or col_low.startswith(ot_low)` clause this used to
                    # have fabricated an edge for any column merely
                    # starting with another table's name -- e.g.
                    # "Person.company_name" -> "Company.id", a real column,
                    # a real table, and nothing to do with each other.
                    # src/mcp_server/tools/join_graph.py is the module that
                    # now does this matching for real (with an
                    # inclusion-dependency check against sampled data, not
                    # just a name guess) — this coverage matrix stays a
                    # lighter-weight, unverified heuristic. NOT prompt-only,
                    # despite an earlier version of this comment claiming
                    # so: the node below appends every one of these entries
                    # straight into state["column_dependencies"], which
                    # pre-populates the deps gate's UI. A wrong parent_column
                    # here isn't just a worse LLM hint, it's a dependency-gate
                    # row that fails validation and vanishes silently the
                    # moment a human approves without editing it.
                    if col_low in (
                        f"{ot_low}id",
                        f"{ot_low}_id",
                        f"{ot_low}key",
                        f"{ot_low}_key",
                    ):
                        parent_column = _resolve_parent_key_column(table_dict[other_table])
                        if parent_column is None:
                            # Every table this heuristic has ever guessed
                            # "id" for regardless of the table's real
                            # columns -- live-observed as 14 rejected
                            # dependency-gate entries in one run, all
                            # "unknown parent column: <origin>.<table>.id",
                            # because the destination's own tables are
                            # rarely literally named "id" (companyID,
                            # entityId, etc.). Omit the entry entirely
                            # rather than fabricate a column this table
                            # doesn't have -- an honest gap in the coverage
                            # matrix, not a guaranteed-wrong dependency-gate
                            # row a human has to notice and delete.
                            continue
                        parent_entity = find_entity_for_table(other_table)
                        entries.append(
                            {
                                "child_origin": origin_id,
                                "child_table": table_name,
                                "child_column": col,
                                "parent_origin": origin_id,
                                "parent_table": other_table,
                                "parent_column": parent_column,
                                "child_entity": child_entity or table_name,
                                "parent_entity": parent_entity or other_table,
                                "rationale": f"Column match heuristic: {table_name}.{col} references {other_table}",
                            }
                        )
    return entries


def _resolve_parent_key_column(table_info: dict[str, Any]) -> str | None:
    """The real column on ``table_info`` the heuristic ID-column match
    (above) should point a guessed FK at, instead of always assuming "id".

    Prefers the table's own declared primary key (what a real FK would
    reference); falls back to a literal "id" column only if one actually
    exists; returns None — never a guess — otherwise.
    """
    pk = table_info.get("primary_key") or []
    if isinstance(pk, list) and pk and pk[0]:
        return str(pk[0])
    for col in table_info.get("columns", []) or []:
        name = col.get("name")
        if name and str(name).lower() == "id":
            return str(name)
    return None


def _format_coverage_matrix(matrix_entries: list[dict[str, str]]) -> str:
    """Format coverage matrix entries for prompt inclusion."""
    if not matrix_entries:
        return "No clear foreign-key patterns or column references detected."
    lines: list[str] = []
    seen = set()
    for m in matrix_entries:
        key = (m["child_table"], m["child_column"], m["parent_table"])
        if key in seen:
            continue
        seen.add(key)
        lines.append(
            f"- [{m['child_origin']}] {m['child_table']}.{m['child_column']} -> "
            f"{m['parent_table']}.{m['parent_column']} "
            f"({m['child_entity']} depends on {m['parent_entity']}) — {m['rationale']}"
        )
    return "\n".join(lines)


def _matrix_to_dependency_tree(
    matrix_entries: list[dict[str, str]],
    target_entities: list[str],
    graph: JoinGraph | None = None,
) -> dict[str, list[str]]:
    """Convert coverage matrix entries to an entity-level dependency tree dict.

    ``graph`` (F2, I-15): when the sampled join graph is given, a
    name-heuristic entry whose table pair the graph EVALUATED against real
    values, without ever confirming this direction, is REFUTED and stays
    out of the tree — the graph already contained-checked those values and
    they dangle (measured on the I-15 suites: a suffixed-id name guess onto
    a same-suffix lookup table, truth-labeled polymorphic_not_fk, nearly
    every value dangling; after destination-entity collapse that one bogus
    edge turns the real junction-table FK into a 2-cycle that aborts the
    whole run — see the .handoff/I15 handoff). A graph that never touched
    the pair stays SILENT: no nodes, no evaluation — the heuristic keeps
    its (unverified) edge, exactly as before this parameter;
    `_break_fallback_cycles` is what then saves the run. Declared FKs are
    never refuted — a stated constraint is fact, a name match is a guess.
    """
    dep_tree: dict[str, list[str]] = {e: [] for e in target_entities}
    for m in matrix_entries:
        child = m.get("child_entity")
        parent = m.get("parent_entity")
        if (
            child
            and parent
            and child in dep_tree
            and parent in target_entities
            and child != parent
            and parent not in dep_tree[child]
            and not _graph_refutes_heuristic_edge(graph, m)
        ):
            dep_tree[child].append(parent)
    return dep_tree


def _graph_refutes_heuristic_edge(graph: JoinGraph | None, m: dict[str, str]) -> bool:
    """True when ``graph`` evaluated this name-heuristic entry's table pair
    against sampled values and this direction never became a verified
    edge (see `_matrix_to_dependency_tree`). Only name guesses can be
    refuted; declared FKs and LLM rationales pass through untouched.
    """
    if graph is None:
        return False
    if not str(m.get("rationale", "")).startswith("Column match heuristic"):
        return False
    child_raw = (m.get("child_origin"), m.get("child_table"))
    parent_raw = (m.get("parent_origin"), m.get("parent_table"))
    if not all(child_raw) or not all(parent_raw):
        return False
    child = (str(child_raw[0]), str(child_raw[1]))
    parent = (str(parent_raw[0]), str(parent_raw[1]))
    if child not in graph.nodes or parent not in graph.nodes:
        return False
    pair = {child, parent}
    evaluated = False
    for edge in graph.neighbors(child):
        edge_pair = {
            (edge.child_origin, edge.child_table),
            (edge.parent_origin, edge.parent_table),
        }
        if edge_pair != pair:
            continue
        evaluated = True
        if (
            (edge.child_origin, edge.child_table) == child
            and (edge.parent_origin, edge.parent_table) == parent
            and edge.confidence in _VERIFIED_CONFIDENCES
        ):
            return False
    return evaluated


def _find_cycle_edges(tree: dict[str, list[str]]) -> list[tuple[str, str]] | None:
    """One cycle of ``tree`` as a list of (child_entity, parent_entity)
    edges, or None when the graph is acyclic. Iterative DFS with the search
    path kept so the back edge reconstructs its cycle; entity graphs are
    tens of nodes, so the path walk is negligible."""
    colour: dict[str, int] = {}
    for start in sorted(tree):
        if colour.get(start):
            continue
        path: list[str] = [start]
        colour[start] = 1
        stack: list[tuple[str, Any]] = [(start, iter(sorted(tree.get(start, []))))]
        while stack:
            node, deps = stack[-1]
            advanced = False
            for dep in deps:
                if dep == node:
                    continue
                state = colour.get(dep, 0)
                if state == 1:
                    cut = path.index(dep)
                    return [(path[i], path[i + 1]) for i in range(cut, len(path) - 1)] + [
                        (node, dep)
                    ]
                if state == 0:
                    colour[dep] = 1
                    path.append(dep)
                    stack.append((dep, iter(sorted(tree.get(dep, [])))))
                    advanced = True
                    break
            if not advanced:
                colour[node] = 2
                stack.pop()
                path.pop()
    return None


def _break_fallback_cycles(
    dep_tree: dict[str, list[str]], matrix_entries: list[dict[str, str]]
) -> tuple[dict[str, list[str]], list[str]]:
    """Make an UNVERIFIED fallback tree a DAG by cutting the weakest edge of
    every cycle it contains; returns ``(acyclic_tree, cut_report)``.

    F2 (I-15): the fallback tree used to reach `topological_sort` INSIDE
    the node's except-handler; its `ValueError: Circular dependency
    detected` escaped and killed the workflow before the human dependency
    gate — 3/3 I-15 composition runs died there with no warning, no
    review, no scores. A cycle in the FALLBACK tree degrades instead: a
    declared FK is only ever cut when a cycle carries no weaker edge
    (deterministic, and the cut is named in the warning so the gate
    reviewer sees exactly what was dropped and why), name heuristics are
    cut first, ties break deterministically. The pre-load mapping-coverage
    gate stays the backstop for any order the human then approves.
    """
    declared = {
        (m.get("child_entity"), m.get("parent_entity"))
        for m in matrix_entries
        if str(m.get("rationale", "")).startswith("Declared FK")
    }
    tree = {entity: list(deps) for entity, deps in dep_tree.items()}
    cut: list[str] = []
    while True:
        cycle = _find_cycle_edges(tree)
        if not cycle:
            return tree, cut
        child, parent = min(cycle, key=lambda edge: (edge in declared, edge[0], edge[1]))
        tree[child] = [dep for dep in tree.get(child, []) if dep != parent]
        rationale = next(
            (
                str(m.get("rationale", ""))
                for m in matrix_entries
                if (m.get("child_entity"), m.get("parent_entity")) == (child, parent)
            ),
            "no matching matrix entry (LLM-authored or cached edge)",
        )
        cut.append(f"{child} depends on {parent} — {rationale}")


def _join_graph_to_dependency_tree(
    graph: JoinGraph,
    target_entities: list[str],
    entity_tables: dict[str, Any],
) -> tuple[dict[str, list[str]], bool, list[dict[str, Any]]]:
    """Walk the real join graph to build a dependency tree directly from
    verified structure (audit §14.3 — FrugalGPT cascade: the graph, not
    the LLM, is the primary source of truth; the LLM is a fallback for
    whatever it can't resolve).

    Returns ``(tree, fully_covered, confirmed_edges)``. An entity is
    counted "covered" — no LLM needed for it — when either at least one
    ``_VERIFIED_CONFIDENCES`` edge touches one of its tables (real
    evidence), or it has no candidate edge in the graph at all (a
    legitimate root, nothing to verify). An entity resting on ONLY
    heuristic/unverified candidates is explicitly NOT covered — that is
    exactly the case the LLM fallback exists for.
    """
    table_to_entity: dict[tuple[str, str], str] = {}
    entity_nodes: dict[str, set[tuple[str, str]]] = {e: set() for e in target_entities}
    for entity, tbls in (entity_tables or {}).items():
        if entity not in entity_nodes:
            continue
        for t in tbls or []:
            if not isinstance(t, dict):
                continue
            table = t.get("table")
            if not table:
                continue
            node = (str(t.get("origin_id") or t.get("origin") or ""), table)
            table_to_entity[node] = entity
            entity_nodes[entity].add(node)

    tree: dict[str, list[str]] = {e: [] for e in target_entities}
    confirmed: list[dict[str, Any]] = []
    seen_confirmed: set[tuple[str, str, str, str]] = set()
    covered: set[str] = set()
    # best evidence tier seen per entity-level dep direction, for the
    # mutual-pair arbitration below (see _TIER_RANK)
    tier_of: dict[tuple[str, str], int] = {}

    for entity in target_entities:
        nodes = entity_nodes.get(entity) or set()
        if not nodes:
            # entity_tables doesn't (or doesn't yet) name this entity's
            # tables -- there is nothing to walk, and that is NOT the same
            # thing as "verified no relationship exists". Left out of
            # `covered` on purpose: an entity with genuinely zero schema
            # relationships still reaches `covered` below via
            # `not has_unverified_edge`, once its tables ARE known and its
            # graph neighbours (correctly) come back empty. This branch
            # exists only so that case is distinct from "we don't even
            # know this entity's tables yet" -- always falls through to
            # the LLM, the safe default.
            continue

        has_verified_edge = False
        has_unverified_edge = False
        deps: set[str] = set()
        for node in nodes:
            for edge in graph.neighbors(node):
                is_child_side = edge.child_origin == node[0] and edge.child_table == node[1]
                other = (
                    (edge.parent_origin, edge.parent_table)
                    if is_child_side
                    else (edge.child_origin, edge.child_table)
                )
                other_entity = table_to_entity.get(other)
                if other_entity is None or other_entity == entity:
                    continue
                if edge.confidence not in _VERIFIED_CONFIDENCES:
                    has_unverified_edge = True
                    continue
                has_verified_edge = True
                if is_child_side:
                    deps.add(other_entity)
                    # entity-level evidence tier for the A depends-on-B edge;
                    # used to arbitrate mutual pairs below (declared beats a
                    # value-verified IND, which beats a probable one).
                    _rank = _TIER_RANK.get(edge.confidence, 0)
                    if _rank > tier_of.get((entity, other_entity), 0):
                        tier_of[(entity, other_entity)] = _rank
                dedupe_key = (
                    edge.child_table,
                    edge.child_column,
                    edge.parent_table,
                    edge.parent_column,
                )
                if dedupe_key not in seen_confirmed:
                    seen_confirmed.add(dedupe_key)
                    confirmed.append(
                        {
                            "child_origin": edge.child_origin,
                            "child_table": edge.child_table,
                            "child_column": edge.child_column,
                            "parent_origin": edge.parent_origin,
                            "parent_table": edge.parent_table,
                            "parent_column": edge.parent_column,
                            "rationale": edge.rationale,
                            "confidence": edge.confidence,
                            "overlap_ratio": edge.overlap_ratio,
                        }
                    )

        tree[entity] = sorted(deps)
        if has_verified_edge or not has_unverified_edge:
            covered.add(entity)

    # Mutual entity dependency (A depends-on B and B depends-on A) is a 2-cycle
    # topological_sort can only fail on — and the join graph reliably produces
    # false ones: a value-verified IND reads both directions when sibling
    # tables share a key column's value set (google_v1 stage 0, APP_FINDINGS
    # 2026-10 #2). Arbitrate by evidence tier; an equal-tier pair is genuinely
    # unknown, so BOTH deps drop and neither entity stays "covered" — the LLM
    # fallback plus the human dependency gate decide, never a coin flip.
    for a, b in list(tier_of):
        if (b, a) not in tier_of or a >= b:
            continue
        ra, rb = tier_of[(a, b)], tier_of[(b, a)]
        if ra > rb:
            tree[b] = [e for e in tree.get(b, []) if e != a]
        elif rb > ra:
            tree[a] = [e for e in tree.get(a, []) if e != b]
        else:
            tree[a] = [e for e in tree.get(a, []) if e != b]
            tree[b] = [e for e in tree.get(b, []) if e != a]
            covered.discard(a)
            covered.discard(b)
    # Longer residual cycles (a 3-cycle of value-verified INDs survives
    # pairwise arbitration) must not crash the run either: the ALGORITHMIC
    # answer is only trusted when it is a DAG; otherwise the LLM fallback
    # and the human dependency gate decide, same as any partial coverage.
    if covered == set(target_entities) and _has_cycle(tree):
        logger.info(
            "Join-graph dependency tree still contains a cycle; falling through to the LLM."
        )
        return tree, False, confirmed
    fully_covered = covered == set(target_entities)
    return tree, fully_covered, confirmed


def _has_cycle(tree: dict[str, list[str]]) -> bool:
    """True when the dependency tree contains any cycle (iterative DFS,
    colours: 1 = on stack, 2 = done)."""
    colour: dict[str, int] = {}
    for start in tree:
        if colour.get(start):
            continue
        stack: list[tuple[str, bool]] = [(start, False)]
        while stack:
            node, returning = stack.pop()
            if returning:
                colour[node] = 2
                continue
            if colour.get(node) == 1:
                colour[node] = 2
                continue
            colour[node] = 1
            stack.append((node, True))
            for dep in tree.get(node, []):
                if colour.get(dep) == 1:
                    return True
                if not colour.get(dep):
                    stack.append((dep, False))
    return False


def _format_confirmed_lines(confirmed_edges: list[dict[str, Any]]) -> str:
    """The ``CONFIRMED (verified against live data): ...`` prompt block
    (audit §14.3) — real join-graph evidence, presented so the LLM treats
    it as settled rather than re-deriving or contradicting it."""
    if not confirmed_edges:
        return ""
    lines = ["CONFIRMED (verified against live data):"]
    for e in confirmed_edges:
        overlap = e.get("overlap_ratio")
        overlap_text = f" ({overlap:.0%} overlap)" if isinstance(overlap, (int, float)) else ""
        lines.append(
            f"- {e['child_table']}.{e['child_column']} -> "
            f"{e['parent_table']}.{e['parent_column']}{overlap_text}"
        )
    return "\n".join(lines)


def _extract_declared_column_dependencies(schemas: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract declared foreign keys across origins as column dependencies."""
    col_deps: list[dict[str, Any]] = []
    for origin_id, schema_data in (schemas or {}).items():
        for table in schema_data.get("tables", []):
            table_name = table.get("name", "")
            for fk in table.get("foreign_keys") or []:
                col_deps.append(
                    {
                        "child_origin": origin_id,
                        "child_table": table_name,
                        "child_column": fk.get("column", ""),
                        "parent_origin": origin_id,
                        "parent_table": fk.get("ref_table", ""),
                        "parent_column": fk.get("ref_column", ""),
                        "rationale": f"Declared FK: {table_name}.{fk.get('column')} -> {fk.get('ref_table')}.{fk.get('ref_column')}",
                    }
                )
    return col_deps


def _build_schema_summary(schemas: dict[str, Any], target_entities: list[str]) -> str:
    """Build a compact schema summary string for the LLM prompt."""
    lines: list[str] = []
    for origin_id, schema_data in schemas.items():
        lines.append(f"\n=== Origin: {origin_id} ({schema_data.get('origin_type', '?')}) ===")
        for table in schema_data.get("tables", []):
            table_name = table.get("name", "?")
            if not _table_may_be_related(table_name, target_entities):
                continue
            lines.append(f"\n  Table: {table_name}")
            lines.append(f"    Columns: {', '.join(c['name'] for c in table.get('columns', []))}")

            # Foreign keys
            fks = table.get("foreign_keys", [])
            if fks:
                for fk in fks:
                    lines.append(
                        f"    FK: {table_name}.{fk.get('column', '?')} -> "
                        f"{fk.get('ref_table', '?')}.{fk.get('ref_column', '?')}"
                    )

            # Sample row (first 3 fields)
            sample = table.get("sample_row", {})
            if sample:
                sample_str = ", ".join(f"{k}={v!r}" for k, v in list(sample.items())[:3])
                lines.append(f"    Sample: {{{sample_str}}}")

    return "\n".join(lines)


def _table_may_be_related(table_name: str, target_entities: list[str]) -> bool:
    """Check if a table name matches a target entity or a recognised
    business concept.

    Broad recall for the dependency-analysis LLM prompt's schema summary,
    not a precision gate — Phase 3.1's entity_grouping.py is what actually
    guarantees every discovered table reaches an entity; this only decides
    what schema context the LLM sees when reasoning about relationships.

    Delegates to entity_aliases' ALIAS_GROUPS / concept_matches — the
    single vocabulary source the pipeline is meant to consult — instead of
    maintaining a second, hand-curated relational-terms list and a third
    copy of the irregular-plurals table (this module used to carry its
    own `_RELATIONAL_TERMS` and `_IRREGULAR_PLURALS`, alongside
    entity_grouping.py's and join_graph.py's own copies of the latter).
    """
    if not target_entities:
        return True
    name_lower = table_name.lower().replace("_", " ").replace("-", " ")
    for entity in target_entities:
        if concept_matches(entity, table_name):
            return True
    # A table naming ANY recognised business concept -- not just one of
    # today's target entities -- is plausibly a junction/relational table
    # worth showing the LLM (e.g. a "person" merge still benefits from
    # seeing an "employment_history" table's foreign keys).
    return any(term in name_lower for group in ALIAS_GROUPS for term in group)
