"""
parse_request node: Groups discovered tables into entities and extracts
merge scope from the user's natural language request.

Entity GROUPING is deterministic (Phase 3.1's group_tables_into_entities) —
every table discover_schemas found is assigned to exactly one group before
the LLM is ever called, so a schema-grounded entity can no longer be
silently dropped the way 7 of 20 tables were in the 4th live run (Bugs/Logs/
4th_try_05_18_local_enrichprompt.txt). The LLM's remaining job is narrower
and lower-stakes: pick a readable name for each group, say which groups the
user's text explicitly named (vs. everything else, included by design so
"all information about X" and "just company records" both reach the same
completeness — see plan Context/Phase 3 for why), and extract the merge
subject/scope for a scoped merge. It cannot add, remove, or move a table
between groups; a mismatched or missing name falls back to the deterministic
key, never to fewer tables.
"""

from __future__ import annotations

import logging
from typing import Any

from src.llm import PROMPT_TEMPLATES, LLMClient
from src.orchestrator.fingerprint import origins_fingerprint, stage_fingerprint
from src.orchestrator.profiles import stage_cache_get
from src.orchestrator.scope_modes import MergeTarget, merge_target_from_state
from src.orchestrator.utils.entity_aliases import (
    dest_resolution_variants,
    resolve_dest_table_identity,
)
from src.orchestrator.utils.entity_grouping import group_tables_into_entities
from src.orchestrator.utils.retry import classify_exception

logger = logging.getLogger("merge-engine.orchestrator.parse_request")

_INACTIVE_SCOPE: dict[str, Any] = {"active": False, "subject": "", "scope_type": "none"}

# Tables the app itself creates in the destination (decision maps, watermarks,
# audit, probes, staging) are bookkeeping, never part of the destination
# CONTRACT a concept may be renamed onto — same exclusion `er_service` applies
# when listing destination tables for a human.
_APP_BOOKKEEPING_PREFIXES = ("merge_engine_", "er_")


def _destination_identity(destination: Any) -> str:
    """Cache-safe identity of the destination for fingerprinting: which DB,
    not how to log into it (no password)."""
    if not destination:
        return ""
    get = (
        destination.get
        if isinstance(destination, dict)
        else lambda k, d="": getattr(destination, k, d)
    )
    return "|".join(str(get(k, "")) for k in ("type", "host", "port", "database", "schema"))


def _destination_contract_tables(state: dict[str, Any]) -> list[str] | None:
    """The destination's business tables — the contract entity names must
    resolve against — or None when unknowable (no destination configured,
    or it is unreachable right now). None means "no contract to reconcile
    against": naming stays as computed and the pre-load guardrail remains
    the backstop, exactly as before this function existed.
    """
    destination = state.get("destination")
    if not destination:
        return None
    try:
        # Imported and CALLED through the module (not `from … import`) so
        # tests can patch the connector — the real function stays the
        # single owner of destination-connection policy.
        from src.mcp_server.tools import load_data as load_data_module

        connector = load_data_module._get_destination_connector(
            destination if isinstance(destination, dict) else None
        )
        from src.mcp_server.tools.dest_family import provisioned_tables

        listed = [str(t) for t in connector.list_tables()]
        # FIX-28 (owner Q-A): DB-provisioned tables are not part of the
        # contract an entity name may be renamed ONTO either — reconciling
        # against them would "win" the rename onto entity/entity_history*/
        # fact tables the mapping must never target.
        provisioned = provisioned_tables(connector, listed)
        return [
            t
            for t in listed
            if not t.startswith(_APP_BOOKKEEPING_PREFIXES) and t not in provisioned
        ]
    except Exception as exc:
        logger.warning(
            "parse_request: destination contract unreadable (%s) — entity names not reconciled",
            exc,
        )
        return None


def _discovered_table_pairs(schemas: dict[str, Any]) -> set[tuple[str, str]]:
    """Every (origin_id, table_name) discover_schemas actually found —
    the ground truth the post-condition below checks entity_tables against."""
    pairs: set[tuple[str, str]] = set()
    for origin_id, schema_data in (schemas or {}).items():
        for table in (schema_data or {}).get("tables", []) or []:
            name = (table or {}).get("name")
            if name:
                pairs.add((origin_id, name))
    return pairs


def _build_group_catalog(groups: dict[str, list[dict[str, str]]], schemas: dict[str, Any]) -> str:
    """Render each deterministic group with its member tables and a
    handful of columns per table, as the LLM's naming/classification input.

    Column lookup is by (origin_id, table name) against the full schema —
    entity_grouping.py only returns origin_id/table, not columns, since
    grouping itself never needs them.
    """
    columns_by_table: dict[tuple[str, str], list[str]] = {}
    for origin_id, schema_data in (schemas or {}).items():
        for table in (schema_data or {}).get("tables", []) or []:
            name = (table or {}).get("name")
            if not name:
                continue
            cols = [c.get("name", "") for c in table.get("columns", []) if c.get("name")]
            columns_by_table[(origin_id, name)] = cols

    lines: list[str] = []
    for group_key in sorted(groups):
        members = groups[group_key]
        lines.append(f"\nGroup: {group_key}")
        for m in members:
            oid, tbl = m["origin_id"], m["table"]
            cols = columns_by_table.get((oid, tbl), [])
            col_str = ", ".join(cols[:8])
            lines.append(f"  - {oid}.{tbl} ({col_str})" if col_str else f"  - {oid}.{tbl}")
    return "\n".join(lines) if lines else "(No discovered tables)"


async def parse_request(state: dict[str, Any]) -> dict[str, Any]:
    """Group discovered tables into entities and extract merge scope.

    Parameters
    ----------
    state : dict
        MergeState with ``user_request`` and ``schemas`` populated.

    Returns
    -------
    dict
        Update dict with ``target_entities``, ``explicit_target_entities``,
        ``merge_scope``, ``entity_tables``, and ``table_selection_notes``.
    """
    logger.debug("ENTER parse_request")
    logger.debug("State keys: %s", list(state.keys()))
    logger.debug("user_request (truncated): %.200s", state.get("user_request", ""))
    schemas = state.get("schemas", {})
    logger.debug("schemas count: %d", len(schemas))

    user_request: str = state["user_request"]
    llm_config: dict[str, Any] = state["llm_config"]

    # Subject-first mode (Phase 3.3): get_initial_state already set an
    # active merge_scope directly from the UI's company-name box. That is
    # authoritative — the LLM's own subject/scope_type guess (still asked
    # for, since the same call also does naming/classification) must not
    # override it, and a naming-call failure must not silently drop it back
    # to inactive either.
    pre_set_scope_raw = state.get("merge_scope")
    pre_set_scope: dict[str, Any] | None = (
        dict(pre_set_scope_raw)
        if isinstance(pre_set_scope_raw, dict) and pre_set_scope_raw.get("active")
        else None
    )
    if pre_set_scope is not None:
        logger.debug("Pre-set merge_scope from subject-first mode: %s", pre_set_scope)

    # FIX-57 A2 (DESIGN_scope_modes_FIX57 §2, ruling O-5): an explicit wire
    # contract outranks every scope derivation in this node — the LLM scope
    # branch below is provably inert for the run (design §6 "explicit mode
    # ⇒ LLM scope branch provably dead"). merge_target ABSENT keeps every
    # path below byte-identical to before this block existed.
    merge_target: MergeTarget | None = merge_target_from_state(state)
    mt_scope: dict[str, Any] | None = (
        merge_target.initial_merge_scope() if merge_target is not None else None
    )

    # Phase A4: reuse a profile-pinned decision if the origins' schema
    # shape AND the request text match exactly what it was computed from.
    # Request text is part of the fingerprint (not just the schema) because
    # explicit_target_entities/merge_scope depend on it as much as
    # entity_tables depends on the schema -- reusing them for a DIFFERENT
    # request would silently answer the wrong question. This is what fixes
    # entity_tables being "pinned then immediately overwritten" (O.1 was
    # inert): the pin is now actually consulted before any work happens,
    # not just seeded into state and ignored.
    origins = state.get("origins", []) or []
    profile_cache = state.get("_profile_cache") or {}
    # FIX-57: a replay must never re-widen (or shift) scope on a cached
    # decision — an explicit merge_target salts the fingerprint. ABSENT
    # contract adds NO key, so every pre-A2 fingerprint keeps matching
    # (byte-identity law; adding a constant salt would have invalidated
    # every pinned profile for a feature that isn't even switched on).
    fp_extra: dict[str, Any] = {}
    if merge_target is not None:
        fp_extra["merge_target"] = merge_target.model_dump(exclude_none=True)
    entity_tables_fp = stage_fingerprint(
        "entity_tables",
        origins_fp=origins_fingerprint(origins, schemas),
        user_request=user_request,
        subject=(pre_set_scope or {}).get("subject", ""),
        # I-1: naming is now reconciled against the DESTINATION contract, so
        # a cache hit is only valid for the same destination too — the same
        # origins+request against a different destination DB may legitimately
        # name entities differently (and must never replay a name that has
        # no table there).
        destination=_destination_identity(state.get("destination")),
        **fp_extra,
    )
    cached = stage_cache_get(profile_cache, "entity_tables", entity_tables_fp)
    if cached and cached.get("entity_tables"):
        logger.info(
            "Reusing entity_tables/target_entities from profile %r (fingerprint match)",
            state.get("profile_name"),
        )
        logger.debug("EXIT parse_request (reused from profile)")
        return {
            "target_entities": cached.get("target_entities", []),
            "explicit_target_entities": cached.get("explicit_target_entities", []),
            "merge_scope": mt_scope
            or pre_set_scope
            or cached.get("merge_scope", dict(_INACTIVE_SCOPE)),
            "entity_tables": cached["entity_tables"],
            "table_selection_notes": cached.get("table_selection_notes", ""),
            "interrupt_data": None,
            "reused_stages": ["entity_tables"],
            "_entity_tables_fingerprint": entity_tables_fp,
        }

    # group_tables_into_entities raises ValueError on any unassigned table —
    # deliberately NOT caught by the `except Exception` below. A grouping
    # failure is a bug in discover_schemas' output (an unnamed table), not
    # something the LLM-naming fallback can meaningfully paper over, and it
    # must not be misreported as "LLM call failed" the way it was before
    # this fix (the failure was previously an AssertionError raised *inside*
    # `_finish`, which `_finish` being called from within the `try` caused
    # to be caught, logged with the wrong diagnosis, and re-raised).
    deterministic_groups, _unassigned = group_tables_into_entities(schemas)

    # FIX-57 A2 mode=tables: the selection filters the groups post-hoc —
    # the grouping orphan-check above is untouched (design §3: every
    # discovered table is still assigned a group by the grouping itself;
    # deselection happens only to what ENTERS the run). A selection naming
    # tables discovery never found is a typed, loud refusal (escalate) —
    # never a silently narrowed run, and deselections can never resurrect
    # through alias resolution later because the removed entries are gone
    # from entity_tables itself. Dependency PARENTS of the selection are
    # auto-included, labeled, at the deps gate (analyze_dependencies), not
    # hidden here (O-2).
    selection: set[tuple[str, str]] | None = None
    if merge_target is not None and merge_target.mode == "tables":
        wanted = {(str(t.origin_id), str(t.table)) for t in merge_target.tables or []}
        discovered_all = _discovered_table_pairs(schemas)
        unknown = sorted(f"{o}/{t}" for o, t in wanted - discovered_all)
        if unknown:
            msg = "merge_target selection names tables discovery did not find: " + ", ".join(
                unknown
            )
            logger.error(msg)
            logger.debug("EXIT parse_request (bad table selection)")
            return {
                "target_entities": [],
                "explicit_target_entities": [],
                "merge_scope": mt_scope or dict(_INACTIVE_SCOPE),
                "entity_tables": {},
                "table_selection_notes": msg,
                "interrupt_data": None,
                "errors": [msg],
                "failure": {
                    "node": "parse_request",
                    "error": msg,
                    "error_class": "PermanentError",
                    "disposition": "escalate",
                    "context": {"unknown_selection": unknown},
                },
            }
        selection = wanted
        deterministic_groups = {
            k: [e for e in v if (str(e.get("origin_id")), str(e.get("table"))) in wanted]
            for k, v in deterministic_groups.items()
        }
        deterministic_groups = {k: v for k, v in deterministic_groups.items() if v}
        logger.info(
            "merge_target mode=tables: %d groups selected of %d discovered tables",
            len(deterministic_groups),
            len(_discovered_table_pairs(schemas)),
        )

    # I-1: fetched ONCE here so `_finish` (and only it) reconciles names
    # against the contract; None (unreadable/no destination) means "no
    # contract" and naming stays as computed.
    contract_tables = _destination_contract_tables(state)
    logger.debug(
        "Deterministic groups: %d covering %d tables",
        len(deterministic_groups),
        sum(len(v) for v in deterministic_groups.values()),
    )

    if not deterministic_groups:
        logger.warning("No discovered schemas to group; parse_request has nothing to work with")
        logger.debug("EXIT parse_request (no schemas)")
        return {
            "target_entities": [],
            "explicit_target_entities": [],
            "merge_scope": mt_scope or pre_set_scope or dict(_INACTIVE_SCOPE),
            "entity_tables": {},
            "table_selection_notes": "No discovered schemas — nothing to group.",
            "interrupt_data": None,
        }

    client = LLMClient(llm_config)
    prompts = PROMPT_TEMPLATES.get("request_parsing", {})
    system_prompt = prompts.get("system", "")
    human_template = prompts.get("human", "")

    if not system_prompt or not human_template:
        logger.warning("request_parsing prompt not found, using fallback")
        system_prompt = (
            system_prompt
            or "You name entity groups and extract merge scope from user requests. "
            "Return only JSON."
        )
        human_template = (
            human_template
            or "Request: {user_request}\n\nDiscovered table groups:\n{group_catalog}\n\nOutput:"
        )

    group_catalog = _build_group_catalog(deterministic_groups, schemas)
    # CLAUDE.md hard constraint: prompt substitution is literal str.replace(), never .format()
    user_prompt = human_template.replace("{user_request}", user_request).replace(
        "{group_catalog}", group_catalog
    )
    logger.debug(
        "Prompt loaded (%d chars, truncated to %d)", len(user_prompt), min(len(user_prompt), 500)
    )
    logger.debug("User prompt (first 500 chars): %s", user_prompt[:500])

    def _finish(
        name_map: dict[str, str],
        explicit_keys: set[str],
        merge_scope: dict[str, Any],
        table_selection_notes: str,
    ) -> dict[str, Any]:
        # entity_tables used to be built as a plain {name_map[g]: ... for g
        # in deterministic_groups} dict comprehension. Naming is supposed to
        # be the LLM's only degree of freedom here (per this function's own
        # docstring) — but nothing stopped it from assigning the SAME
        # display name to two different deterministic groups, and a plain
        # dict comprehension lets the second group's tables silently
        # overwrite the first's entry, with no error at the point of loss
        # — only downstream, when the post-condition below (correctly)
        # notices tables are missing. Live-reproduced on Airbus, twice,
        # deterministically for that request's own LLM-naming output
        # (never Boeing's) — root-caused, not "the LLM is flaky": resolved
        # by falling back to the group's own guaranteed-unique deterministic
        # key for whichever group loses a naming collision, so no group's
        # tables are ever dropped, regardless of what the LLM named things.
        used_names: dict[str, str] = {}  # display name -> group_key that holds it
        resolved_names: dict[str, str] = {}  # group_key -> the name actually used
        for g in deterministic_groups:
            proposed = name_map.get(g, g)
            if proposed in used_names and used_names[proposed] != g:
                candidate = g
                suffix = 2
                while candidate in used_names and used_names[candidate] != g:
                    candidate = f"{g}_{suffix}"
                    suffix += 1
                logger.warning(
                    "parse_request: LLM assigned the name %r to both group %r "
                    "and group %r — keeping %r for %r, using %r for %r instead "
                    "so neither group's tables are lost.",
                    proposed,
                    used_names[proposed],
                    g,
                    proposed,
                    used_names[proposed],
                    candidate,
                    g,
                )
                resolved_names[g] = candidate
                used_names[candidate] = g
            else:
                resolved_names[g] = proposed
                used_names[proposed] = g

        target_entities = [resolved_names[g] for g in deterministic_groups]
        entity_tables = {resolved_names[g]: deterministic_groups[g] for g in deterministic_groups}
        explicit_target_entities = [resolved_names[g] for g in explicit_keys]

        # I-1: the destination CONTRACT wins the entity's name and the
        # merge shape. The LLM names groups from the SOURCE table shapes
        # ("public.papers"), and for a benchmark-shaped destination that
        # name has no table — the live dblp_acm flake: it emitted 'paper'
        # where the contract is `publication`, map_fields resolved no
        # columns, and the guardrail (correctly) refused a 0-coverage
        # mapping. Two rules, both deterministic:
        #  (a) a name that resolves to a contract table takes that table's
        #      own name — what EVERY downstream stage keys on anyway;
        #  (b) when the contract has EXACTLY ONE table, every source group
        #      becomes one entity named for it (the destination says: these
        #      sources describe one thing). Ambiguous contracts (several
        #      tables) only get rule (a) — no invented multi-entity split.
        # This is not naming freedom — it is saying the same name the
        # mapper re-discovers one stage down, so the whole run agrees
        # instead of the LLM flake deciding. Two identical runs can no
        # longer disagree at the guardrail: after reconciliation both
        # carry the same deterministic names.
        subject_word = (
            str(merge_scope.get("scope_type") or "") if isinstance(merge_scope, dict) else ""
        )
        contract_list: list[str] = list(contract_tables or [])
        renames: dict[str, str] = {}

        def _strict_resolve(nm: str) -> str | None:
            # FIX-58 F2: identity renames ride ONLY exact name identity or
            # whole-word alias-group membership (the subject-stripped variants
            # stay in play, but each resolves strictly). The compound-token
            # fallback of concept_matches is a RECALL device — the proven leak
            # of the issue #12 root hijack — and is structurally absent from
            # this path.
            if not contract_list:
                return None
            for v in dest_resolution_variants(nm, subject_word):
                r = resolve_dest_table_identity(v, contract_list)
                if r is not None:
                    return r
            return None

        if contract_list:
            # FIX-19/FIX-51: reconciliation also tries the subject-stripped
            # raw category (`company_experience` -> `experience`) via the
            # same reusable strip the mapper uses — strip-by-known-
            # construction against the run's own subject word, never a
            # blind token-split, so the org_founders leak guard holds.
            for name in target_entities:
                resolved = _strict_resolve(name)
                if resolved is not None:
                    renames[name] = resolved
                elif len(contract_list) == 1:
                    renames[name] = contract_list[0]
            # A same-name rename (resolve_dest_table is exact-identity when
            # the name IS a contract table) still folds groups; only a
            # group renaming onto ITSELF changes nothing.
            renames = {k: v for k, v in renames.items() if k != v}
            if renames:
                logger.warning(
                    "parse_request: destination contract wins the entity "
                    "name/shape — %s (destination contract wins over "
                    "source/LLM naming)",
                    ", ".join(f"{a!r} -> {b!r}" for a, b in sorted(renames.items())),
                )
                merged: dict[str, list[dict[str, str]]] = {}
                for k, v in entity_tables.items():
                    merged.setdefault(renames.get(k, k), []).extend(v)
                entity_tables = merged
                target_entities = list(entity_tables)
                explicit_target_entities = list(
                    dict.fromkeys(renames.get(n, n) for n in explicit_target_entities)
                )

        # The hard post-condition: every table discover_schemas found must
        # still be reachable through entity_tables. Membership itself is
        # fixed the moment deterministic_groups was built and naming
        # collisions are now resolved above, so this can only fail if
        # this function has a bug, not because of anything the LLM said.
        discovered = _discovered_table_pairs(schemas)
        if selection is not None:
            # FIX-57 mode=tables: deselected tables are BY DESIGN out of
            # the run — they are not orphans. Only the selection's tables
            # must reach entity_tables whole.
            discovered = {p for p in discovered if p in selection}
        mapped = {(e["origin_id"], e["table"]) for lst in entity_tables.values() for e in lst}
        orphaned = discovered - mapped
        if orphaned:
            # Not an `assert` (silently vanishes under `python -O`) and
            # deliberately raised from OUTSIDE the LLM `try/except` below —
            # see the call site. A failure here must surface as exactly what
            # it is: a bug in this function or in group_tables_into_entities,
            # never as "the LLM call failed".
            raise ValueError(f"Orphaned source tables in parse_request: {orphaned}")

        logger.debug("Extracted target_entities: %s", target_entities)
        logger.debug("Extracted explicit_target_entities: %s", explicit_target_entities)
        logger.info(
            "Parsed request: %d entities (%d explicit), scope = %s, tables = %d",
            len(target_entities),
            len(explicit_target_entities),
            f"{merge_scope['scope_type']}:{merge_scope['subject']!r}"
            if merge_scope["active"]
            else "none",
            sum(len(v) for v in entity_tables.values()),
        )
        # ── FIX-58 F3: identity gate (loud RED, never silent) ─────────────
        # Re-derive — independently of the rename block above — the only
        # names identity may carry: each source group's display name, or its
        # STRICT contract resolution (exact / whole-word alias group; single-
        # table contract collapses all groups onto that one name per I-1(b)).
        # A key outside that set (an alias-table hijack, an LLM coinage, a
        # rename-block bug) plus an explicit target absent from the tree are
        # hard gate failures: same disposition analyze_dependencies uses for
        # "less structure than we need to proceed safely" — set failure +
        # escalate, the run stops at the error gate instead of silently
        # presenting non-source roots at the deps gate (issue #12).
        gate_violations: list[str] = []
        gate_msg = ""
        # Audit every rename the block above applied, INDEPENDENTLY of the
        # resolver that produced it (the gate must catch a resolver bug, so
        # it re-checks the pair against the raw alias primitives, not via
        # resolve_dest_table_identity).
        from src.orchestrator.utils.entity_aliases import _group_of, _norm

        illegal = [
            f"{frm}->{to}"
            for frm, to in renames.items()
            if frm != to
            and _norm(frm) != _norm(to)
            # I-1(b) single-table contract: all groups collapse onto the one
            # contract name — legitimate by the ratified rule (b), and the
            # only non-alias rename the rename block may perform.
            and not (len(contract_list) == 1 and to == contract_list[0])
            and not (
                _group_of(_norm(frm)) is not None and _group_of(_norm(frm)) is _group_of(_norm(to))
            )
        ]
        if illegal:
            gate_violations.append(
                f"identity renames not permitted under the strict identity law "
                f"(exact or whole-word alias-set membership only): {sorted(illegal)}"
            )
        missing_groups = [k for k, v in entity_tables.items() if not v]
        if missing_groups:
            gate_violations.append(f"identity keys with zero source tables: {missing_groups}")
        absent_explicit = [n for n in explicit_target_entities if n not in entity_tables]
        if absent_explicit:
            gate_violations.append(
                f"explicit targets absent from the entity tree: {absent_explicit}"
            )
        if gate_violations:
            gate_msg = "FIX-58 identity gate RED: " + "; ".join(gate_violations)
            logger.error(gate_msg)

        response: dict[str, Any] = {
            "target_entities": target_entities,
            "explicit_target_entities": explicit_target_entities,
            "merge_scope": merge_scope,
            "entity_tables": entity_tables,
            "table_selection_notes": table_selection_notes,
            "interrupt_data": None,
            # Recorded even on a normal (non-degraded) computation so a
            # completed run's capture_from_state can cache this decision for
            # the NEXT run against the same schema/request -- the cache
            # check above is what actually consumes it.
            "_entity_tables_fingerprint": entity_tables_fp,
        }
        if gate_violations:
            response["errors"] = [gate_msg]
            response["failure"] = {
                "node": "parse_request",
                "error": gate_msg,
                "error_class": "PermanentError",
                "disposition": "escalate",
                "context": {
                    "renames": dict(renames),
                    "absent_explicit": [
                        n for n in explicit_target_entities if n not in entity_tables
                    ],
                },
            }
        return response

    # Only the LLM call and the parsing of its response are caught here.
    # `_finish` (called exactly once, below, outside this block) is
    # deliberately NOT inside the try — its post-condition raising must
    # never be caught and re-logged as "the LLM call failed", which is what
    # happened when `_finish` used to be called from inside this block: the
    # AssertionError it raised was swallowed by `except Exception`, logged
    # with a false diagnosis, and `_finish` was then called a second time
    # from the handler, raising the same error uncaught anyway.
    degraded_errors: list[str] | None = None
    try:
        logger.debug("Calling LLMClient.call_json()")
        result = await client.call_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        logger.debug(
            "LLM response received: type=%s, repr=%.300s", type(result).__name__, repr(result)
        )
        if not isinstance(result, dict):
            result = {}

        raw_names = result.get("group_names", {})
        name_map: dict[str, str] = {}
        for group_key in deterministic_groups:
            candidate = raw_names.get(group_key) if isinstance(raw_names, dict) else None
            name_map[group_key] = (
                candidate.strip() if isinstance(candidate, str) and candidate.strip() else group_key
            )

        raw_explicit = result.get("explicit_groups", [])
        explicit_keys = (
            {g for g in raw_explicit if g in deterministic_groups}
            if isinstance(raw_explicit, list)
            else set()
        )

        if mt_scope is not None:
            # FIX-57 A2: explicit contract — the LLM's scope fields are
            # DISCARDED here (it is still asked, because the same call does
            # naming/classification; its answer simply cannot steer scope).
            merge_scope = mt_scope
        elif pre_set_scope is not None:
            merge_scope = pre_set_scope
        else:
            subject = str(result.get("subject", "")).strip()
            scope_type = str(result.get("scope_type", "none")).strip().lower()
            merge_scope = {
                "active": bool(subject) and scope_type not in ("", "none"),
                "subject": subject,
                "scope_type": scope_type or "none",
            }
        table_selection_notes = str(result.get("notes", "")).strip()

    except Exception as exc:
        # Grouping never depended on the LLM (Phase 3.1) — only naming,
        # explicit/inferred classification, and subject extraction did. A
        # failure here degrades to the deterministic keys as their own
        # names and an inactive scope, rather than the empty-entities
        # silent-continue this project has already been burned by twice
        # (Phase 1.4, Phase 1.5): the run can meaningfully proceed with
        # ugly-but-complete entity names, so it does, and says so loudly
        # via table_selection_notes rather than either hiding the failure
        # or stopping a run that doesn't need to stop.
        logger.error(
            "Naming/scope LLM call failed, falling back to deterministic keys: %s",
            exc,
            exc_info=True,
        )
        classified = classify_exception(exc)
        name_map = {g: g for g in deterministic_groups}
        explicit_keys = set()
        # FIX-57: a naming failure must never silently drop an explicit
        # scope contract either (same law as the subject-first path).
        merge_scope = mt_scope or pre_set_scope or dict(_INACTIVE_SCOPE)
        table_selection_notes = (
            f"LLM naming/scope extraction failed ({classify_exception(exc).__class__.__name__}: "
            f"{exc}); entity groups use their deterministic keys as-is and no merge scope was "
            f"extracted from the request text."
        )
        degraded_errors = [f"Request parsing degraded: {exc}"]
        # Not a hard failure (state["failure"]) — the run has usable,
        # complete entity_tables and can continue. classified.disposition
        # is still logged so the pattern (transient vs permanent) is
        # visible without escalating a recoverable degradation to a stop.
        logger.debug(
            "Classified as %s (disposition=%s)", type(classified).__name__, classified.disposition
        )

    response = _finish(name_map, explicit_keys, merge_scope, table_selection_notes)
    if degraded_errors is not None:
        response["errors"] = degraded_errors
    logger.debug("EXIT parse_request%s", " (degraded)" if degraded_errors is not None else "")
    return response
