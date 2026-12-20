# DESIGN — FIX-57: Three Scope Modes (named-company closure / whole-database / chosen tables)

STATUS: DESIGN RATIFIED 2026-12-20 (owner rulings O-1..O-5; O-5 supersedes O-1) — implementation = fixer round 3.
Owner law: UI, REST API and MCP must offer **identical** options. General, origin-agnostic (D-6).
Evidence: `.handoff/fix57_research/{scope_plumbing,closure_capability,surface_symmetry}.md` (three independent read-only audits at `03d25b7`, all file:line).
Predecessor: `.handoff/DECISION_whole_database_er_mode.md` (this document supersedes its blank⇒full prohibition, §8 fact 1 + FIX-31 banner, per owner instruction 2026-12-20).

## 1. Owner rulings (verbatim decisions, 2026-12-20)
- O-1: "ER globally, scope the load to the closure" for named mode (see §5 conflict — pending final ratification).
- O-2: chosen-tables mode auto-includes required dependency parents, clearly labeled at the gate.
- O-3: named mode runs the closure for ALL name-matches together (ER decides which matches are one company).
- O-4: surfaces identical (UI/API/MCP).

## 2. Wire contract (single source of truth, all three surfaces)
```
merge_target: {
  mode: "named" | "full" | "tables",
  company_name?: str,          // required iff mode=named
  tables?: [{origin_id, table}] // required iff mode=tables
}
```
- REST: `merge_target` added to `WorkflowStart` (api/main.py:218-248). ABSENT ⇒ exactly today's semantics (`subject`/`request` paths byte-compatible, zero legacy-test churn).
- Legacy fields deprecate mechanically: `subject` present ⇒ `mode=named`; advanced free-text request kept as a power-user annotation but NO LONGER the scope mechanism (LLM scope branch parse_request.py:461-470 must not run when `merge_target.mode` is explicit — fixes the silent re-scope hazard DECISION §8-fact-1).
- UI: Setup becomes a mode picker: [Named company ▸ name box] [Whole database ▸ confirm banner "all N entity groups / M tables will be merged"] [Tables ▸ multi-select from discovered schema]. FIX-31 blank-forbidden banner (PipelineScreen.tsx:398-415) replaced. First frontend tests in repo history (none exist today) pin the three paths.
- MCP: NEW `start_merge` workflow-level tool whose schema IS `WorkflowStart` (+ status/feedback pair) — today MCP cannot start runs at all (server.py:94-277 = 7 stage primitives; drift already exists: `subject` in impl but not schema). Symmetry law ⇒ tool is built, not waived.
- Profiles pin `merge_target` so a replay can't re-widen scope (profiles.py:44-52 bundle).

## 3. Per-mode semantics
### mode=full (whole database)
= today's inert path (active=False everywhere; scope consumers inert by construction). Explicit declared-none: suppression of the LLM scope branch is the ONLY behavioral change. Gates unchanged.

### mode=tables (chosen tables)
- Selection filters `entity_tables` post-grouping (grouping orphan-check untouched).
- FK/dependency closure at the DEPS gate: chosen set is auto-closed over `column_dependencies` + join-graph edges; every auto-included parent shown as `auto-included (dependency)` (O-2). Refuse-only on true cycles. Replaces the parse_request orphan raise (:389-398) and stops silent alias-resurrection of deselections.
- Out-of-scope domains at the final gate get a NEW reason class `out_of_chosen_scope` + `scope_exempt` list (mirror F3 `coverage_exempt` precedent, load_data.py:540-560,792-800): by-design exclusions must never render as silent withholding (issue #7 / G-13 law); `mapping_coverage` denominator and `would_fail`/typed-ack must ignore scope-exempt domains.

### mode=named (company + relation closure)
Today's shipped scoped-merge (plan_scope per-table match/link_path + fixpoint IN-filter + `_close_subject_family`) is the base. Known gaps to close (closure_capability.md §2):
- G-a: **one route per table** — `_scope_entry_for` keeps only the best path; alternate-route rows are silently missed ⇒ multi-route closure union, with missed-row count reported.
- G-b: all-name-matches closure (O-3): resolve name → candidate root set (all fuzzy matches), union their closures.
- G-c: cross-origin reach: closure edges currently same-origin; declare loud flag when related data exists in an origin the closure can't traverse.
- Destination write layer stays scope-agnostic (tools/load_data.py has zero scope refs) — scope is enforced upstream, per O-1 whichever cut is ratified (§5).

## 4. Shared-record consistency (the reason the cut-point matters)
closure_capability.md §4 (structural, confirmed): ER runs per-entity across ALL spooled rows; cluster ids are membership-hash; two scoped runs containing the same contact fork different cluster ids; entity_map only rescues exact re-see; destination dedup is subject-entity-only; resolve_cache is scope-subject-keyed. Whatever §5 decides, these must be fixed: cross-subject destination dedup (all entities, not subject-only) + resolve_cache key includes scope or is disabled for scoped runs (loud).

## 5. RESOLVED — cut point for named mode (owner ruling O-5, 2026-12-20)
Owner ratifies **Option Y**: extraction-time closure (read only the closure; size discovered per-company via the value-verified join graph walked to fixpoint; scope gate shows per-table planned row counts, incl. newly-counted alternate-route rows and cross-origin flags) + ALL §4 consistency fixes shipped together: all-entity (cross-subject) destination dedup, scope-aware resolve_cache key, decision-memory replay. Option X (full-read + load-prune) rejected. O-1 superseded by O-5.
Original conflict record (for the archive): Owner ruling O-1 had said ER globally, filter at LOAD; the closure audit (closure_capability.md §4) showed load-time-only filtering never avoids the reads and fights FK translation, while the consistency worry behind O-1 is independently fixable — owner accepted Option Y after a worked DISH/John-Smith example.
Owner ruling O-1: ER globally, filter at LOAD to the closure.
Engineering finding (closure lane, §4/recommendation): load-time-only filtering NEVER avoids the reads (extraction already pulled everything) and fights the FK-translation/contract machinery; whereas the shipped extraction-time closure already avoids the reads and the consistency risk it creates (§4) is fixable independently.
- Option X (O-1 as given): full read + full ER every named run (cost = whole-DB run), then closure filter at load. Simplest correctness story, highest cost, needs NEW load-time closure code + the §4 fixes anyway.
- Option Y (recommended): keep hardened extraction-time closure (multi-route, all-name-matches, cross-origin flag) + ship ALL of the §4 consistency fixes (cross-subject destination dedup, scope-aware cache key, decision-memory replay). Same consistency guarantees, much cheaper runs; residual risk = two runs' ER decisions can differ, neutralized by dedup + memory at destination.
Cost difference is material: named mode on diffbot-size data = ~4k vs ~52k records read, ER work proportional. Owner ratifies X or Y.

## 6. Tests/acceptance for the fixer round
- Wire: `merge_target` accepted/validated on all 3 surfaces; absent ⇒ byte-identical legacy behavior; explicit mode ⇒ LLM scope branch provably dead (new test; must keep test_parse_request_node.py:905 green).
- mode=full: full-DB run with blank picker == today's advanced full run on same fixtures.
- mode=tables: auto-close + labels; `out_of_chosen_scope` never renders as silent withheld; ack/mapping-coverage math exempt-scope domains.
- mode=named: multi-route closure finds a row only reachable via the dropped alternate route (new fixture); all-name-match union closure (DISH-shape fixture, general vocab only); cross-origin flag fires.
- §4 fixes: same contact in two scoped runs lands ONE destination row after dedup (integration, local PG).
- MCP start_merge: parity matrix test — same body yields same scope state on UI/REST/MCP.
- Ledger: update DECISION_whole_database_er_mode.md with an amendment block (owner GO here) + FIX-57 entry in FIX_MASTER_LEDGER.
