# FIX MASTER LEDGER — everything proven on wf_5ef1d278/wf_f7317c1b/wf_213a7bdc/wf_c45822d1
**Single source of truth for the fixer wave.** Every item = proven defect or ratified design with
evidence. Evidence pointers: `.handoff/` docs (issue files, DECISION_whole_database_er_mode.md §1-§26,
REALUSER_LEARNINGS_TITLES.md #1-#42, forensic replay `.handoff/forensics_c458/`,
REALUSER_adjudication_wf_c45822d1.md, DESIGN_field_cardinality.md, MAPPING_LANGUAGE_REGISTER.md,
FIXER_patch_*.md) + `logs/debug.log` + `.tmp/hermes_probe_c45822d1*.json` + run spool
`logs/spool/wf_c45822d1.duckdb`.

STATUS LEGEND: [OPEN] must implement · [VERIFY] may already exist on feat/part1-fixes — code-audit
first, skip with file:line proof if done · [DESIGN] design doc exists, implement it.
STEP 0 (mandatory): for EVERY item, audit the current code, write DONE/OPEN + file:line into the
FIX_ROUND.md ledger entry BEFORE touching anything. Do not re-implement what exists.

Owner laws (binding, verbatim intent):
- "unmerged is much better than merged because with wrong merged we lose data" -> every guard defaults
  to separation/flagging, never to merging.
- "app should completely be general not database specific" -> no destination/source names in src;
  destination specifics ONLY in declarative profiles (arch-lint item FIX-56).
- "no column add to destination at all" -> loader never invents columns/tables (pending_schema_changes
  must stay empty for mobin).
- "we should not implement what db-catalogue could handle, we only tell them" -> no dbig client work.
- Never lower match thresholds to reduce review load; determinism + calibration first.

## A. ER MATCHER — scoring bypasses & megaclusters (root cause = 4 bypass rules, replay-proven)
Evidence for A-block: forensics_c458/REPORT.md (real scorer replayed on run's own pairs) + adjudication sheet.
1. [OPEN] FIX-01 B1 domain det-match guard: `_exact_match_reason` resolve_entities.py:1722-1735 gives
   1.0 on equal registrable domain WITHOUT name check (directvdealer-29: 251/251 edges 1.0 model=0.0;
   Boeing 30/36). Guard: domain-equal => 1.0 only with at-least-weak name agreement; aggregator cap:
   domain shared by >N distinct normalized names => NOT identity (frequency table from corpus).
2. [OPEN] FIX-02 B2 three-way promotion: :2825-2881 forces 0.95 (auto-merge) when name-exact + shared
   anchor — overrode model 0.1028 on dish.com vs dishnetwork.com (owner saw them as separate; owner was
   right). Promotion must require same registrable domain OR non-degenerate model support; never
   override domain DISAGREE; promote to review-cap 0.93 at most, never across the auto threshold.
3. [OPEN] FIX-03 B3 degenerate-fit floor: when band math is degenerate (company_contact prior 3.1e-4),
   heuristic floor produced 0.895/0.932 band + 0.9757 merges while model=0.0005 (different-phone
   contacts merged). Floor may never exceed 0.85; degenerate category => flag at gate, not silent band.
4. [OPEN] FIX-04 B4 provenance/metadata tokens in blocking keys + boilerplate field weights:
   created_at/confidence digits + filler tokens built hub blocks; EM learned +7.4 weights on
   alldescriptions/descriptors (AMEKSKOM/L-GRUPP 0.9962, name −3.03; LLM ALSO fooled p=0.95-0.99).
   Strip provenance/metadata from blocking keys; consider down-weighting directory-boilerplate fields
   (df-based) at scoring.
5. [OPEN] FIX-05 block-size trim: measured on today's data — cap block at 20 members kills 87% of
   56,716 junk pairs with no true-pair loss on sample.
6. [OPEN] FIX-06 revive cohesion cut: `_MIN_COHESION=0.90` exists but live path passes min_cohesion=0
   (dead). Wire config; default ON (0.90); megacluster avg-linkage 0.00 must split.
7. [OPEN] FIX-07 F4 domain-frequency u-correction: shared-domain agreements over-estimated (u too low)
   on category-scrape corpora; u for domain/description fields must account for field frequency
   (frequency-weighted sampled-u or explicit aggregator penalty).
8. [OPEN] FIX-08 cluster anomaly guard at ER output: pre_load_gate already has largest_cluster_share +
   flagged_clusters (they FIRED and saved the destination: 0.135 vs 0.0157) — surface the SAME guard at
   the matches gate (payload + UI red table) so review starts from anomalies, not 339 flat pairs.
9. [OPEN] FIX-09 band auto-adjudication R1: companyid/scope-key mismatch => auto-EXCLUDE before
   similarity (machine-decides 250/339 today; dominant pair class was facts of DIFFERENT companies
   wearing identical labels).
10. [OPEN] FIX-10 R2: name-normalized(+typo-edit) equality with registrable-domain proof: same domain
    => auto-MERGE proposal; different org domains => auto-EXCLUDE. (DISH typo twins vs brand/retailer.)
11. [OPEN] FIX-11 R3 sibling/qualifier guard: Roman numeral / country / org-unit / given-name suffix
    mismatch => auto-EXCLUDE (Braintree I vs V; Boeing vs Boeing Mesa Fire); pure token-addition =>
    human.
12. [OPEN] FIX-12 R4 clustering-side rules: URL-path identity (boeing.com/features/... must not match
    bare boeing.com), companyid-bounded clusters, relation edges clustered by edge-key not surfaceform.
13. [OPEN] FIX-13 P2.5 LLM veto discard: resolve_entities.py:3485 discards any LLM answer < 0.95 —
    all 26 companyinvestor judgments AND the 0.15 'likely separate' contact vetoes were thrown away.
    Use the LLM answer inside the band (configurable), show `model=/floor=/llm=` components on the
    gate; make threshold explicit, not hardcoded fusion.
14. [OPEN] FIX-14 moot-pair suppression: after cluster split decisions, invalidate pending pairs whose
    members were evicted (42 pairs touched cluster members today; 8 moot, 34 must re-scope); never
    re-issue intra-subentity merges for split members (inverse trap documented in adjudication §D).
15. [VERIFY] FIX-15 EM convergence monitor (fixed 8 iterations, no check) + FIX-16 golden FS posterior
    test pinning engine to hand-computed values (probe exists in scratch; make it a repo test).
16. [OPEN] FIX-17 dead algorithm stack decision: Splink package not installed but knob in UI (delete
    the knob or add the dep + benchmark); trigram off by default; embedding/rerank retrieve-then-rerank
    tier BUILT but zero callers (wire per P6 design); relationship_scoring zero importers; ADR-0007
    MinHash zero imports; costed blocking absent; cohesion was dead. Every dead path: wire it behind a
    flag + benchmark on the replay harness, or delete it. Owner R&D must not be decorative.
17. [OPEN] FIX-18 config strictness: unknown keys in config.yaml silently ignored (llm.timeout,
    llm.max_retries = dead keys, issue #6 drafted patch FIXER_patch_timeout_whitelist.md). Validate
    schema strictly (unknown key => loud warning or error) and wire timeout/retries for real.

## B. MAPPING / DESTINATION CONTRACT (grade C- mapping gate, 59% withheld, 3 load-corrupting classes)
Evidence: issue #7 file, MAPPING_LANGUAGE_REGISTER.md (14 kinds vs supported 4), mobin dump (owner-
provided), DECISION §12-§16/§25.
18. [OPEN] FIX-19 alias subject-prefix strip (FIXER_patch_subject_prefix_strip.md; concept_matches
    one-directional + `<subject>_<category>` generated compounds) — recovers company_experience->
    experience and company_industry->company_classification = ~5,496 rows of withheld data.
19. [OPEN] FIX-20 D-9 id-space separation: hard-exclude id-family columns from BOTH sides of LLM
    candidate space (companyid->UUID FK maps were mapped and would corrupt); extend the intra-entity FK
    overwrite to cross-table/cross-family links; annotate pipeline-managed links. (Origin ids stay in
    ledger only, never as destination values.)
20. [OPEN] FIX-21 G-10 enum awareness: introspect pg_enum labels; LLM sees domains; guard allows only
    domain-confirmed mappings; boolean-into-enum forbidden (ispublic->ownership_type today; no
    public label exists).
21. [OPEN] FIX-22 G-14 NOT NULL enum/domain coverage: unmapped required enum columns (location_type,
    alias_type, association_type, participant_role...) need declared default/backfill in profile or the
    load violates NOT NULL; profile-declared constants only, never invented columns.
22. [OPEN] FIX-23 G-13 view filter: destination discovery must exclude views (person_current_employer,
    company_operating_countries etc. are views; today they're writable candidates).
23. [OPEN] FIX-24 ghost-row fan-out guard: company.summary->experience.summary + person.role/summary->
    experience.* would emit experience rows for companies (issue #7 class A). Cross-entity dest_table
    assignments require an entity-type proof at map validation + load guard.
24. [OPEN] FIX-25 D-10 pattern pack: declarative destination_profiles YAML mapping source categories
    to generic homes (relation_ship/event/product/taxonomy per destination; investor via relation_ship
    default, experience.association_type='invests_in' for persons only). Unblocks the other 5 withheld
    domains. mobin is EXAMPLE data only.
25. [VERIFY] FIX-26 G-5 preflight fails fast when destination contract tables absent (issue #3/#4
    class); G-6 all-zero mapping verdict = red typed-ack (no silent key-only path).
26. [VERIFY] FIX-27 G-9 rename provenance UI: when destination contract renames an entity
    (location->company_location), show rename + origin table attached (owner was confused for a
    whole gate about phantom renames; root cause proven at parse_request.py:335-353).
27. [OPEN] FIX-28 exclude supertype/history tables from mapping candidates (entity, entity_history*
    are DB-provisioned; owner Q-A).
28. [OPEN] FIX-29 D-11: merge_engine_* ledger tables must live in a merge-engine-owned schema
    (proposed `merge_engine`), never inside target v8_* schemas.
29. [OPEN] FIX-30 withheld-domains truth at final gate: mandatory per-entity table (rows withheld,
    reason: no home/alias-miss/contract-refusal, % withheld) rendered FIRST (today 24,525/41,717=59%
    withheld lived in a buried exemptions dict).

## C. GATES / UI / OPERATOR TRUST (three live incidents this week)
Evidence: issue files #1/#10/#11, FIXER_patch_gate_ux_redesign.md, adjudication automation section.
30. [VERIFY] FIX-31 issue #1 Start Merge gating root-cause fix (blank company-name guard + disabled
    button path) — file REALUSER_issue1_*.
31. [OPEN] FIX-32 issue #10: mount-time poll /api/workflow/active; re-attach UI to interrupted/running
    workflow (api.ts:417 wrapper exists, zero callers — proven dead code); progress survives reload.
32. [OPEN] FIX-33 issue #11: final gate must REFUSE approve when payload says would_fail=True (it
    KNEW and let the click through; guardrail then killed the run 'unrecoverably' — no retry/override
    path although all state survives and retry costs seconds). Add repair path + typed-ack threshold
    override recorded to run report + recoverable error gate.
33. [OPEN] FIX-34 matches-gate redesign per spec: funnel totals (339-shown-of-70,542 must be stated),
    anomaly table first with mechanism labels (domain-det/promotion/floor/model from evidence),
    per-pair model/floor/llm components, color semantics (red=machine says wrong), grouped
    decision-classes with ONE checkbox per group (93.2% machine-decidable today).
34. [OPEN] FIX-35 cluster SPLIT control: backend already applies cluster_decisions + records
    human_split_pairs into merge_engine_merge_audit (api/main.py:801, human_nodes.py) — frontend never
    sends them. Ship the control + bulk evict-by-rule.
35. [OPEN] FIX-36 decision memory: MERGE_ENGINE_DECISION_MEMORY env exists but off by default; pair
    decisions (Techstars=one entity) must persist across runs + power the unattended tier. Opt-in
    documented; UI shows memory hit/miss.
36. [OPEN] FIX-37 Langfuse tracing: refused connection every 60s all day (run continued untraced, no
    loud fail). Fail-fast config or explicit off switch + single warning, not a daily 60s loop.

## D. LOAD / MERGE SEMANTICS (survivorship works; collapses everything; hierarchy absent)
Evidence: merge-semantics matrix DECISION §22 (file:line complete), DESIGN_field_cardinality.md with
measured spool numbers (4,737 contact facts / 822 multi clusters / max 531 / 1.9x fan-out / 26
multi-website / 32 multi-foundingdate / union desc 8.7k chars).
37. [DESIGN] FIX-38 cardinality classifier (3-phase: structure@map via PK/FK/UNIQUE introspection,
    shape+hierarchy@unify, execute@load; constraint-unknown => never guess, default single + loud
    flag). UNIQUE/length/enum introspection additions also close FIX-21/G-10 partially.
38. [DESIGN] FIX-39 multi-value fan-out: junction rows per distinct value, deterministic
    uuid(parent, table, hash(value)) (replaces 1-row collapse at tools/load_data.py:745-767/:765);
    per-parent fan-out cap => flag not crash (the 531-fact cluster trips cap).
39. [DESIGN] FIX-40 aggregation: union/combine rules for declared aggregate fields (dedup, provenance-
    preserving, length caps named in log); description family default stays longest unless profile
    declares union.
40. [DESIGN] FIX-41 hierarchy (D-B/D-14 ratified): root+branch via parent_company_id behind F1 name
    guard (same normalized name + same registrable domain + differing location fields); destination
    without parent home => 'hierarchy collapsed' named flag, never a silent fat entity.
41. [OPEN] FIX-42 er_field_history loses winning_rule (reason hardcoded HIGHER_PRIORITY_SOURCE,
    er_hooks.py:353-388) — propagate actual winning rule; keep losers durable on all destinations, not
    only Postgres.
42. [OPEN] FIX-43 re-run overwrite hazard: ON CONFLICT DO UPDATE overwrites ALL mapped columns
    wholesale — a later run nulls values an earlier run set (DECISION §22 caution; matters for the 6-
    schema wave). COALESCE-preserving update or explicit overwrite policy per profile.
43. [OPEN] FIX-44 cardinality/data-quality report into pre_load_gate: per-run discard counts,
    fan-out ratio, truncation names — operator sees every value the pipeline touched.
44. [OPEN] FIX-45 pandas: not installed in app venv -> every spool insert row-by-row (warning every
    second, 660MB spool). Add to pyproject+requirements (hook enforces sync) + install. SPEED only.

## E. PIPELINE-OPS / PRE-EXISTING (older issues; most drafted, some maybe landed in part1)
45. [VERIFY] FIX-46 issue #2 destination auth (ER_TEST_PG_* confusion): label destination creds
    inputs explicitly; preflight gives auth-specific error text.
46. [VERIFY] FIX-47 issue #3 preflight-writable creates-into-target-schema chicken-egg: CREATE SCHEMA
    IF NOT EXISTS on probe path (postgresql_destination.py:1464 area) or clearer error telling operator
    to pre-create.
47. [VERIFY] FIX-48 issue #5 join_graph.py:515 type-incompatible inclusion probes (datetime->text):
    type-guard probes (patch drafted at issue filing).
48. [VERIFY] FIX-49 issue #6 = FIX-18 (timeout whitelist wiring, FIXER_patch_timeout_whitelist.md).
49. [VERIFY] FIX-50 dependency layer: D-8 algorithm-first ordering + fallback may never be emptier
    than confirmed tree; G-1..G-4 evidence panel; mutual-tier cancellation fix; join-graph probe edges
    must be reused by fallback (they were computed then discarded).
50. [VERIFY] FIX-51 mapping-time destination contract: subject-prefix strip in destination resolution
    (same root as FIX-19) applied in dependency prompts too.
51. [OPEN] FIX-52 acceptance harness: golden-set replay test — today's spool replay must show:
    26 megaclusters split per adjudication sheet, DISH stays TWO, Techstars merges, contact fan-out
    counts match FIX-39 measurements; wire tests/eval/test_matcher_recall.py to it. This harness is
    the proof-of-correctness for items A + D (owner's 'verified proof' law).
52. [OPEN] FIX-53 unattended readiness package (design DECISION §19): gate policy file, RED-guard
    pause-only mode, coverage floor + vw_dq_* deltas, review pack generation. NOT auto-merge-everything;
    supervised -> semi-unattended tiers per doc.
53. [OPEN] FIX-54 arch-lint: ban destination/source-specific string literals in src/ (D-6 enforced by
    CI, destination specifics only in profiles) — from cardinality design migration.
54. [OPEN] FIX-55 learnings #1-#42 cross-check: skim each learning title; if its defect has no ledger
    item, add it (prevents silent coverage gaps in this wave).

56. [OPEN] FIX-56 p16 giant-cluster cost gate is borderline-red (owner-ruled class):
   test_r2_giant_cluster_cost_is_near_linear_past_ten_thousand_names XPASSes strict on fast runners —
   ratio measured 27.8x vs threshold 20x locally, only 1.4x margin; fail/pass/fail/fail today. ROOT
   ISSUE: wall-clock assert is machine-speed-dependent, not machine-invariant. OWNER LAW: do NOT just
   raise the ratio number (threshold changes = owner call, L1). Deterministic rework options (from
   LESSONS p16 entry, endorsed by prompt-4 agent): count str.find/parse operations instead of time, OR
   fit the exponent from three sizes instead of one ratio, OR raise n-scale until the quadratic term
   dominates. Acceptance: the test cannot pass/fail based on runner speed.
   Also: while FIX-01..05 reduce actual cluster cost, re-check this gate afterwards.

## Fixer contract
- New branch from `feat/part1-fixes` AFTER the 4 repo-setup agent prompts (1-4) have merged (owner
  runs them first); suggested name: `fix/full-wave-2026-12`. Grouped clean commits,
  one per FIX-nn (or tight theme), message prefix `fix(FIX-nn):`.
- Push only to origin/<branch>. NEVER merge, never touch main/feat/part1-fixes. Wait for owner
  "merge it".
- Tests: unit per touched rule + replay-harness acceptance (FIX-52) + `make lint` + `pytest`.
- LIVE verification scope (OWNER RULING 2026-12-19, DECISION §27): CLI/API/pytest/replay-harness only.
  UI verification happens ONLY after implementation completes and owner starts the UI session himself;
  owner is the sole human clicker. Notify owner when the branch is implementation-complete.
- Ledger discipline: append DONE/OPEN + file:line to .handoff/FIX_ROUND.md per item (append-only).
- If an item's evidence seems stale/contradicted by code: STOP that item, ask owner via FIX_ROUND
  question block — do not guess (owner law).

### FIX-57 — Three scope modes: named-company closure / whole-database / chosen-tables
**Status:** DESIGN RATIFIED 2026-12-20 (O-1..O-5; O-5 = Option Y closure cut supersedes O-1) → `.handoff/DESIGN_scope_modes_FIX57.md` (research: `.handoff/fix57_research/`). Fixer round-3 item; supersedes DECISION_whole_database_er_mode blank⇒full prohibition (amendment block needed with owner GO).

### FIX-58 — Dependency-gate root hijack by destination alias table (issue #12)
**Status:** FILED 2026-12-20 → `.handoff/REALUSER_issue12_alias_root_hijack.md` (mechanical evidence both runs, live schema checks). Root fix = fixer round 3 alongside FIX-57. Laws: G-9 identity-from-source; parent-edges-only-from-real-dependency; gate self-consistency RED row.

## OWNER RATIFICATIONS 2026-12-21 (Q14/Q15/Q16 — binding for round 4)
- Q14: when the rerank c458 live gate turns green (≥0.933 on the 339 owner pairs), the VERIFIER flips rerank_mode default ""→auto_merge_only automatically and reports evidence; no separate owner round-trip. Merge-GO remains owner-side.
- Q15: ann_blocking_similarity (placeholder 0.80) is set by the live ANN gate from the recall@budget curve on the 560 golden pairs when :8001 returns; curve ships as evidence alongside the config value.
- Q16: p22 field-mapping bake-off runs on bench box 10.10.9.41 with P22_BENCHMARK_ROOT against existing workspaces; sqlite sources NOT vendored into git.
- Round-3 wave MERGED: feat/part1-fixes fast-forward d03eae1..a828efc (verified: suite 4186/0 reproduced, replay GREEN, knob-off byte-identity e635f800 pinned, identity path zero-diff, CI+Docs+Rule green on a828efc).
- ROUND 4 SCOPE (owner, verbatim intent): FIX-58 (F1-F3) + FIX-57 (three scope modes) + the four live gates & Q14/Q15 default flips + OWNER'S COMING "forced tasks" (to be discussed; deep code research first) + all carried residuals. Owner paused UI runs meanwhile; app deliberately stopped, not to be restarted without owner instruction.

## ER-SERVICE FOR ENRICH TEAM — OWNER RULINGS 2026-12-26 (round-4 scope; deploy AFTER round 4)
- DEPLOY GATE (owner verbatim): "we should fix every issue in er services THEN deploy" — nothing exposed to enrich team until round 4 fixes land + verify. Round 4 = engine fixes (FIX-58, FIX-57) + ER-service fixes + owner's forced tasks (owner will write) + carried residuals.
- Service model: ER service = ONE database (the unified store), no origin/destination concepts in service mode. Main scenario (1d): unified DBs are HANDED OVER by other systems; our app only ERs them.
- Schema policy (1a = B+C): ER must serve ANY spelling. Descriptions come from the db-catalogue (DBIG) team app (collectors→builder→requester; packages/contracts ir-v1); catalogue answers are LEADS marked as guesses (D-7 binding) — engine re-verifies against live data before trusting any table/column mapping. Per-registration stored mapping.
- Ledger placement (1b): merge_engine_* ledger side-tables created INSIDE the handed-over DB; one DB per deployment unit.
- Topology (1c = A+B, user-selectable): both one-instance-per-DB and one-service-many-DBs (request-selected), chosen at setup.
- Auth (1e): one API key per registered unified-DB registration (DB-A key cannot touch DB-B). Today's single global ER_API_KEY is interim only.
- Setup UI: small ER-service section in the MAIN app UI (register DB + creds, per-DB key, enable/disable, health) — UI/REST/MCP identical contract (standing rule). No ER setup UI exists today (verified zero frontend refs).
- Security for prod exposure: TLS reverse proxy routing ONLY /v1/*; dashboard /api/* never exposed (currently unauthenticated on same port — RED).
- Round-4 ER punch list (from audit .handoff/er_service/status.md): PATCH Idempotency-Key replay (contract §4.6 violation — retries double-bump version/history); dead GET /v1/reviews/{ticket} (open_review uncalled); conformance/registration checker; extension-store (Mongo) staging live-tier run before enabling; er_model thresholds fitted on real data; ops runbook; config.yaml empty-destination/clickhouse-type must be a real registration flow, not hand-edited config.
- Deploy host: owner is preparing a machine; will supply ip/hostname/username.
- 2a: enrich-team scope = contract v13 exactly (9 endpoints). Round 4 = fix/harden/multi-DB/setup-UI; NO new endpoints promised.
- 2b: db-catalogue integration = ER registration triggers DBIG collector scan with handed-over DB read-only creds → catalogue PROPOSES mapping in setup UI → engine verifies vs live data → confirmed per-registration mapping. Requires cross-team integration ask to db-catalogue owners (draft per cross-team-capability-audit when tasked).
- 3a: ER service official scope = PostgreSQL unified DBs only (typed refusal otherwise; ClickHouse = researched item on demand).
- 3b: FULL limits package adopted: per-key rate limit, batch max per contract, 64KB clamp becomes AGREED term with enrich (not deviation), 10s request timeout, chunked/refuse-above-N memory guard on index rebuild, read-only DB role (docs/er_readonly_role.sql) for read routes, TLS proxy + source-IP allowlist (enrich hosts only).
- 3c: deploy box = develop@10.10.9.42 (co-located with db-catalogue, normalization, standard); owner directs; verifier must check RAM/CPU headroom before deploy.
- DBIG audit complete (.handoff/dbig_integration/audit_report.md): scan-trigger genuinely-central (manual 5-call chain, DB registration is operator-edited sources.toml NOT API); mapping-proposal bulk read-through = the gap (edges computed+indexed, no enumerating route); entity-table/name-column detection NOT FOUND (we compute it ourselves); join-paths usable as-is (tentative-marked). Owner-forwardable asks: .handoff/dbig_integration/DB_CATALOGUE_MESSAGE_1.md (A1..A5 + non-asks + acceptance bar).
- .42 headroom check (2026-12-26, ssh develop@10.10.9.42 'template'): 12 cores, 15Gi RAM (14Gi available), load 0.04 — CPU/RAM ample for ER container. CONSTRAINED: root disk 9.8G total, 6.4G FREE (32% used) — docker image+build footprint must stay slim (multi-stage, no build cache left behind) or infra must extend the LV before deploy. Co-tenants live: DBIG stack (builder/requester/collectors/planner/contracts), normalization api+postgres, search-assistant. DBIG on same box = integration-friendly.
- GATEWAY (2026-12-26, infra handoff): central AI gateway http://10.10.9.28:4000 live and key-verified from this box (embeddings bge-m3 1024-dim OK; rerank jina-reranker-v3.5 OK — LOGIT scores; systemone vela3-lite OK on Acme pair: same_entity conf 0.95, review-no). Key stored in .env GATEWAY_API_KEY [REDACTED, never tracked]. RETIRES the .45:8001/:8002 pooling dependency for Wave C; model choice for ANN = measured 4-arm comparison; vela3-lite added as free third adjudication arm on c458 339 pairs. Item-size clamp made per-registration configurable (owner "make it adaptable"), default 64 KB.
