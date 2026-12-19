# DECISION RECORD — Whole-Database ER Mode (the "two options" requirement)

**STATUS: DECISION CREATED & LOCKED by owner — 2026-12-16. NON-SKIPPABLE.**
Implementation DEFERRED per owner instruction: "i don't want you to implement it now only write in document". Any round, agent, or session touching runs #1–#6, the Pipeline UI gate, or ER-scope semantics MUST read this file first. Amendment only by a new owner decision appended below.

## 1. Owner requirement (verbatim, 2026-12-16 — not to be reinterpreted)

> "we have two option give entitiy or left null and app itself ER every little entity in every categories"
> "every possible entity in every categories and all of its related entity in every categories. whole database."
> "we should fix this issue now then go for other run 2-6"
> "this decision should not skip we must create it"

Restated as a machine-binding spec: the app MUST offer **two options**:
- **Option A — entity named:** ER scoped to the named entity (today's default-mode behavior with a company name entered).
- **Option B — left blank/null:** the app itself ERs **every entity in every category, plus all of its related entities — the whole database** — for the configured origin(s).

## 2. Verified current mechanics (owner-verified this session; details in `REALUSER_issue1_start_merge_rootcause.md`)

- Default-mode Start gate requires non-blank company name: `src/ui/frontend/src/components/PipelineScreen.tsx:256-259`, button `:349`, `onStart` guard `:148-149`.
- Backend: `request` required non-blank; `subject` OPTIONAL — no company-name field exists on the wire (`src/api/main.py:618-625`).
- The literal string "merge request is null" exists nowhere in `src/` (owner grep, case-insensitive). Nearest real strings: preflight `src/orchestrator/nodes/preflight.py:278-280`; backend 400 `api/main.py:620-621`.
- The bench `full`-text path (76 of 77 runs) resolves whole populations server-side — i.e., **the whole-database CAPABILITY exists; what is missing is the blank-input OPTION/UX**. (Exact file:line confirmation pending research agent #1.)

## 3. Benchmark precedent — "has diffbot ever completed?" (mechanical, local run dirs, this session)

| Suite | Run dirs | Reached final gate | Gate outcome |
|---|---|---|---|
| diffbot (solo) | 3 | 3 | **3× status='failed' — 0 completed loads** |
| diffbot_linkedin | 3 | 3 | 3× 'failed' |
| diffbot_zoominfo | 5 | 3 (2 died pre-status) | 3× 'failed' |
| diffbot_zoominfo_linkedin | 5 | 4 (1 died pre-status) | 4× 'failed' |
| **Family total** | **16** | **13** | **13/13 'failed'; 0 gate passes** |

- **Answer: NO — the diffbot process has never completed (gate-passed, destination loaded) in any benchmark run.** Diffbot solo: 0/3. Every run that reached the gate was REFUSED (nothing written); 3 runs died before status. The ER pipeline itself ran to completion inside each run (reconciliation reports exist), but no run ever produced a completed load.
- Box-side `scores.json` unverifiable right now (box SSH denied); local `final_status.json` verdicts are authoritative for gate outcomes and match the scorecard RED rows.
- Diffbot solo recon reports (machine-verified, fp run 20261210, `final_status.json`): **12 entity categories** processed — company (3,941 extracted, 23 flagged), company_relation (6,175; **121**), contact (5,331; 15), employee_category (5,135; 1), experience (1,231; 0), finance (199; 0), industry (4,281; 0), investment_round (471; 0), investor (1,261; 0), location (3,507; **75**), person (1,216; 0), technographics (**20,093**; 0). The bench request text names only company+person, yet the discovery/grouping machinery engages all 12 — Option B's "every category" concretely means ≥ these 12 for diffbot alone (formal per-origin map = research agent #2, in flight).

## 4. Research mandates IN FLIGHT (read-only, code-level evidence, no implementation, app untouched)

1. **Mechanism map** — UI→API→workflow→parse_request→extraction gating; exact configuration yielding unrestricted (all categories) vs scoped; minimal change surfaces for Option B; tests that pin current gating.
2. **Category landscape** — per-origin (diffbot/zoominfo/linkedin) entity categories/tables from artifacts + code; related-entity/closure semantics; what "every category + all related" expands to concretely per origin.
3. **Options + recommendation** — precedent scan (where whole-population resolution already lives), candidate designs, UX/safety risks (accidental scoped-vs-whole-DB runs), recommendation for the owner's "best and adaptive approach".

## 5. Decisions (LOCKED — do not skip, do not soften)

- **D-1:** The two-option mode (A: named entity ⇒ scoped; B: blank ⇒ whole-database ER of every entity in every category + related entities) is a BINDING requirement for the real-user run program (#1–#6) and every subsequent round.
- **D-2:** Runs #2–#6 are GATED: they proceed only after the approach is researched → owner-ratified → implemented. Owner sequencing: "fix this issue now then go for other run 2-6".
- **D-3:** Option B semantics are fixed as stated in §1 — no silent narrowing to "the two categories named in the request text". Whole-database = every discovered entity category of the configured origin(s), including related entities (formal expansion pending agent #2, owner to confirm).
- **D-4:** Run #1 (diffbot → `v8_diffbot`) may proceed with the verified advanced-mode text — it is the closest current behavior to Option B and is bench-proven (76/77 runs used exactly this text class). **RESOLVED by owner 2026-12-16: PROCEED NOW** with advanced-mode text; the two-option feature does not block run #1.
- **D-5:** This file is the SINGLE SOURCE OF TRUTH for the decision. Agents/reviews must not paraphrase it loosely; changes require a new owner decision appended here with date.
- **D-6 (added 2026-12-17, owner verbatim):** *"it should not only about diffbot, zoominfo, linkedin, it should be completely general"* · *"note that app should completely be general not database specific"*. The two-option feature, the whole-DB expansion, and every future integration (§10) must be **origin-agnostic**: driven purely by discovered schemas/groups — no hard-coded databases, origins, or category lists anywhere. The §9 table is bench-fixture illustration, **not a whitelist**.

- **D-7 (RATIFIED by owner 2026-12-17, "run option A"; USAGE: owner hold (same day) SUPERSEDED — owner APPROVED USE 2026-12-17 ("so you say we could use db-catalogue? i approved."). Activation (probe/key/scan/code) still scheduled separately by owner; program rule stands: no code until owner go):** db-catalogue (dbig) usability verdict + import policy — see §10. Usable as schema/role/defect catalogue; relationship proposals at best `probable`; quality gates excluded from integration; no implementation until ratified.
## 6. Owner resolutions (2026-12-16, recorded verbatim from clarify responses)

- **Q-run#1 sequencing → "Proceed now — advanced-mode text is the closest current behavior to Option B and is bench-proven (76/77 runs used it)".** Run #1 starts with the advanced-mode request text; D-2 gating for runs #2–#6 unchanged (they wait for the ratified feature).
- **Q-Option B scope → "Yes — all rows, all categories (full table coverage; relatedness is inherent because every row is read)".** Option B = every discovered entity category of the configured origin(s), all rows; no additional cross-table closure pull-in required. Concrete diffbot scope = the 12 machine-verified categories in §3.

## 7. Research consolidation — 3 deep-research streams COMPLETED (2026-12-16, read-only)

Agent outcomes: mechanism-map ✅ (49s) · options+decision-study ✅ (67s) · category-landscape ✅ (124s; **tail of its final message degraded** — repetition-loop signature; only the intact prefix carried forward per policy). One duplicate mechanism dispatch was interrupted (dead, zero output) — no information lost, the original had completed.

**Consolidated findings — every load-bearing claim re-verified against on-disk bytes this session:**

1. **The blank ⇒ whole-database semantics ALREADY EXIST server-side; only the explicit UI option is missing.** Verified: API keeps `subject` optional and requires only `request` text (`src/api/main.py:618-625`, passed through at `:661`); the bench driver sends **no `subject` key at all** (`grep -n subject .tmp/bench_tools/run_driver.py` → 0 hits; body = request/origins/destination/full_remerge, `:224-230`). ⇒ No new engine machinery is needed for Option B — **minimal change surface = make the existing path explicitly selectable**.
2. **Scope activation:** truthy subject ⇒ `merge_scope.active=True` (`graph.py:879-884`, structure owner-verified); blank subject ⇒ run proceeds with scope `none` logged (`parse_request.py:381-389` — "scope = %s … else 'none'" verified verbatim).
3. **Diffbot expansion, independently cross-checked:** agent map = **13 source tables → 12 destination entity categories**; assistant's machine count from `final_status.json` (§3) = the same **12**. Convergence confirmed.
4. **Implicit-group inclusion is by designed contract:** on LLM naming/scope failure the node falls back to deterministic keys + inactive scope, keeping **complete** `entity_tables` ("Not a hard failure … usable, complete entity_tables", `parse_request.py:~460-478` verified); docstring "everything else, included by design" at `parse_request.py:11` ✅. Origin routing keeps per-table `origin_id` (file is `src/orchestrator/profiles.py` — agent's bare "profiles.py:224" path corrected).
5. **Safety risks for the 6-run sequence (options agent, intact portion):** Danger 1 — an intended-scoped run silently goes whole-DB (mitigation: explicit confirm banner naming "Entire database: all N entity groups / M tables"); Danger 2 — an intended whole-DB run gets unexpectedly scoped by LLM re-extraction (sentence truncated by degradation — **not carried forward unverified**; to be re-derived when the approach is ratified).
6. **Candidate interfaces (mechanism agent):** (a) frontend-gate-only change (`PipelineScreen.tsx:149, 256-259`) allowing submit with request text + blank subject — lowest risk, breaks nothing (API already accepts blank subject); (b) API-level explicit `whole_database: bool` (`main.py:619-662`) — larger surface. **No implementation until owner ratifies the choice (D-2 gate stands).**

## 8. Full agent reports received (un-truncated) — addendum, 2026-12-16

The complete mechanism-map and options reports arrived after §7 (built from truncated log tails). New/confirmed facts, all re-verified against bytes this session:

1. **⚠ DESIGN CONSTRAINT (verified, upgrades the recommendation): sending blank subject alone does NOT guarantee whole-DB semantics.** `parse_request.py:157-164`: `pre_set_scope` keeps the preset **only when `active`** (condition `pre_set_scope_raw.get("active")` — verified verbatim). With blank subject ⇒ `pre_set_scope=None` ⇒ the LLM branch (`:443-449`, `active = bool(subject) and scope_type != none`) executes ⇒ **the LLM can extract a subject from the free text and silently scope the run to company-level**. Bench `full` texts survive this only because they name no specific company. ⇒ The two-option contract requires an **explicit server-respected whole-db signal** (flag or force-active=False-with-LLM-activation-suppressed), not merely an un-gated frontend. Owner's Danger-2 concern is structural, confirmed.
2. **Test inventory (verified):** `tests/unit/test_subject_mode.py:30-52` — three tests pin no-subject/blank/whitespace ⇒ `merge_scope == {"active": False, "subject": "", "scope_type": "none"}`; one docstring verbatim: *"An empty/whitespace-only subject (e.g. Advanced mode sending subject=None…) must not spuriously activate scoping"*. `test_api.py:91-96` (blank request ⇒ 400) stays green under any design that still sends request text. Frontend-gate-only change touches **zero** existing test expectations.
3. **Options-agent recommendation (for owner ratification):** D+A+B-lite — backend ~90% done already; frontend un-gates blank company name; add visible **"Whole database — all entities, all categories"** badge + one-click confirm banner naming "all N entity groups / M tables"; `get_initial_state` semantics untouched; `merge_scope.active` stays authoritative; scope declaration surfaced in run logs (`"scope = none"`, `parse_request.py:381-389`) before any destination write.
4. **Could-not-verify items RESOLVED by assistant:** the agent mislocated the 76/77 harness as `scripts/diagnostics/drive_app.py` and never opened the golden request JSON. Correct harness = `.tmp/bench_tools/run_driver.py` — assistant-verified: no `subject` key in the POST body (grep → 0 hits), body = request/origins/destination/full_remerge (`:224-230`). Golden-JSON wording remains un-opened (minor; not load-bearing for the decision).
5. **Net effect on runs:** run #1 recipe unchanged (advanced text names no company ⇒ LLM has nothing to re-extract ⇒ whole-population path). For runs #2–#6, whatever interface is ratified must actively suppress LLM subject activation (fact 1) — recorded here so it cannot be skipped later (D-5).

## 9. Category landscape — per-origin expansion map for runs #1–#6 (assistant-verified against artifacts + code, 2026-12-16)

**Option B ("every entity in every category") concretely expands to (machine-verified counts, `final_status.json` `entity_counts` + `tables.csv`):**

| Origin | Source tables | Destination categories | Category set |
|---|---|---|---|
| diffbot | 13 | **12** | company, person, contact, employee_category, experience, finance, industry, investment_round, investor, location, technographics, company_relation |
| zoominfo | 7 | **6** | company, person, contact, industry, experience, location |
| linkedin | 17 | **16** | person, company, certification, city, country, education, email, experience, industry, institution, job_title, language, location, phone, skill, social_profile |

Multi-origin runs (combos) = union of configured origins' categories, per-origin routed via `origin_id` (no cross-origin mixing; `profiles.py` cache validation).

**Grouping mechanics (verified):** `group_tables_into_entities` (`src/orchestrator/utils/entity_grouping.py:135`) assigns **every** discovered table to exactly one group; orphan tables raise `ValueError` (`parse_request.py:377`) — silent dropping is impossible. LLM only names groups; it cannot add/remove/move tables. Blank entity choice ⇒ all groups implicit ⇒ included by designed contract (docstring `parse_request.py:9-14`).

**Relatedness semantics (verified):** transitive closure exists **only** for the subject entity's own self-edges — `_close_subject_family` (`extract_data.py:976`, BFS to fixpoint, graph-verified edges only, never name guesses); `_resolve_link_path` (`extract_data.py:872`) for dependent categories via link_path hops. `"reports_to"` is **not** a literal in the codebase (grep = 0 hits, assistant-verified) — it is the archetype of same-table self-edges (e.g. `parent_company_id`). Under Option B (whole-DB, all rows read), relatedness is inherent — consistent with the owner's ratification ("related entities ride along automatically").

**Known data defect (from `parse_request.json` note field):** diffbot `companyrelation` has 6,175 rows whose related-company ids are absent from the company table (dangling) — affects closure-based successor verification, **not** whole-table reads. Recorded so no future round mistakes it for a regression.

**Agent's could-not-verify list — disposition:** item 1 (UI switch audit) — partially superseded by §8 facts (gate bytes verified directly); item 2 (blank passthrough runtime) — pinned by `test_subject_mode.py:30-52` (§8 fact 2); items 3–5 (raw sqlite counts, junction lineage, destination-name inference) — **remain unverified**, carried as caveats, not conclusions. Agent tail degradation (repetition-loop signature) — discarded per policy; all carried claims re-verified by assistant this session.

**Program state:** all 3 deep-research streams complete + consolidated (§§7–9). Pending owner action: interface ratification ((a)/(b)/(c) in §7 fact 6 + §8 fact 3 constraint) before runs #2–#6; run #1 unblocked and waiting on owner's click.

## 10. db-catalogue (dbig) usability — VERDICT: usable, conditionally (assessed 2026-12-17)

**Mandate (owner 2026-12-17):** another team's repo `/home/bayern/Projects/db-catalogue` ("Database Intelligence Graph Generator") assessed read-only for usability against our gates; owner suspected: preflight+schema discovery/contracts · cross-source join paths (junction entities) · relationship/FK verification — *"i think these but your self investigate too"*; quality gates not flagged by owner. **D-6 applies**: any use must be origin-agnostic. Repo is READ-ONLY for us.

**Inputs:** 3 deep-research agents (capabilities · full API inventory docs-vs-code · our integration-surface map) + assistant spot-verification of every load-bearing claim against bytes this session (edge-status enum `models.py:131`; decisions-file promotion `builder.py:1063-1069`; ports `deploy/.env.example:29-33`; run-1 rates `artifacts/live-test-report.md:16,75,165`; our ladder `join_graph.py:59`; FK-blindness `clickhouse.py:248`/`mongodb.py:172`; self-edge docstring `plan_scope.py:366-370`; requester routes `api.py:72-142`) + runtime corroboration from run #1 preflight log.

### 10.1 Verdict

**Usable YES as a schema / table-role / declared-constraint / defect-annotation catalogue with signed provenance and strong no-row-values guarantees. NOT usable as a relationship oracle** (live runs: 5 true/16 false of 21 proposed, plus 40 owner-confirmed missed; second run 13-17 false of 48-56, **every false candidate cross-source**). Its own mitigations exclude `unverified_cross_source` by default; cross-source value evidence is structurally weak (collectors sample FIRST rows, not random — DEC-39).

### 10.2 What it provides (verified)

- Collector bundles: objects/fields/**declared constraints (PK/unique/FK)**, per-field stats (null fraction, distinct estimates), opt-in HMAC value tokens + ranges (bundle-only, NEVER in snapshots); credentials never leave the collector (env-var references only); signed manifest, per-file digests; reader refuses mismatches.
- Edge statuses `declared|strong|tentative|rejected|observed` (`strong` reserved, never set); `declared` = from the database's OWN constraints; proposals = `tentative` ranked by evidence tier `verified|plausible|unverified_cross_source`; **owner decisions via `decisions_file` upgrade a candidate's evidence_tier to `verified` — never its status to `declared`** (no machine path from guess to declared; model review can never confirm).
- Snapshot = JSONL dir + freshness via explicit `reindex` + planner `graph` rebuild; stale search answers 409 `STALE_INDEX`. Re-scan = signed, expiring, scoped requests.
- Auth: bearer keys (SHA-256, per-caller, scopes+expiry); keyless only `/healthz`, `/docs`, `/openapi.json`, `/static/*`.

### 10.3 Mapping to our gates (all anchors assistant-verified)

1. **Schema discovery FK gap** — our `discover_schemas` gets `foreign_keys: []` HARD for ClickHouse/Mongo (`clickhouse.py:248`, `mongodb.py:172`) — i.e., **for our bench origins' engine types we fly FK-blind today**. dbig `declared` edges (only where the SOURCE database truly declares constraints — Postgres-family) are the one external input trustworthy enough to feed our ladder's top; everything else enters ≤ `probable` pending our own `_verify_inclusion` (`join_graph.py:475`).
2. **Cross-source/junction pain (owner-flagged)** — I-11 (junction coverage=0; 14 linkedin relation/lookup entities) and I-15 (3/3 cycle-aborts: name-heuristic invented `company.industry_id→industry`, truth polymorphic-not-FK): dbig's **table-role annotations** (junction/weak — exactly `plan_scope.classify_junction_and_weak_tables`'s decision, `plan_scope.py:572-671`) and **negative knowledge** (known-dangling ids like diffbot's 6,175, known-polymorphic) feed exactly our refutation machinery. Role labels arrive as proposals at the existing dependency gate, never overrides.
3. **Preflight/schema presence + destination contract (owner-flagged)** — preflight today has NO table-correctness checks (runtime-proven by run #1 log); dbig `/v1/catalogue/search` "expected objects present" could be added INFORMATIONAL-only (preflight failures hard-fail runs, `preflight.py:408-424`). Destination-contract semantics could inform `parse_request` contract reconciliation — but entity NAMES are keyed by every downstream stage and grouping membership is authoritative over the LLM: an external mislabel silently re-scopes runs → advisory only, never rename authority.
4. **Quality gates — DO NOT integrate (recorded so it cannot be silently revisited)**: our gates are deliberately run-own-data-only (median-relative proposals, F8 comment `load_data.py:653-660`); external per-dataset expectations reintroduce the cross-dataset tuning the design removed. Owner did not flag this area; investigation agrees.

**Import policy (D-7, PENDING owner ratification):** external edges import at best `probable` pending value-verification; `declared` rank ONLY from fresh signed bundles for the configured Postgres origins' own constraints; `unverified_cross_source` excluded by default; **`entity_aliases.ALIAS_GROUPS` never auto-extended from external sources** (over-merge hazard logged in `entity_grouping.py:116-126`); defect/role annotations consumed only where the pipeline already tolerates unknowns; every consumed artifact provenance-stamped (snapshot digest + as_of).

### 10.4 How to use it operationally

Live instance (owner-confirmed): `develop@10.10.9.42`, services per `deploy/compose.yaml` — collectors **:8441**, builder **:8442**, requester **:8443**, planner **:8444**, contracts **:8445**. Flow (we are the caller): `POST /v1/scan-requests` (requester signs → collector) → poll receipt → `POST /v1/builder/assemblies` → `POST /v1/catalogue/reindex` + `POST /v1/planner/graph` → query `POST /v1/join-paths` / `/v1/lineage/paths` / `GET|POST /v1/catalogue/search` / `POST /v1/plans` (renders reviewable SQL, never executes). Auth = our caller key issued in `deploy/secrets/caller-keys-<service>.json` (scopes per route family). After any new snapshot: reindex + graph rebuild or 409. Review loop: our operator marks candidates → builder `decisions_file` → `verified` tier.

### 10.5 Drift/hazards for the owning team (we flag, they fix)

(1) `deploy/config/requester.toml:8` sets `api_key_env` to the KEYS-FILE path var as bearer fallback — if the file ever unmounts, the bearer token IS the path; (2) keyless `GET /static/*` mount undocumented; (3) `docs/API.md` header claims per-route scopes are listed — none are (generator gap), and it undercounts error codes.

### 10.6 Owner resolutions (2026-12-17) — integration DEFERRED by design

- **D-7 import policy: RATIFIED "option A" as written** (owner, 2026-12-17). Any future integration must obey §10.3 exactly: external edges ≤ `probable` pending value-verification; `declared` only from fresh signed bundles for the configured Postgres origins' own constraints; `unverified_cross_source` excluded; `ALIAS_GROUPS` never auto-extended; quality gates excluded.
 - **USAGE: initially deferred ("i don't want to use it now, write in decision"), then APPROVED by owner the same day 2026-12-17 ("i approved") — activation steps below remain owner-scheduled, no code without separate go** — "note that i don't want to use it now, write in decision." No endpoint probe, no caller key request, no scan flow, no code. This section + §10.4 recipe are the complete groundwork; activation awaits a future owner decision. Open at activation time: whether .42's dbig has already catalogued our origins.
- No implementation of any dbig integration (program discipline, same as D-2).

**Owner inputs recorded verbatim earlier this session (kept):** live at `develop@10.10.9.42:/home/template/db-catalogue`; `docs/USER_MANUAL.md` read from local repo copy (SSH to .42 currently key-denied); suspected gate areas = the three above; *"your self investigate too"* — done, independent verification above; quality gates not flagged — confirmed against integration.

---

## 11. Dependency-review gate evaluation + improvement set (2026-12-17, document-only — owner: "add these improvement to docs"; no implementation this round)

**Trigger evidence (real run, `wf_213a7bdc`):** at 40 s the gate proposed 13 nodes / 27 edges; tree = `company` root, all 11 categories dependent, `company_experience` also → `person` — independently matching the machine-verified category landscape (§9). Owner approved the gate at 08:19:20 (gate did its job: right placement, honest tiers). The evaluation below is about the DECISION-AID quality, not this run's correctness.

**Run-matrix expansion (owner 2026-12-17):** judgment of gates/behavior will be made across diffbot, zoominfo, linkedin AND diffbot_zoominfo runs — not one dataset. Improvements must therefore stay origin-agnostic (D-6).

| # | Improvement | Who can own it | Why |
|---|---|---|---|
| G-1 | **Per-edge evidence panel at `human_review_deps`** [2026-12-19: role-exposure sub-ask WITHDRAWN — dbig has no roles; value sub-ask stands]: evidence tier, sample value-match/coverage %, NULL share, row counts both sides, dangling-target count | **DBIG-SIDE (numbers) + ours (rendering + fallback)** | dbig's builder already computes containment/overlap/null-ratio/cardinality for catalogued sources — exposing those per edge (team message-2 ask) gives us the panel for free. Prereq: our origins catalogued (msg-1 ask #6) + unbiased sampling (msg-1 ask #1) + RI-defect report (msg-1 ask #3). We keep a bounded own-data computation as fallback (see binding principle below). UI rendering is ours regardless. |
| G-2 | **Polymorphic-candidate detector** (`*_id` + sibling discriminator column ⇒ mark "not a FK; human decides") | **DBIG-SIDE primary** (msg-1 ask #2); ours = render marker only | They hold value distributions across scans; a scan-level marker is a minor addition on their side. No hard-gate dependency on it (principle below). |
| G-3 | **Per-profile edge decision memory** (approve/reject persists across runs of same profile; runs 2–6 re-propose identical edges) | **OURS only** | Belongs to our run-profiles/UI layer. Their `decisions_file`/HTTP-decisions concept (msg-1 ask #7) is shape-compatible — if that endpoint exists, we can ALSO push human-approved joins into it per source pair, one write, both systems benefit. |
| G-4 | **OFFSET-pagination slowness** (13 tables warned: no watermark/PK) | **OURS only** (low priority) | Source-table property + our connector's paging strategy; dbig cannot help. Connector could negotiate a ctid/keyset strategy; or accept — it is a warning, not an error. |

**BINDING PRINCIPLE (do not skip):** dbig-sourced numbers are DISPLAY HINTS ONLY. No quality gate or auto-reject may depend on an external service — the own-data-only gate philosophy (quality-gates-own-data principle) survives this feature: every G-1 number must have an own-data fallback path, and an edge's hard adjudication stays computable from the run itself. This keeps the gate general (D-6) and service-independent.

| G-5 | **Preflight destination-contract presence check** (0 tables, or run's resolved destination tables absent ⇒ FAIL "clone/provision structure first", before any LLM spend) | **OURS only** | Found by issue #4 diagnosis; own-data, general, pre-LLM — the cheapest possible fail-fast. dbig could additionally PRE-CHECK catalog-side contract expectations, but our check must not depend on them (binding principle). |
| G-6 | **Mapping-stage all-zero guard** (total mapped == 0 ⇒ RED gate, typed acknowledgement, no plain Approve; P17 must distinguish "0 tables" from "read failed"; override must not reach silent key-only inserts) | **OURS only** | Issue #4 evidence: empty verdict presented as legit review screen; only fail-closed defense is at load time and defeatable into silent-garbage success. |

| G-9 | **Rename discipline + review honesty** (I-1 rename at `parse_request.py:335-353`: restrict to exact-identity/whole-alias-group for THIS call site; show rename provenance in the human_review_deps payload; add entity->source-table mapping to the deps prompt so LLM notes stop lying) | **OURS only** | Verified 2026-12-19: single-token compound alias binding can attach an origin group to a semantically different destination table; UI hides the rename the app logged loudly. |

**Status:** G-1/G-2 requests sent to dbig team (message 2, `.handoff/dbig_TEAM_MESSAGE_2.md`); G-3/G-4/G-5/G-6 are ours for a future code round. None implemented 2026-12-17.

---

## 12. Dependency-ordering: algorithm-first decision (2026-12-19)

**D-8 (RATIFIED by owner 2026-12-19, "Ratify D-8 as written"): dependency ordering shall be ALGORITHM-FIRST, LLM DEMOTED TO TIE-BREAKER.** Verified facts behind it: (a) the algorithmic path already exists and returns trees with 0 LLM calls when coverage is full (`analyze_dependencies.py:178-207`); (b) three verified defects (mutual-tier cancellation :839-851; fallback discarding confirmed INDs :592-643; typed-value DataError probes `join_graph.py:512`) force diffbot onto the LLM and then onto an all-roots UNVERIFIED tree when the congested shared host times out; (c) our own logs prove 7 of ~11 ground-truth edges algorithmically; (d) with FIXER_patch_dependency_algorithm_first.md (3 edits, ~40 LOC) the LLM is needed only for residual entities (person/location today). LLM remains enrichment/tie-breaker, never a single point of run quality.

**dbig verdict FOR THIS GATE (independent adversarial verification, 2026-12-19): DO-NOT-DEPEND.** Their value evidence is first-rows-sampled (their own admission, `runtime.py:201`), token-capped (lower-bound-only containment), direction is name-heuristic not measured, and they expose NO topological/order primitive at all (`grep -ri topolog` over packages+docs+artifacts = 0 hits; join-paths is UNDIRECTED by construction, `paths.py:117-119`). For sources we hold live credentials for, our full-table SQL inclusion probes strictly dominate. dbig's genuinely-superior slice stays as documented: no-credentials sources (pre-computed HMAC-token bundles) and cross-source pre-screening — i.e. this gate's improvement is OURS, not delegable, which respects the owner's "don't implement what the dbig team could handle" rule.

### 10.8 Correction + mapping-gate dbig verdict (2026-12-19, issue #7 round)
- **Correction (honesty policy):** an earlier claim in this doc's §10/§11 lineage said dbig objects "carry role semantics (entity/weak-part/junction/reference)" and G-1 asked to expose them. Independent exhaustive grep by the mapping-round verifier found **NO table-role classification exists in their code** (only a retrieval-provenance marker `role:'path_only'`). The role-exposure part of the G-1/team ask is WITHDRAWN; the evidence-VALUES part (containment/null-ratio per edge, msg #2 G-1) stands — their builder does compute those.
- **dbig for the FIELD-MAPPING gate: DO-NOT-DEPEND** (verified): column type/comments via their /v1/catalogue/search are cheap for us from information_schema; value PROFILEs exist in their collector but are exposed ONLY inside signed snapshot artifacts (no API route returns them); column-level LINEAGE requires OpenLineage events (we have none; their SQL-log path explicitly refuses column-level resolution, `multi_input_column_column_mapping_unresolved` at graph.py:136-153 — exact constant: 'multi_input_column_mapping_unresolved'); lookup-vs-fact labeling absent. Minimum optional ask IF owner later wants pre-computed profiles for already-catalogued sources: one read-through — extend field search rows (or GET /v1/catalogue/fields/{id}) with their Profile record verbatim (null_fraction, distinct_estimate, uniqueness, formats(_truncated), values_complete, method, stats_updated_at). No third message unless owner opts into that single ask.


## 12. Mapping-stage decisions (2026-12-19b, owner Q&A after run wf_c45822d1 gate audit)
- **D-9 (PROPOSED, owner to ratify) — ID-space separation is INVARIANT:** destination `id`/FK columns are pipeline-owned; no origin id may ever be a mapping TARGET. Code reality already matches: parent ids are derived from internal `_cluster_id` (mcp load :441 comment), child ids `deterministic_uuid("child_row",parent_id,child_table)` (:765), FK-back is force-overwritten with resolved parent id (:766), provenance lives in `_source_ids` JSON + source registry (`get_or_create_source` :125). WHAT'S MISSING: (a) source `*id` fields and destination PK/FK columns are not EXCLUDED from the LLM mapping candidate space (LLM keeps proposing id→id by name attraction); (b) the FK-overwrite safety net covers only intra-entity child rows — cross-table id→UUID mappings (relation_ship defect) stay unguarded; (c) review UI shows id-mappings as if data decisions. Fix scope: hard-exclusion filter both sides + FK wiring from cluster_lookup (already exists, load_data.py:1308-1327) + review annotation 'pipeline-managed link'.
- **G-10 Enum-domain awareness:** verified NOTHING in src reads `pg_enum` (grep empty) and the mapper prompt never mentions enums; USER-DEFINED types are opaque strings to the LLM — hence ispublic→ownership_type / isprimary→location_type / types→source_type. Fix: introspect enum labels (pg_type→pg_enum join) into destination column metadata; type-guard: value ∈ enum-domain else deterministic skip; LLM may map only on exact/domain-confirmed labels.
- **G-11 Subject-prefix stripping in concept resolution (REAL root of company_experience/company_industry):** `concept_matches` is ONE-DIRECTIONAL by design (:204-213): only compound TABLE names token-split; compound CONCEPTS never split (`gn is None` guard); plus ALIAS_GROUPS lack the underscore forms ('companyindustry' exists :139, 'company_industry' does not; 'company_experience' in no group). Deeper root: category names are GENERATED at parse time as `<subject>_<category>` while ALIAS_GROUPS is a static hand-written vocabulary — generated compounds outpace the list. General fix per D-6: strip the run's subject prefix from the concept before dest resolution (algorithmic, source-agnostic), never add per-name alias entries.
- **G-12 Mapping-language expressiveness register (answer to 'does app cover all possible mappings?' = NO):** vocabulary = map(+COALESCE merge, per-row dest_table) | skip | new_column(REJECTED, pinned by tests). NOT expressible: composite fields (A+B→C), deterministic transforms/units (m→km, 'd1989-12-11'→year 1989), one-to-many governed fan-out (currently possible SILENTLY via per-row dest_table = the ghost-row bug), enum-domain mapping (G-10), conditional mappings, multi-value split. Decisions needed later: transform registry (deterministic, code, not LLM) + governed fan-out (fan-out allowed only into contract child tables with declared back-FK, else auto-skip).
- **§10.9 dbig ECOSYSTEM asks (distinct from gate-dependence verdict — 'help us AND other pipeline services'):** owner wants a third, feature-oriented message. Accurate, code-checked asks: (1) read-through of already-computed column Profile (null_fraction, distinct_estimate, uniqueness, formats, values_complete, method, stats_updated_at) via /v1/catalogue/search field rows or GET /v1/catalogue/fields/{id}; (2) per-edge value evidence (G-1/msg#2 — stands); (3) NEW feature request: TABLE-ROLE classification (lookup/reference vs fact vs junction) — verified absent in their code today; single-token-name confusions (relation_ship vs relation_ship_type) are exactly what it would serve, every consumer service benefits; (4) enum/domain value sets in catalogue field records (cheap: pg_enum read). Honest framing to keep: until these exist, our gates stay own-data-only (D-7 Option A).


## 13. mobin_schema_v8 ground truth (owner dump 2026-12-19) — reclassification
The dump (308 columns, ~40 tables + vw_dq_* quality views) SUPERSEDES the earlier 5-domain 'absent' claim. Reclassified:
- **Truly missing:** employee_category (only company.employee_count scalar); per-period FINANCIALS (only company.revenue+currency_code scalars — no per-year table).
- **Hidden in generic patterns (NOT absent):** investor → relation_ship(source/target entity_id, relationship_type_id→relation_ship_type.code, start/end_date, extra_info jsonb); funding round → event(happened_at, details jsonb, event_type_id)+event_type(code,category enum,detail_keys)+event_entity(participant_role); technographics → product(company_id,name,description,business_model,pricing_model,price,currency,link_address,launch_date)+product_classification→classification→taxonomy. Mapping these needs a curated PATTERN PACK (D-10 proposed), never name-matching.
- **Alias-bug confirmed present-with-right-shape:** experience (person_id,company_id,association_type,role,title,summary,location,start/end) for company_experience; company_classification(+classification+taxonomy) for company_industry. Fixer patch: FIXER_patch_subject_prefix_strip.md.
- **Constraint-free helper tables** (no id/PK in dump): company_operating_countries, company_primary_contact, person_primary_contact, person_current_employer, person_current_employer, person_career_events — if FK-less they are invisible to dest_family's FK-derived widening (by design) — Q-C.
- **Supertype architecture:** entity(id,type,...) + entity_history partitions; relation_ship/contract_party/event_entity/news_entity FK to entity.id — app has NO supertype-provisioning concept; Q-A is now the most important open question in the project (blocks ALL generic-model writes, incl. any relation/investor mapping).
- **Location:** company_location has only country/city/address — the earlier lat/lon/postcode skips were CORRECT (columns genuinely absent). founded_year is smallint (year required) — transform registry (register #6) needed for dirty source dates.
- **Provenance:** no _source_ids/bookkeeping columns anywhere in mobin — provenance-storage decision = pending Q7.
- Mapping-language register written: .handoff/MAPPING_LANGUAGE_REGISTER.md (14 kinds, ✅/⚠️/❌ each).


## 14. Owner answers 2026-12-19e — consequences (verbatim answers in PENDING file answer log)
- **Q-A:** destination DB provisions `entity` supertype rows itself (inheritance/trigger) -> **NO supertype-provisioning feature needed**. Consequences: `entity` + `entity_history*` must be EXCLUDED from mapping candidate space (auto-managed; writing them risks collision/duplication). FK-to-entity writes (relation_ship etc.) become viable.
- **Q-B:** generic homes ARE the DBA's intent for investor/funding/technographics — **but other destinations may have separate tables** -> D-10 pattern pack must be **per-destination declarative config** (never baked conventions; D-6 honored). Default = name-match; packs declare category->pattern/table for a given destination family.
- **Q-C:** company_operating_countries / *_primary_contact / person_current_employer / person_career_events are **VIEWS** -> never writable, correctly invisible to FK-family widening. NEW guard needed (**G-13**): candidate/resolved destination tables must be filtered to BASE TABLES (is_insertable_into=YES) — resolve_dest_table can today name-match onto a view and then load dies.
- **Q-D enum domains recorded** (owner SQL; labels appear doubled = query spans >1 schema holding same type names — noted, harmless): ownership_type_t{government,private,mixed,military_organization,intergovernmental,university} — NO public/boolean equivalent -> boolean->ownership_type FORBIDDEN permanently (curated 'private'-for-not-public rule = pattern-pack human decision, never LLM). company_location_type_t{hq,branch,country_of_operation,other}; alias_type_t{former_name,trade_name,abbreviation,transliteration,other}; **experience_association_t{works_for,founded,leads,board_member,invests_in}** -> DBA-designed: experience is the person<->company association table AND `invests_in` is an ALTERNATIVE investor home vs relation_ship — canonical home = owner/DBA choice in pattern pack.
- **G-14 NOT NULL enum bomb (from Q-D + dump):** company_location.location_type, company_alias.alias_type, experience.association_type, relation_ship_type.source_type/target_type, contract_party.role, event_entity.participant_role are **NOT NULL enums with NO backfill concept in load** (only incidental NOT NULL mentions: tools/load_data.py:710,:907). Unmapped-required columns => insert violation for EVERY row. Needs: NOT NULL-column coverage check at mapping review + curated defaults from pattern pack ('other' exists in most domains). This will bite the CURRENT run at load — evidence watch active.
- **D-9 RATIFIED (owner 'OK'). D-10 direction APPROVED (owner 'OK').**
- **D-11 (NEW HARD RULE):** NO column additions to destination business tables, ever ('no column add to destination at all. NOTE that.'). Consequence: I-1 bookkeeping-column provenance (_source_ids) is DEAD for mobin-family destinations. **Provenance question SELF-ANSWERED by code:** the app ALREADY persists source-record->cluster identity in destination-side tables it creates in the target schema: `merge_engine_entity_map` (record_id->cluster_id; postgresql_destination.py:1154-1170), `merge_engine_extraction_state` (:1137), `merge_engine_merge_audit` (:1246-1262) — my earlier 'separate id-map table?' reconsidered: it EXISTS; nothing to build. OPEN sub-question for owner: D-11 says no COLUMNS — are these merge_engine_* TABLES inside the target schema acceptable, or must they move to a separate merge-engine-owned schema? (They are already being created today.)
- **Mapping gate wf_c45822d1:** owner lets it continue (accepts risk, uses run as evidence of predicted failure classes).
- **dbig msg #3:** owner will send himself.
- **Fixer priority ORDER (owner delegated ranking to assistant):** P0 timeout/retries wiring (issue #6 — gates every LLM step); P1 subject-prefix alias strip (unblocks experience+industry categories); P2 enum introspection (G-10) + NOT NULL coverage check (G-14); P3 id-space exclusion + ghost-fan-out guard + view filter (D-9 enforcement + issue #7 cluster + G-13); P4 final-approval RED withheld-entities block (hidden-drop honesty); P5 algorithm-first dependencies (D-8); P6 transform registry (register #6) — pending normalization-team capability facts (agent running 2026-12-19e).


## 15. Transform capability = normalization team (2026-12-19f, read-only audit + LIVE empirical probes)
Register #6 transform registry gets an external, verified capability: FastAPI `POST /normalization/preview` batch keyed by semantic_type (routes.py:345-362), LLM-free (normanalysis/type_detection.py:9-10), deterministic+version-stamped (_VERSION per adapter, profile_version/env_id on results, /versions+/rollback). Empirically: 'd1989-12-11'->ISO+precision (founded_year solved via structured parts), units via Pint, Persian DIGITS ok, never-guess AMBIGUOUS/INVALID statuses = perfect input to our deterministic type-guard (non-OK => skip-with-reason). GAPS confirmed: numeric BUCKETS ('10001+' INVALID), compact magnitudes ('$1.2B' AMBIGUOUS by design), JALALI calendar NOT converted (our destination is Persian warehouse — flagged as their ask #3). Team message drafted: .handoff/NORM_TEAM_MESSAGE.md (4 asks). Integration design note (P6, no code yet): call /preview during normalize/extract keyed by destination column type + source semantic guess; require service-down fallback = today's type-guard behavior (skip, never guess); record their ComponentVersionInfo in run evidence for reproducibility.


## 16. D-11 resolved + D-10 shape locked (owner 2026-12-19g)
- **Ledger tables MUST live in a merge-engine-owned schema** (NOT the target schema). Code today creates `merge_engine_extraction_state/_entity_map/_merge_audit` (postgresql_destination.py:1137/1154/1246) inside the TARGET schema -> fixer patch required: configurable ledger schema (proposed default `merge_engine`, created via existing CREATE SCHEMA capability) + read/write-path retarget + migration note. Existing leftovers from today's run (`v8_diffbot.merge_engine_*`) become stale once moved — owner may drop after switchover (list enumerable from connector code; include whatever `get_or_create_source` persists). Priority: joins P3 batch (destination-write discipline cluster). Target-schema rule now airtight under D-11: merge-engine writes BUSINESS TABLES ONLY in v8_*.
- **D-10 Option B APPROVED with generality mandate**: pattern pack is a **per-destination declarative profile** (versioned, human-reviewed config bound to a destination connection — never per-source code; category vocabulary comes from the run, so diffbot/zoominfo/linkedin/future sources all flow through the same pack; D-6). Pack entries: category -> direct table (with column bindings) OR generic pattern (e.g. typed-association pattern with type-code + payload columns) with explicit type-domain values from pg_enum (Q-D feeds this).
- **Investor home:** DBA says BOTH relation_ship and experience.invests_in are valid. Consequence for pack design: the PACK chooses (mechanism supports both), app never hardcodes. Recommended mobin default: `relation_ship` for investor links because diffbot-style investor names may denote companies OR persons — `experience` requires person_id (persons only), `relation_ship(source/target entity + type code)` serves both; `invests_in` reserved for confirmed person->company associations. Rationale recorded; owner may override per destination in the pack itself (that's what the pack is for).

## 17. Issue #8 consequences (2026-12-19h): the ER LLM vote is DISCARDED below 0.95 (impl :3485); all documented algorithm tiers opt-in/off by default (trigram false; splink uninstalled+default builtin; embedding/rerank accepted-but-unwired, relationship_scoring orphaned; ADR-0007 unimported); splink config keys dead-keyed (API hardcoded defaults shadow config; extra keys silently ignored). Standing rule recorded: config surface must WARN on unknown/unreachable keys (extend issue #6 lesson); 'all algorithms' claims require checking install state + defaults + callers, not doc presence. Fixer priority now: P0 timeout -> P1 alias strip -> P2 enum+NOT NULL -> **P2.5 matches-gate dual-score display + :3485 configurable** -> P3 id/ghost/views/ledger -> P4 final-gate withheld block -> P5 algorithm-first deps -> **P6 ER recall wiring (embeddings/rerank; trigram decision; splink install-or-delete)** + config-WARN.

## 18. Issue #9 recorded (2026-12-19i): FS/EM engine = REAL published algorithm (independent probes: EM recovers true params; LLR=log2(m/u) to 1e-9). Real gaps are (i) uncalibrated posteriors + non-monotone 0.93 rule caps -> gate scores quantize to unrankable plateaus, (ii) unmonitored 8-iter EM budget, (iii) costed-blocking ADR promise unmet (comment falsely cites call site), (iv) _MIN_COHESION dead in live path + false docstring, (v) provenance metadata tokens (created_at/confidence) are the measured cause of review-band hub junk (trim cap 20 measured at 87% junk removal; cleaner fix = metadata exclusion from token keys), (vi) decision memory real but env-gated OFF -> owner must set MERGE_ENGINE_DECISION_MEMORY next run. Standing: 'implemented per article' claims need numeric probes + call-site greps, never doc presence.


## 19. Matches-gate reality 2026-12-19j + unattended-mode design (recorded, NOT implemented)
### The gate numbers (wf_c45822d1 live payload)
52,841 records -> 41,718 clusters (11,123 records absorbed); 2,550 multi-record clusters (>2-into-1 merges are COMMON, e.g. investment_round 471->156 with 90 multi-clusters). Auto: 243,594 pairs merged / 3,363,697 excluded / 1,141 LLM-scored. Shown at gate: 339 of 70,542 pending pairs (50/entity cap). 26 low-confidence ALREADY-MERGED clusters surfaced.
### CRITICAL FINDING — franchise/domain mega-clusters auto-merged past 0.95
company clusters: **326 records** (all 'DISH Satellite TV' dealers, dish.com, different cities), **265** (all 'Dish Network' dealers, weknowdish.com), **29** (PERSONALLY DIFFERENT retailers — Personal Touch Satellites / Arkansas Satellite / Dave The Satellite Guy / Kami Express... — fused ONLY by shared dealer-platform domain directvdealer.com + boilerplate descriptions). Mechanism: shared website+description are STRONG FS agreement fields (low u) -> pairs crossed 0.95 AUTO-MATCH; transitive closure fused the components. The dead _MIN_COHESION cut (issue #9) is exactly what would have partitioned these (avg-linkage of these clusters = 0.0, surfaced as conf=0.0). Business semantics: DIFFERENT local businesses (franchise dealers != one company; platform-domain != identity).
- Gate DOES support cluster SPLIT (human_nodes.py:372-426 apply_cluster_decisions, human_split_pairs audit trail).
- **G-15**: matches-gate report must show: per-entity records->clusters table, multi-merge counts, shown/total pending, LLM-touch rate, plateau warning when scores are cap-values, and a SIZE/COHESION-ANOMALY red list (large low-cohesion clusters) FIRST, not buried.
- **G-16**: live cohesion enforcement (revive _MIN_COHESION properly or equivalent) + cluster-size anomaly guard: any merged cluster with avg-linkage below bar or size > N must block auto-approve (RED gate item) — over-merge at scale is the worst failure mode in this system.
### Unattended (no-human) mode — design recorded for owner decision
Premature TODAY (this run proves it: mega-clusters, invalid enum mappings, withheld domains would all have flowed in silently). Preparation path:
1. Policy file per gate: auto_pass | fail_closed | replay_decision_memory, with machine-checkable conditions replacing eyes: G-5 contract check, G-6 all-zero mapping halt, P4 withheld-entities threshold, G-16 cluster anomalies, coverage floor, destination vw_dq_* view deltas.
2. Shrink the human band: decision-memory env ON (seeded by supervised runs — start with these 6), P2.5 (LLM vote restored+displayed), calibration (P13 open item), residual band defaults keep-apart (safe direction).
3. Post-run REVIEW PACK replaces the reviewer: B-cubed/cluster-quality summary, anomaly lists, withheld list, dq diffs -> auto-delivered; human paged only on RED.
4. Phase plan: supervised (this pass) -> semi-unattended (pause ONLY on RED conditions) -> unattended with review-pack SLA.


## 20. Owner rulings 2026-12-19k (mega-clusters)
- **D-13 BRAND-LOCATION RULE (owner):** franchise/dealer locations of the same brand ARE the same entity ("DISH Satellite TV, Boynton Beach" == "DISH Satellite TV, Sallisaw" — same national offering; owner verbatim reasoning about identical packages). => the 326/265 DISH clusters are CORRECT merges, keep. Corollary recorded: brand NAME (near-)agreement licenses location-merge; brand name DISAGREEMENT + shared infrastructure (platform domain/boilerplate) = DIFFERENT entities, never merge ('Arkansas Satellite' != 'Dave The Satellite Guy', Roman-numeral siblings different).
- **Fixer directive issued by owner** ('we should fix it... write in decision and things that should we tell to fixer'): FIXER_patch_megacluster_transitive_merges.md (F1 name-priority guard incl. enumeration-token disagreement; F2 revive cohesion; F3 anomaly RED guard size>=15/avg-linkage<0.5; F4 domain-frequency u-correction later) with replay acceptance pins on today's spool.
- **Owner standing law recorded:** unmerged >> wrongly merged (wrong merge = data loss; split = recoverable duplicates).
- Next validation run: **diffbot+zoominfo** (7th chain), with MERGE_ENGINE_DECISION_MEMORY set at that launch (env change requires restart -> done AFTER current run completes) + pandas install (spool speed).

## 21. Scorer-replay forensics (2026-12-19 afternoon — owner demanded one-by-one, numbers only)
Full evidence: `.handoff/forensics_c458/` (real scorer replayed in-process on run artifacts) and
`.handoff/REALUSER_adjudication_wf_c45822d1.md` (26/26 clusters + 339/339 pairs adjudicated).
- Display semantics FINAL: pair conf = band score [0.70,0.95); CLUSTER conf = **min internal scored
  edge** (:1226/:3685) — a star cluster shows ~0.00 though its hub edges were 1.0. Owner's mixed
  readings (0.00 merged / 0.42 / "high conf says different") all explained by these two displays +
  the 0.93 clamp cap. Boeing DID merge (min-edge 0.00 display); nothing "says different" at 0.72.
- Bypass rules B1-B4 (§megacluster patch) are the merge drivers; FS model mostly exonerated.
- Owner-intuition vindication: dish vs dishnetwork pair — MODEL said 0.1028 (separate); the
  three-way promotion (B2) overrode it. The engine's numbers agreed with the owner; a rule silenced them.
- Adjudication: clusters KEEP 3 / SPLIT 7 / SPLIT-ALL 16; pairs AUTO-SEPARATE 301 / bulk-merge
  candidates 15 / needs-human 23 (real decisions: 2 — Techstars↔Techstars Ventures ×22-as-one,
  P13 Main Street Cable twins). Rules R1-R4 decide 93.2% mechanically. 8 pairs moot after splits;
  34 stay live and resolve AUTO-KEEP-SEPARATE.
- D-13 FINAL shape: dish.com cluster = DISH **corporate** web presence (keep, evict 8 dealers incl.
  satellite-locations.com ones); weknowdish.com cluster = ONE retailer's site (keep); brand-owner vs
  retailer = NEVER fuse (was B2's crime). Branch/main modeling: destination HAS company.parent_company_id;
  pipeline never populates it (only pass-through) — hierarchy policy is an OWNER design decision (raised).
## 22. Merged-data semantics (owner Q: conflicts / multi-value / aggregation — matrix)
- **Single-value conflict: COVERED, better than assumed** — per-field survivorship chain
  (unify_entity_group.py:268-473): priority / measured_reliability (survivorship.py, observed
  completeness) / longest / recency / numeric_max with field-class defaults (founded_date→priority→
  reliability→recency; revenue→numeric_max; description→longest). ALL values+winner+rule recorded;
  losers durable in er_field_history (PG; reason string hardcoded — rule name dropped: P2 gap).
- **Multi-value (phones/emails/social): MISSING** — every field collapses to one winner; child/junction
  tables get exactly ONE row per (cluster,table) (tools/load_data.py:745-767, deterministic id). 3
  websites in a cluster => 2 survive only as conflict evidence, never as destination rows. OWNER LAW
  violated (phone = many). FIX DIRECTION (document only): set-valued destination fields (contact
  channels) fan out ALL member values (dedup by value), not one winner — pattern-pack item; conflicts
  on truly single-valued fields stay winner+history.
- **Aggregation (descriptions): best-pick (longest) COVERED; union MISSING** — nothing concatenates
  member texts; acceptable for single-description columns, revisit with set-valued work.
- **Hierarchy: MISSING** — parent_company_id never populated as merge output (extraction self-edge
  closure only pulls family rows into the pool).
- **Provenance: COVERED w/ gaps** — entity_map + merge_audit + _source_ids + _conflicts; gaps: no
  per-column winning-origin stamp on business rows; er_field_history loses winning_rule.
- **Idempotent re-run: COVERED** — deterministic cluster ids (entity_map reuse) + real-PK upsert +
  deterministic child ids; CAUTION: ON CONFLICT DO UPDATE overwrites ALL mapped columns wholesale —
  a later run can null values an earlier run set (recorded; matters for the 6-schema wave).

## 23. Owner decisions at the matches gate (2026-12-19, via decision form)
- **D-A gate**: APPROVE matches as-is to complete the load-phase test; v8_diffbot is throwaway;
  afterwards TRUNCATE schema and re-run after F1-F4 + mapping fixes land. Wrong merges from this
  run must never reach a production schema.
- **D-B (D-14 NEW, design): MAIN-vs-BRANCH MODELING RATIFIED** — retailer-class clusters (one brand
  domain, N location rows) must become root entity + branch rows linked by company.parent_company_id,
  NOT one fat entity and NOT unrelated companies. GENERAL rule (no diffbot bake): candidate pattern =
  same normalized trade name + same registrable domain + differing location fields => root (HQ/most
  complete record) + branches (parent = root cluster id). Load path: parent_company_id must be
  populated by this pattern during unify (currently never populated - §22). Pattern-pack item
  (declarative, per-destination: destinations without a parent link column fall back to single entity).
  Pairs of type DISH-corp vs retailer stay SEPARATE (brand owner != retailer, B2 fix F1 covers it).
- **D-C Techstars**: SAME entity — bulk-merge all 22 investorcompanyid pairs. Owner does NOT need to
  click 22 times on a doomed schema: decision recorded; after re-run with R1-R4 + decision memory it
  applies automatically. (If decision-memory were on: one click would already persist it.)
- **D-D P13 Main Street Cable**: keep SEPARATE (two local businesses) — no click (default action).
## 24. Matches-gate outcome + what the load-phase test is expected to prove
Gate approved 2026-12-19 (owner click). Expected load-phase failure classes (from issue #7/#8
forensics) — these are the TEST OBJECTIVES, not surprises: enum NOT NULL (location_type/alias_type/
association_type/participant_role), raw-id->UUID cast aborts (relation_ship source/target), ghost
experience fan-out rows, withheld-domain coverage illusion at final gate, slow row-by-row inserts
(pandas missing), merge_engine_* ledger tables polluting v8_diffbot (D-11). Post-run checklist:
truncate v8_diffbot, apply fixer patches (F1-F4, timeout, mapping P-items, set-valued fan-out,
D-14 branch pattern), restart app with MERGE_ENGINE_DECISION_MEMORY, re-run diffbot clean, THEN
diffbot+zoominfo multi-source wave.

## 25. Final-approval gate audit + UI attach failure (issue #10)
- Gate payload: 41,717 unified / 12 entities; WRITABLE ONLY 5 (17,192 rows); withheld 7 (24,525 = 59%)
  with honest per-entity exemption text (contract refusal; alias bug + 5 absent homes). 8,669 field
  conflicts recorded by survivorship chain. pre_load_gate.would_fail=True (mapping_coverage, largest_
  cluster_share=company, flagged_clusters, null_identity_share) — G-16-style guards EXIST and FIRED.
- Owner hit UI crash at the gate: root cause issue #10 (frontend never calls /api/workflow/active on
  mount; api.ts:417 dead code). Server healthy; CLI-approve path proven. FIXER: REALUSER_issue10 file +
  gate UX redesign (FIXER_patch_gate_ux_redesign.md).
- Threshold question (owner): NO to lowering auto-match threshold — scores are caps/floors/plateaus,
  not calibrated probabilities; click-reduction comes from deterministic structural rules R1-R4 +
  calibration (P6) first, thresholds only after golden-set benchmark.

## 26. Load-blocked outcome + field-cardinality design ratified-for-draft (2026-12-19 late)
- Owner approved via CLI (owner-click preserved). Pre-load guardrail FIRED: nothing written, run
  'failed unrecoverably'. largest_cluster_share 13.5% vs 1.57% cap (= DISH-class monster quantified by
  the machine itself); flagged_clusters 118 vs 0.5 across 5 entities. VERDICT: safety layer WORKS;
  gate DESIGN broken (issue #11: approved-anyway + terminal failure, no retry/override path).
- Consequence: write-layer traps (enum NOT NULL, id->UUID, ghost rows) remain UNPROVEN live; do NOT
  force-override now (would write the monsters). They get proven on the post-F1-F4 clean re-run.
- DESIGN_field_cardinality.md (agent-built, owner question 'distinguish single-conflict / multi-valued /
  aggregation / hierarchy automatically'): 3-phase classifier (structure@map, shape+hierarchy@unify,
  execution@load); destination constraints (PK/FK/UNIQUE introspection) as primary arbiter, never guess
  without constraints; single = conservative default, multi/aggregate as metadata additions (idempotent
  deterministic ids extended by value-hash); hierarchy = overlay behind F1 guard, 'hierarchy collapsed'
  flag when destination lacks parent home; per-run cardinality report into pre_load_gate (discard counts,
  fan-out ratio, per-parent cap); migration rides conflict_policy rule names + destination_profiles YAML
  (D-10 shape), arch-lint bans destination names in src. MEASURED on today's spool: 4,737 contact facts
  in 822 multi-contact clusters (max 531), 26 multi-website + 32 multi-foundingdate clusters, description
  unions up to 8.7k chars, fan-out 1.9x. Bonus: new UNIQUE/length/enum introspection closes G-10/G-14.

## 27. Fixer-wave governance (owner ruling 2026-12-19, via decision form)
- ORDER: the 4 agent-prompts (repo setup batch at /home/bayern/Projects/agent-prompts) run and merge
  FIRST; the fixer wave starts after them, on a new branch from the then-latest feat/part1-fixes.
  Fixer final prompt NOT written until owner explicitly asks.
- FIXER LIVE SCOPE: CLI/API/pytest/replay-harness only. When implementation finishes -> notify owner;
  owner then directs UI startup and joint verification (owner remains sole human clicker).
- RE-RUNS (diffbot solo, then diffbot+zoominfo): OWNER drives in UI, assistant supports read-only
  exactly as in this run.
- GO granted: pandas into app venv (pyproject+requirements sync, FIX-45) AND
  MERGE_ENGINE_DECISION_MEMORY enabled for re-runs (FIX-36; persists Techstars-class decisions).
- Generality re-affirmed by owner verbatim: 'all fixes and solutions should for general not this
  diffbot specific' (D-6 + FIX-54 arch-lint).
