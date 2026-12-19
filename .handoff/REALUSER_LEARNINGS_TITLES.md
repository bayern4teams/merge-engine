# REALUSER run learnings — TITLES INDEX (2026-12-17)

One-line titles of everything we understood/learned from the real-user UI runs so far. Titles only — full evidence lives in the referenced files. NOTHING in this list may be forgotten when the reviewer pass happens.

## Issues (each has a full root-cause file)
1. Issue #1 — Start Merge disabled: UI `canStart` gating + the string "merge request is null" never existed in source (`REALUSER_issue1_start_merge_rootcause.md`).
2. Issue #2 — Run #1 preflight died on destination auth: `FATAL: password authentication failed for user "postgres"`; `ER_TEST_PG_*` proven to be ORIGIN credentials, not destination (`REALUSER_issue2_preflight_dest_auth.md`).
3. Issue #3 — Chicken-and-egg: preflight writability probe `CREATE TABLE`s into a schema it never creates; the app's only `CREATE SCHEMA` sits on the write path preflight guards; my earlier wrong "schema self-created, no pre-creation needed" claim corrected (`REALUSER_issue3_preflight_writable_schema.md`).
4. Issue #4 — Empty destination contract produced a NORMAL-LOOKING review screen with a dead verdict: 0/12 categories mapped, structurally-zero schema changes (mapper forbidden by prompt+code+tests), zero WARNING signal, only fail-closed defense at load time AND defeatable into silent key-only "inserted=N success" garbage, P17 defect reporter blind to fully-empty schemas; trigger was operator-side (forgot the mobin_schema_v8 structure clone) but the app-side design gap is real (`REALUSER_issue4_empty_contract_dead_verdict.md`).

## Benchmark-interpretation findings
5. Bench diffbot destination contract contained ONLY company+person tables (harness pre-created fixed DDL) → 10 of 12 diffbot categories were unmappable in EVERY bench run by contract — part of diffbot's bench failure history is destination-contract incompleteness, not ER quality; scorecard diffbot rows must be read with this layer.
6. Diffbot family never completed in bench: 13/13 final-status runs failed; diffbot solo 0/3.
7. flagged_clusters gate paired slice: 100% genuine for company (371 chinook / 916 zoominfo_linkedin), 97% misfire for person (75/77) — gate quality is entity-type-dependent.
8. Bench always resolved ALL entities: 76/77 runs full-scope (`scope = none`) — the whole-database path was real in bench, never one-entity.

## This-run (2026-12-17) positive validations
9. Whole-DB semantics proven live through the real UI for the first time: 13 tables discovered, 12 entities, `scope = none`, full re-merge.
10. Dependency gate placement is excellent: interrupts at ~t+40 s before ANY extraction/LLM spend; LLM-verified tree (08:06) matched independently machine-verified ground truth; owner approved.
11. Mapping LLM exonerated on the empty contract: 92 skips were truthful, fully-valid structured answers to a literally empty destination-schema prompt block; its 5 hallucinated maps were correctly rejected by our resolver — not an I-2 parse artifact.

## The dependency-gate LLM timeout event (08:54 run)
12. `Dependency analysis failed: Request timed out.` after 363 s — the LLM WAS attempted (service up), every model in the 9-model fallback chain timed out at the old 60 s/model budget; root suspect = shared inference host (`.45:8000` confirmed shared by owner); server-side queue depth unverifiable from laptop (permanent no-touch rule on that host).
13. CORROBORATION: my own two delegated verifier agents died the same way in the same window (572 s and 104 s model-response interruptions) — the congestion hit every client, app and tooling alike.
14. The programmatic fallback has NO dependency signal on constraint-free sources: coverage matrix = 0 entries (it consumes declared FKs; the diffbot scrape has none), fallback tree showed EVERY category as root (owner's UI testimony) — for diffbot, the LLM was the ONLY dependency-structure signal; fallback order is flat and materially wrong.
15. join_graph type-guard defect: candidate generator proposes type-incompatible inclusion probes (`created_at` datetime → `techid` text), producing dozens of wasted `DataError: invalid input` queries per run (`join_graph.py:515` DEBUG spam).
16. UNRESOLVED (verifiers interrupted, must be redone): (a) exact 363 s budget math across the 9-model chain + whether a deterministic value-inclusion topological ordering can match the LLM tree without LLM; (b) honest dbig verdict for the dependency-ORDERING gate (helps / marginal / do-not-depend).
17. Config mitigation applied before restart: `llm.timeout 60→180`, `llm.max_retries 2→4` (owner-directed; config only, no code) — tolerance for shared-host congestion, not a fix for it.

## Improvement decisions recorded (docs only, zero code changed)
18. DECISION §11 G-1..G-4 — dependency-gate improvements with ownership split: G-1 per-edge evidence panel (dbig numbers + own-data fallback), G-2 polymorphic-candidate detector (dbig-side), G-3 per-profile edge memory (ours), G-4 OFFSET-pagination speed (ours, low prio) (`DECISION_whole_database_er_mode.md` §11).
19. DECISION §11 G-5..G-6 (from issue #4, ours): G-5 preflight must FAIL on 0 contract tables before any LLM spend; G-6 all-zero mapping verdict must be a RED typed-ack gate, P17 emptiness-blindness removed, silent key-only insert path closed.
20. Binding principle (non-skippable): dbig data = display hints/proposals only; every evidence number needs an own-data fallback; no quality gate may depend on an external service; gates stay run-own-data-only; app must remain origin-agnostic (D-6, owner's words: general, not database-specific).
21. db-catalogue status: conditionally usable (schema/role/constraint/defect catalogue), NOT a relationship oracle (their live precision 5/21 true, false candidates 100% cross-source); owner approved use (2026-12-17) with activation owner-scheduled; two team messages sent (msg #1: 9 asks incl. random sampling, polymorphic edges, RI-defect report, reachability/keys, origins-catalogued prereq, decisions-over-HTTP, 3 verified code-drift fixes; msg #2: G-1 evidence-values API, G-2 confirm, G-3 promotion endpoint, free precision-harness offer) (`dbig_TEAM_MESSAGE.md`, `dbig_TEAM_MESSAGE_2.md`).

## Owner-process lessons
22. Six `v8_*` destination schemas MUST get mobin_schema_v8's STRUCTURE (LIKE … INCLUDING ALL, zero rows) before Start Merge — the original run-plan step that was skipped on my wrong claim; also fixes issue #3's gate and issue #4's empty contract at once.
23. The app process persists across "reruns" (new workflows, same pid); config edits need a real restart to take effect.

## Late additions (2026-12-19 restart + rerun)
24. join_graph candidate generator has NO column-type guard: `created_at` datetime probed against text `techid` -> dozens of wasted `DataError` queries every run (`REALUSER_issue5_join_graph_type_guard.md`).
25. `llm.timeout`/`llm.max_retries` are DEAD keys for UI workflows: `_load_llm_config` (graph.py:1057-1075) rebuilds the runtime dict from a whitelist that omits them; UI run_config whitelist omits them too — file values silently dropped, client defaults to 60s; config file documents them as live (config lies about effect) (`REALUSER_issue6_timeout_config_dead_key.md`).
26. Consequence: dependency-tree LLM call timed out AGAIN 2026-12-19 08:36 (60 s/model) => second consecutive UNVERIFIED all-root fallback tree on diffbot; raising the timeout needs the 2-line whitelist patch (code change — needs owner GO or fixer round).

## Deep-research resolution (2026-12-19, closes open item #16)
27. RESOLVED #16(a): the app ALREADY has an algorithm-first dependency path returning trees with 0 LLM calls — three verified defects (mutual-tier both-direction cancellation; fallback consuming only the FK matrix and using the join graph only to REFUTE; DataError-killed typed probes) force diffbot onto the LLM and into the all-roots UNVERIFIED fallback; our own logs prove 7/~11 correct edges algorithmically; fix = 3 edits (~40 LOC) in FIXER_patch_dependency_algorithm_first.md; proposed D-8 = algorithm-first, LLM demoted to tie-breaker.
28. RESOLVED #16(b): dbig for the dependency-ORDERING gate = DO-NOT-DEPEND (first-rows-biased sampling by their own admission, capped-token lower-bound containment, name-heuristic direction, zero topological/order primitive in their API — join-paths undirected by construction); dbig remains right for no-credentials sources and cross-source pre-screening only.

## Mapping-gate audit, 2026-12-19 (issue #7)
31. Field-mapping verdict C-: 8/25 clean; three load-corrupting classes — cross-table GHOST-ROW fan-out into `experience` (guard only covers primaries), raw origin-id into FOREIGN UUID endpoints (I-15 family; FK-back overwrite protects only intra-entity), boolean/JSON text into ENUM columns (gate self-contradicted: skipped the identical concept elsewhere); per-row dest_table IS honored at load (tools/load_data.py:321).
32. mobin_schema_v8 is a GENERIC ENTITY warehouse: 5 diffbot domains (financial/investment_round/investor/technographic/employee_category) have NO destination table at all -> out-of-contract by structure (owner decision: fix clone vs accept loss); 2 categories (company_experience->experience, company_industry->company_classification) exist but alias resolution can't bridge them (app bug); extracted work for withheld categories is pure waste.
33. WORST GATE HONESTY FINDING: `_out_of_contract_coverage_entities` exempts exactly the zero-coverage entities -> coverage invariant PASSES and final approval shows a HEALTHY metric while 5-7 whole domains are silently withheld at load (logger.error only). Fixer asks: RED withheld-entities block in final approval; ghost-fan-out guard extended to non-primary contract tables; enum-domain value checks; cross-table UUID mappings auto-demoted without FK-back. dbig-for-mapping verdict: DO-NOT-DEPEND (no roles, no API profiles, no column lineage without OpenLineage) — earlier role claim withdrawn; optional single ask: Profile read-through endpoint.
