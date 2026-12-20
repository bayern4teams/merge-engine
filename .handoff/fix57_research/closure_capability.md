# fix57 — Relation-closure & table-selection capability (tip 03d25b7)

READ-ONLY lane. All evidence from reading the tree at 03d25b7; line numbers are tip lines.

## Bottom line

Mode A ("named company → closure") is **already the engine's flagship scoped-merge feature**, not a green-field:
`merge_scope` → `plan_scope` (per-table match/link_path plan over a value-verified join graph) →
`extract_data` two-phase fixpoint walk with IN-filters and self-edge family closure. Mode B (whole DB) is the
default unscoped path. Mode C (chosen tables only) is **structurally forbidden today** by a fail-loud invariant
in parse_request. The main *real* gaps for the owner's three modes: (1) single-route-per-table scoping (closure
completeness), (2) ER candidate pools are per-run/scope, so shared records across company-scopes can fork
identities — partially mitigated by the destination `merge_engine_entity_map` ledger, and (3) no FK-closure
guard or explicit deselect path for a user-chosen table subset.

---

## 1. What relationship structure the engine already knows

### 1.1 The join graph — real, value-verified, per-origin
`src/mcp_server/tools/join_graph.py`
- `JoinEdge` (:82): directed child→parent edge, `confidence ∈ {heuristic, probable, verified, declared}` with
  `overlap_ratio`; `_CONFIDENCE_RANK` (:62) ranks trust (heuristic < probable < verified < declared).
- `build_join_graph` (:602): two tiers.
  - **Tier 1 declared FKs** (:648–676) from discovered schemas — authoritative on PostgreSQL, *always empty on
    ClickHouse/MongoDB* (clickhouse.py:248, mongodb.py:172 — noted in the module docstring :16–19).
  - **Tier 2 inclusion-dependency (IND) discovery** (:678–717): per-column distinct-value sampling
    (`sample_distinct_values`, capped at `_DEFAULT_SAMPLE_SIZE=500`), candidate = parent-unique, scored by
    containment |child∩parent|/|child|, cut at the largest score gap (`_cut_at_cliff` :577) — **reads no names**;
    the old `<table>id` name tier was deliberately removed (docstring :20–26).
  - So today it finds `Experience.companyID → Company.id`-style keys, parent-id columns, and shared-key joins
    **by data containment**, regardless of naming — given a live connector (without one, tier 2 proposes
    nothing; :672–679).
- `find_paths` (:1110): BFS shortest paths between two (origin,table) nodes, ≤`_DEFAULT_MAX_HOPS=6`, ranked by
  hops/confidence/fanout. `JoinPath` (:992) carries fanout & min-overlap.
- `derive_relationship_edges` (:772) — **row-level typed edges**: `DIRECT_PARENT`/`ULTIMATE_PARENT` from
  self-INDs (parent pointers, cycles listed not broken) via `_walk_hierarchy` (:727), `RELATED` from junction
  tables. Computed in the dependency stage (analyze_dependencies.py:166–175) and **reported at the gate only**
  (graph.py:610 `relationship_edges`; human_nodes.py:83 shows cycles; no consumer downstream).
- `classify_junction_and_weak_tables` (plan_scope.py:572): junction = *minimal unique column combination equals
  the union of ≥2 FK columns*; weak entity = minimal key mixes FK + discriminator. Surfaced as `state["table_roles"]`
  (analyze_dependencies.py:155–202) — "Proposed at the dependency gate … never acted on" (:155–157).

### 1.2 Entity-level dependency machinery
`src/orchestrator/nodes/analyze_dependencies.py`
- `_join_graph_to_dependency_tree` (:724): entity-level dependency tree built from verified join-graph edges
  (FrugalGPT cascade: graph first, LLM only for what the graph can't cover, :730–740); mutual-direction pairs
  arbitrated by evidence tier (`_TIER_RANK` :41–48). `extraction_order = topological_sort(tree)`
  (utils/dependency_sort.py).
- `_extract_declared_column_dependencies` (:908): declared FKs as table/column-level edges (`column_dependencies`
  state key, profiles.py:53 cached with the tree).
- **Entity-level only**: the tree orders *entities*; there is no table-level closure operation anywhere that
  auto-adds parent tables.

### 1.3 Selection & override layers
- `select_entity_tables.py`: entity→tables. Heuristic alias floor + LLM that may only ADD (drop-invented) (:146–265).
  `build_table_catalog(include_foreign_keys=True)` (:36) exists for the scope planner — selection itself doesn't
  use FKs (:42–47).
- parse_request: deterministic grouping of **every discovered table** into entity groups; LLM only names them
  (parse_request.py:440–470). Destination contract can rename/fold groups (parse_request.py:340–381).
- HITL overrides: the dependency gate accepts an edited `entity_tables` (workflow_manager.py:1394–1404,
  `_sanitise_entity_tables` :1131 validates existence only — **no coverage/closure check**) and the scope gate
  accepts an edited `scope_plan` (:1408–1411). Custom dependency links are validated per column (:1189+).
- Profiles: `PINNED_KEYS` includes `entity_tables` (profiles.py:64–70); `CACHEABLE_STAGES` bundles
  entity_tables+target_entities+merge_scope, plus `dependency_tree` and `join_graph` artefacts with
  schema-shape fingerprints (profiles.py:44–55, plan_scope node :45–61 reuse on fingerprint match).
  `apply_profile` only fills unset keys (profiles.py:277–300).

### 1.4 Destination-side introspection
`src/mcp_server/connectors/postgresql_destination.py`
- `get_foreign_keys` (:346) column→ref_table for load-time FK translation; `get_unique_constraints` (:378)
  (set-home vs satellite arbiter); `_fk_targets_for_column` (:429) keeps *all* targets of one column (the
  entity/knowledge-graph destination gives one column two FKs); `get_entity_supertype_chain` (:461) walks
  PK→FK→PK up to `entity` (ancestor rows must exist before a leaf row — auto-created by
  `ensure_entity_chain`, mcp load_data.py:451–458).
- `get_entity_map`/`save_entity_map` (:1319/:1337): the persistent **`merge_engine_entity_map`
  (entity_type, record_id → cluster_id)** ledger — cross-run identity ("re-runs update, not duplicate").
- `read_entity_rows` (:724) bounded destination read for dedup; `er_idempotency` table (:1628).
- `dest_family.py`: destination FK **family walk** — `build_family_map` (:~40–130) builds the one-hop FK family
  then *removes* supertype ancestors/item-keyed fact tables; `provisioned_tables` (:145) excludes DB-provisioned
  tables (supertype ancestors, PK-is-FK facts, `*_history` mirrors) from mapping. This is a **closure walk used
  to EXCLUDE, never to auto-include**.

> Note on the lane brief's premise "dependency-closure auto-inclusion exists for destination contract tables
> (G-5 preflight)": I could not find such an auto-inclusion in preflight.py (its checks are connectivity /
> writability / LLM / disk only, preflight.py:300–420). "G-5 family" in-code refers to the FIX-19 **fail-loud
> contract** comments (map_fields_node.py:368). The closest real mechanisms are (a) `ensure_entity_chain`
> auto-writing supertype *rows* at load, and (b) out-of-contract coverage **exemption** by name
> (orchestrator load_data.py:540–577). No table-subset auto-include exists anywhere.

---

## 2. Mode A — named company → closure: what exists, what's missing

### 2.1 The machinery (all live, on the default path)
1. **Scope capture**: UI subject box sets `merge_scope = {active, subject, scope_type:"company"}` directly
   (graph.py:860–890, "subject-first mode"); otherwise the parse LLM derives subject/scope_type from free text
   (parse_request.py:462–470). scope_type is an entity concept, not hard-wired to company
   (plan_scope node defaults `"company"` only as fallback, nodes/plan_scope.py:34).
2. **Plan** (`plan_scope` node + tool): per target entity, per subject origin, one entry per (origin, table):
   `mode:"match"` (subject's own tables, name-column LIKE) or `mode:"link_path"` (N-hop path from
   `find_paths`/`traverse_subgraph` through the verified graph). LLM proposals are *sanitized against the real
   graph* — every hop must be a real `JoinGraph.find_edge` or the entry is dropped (plan_scope.py:674–720,
   docstring :20–26). Heuristic floor always computed (:161–274); a dependent table with **no route is left
   out**, never extracted whole (:173–177). v3 alternative engine behind `scope_config.engine=="v3_discovery"`
   (:850–869; default off, config.yaml scope section, max_hops:6).
   `self_links` (subject-table parent-pointer self-INDs, `_self_links_for` :361) ride on match entries.
   `probe_subject_candidates` (:1065) previews matched rows for the "did you mean Novatech?" gate.
3. **Gate**: `_scope_router` (graph.py:287–293) shows the scope gate only for active+plan; humans can edit the
   plan (incl. disabling high-fanout paths — checked-unchecked semantics, extract_data.py:374–386).
4. **Extraction = the closure walk**: two-phase fixpoint (extract_data.py:178–220 read of plan;
   `subject_seed_values` per origin/column :226–288; `_resolve_link_path` :872–938 queries each hop's
   `to_table` with chunked `IN` filters — scratch-table subquery for big lists on ClickHouse (:904–912) —
   projecting the next hop's seed column; the final hop becomes the entity table's own filter (:455).
   `_close_subject_family` (:985–1091) closes the subject table's self-edge to a **bidirectional fixpoint**
   (descendants via child_col IN, ancestors via pk IN parent_col), adds family rows to the spool and extends
   the seed sets so dependent paths fire from the *whole family* (motivated by "google_v1: 2/10 family
   companies", :991–993; failure is an error, never a thin family, :1059–1066).
   Fail-loud: scoped run + empty plan = STOP, never fall through to full extraction (:195–221).
5. **Downstream scope-awareness**: destination dedup injection for the subject entity's existing rows so a
   re-merge updates in place (resolve_entities.py:603–700); a load-time guardrail pausing a scoped run whose
   subject clusters all self-singleton (load guardrail, orchestrator load_data.py:54–97); reconciliation report
   marks the subject entity (load_data.py:120–121).

**Answer to "can join_graph find rows related to a company id today?"** — yes, structurally: declared FKs +
IND-verified edges (companyid-style, parent ids, junction pair columns all surface as edges without name help),
N-hop paths, junction classification, row-level DIRECT_PARENT/RELATED edges. It is *table-and-column* planning +
value-set walking, not a generic graph query — bounded by max_hops=6 and the plan's chosen edges.

### 2.2 Closure gaps (measured, not hypothetical)
- **One route per table**: `find_paths` returns many paths but `_heuristic_plan` keeps only `best`
  (plan_scope.py:225–236); `traverse_subgraph` provenance keeps one BFS parent per node; extraction's
  `_scope_entry_for` takes the **first entry** per (origin, table) (extract_data.py:854–868). Rows of a table
  reachable *only via a second route* are silently out. A true row-closure ("EVERY related row") needs the
  union of routes — the entry shape is already a list per entity, so OR-ing multiple `link_path` entries per
  table is a contained change (plan entry + `_scope_entry_for` → filter merge).
- **Bench-measured reachability**: docs/BENCH_STAGE0.md:36–51 — scoped google_v1 run reached 2 of the truth's
  10 family companies; "the bottleneck is scope, not ER"; BENCH_DECISIONS.md:80–98 attributes the 2/16 loss to
  the seed-column gap (since fixed: `required_seed_columns`, extract_data.py:226–276) and missing family closure
  (since fixed: `_close_subject_family`) — but the bench scorecard predates both fixes; the scoped bench rows
  are "scope-plumbing tests, not ER tests" and should be re-measured before claiming closure parity.
  Bench harness supports a scoped variant: `run_driver.py --request scoped` (run_driver.py:211,261;
  truth `steps/scope_rows.csv` = expected in-scope row set; score.py:122–123 already diffs
  scope_expected vs scope_reported).
- **Scope_type ≠ company is unproven** end-to-end (the plumbing is concept-generic, but subject-table
  discovery leans on `concept_matches` aliases; cross-origin reach is per-origin only — cross-origin
  "same entity" is explicitly the entity_grouping's job, join_graph.py:88–91 — a company that exists in two
  origins gets no join path between its halves; resolution, not the walk, glues them).

---

## 3. Mode C — chosen tables only: not safe today, cheap to make safe

**Today it is forbidden by design.** parse_request's hard post-condition: every discovered table must be
reachable through `entity_tables` — `raise ValueError(f"Orphaned source tables…")` (parse_request.py:389–398),
raised outside the LLM try so it can't degrade. The whole pipeline assumes whole-DB coverage
(extraction_order over all entities; `target_entities` includes inferred wildcard entities).

Two escape hatches exist but are unguarded:
1. Dependency-gate `entity_tables` edit (workflow_manager.py:1394) — sanitised for *existence* only
   (:1131–1178), no closure/coverage re-check. Worse: an entity emptied by the user falls back to the
   **alias heuristic** at extraction (`if not table_candidates: _find_entity_tables(...)`,
   extract_data.py:294–296) — deselected tables can silently come back.
2. Profile-pinned `entity_tables` (profiles.py:64–70) can carry a stale subset, but apply only fills unset
   keys and the orphan check ran earlier in that run.

**What dangling FKs cost if a subset were allowed:** the engine currently *survives* missing parents by
**nulling** unresolvable FK values at load (`_translate_foreign_keys`, mcp load_data.py:233–275: "the child
row is still worth keeping, the unresolvable link is not"; nulling is *mandatory* when the referenced entity
has zero clusters this run, :253–262) and `ensure_entity_chain` auto-creates only destination supertype rows.
So a naive subset loses relationship values silently-but-reportedly — the opposite of what a "chosen tables"
mode should do without consent.

**Can the dependency analyzer serve Mode C?** Yes, with the pieces on the shelf: `column_dependencies`
(declared FKs, analyze_dependencies.py:908–928) + the IND join graph give a per-(origin,table) FK edge set;
`topological_sort` already orders loads. A table-level closure is mechanical:
- upward closure: for each selected table, auto-include every table referenced by its FK/IND edges (parents,
  and junction partners when a junction's minimal-unique-FK-union role says two parents define its rows —
  classify_junction_and_weak_tables, plan_scope.py:572–590);
- refusal: selected child whose parent stays excluded → surface as an explicit "these FK values will be
  nulled" gate row (the load already does exactly that), rather than discovering it in the reconciliation
  report.
This reuses `dependency_tree`'s sibling structures, not the entity-level tree itself (entities ≠ tables).
Required companion change: relax the orphan invariant to "assigned **or explicitly deselected**"
(parse_request.py:389–398) + kill the heuristic-resurrection fallback for user-nulled selections
(extract_data.py:294–296).

---

## 4. ER inside a subset vs ER global + scope the LOAD only

**Resolution is per-entity across ALL extracted rows of that entity, per run.** Evidence chain:
- Spool: one DuckDB table per (run, entity): `rows_<entity>` / `clusters_<entity>` / `unified_<entity>`
  (spool.py:93–101); `entity_rows(state, entity)` = `read_all` of that whole table (spool.py:494–499).
- resolve node: `records = entity_rows(state, entity_type)` plus **cross-table pooling** of every
  concept-matching spooled table, written back under the concept name (resolve_entities.py:259–284). Blocking,
  scoring, clustering (and Splink) run against that pooled set; nothing partitions by company or by scope.
- Cluster id = `deterministic_uuid(entity_type, *member_ids)` unless a member already has a destination id
  (`_assign_cluster_id`, mcp resolve_entities.py:4115–4137, docstring explicitly: subset runs legitimately
  change membership-derived ids); ids are reused from `known_cluster_ids` = the destination
  `merge_engine_entity_map` ledger (orchestrator resolve_entities.py:232,702–735; postgresql_destination.py:1319).
- `resolve_cache` (cross-run matching cache) is keyed by a content hash that **includes the scope subject**
  (resolve_cache.py:1–16) — two company-scoped runs never share a cached cluster set.

**Consequences for per-company-scoped ER (subset ER):**
- Same record reappearing in another company's scope: same `origin:table:row` record_id → ledger hit → same
  cluster id → UPDATE, not duplicate. ✅ (This is the ledger's whole purpose.)
- **The dangerous fork**: contact r1 (reached via company A's scope) clusters to id X; person r2 — the same
  real person, but only linked to company B — never met r1 because r1 wasn't in B's candidate pool → new id Y
  → destination holds two rows for one person. No matcher could have merged them (different runs), and no
  ledger entry existed for r2 to redirect it. The pool is scope-bounded *by construction of the extraction
  filter*, so shared contacts/investors that attach to several companies **are resolved inconsistently across
  scoped runs** — exactly the risk the owner asked about, and it is structural, not a bug.
- Partial mitigation is already written but subject-only: destination-row injection is "only for a scoped
  merge, only the subject entity, only rows whose text matches the subject" (resolve_entities.py:613–616).
  Dependent entities get no destination-candidate re-injection.
- Global ER + scoped LOAD inverts this: candidate pool is the whole DB (correct clustering), but (a) it pays
  full extraction — the entire reason the spool exists is the 43M-row table (spool.py:1–15) — and (b) load-side
  filtering must itself be closure-consistent or the existing FK translation will **null links to
  non-loaded parents** (mcp load_data.py:253–262), shipping companies without their already-resolved
  contacts. (c) destination contract refusal/exemption machinery already complicates partial loads
  (orchestrator load_data.py:540–577).

**Verdict:** subset-ER across separate scoped runs is the riskier of the two; whole-DB ER for every
"everything about X" run is too expensive at the scale the spool was built for. The right cut keeps ER
*inside the extracted closure per run* and spends its identity-consistency budget on the ledger + wider
destination dedup, which already exist as seams.

---

## 5. Recommended architecture (where to cut)

**Cut at extraction time (keep today's shape), with closure-hardening; do NOT move scope to load time.**

1. **Mode A = existing scoped merge, hardened to true closure.**
   - Multi-route: let `plan_scope` emit several `link_path` entries per (origin,table) (union/OR of
     `IN`-filters in `extract_data`; `_scope_entry_for` → find-all + filter-OR). Shortest-path ranking stays
     for gate legibility; add an "n other verified routes exist" hint so the gate can approve widening.
   - Make `scope_type` first-class beyond company (anchor discovery already refuses name-equality
     auto-pick: entity_extraction_v3 `discover_anchors`, :30–33; the v3 `TraversalPolicy` caps + context
     scores are the right way to bound a general anchor closure — promote `engine=v3_discovery` once it
     re-measures ≥ v2 on the scoped bench rows, `truth/steps/scope_rows.csv` is already the truth format).
   - Widen destination dedup injection from subject-only to any dependent entity whose seed values overlap
     destination rows (reuse `read_entity_rows` + name/seed match) — cheapest defense for shared contacts;
     the `merge_engine_entity_map` ledger + `_assign_cluster_id` min-known-id tie-break stay the last line.
   - Re-run the scoped bench (google_v1 etc.) post-`_close_subject_family` before quoting reachability
     numbers — BENCH_STAGE0's 2/10 predates the family-closure fix.
2. **Mode B = status quo (unscoped)** — merge_scope inactive → whole tables; already exact.
3. **Mode C = selection-time cut + FK-closure guard.**
   - Relax the orphan invariant to "assigned or explicitly deselected" (parse_request.py:389–398); carry an
     `excluded_tables` state key from the deps gate.
   - New small preflight step over `column_dependencies` + join graph: auto-include FK/IND **parents and
     junction partners** of chosen tables (report what was added and why, in `table_selection_notes`), and
     refuse (or force an explicit "null these FK columns" approval) for selected children with excluded
     parents — matching, at the gate, what `_translate_foreign_keys` would silently do at load.
   - Fix the silent-resurrection: user-nulled entity selections must not fall back to `_find_entity_tables`
     (extract_data.py:294–296).
   - ER then runs over the chosen subset globally (one run, one pool) — the Q4 fork only bites across
     *separate* runs, so Mode C is ER-safe as long as it's one run per chosen set.
4. **Load-time filtering: reject as the primary cut.** It never avoids the read (the cost scoping exists for),
   fights the atomic-load + contract machinery, and requires a second closure computation anyway to keep FK
   links from being nulled. Its one advantage — a global candidate pool for ER — is better bought per §5.1's
   destination-dedup widening than by paying full extraction per scoped run.

### Key files
- `src/mcp_server/tools/join_graph.py` — edges/IND/BFS/row-edges (the closure substrate)
- `src/mcp_server/tools/plan_scope.py` — per-table scope plan; sanitize-vs-graph; junction roles
- `src/mcp_server/tools/entity_extraction_v3.py` — capped subgraph traversal/anchors/cost preview (flag-gated)
- `src/orchestrator/nodes/extract_data.py` — the closure walk (seed capture, `_resolve_link_path`, family closure)
- `src/orchestrator/nodes/parse_request.py` — subject/scope derivation + whole-DB orphan invariant (Mode C's blocker)
- `src/orchestrator/nodes/resolve_entities.py` + `spool.py` + `mcp resolve_entities.py::_assign_cluster_id` — per-run per-entity ER, entity_map ledger
- `src/mcp_server/connectors/postgresql_destination.py` — FK/UNIQUE/supertype-chain/entity-map introspection
- `src/mcp_server/tools/dest_family.py` — destination-side family walk (exclusion-shaped today; the pattern to reuse for Mode C inclusion)
