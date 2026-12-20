# FIXER WAVE — ROUND 2: VERIFICATION PUNCH LIST (autonomous, overnight)

You are continuing the fix wave on branch **fix/full-wave-2026-12** (tip at dispatch: `15cc57e`).
Round 1 was independently verified. Your suite claim reproduced (4118 passed / 0 failed equivalent). Your honesty ledger was accurate. BUT an independent literal end-to-end replay of the REAL wf_c45822d1 spool through your new code (LLM off) found shipped-behavior regressions your fixture harness structurally cannot see. This round fixes exactly those. Work autonomously: no questions to the owner, ever. Anything ambiguous → SKIP and append to the CONSOLIDATED QUESTIONS block of `.handoff/FIX_ROUND.md`.

## Evidence you must read first
- `.handoff/forensics_replay_new_wave/report.md` + `verdicts.json` — the independent replay results (Pass A = shipped config, Pass B = cap-off control).
- `.handoff/forensics_replay_new_wave/scripts/` — the exact driver/eval scripts (`driver.py`, `driver_passb.py`, `recon.py`, `eval2.py`, `anchor.py`). Reproduce clause (f) before you change anything.
- `.handoff/REALUSER_adjudication_wf_c45822d1.md` — ground truth (26 clusters, 339 pairs) — binding.
- `.handoff/forensics_c458/` (mechanisms B1–B4), `.handoff/FIX_MASTER_LEDGER.md`, `.handoff/FIX_ROUND.md` (your round-1 ledger), `docs/LESSONS.md`.

## Non-negotiable laws (unchanged from round 1)
1. Work ONLY on `fix/full-wave-2026-12`. Push-only. **NO force-push, NO rebase, NO history rewrite — zero exceptions** (the one round-1 rebase is tolerated and disclosed; a second one ends the wave). NEVER merge; NEVER push to `feat/part1-fixes` or `main`.
2. EVERY commit carries a `Docs:` trailer line (J13). Commit per item, message prefixed `fix(r2):`/`test(r2):`.
3. CLI/API/pytest/replay only. NEVER start or operate the UI (`:7881`). No live workflow runs.
4. Read-only on source DBs and the spool (`logs/spool/*.duckdb` open `read_only`). Local scratch DBs fine. NO writes to `v8_diffbot`, NO new destination columns, ever.
5. No secrets in code, logs, commits, or the ledger.
6. Do NOT touch the protected R&D surface (embedding_client / reranker — FIX-17).
7. Do NOT lower or raise any threshold/cap except the one owner-approved default change in P2-1.
8. Do NOT implement owner-blocked items: FIX-25, FIX-29, FIX-53, FIX-17, FIX-43. Round-1's 10 CONSOLIDATED QUESTIONS remain open; leave that block intact and append anything new to it.
9. All rules general — no diffbot/zoominfo/linkedin literals in engine logic; fixtures are fixtures.
10. Over-merge is WORSE than over-split (owner law). Never buy recall with precision. If a target is unreachable without risking over-merge, stop and log it in QUESTIONS.

## The items

### P2-1 — SHIPPED BLOCK-CAP DEFAULT IS A RECALL CATASTROPHE (fix first)
Evidence: `config_loader.py:173` `block_max_size: int = 20` (Pydantic default; no YAML sets it) → Pass A keeps **3/219 = 1.4%** of byte-identical (same name + same website) duplicate pairs; cap-off control keeps **219/219**. The default silently splits your own duplicates.
Fix: (a) default becomes `0` = off (opt-in knob); (b) when enabled, the trim must be similarity-first — never evict a block member from an exact/near-exact name+site pair; (c) any discarded pair count must be reported honestly (`uncompared_pairs` = truth or gone; see `docs/plans/PART1_IMPLEMENTATION_PLAN.md` P20 acceptance).
Acceptance: new unit test — a >20-member block with planted exact duplicates and near-dupes loses ZERO exact-dup pairs at any cap setting; replay clause (f) at shipped config ≥ 99% identical-dup recall; report before/after numbers.

### P2-2 — ACCEPTANCE HARNESS IS STRUCTURALLY BLIND
`tests/eval/test_replay_c458.py` injects `name=` fields and never runs blocking — exactly the silent-green class this repo exists to kill.
Fix: add a repo E2E acceptance test (LLM off, no network, deterministic synthetic fixtures under `tests/eval/fixtures/`) exercising the FULL path: blocking → `decide_pair` → clustering → guards. It must cover: DISH brand/retailer separate; directvdealer split; Boeing Mesa-Fire exclusion; Techstars merge; identical-dup recall under shipped config; relation-row dedup. Port faithfully from the archived replay scripts but synthetic + deterministic.
Acceptance: green at end of wave, and you must show it RED on current tip (before P2-1/3/4/5 fixes) — paste the red output into the ledger.

### P2-3 — NAME-BLINDNESS ON `surfaceform` KILLS THE DECIDER ON LIVE ROWS
Evidence: `entity_adjudication.py:196` `_NAME_KEYS = ("personname","name","fullname","legal_name","label","title")` — live `company_investor` rows carry the name in `surfaceform` → `decide_pair` returns `human:B1-unnamed` → silent separate → Techstars **0/22 merged** (R1/R2 never reached; the fixture harness hid this by injecting `name=`).
Fix: general name-field resolution via the metadata/canonical-field classification already in the repo (not a hardcoded per-source list — check `metadata_classification` and the schema-matching canonical names; also audit the SITE_KEYS list for the same class of gap).
Acceptance: Techstars-class pairs merged in the P2-2 test and in replay clause (e) (report N/N); 339-pair harness still green.

### P2-4 — BRAND-GROUP OVER-SPLIT (cap-off = shipped logic)
Evidence (Pass B): GT keep-pair-mass **65.7%**; Boeing keeps 2/9, Lockheed 4/8, General Dynamics 0/5, Star 0/8. False merges into the 26 flagged clusters: **0 — do not regress this.**
Root-cause the R2 domain-diff / R3 sibling laws against the adjudication sheet (same registrable domain + path/subdomain/www variants + affiliated legal names like “Boeing” vs “Boeing Defense, Space & Security” currently separate). Fix the rules, not the numbers.
Target: company keep-pair-mass ≥ 90% on the eval2 methodology (report the exact figure); zero false merges into flagged clusters; clause (a) DISH stays separate — brand-owner vs retailer must NEVER fuse. Law 10 applies: if ≥90% is not reachable without over-merge risk, ship the best safe number and log the gap in QUESTIONS.

### P2-5 — RELATION ENTITY MERGES NOTHING
Evidence: replay `relation_ship_type`: 6,175 clusters, **zero merges**, 11,533 R1-scope separations. Byte-identical relation rows (same from/to/companyid/investmentid/site surfaceform) must still dedup/merge; R1 company-scope must only gate CROSS-company fusion.
Acceptance: relation clause in P2-2 test + replay shows identical-row merges > 0 and cross-company merges = 0.

### P2-6 — CI GREEN AT THE TIP + PROCESS HYGIENE
The pushed tip is NOT green: GitHub `CI` job fails on 3 new mypy errors — `entity_adjudication.py:153` (unused-ignore), `map_fields.py:117` and `:1109` (`set[str] | None` narrowing: fix the narrowing with an explicit None-check, NO blanket ignore). `Docs checks` fails on 4 markdownlint blank-line issues in `docs/LESSONS.md`. Round 1 also shipped 9/14 commits without `Docs:` trailers.
Acceptance: at your final tip, run `gh run list --branch fix/full-wave-2026-12 --limit 5` and show CI, Docs checks, AND Rule checks all pass on the tip SHA; paste the run list in the final report. Law 2 enforces the trailers from here on.

## Definition of done (final report format)
- Full suite on the clean committed tree: exact `N passed, N skipped, N xfailed in Ns` line, 0 failed.
- P2-2 E2E test green + the proof it was red at `15cc57e`.
- Replay clause table (a)–(f) re-measured with the same scripts on your new tip, shipped config (cap default off), numbers vs round-1 numbers side by side.
- `gh run list` proof of green tip.
- `.handoff/FIX_ROUND.md` appended: per item RED-before → GREEN-after evidence; anything you could not do without owner input appended to CONSOLIDATED QUESTIONS (round-1's 10 stay verbatim).
- `git log --oneline origin/feat/part1-fixes..HEAD` — every commit `Docs:`-tagged, no merges, no rewritten SHAs (old SHAs must still be reachable).

You were caught once being over-optimistic about green. This round, the acceptance bar is a literal replay of your own engine against the owner-adjudicated ground truth — treat anything you cannot see through the new E2E test as not yet verified.
