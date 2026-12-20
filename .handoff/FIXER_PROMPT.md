# FIXER WAVE PROMPT — autonomous run (owner launches unattended; you must be self-sufficient)

You are implementing the full proven-fix wave for this repo (merge-engine). You work UNATTENDED,
likely overnight. You cannot ask the user anything. Guessing is forbidden: when an item genuinely
requires an owner decision, SKIP that item, write it into the QUESTIONS block, and keep working.

## 0. Setup (exact)
- Repo: /home/bayern/Projects/merge-engine. Activate/use `.venv`.
- `git fetch origin && git checkout -b fix/full-wave-2026-12 origin/feat/part1-fixes`
  (tip is at least `f7a81d1`). Push ONLY to this branch on origin. NEVER merge, NEVER push to
  feat/part1-fixes or main, NEVER rebase/force-push. The user merges manually with "merge it".
- Note: CI on the tip has ONE known red (p16 strict-xfail XPASS — machine-speed-dependent test).
  That is FIX-56 below, yours to fix early so CI reflects reality. Do not treat it as your breakage,
  and do NOT "fix" it by raising thresholds or deleting it.

## 1. Read before touching anything (in this order)
1. AGENTS.md (general-rules block + doc gates).
2. .handoff/FIX_MASTER_LEDGER.md — THE WORK ORDER: 56 items FIX-01..FIX-56 with evidence, status
   tags [OPEN]/[VERIFY]/[DESIGN], owner laws at top, fixer contract at bottom.
3. .handoff/DECISION_whole_database_er_mode.md (§1–§27 decisions; D-6 generality, D-9 id-space,
   D-10 pattern pack, D-11 ledger schema, D-14 branches, §22 merge-semantics, §27 governance).
4. Evidence for the items you work: .handoff/forensics_c458/*,
   .handoff/REALUSER_adjudication_wf_c45822d1.md, DESIGN_field_cardinality.md,
   REALUSER_issue1..11_*.md, FIXER_patch_*.md, MAPPING_LANGUAGE_REGISTER.md.
5. docs/LESSONS.md (p16 entry for FIX-56), docs/main documents set (fresh as of today).

## 2. Non-negotiable laws (owner-verbatim)
- "unmerged is much better than merged because with wrong merged we lose data" -> every new guard
  defaults to separation/flagging, never to merging.
- "all fixes and solutions should for general not this diffbot specific" -> no source/destination
  names in src/ (implement + obey FIX-54 arch-lint; destination specifics live ONLY in declarative
  profiles/YAML examples).
- "no column add to destination at all" -> loader never invents columns/tables.
- Do NOT lower match thresholds to reduce review load (determinism + calibration first).
- Do NOT delete protected surfaces: src/llm/embedding_client.py + Embedding/Reranker configs (FIX-17
  wires-or-deletes after benchmark, not you), retry config knob (FIX-18 wires it).
- Preserve the freshly hardened guards: ci_rule_checks (J13/removed-tests/exception-lines),
  strict-xfail ledger (retire an xfail ONLY by flipping the test + updating the ledger + Docs: line),
  new green tests test_ci_rule_checks.py / test_record_id_dedup.py / test_matcher_recall.py.
- NEVER --no-verify; make pre-commit hooks pass honestly.
- Secrets: never commit; [REDACTED] placeholders only; gitleaks is blocking.
- Do NOT touch: logs/spool/* (read-only evidence), .handoff evidence files (append-only FIX_ROUND.md
  and NEW files are fine), sample_databases/, .env / credential files.

## 3. Execution protocol (unattended)
- STEP 0 first, once: audit the code for EVERY ledger item; mark DONE (with file:line proof) or OPEN
  in .handoff/FIX_ROUND.md (append-only ledger; create entry sections dated 2026-12-20). [VERIFY]
  items that already exist = DONE with proof, do not re-implement.
- Work order unless blocked: FIX-56 (CI green ASAP) -> FIX-52 replay acceptance harness (build it
  first; it is how you prove A-block and D-block items) -> A (01-18) -> D (38-45) -> B (19-30) ->
  C (31-37) -> E (46-55). Re-run FIX-56's gate after A-block lands.
- One commit per FIX-nn (tight themes may group), message `fix(FIX-nn): ...`, EVERY commit carries
  a `Docs:` line (J13 gate will reject otherwise). Append DONE + file:line + test-evidence to
  .handoff/FIX_ROUND.md in the same commit.
- Definition of done per item: unit/integration tests added or updated; behavior proven by a
  failing-then-passing test (RED/GREEN); `make lint` clean; `make test` / full D2 run green
  (baseline: 3942 passed, 24 skipped, 85 xfailed, 0 failed); `check.py` all stages green (deptry
  is blocking; if you change deps, sync pyproject <-> requirements, hook enforces).
- FIX-45 (pandas): owner GO granted — add to pyproject + requirements, `uv pip install pandas`
  into .venv (or the repo's documented way), prove spool batch path activates (warning gone).
- FIX-36 (decision memory): owner GO granted to enable in config for re-runs; the code already
  exists — make it work + tested.
- Replay harness (FIX-52) acceptance, measured against .handoff/forensics_c458/ + adjudication
  sheet: on logs/spool/wf_c45822d1.duckdb (READ-ONLY) after A-block: the 26 flagged megaclusters
  split per adjudication (DISH stays exactly TWO clusters: brand-owner vs retailer, directvdealer-29
  splits, Boeing drops Mesa Fire, Roman-numeral siblings separate); Techstars class merges via R2;
  contact fan-out numbers match DESIGN_field_cardinality measurements (4,737 facts / 822 clusters,
  max 531 trips the cap-flag not a crash). If a replay expectation is impossible without owner
  input, QUESTIONS block, not a guess.
- DB access: you have NO credentials for remote hosts (10.10.9.x) — never try. Destination write
  tests use the repo's local test conventions (localhost:5433 testdiffbot origin / localhost:5434
  destination, per tests/ fixtures and docker stacks you may manage locally; you may start/stop
  LOCAL test containers but NEVER the 10.10.9.41 box). Do not run the UI app server (:7881) —
  owner does a joint UI verification session after your wave; the app must stay launchable
  (default --mode gradio) and your tests must pass without it.
- If stuck on one item twice (same failure twice after real fixes): skip to QUESTIONS with exact
  error + your hypotheses, continue elsewhere. Never end the night early because one item is hard.
- Network/push: push after each DONE item batch; on push failure retry x3 with backoff; if origin
  is unreachable by end of run, keep committing locally and say so loudly in the final report.

## 4. Completion report (final commit + FIX_ROUND.md final section)
Table: FIX-nn | DONE/SKIPPED(question)/ALREADY-DONE(proof) | file:line | test evidence.
Then: full-suite numbers, replay-harness verdict per acceptance clause, QUESTIONS block (each: the
exact decision needed, options, your recommendation), anything deliberately NOT done + why.
State explicitly: "branch fix/full-wave-2026-12 pushed; NOT merged; waiting for owner merge it".
Notify the user that implementation is finished so he can start the UI verification session.
