# Lessons — what was tried and did not work

One entry per approach that failed, was reverted, or was rejected by a review
or a measurement: what was tried, the measured result, why it was dropped,
what replaced it, and a link to the record. Links, not copies (J2). Where a
source does not say why, the entry says "reason not recorded".

<!-- verified: b11913f -->

## Silent data loss

### Hard comparison budget truncated comparisons (before 2026-08)

- Tried: cap candidate-pair scoring at `_MAX_COMPARISONS` (10,000, later
  250,000) and break past it.
- Measured: on 2,484 records / 28,170 candidate pairs, 18,170 pairs were never
  compared and the run reported success; two identical runs produced 2,483 and
  2,482 output rows (unstable block iteration order, `llm_scored=0` both).
  Phase L made the loss counted; it was still loss — one entity later discarded
  711,670 pairs unexamined on a run that ended `completed`, and an enrichment
  run ended `completed` having dropped 9,556,382 pairs.
- Why dropped: data loss with no evidence it happened.
- Replaced by: lossy-by-design blocking (token blocks, filtering, purging,
  WNP meta-blocking) whose losses are properties of the block collection and
  are reported as upper bounds; `_MAX_CANDIDATE_PAIRS` (5M) kept only as an
  out-of-memory guard that fails the run loudly.
- Records: docs/architecture/data_pipeline.md §7,
  docs/architecture/known_problems.md §18.4,
  docs/decisions/0014-replace-budget-truncation-with-blocking-analysis.md.

### OFFSET pagination skipped rows (before 2026-08)

- Tried: extract with OFFSET/LIMIT.
- Measured: on a synthetic 300,000-row table with a 3-column key, 33% of rows
  were silently lost and the run reported success (a strict `>` boundary
  predicate dropped same-key rows at every batch edge). The `>=` fix then
  exposed a second bug: without a tiebreak, PostgreSQL reordered equal-key
  rows and duplicated 3 of 16,044 real Pagila rows.
- Why dropped: silent loss and silent duplication.
- Replaced by: keyset pagination — `>=` + a `boundary_seen` count + a
  deterministic md5/cityHash tiebreak column (`src/mcp_server/connectors/keyset.py`).
- Record: docs/architecture/data_pipeline.md §6.

### A blanket `*.gitignore` rule deleted real project inputs (2026, twice)

- Tried: bare `*.json` and `*.csv` lines in `.gitignore` (intended for data
  dumps).
- Measured: `src/ui/frontend/package.json` was silently untracked — a fresh
  clone could not `npm install`; then `tests/eval/pagila_staff.csv` was never
  committed to any branch and is unrecoverable from history — the eval
  harness degraded to a 2-row stub whose 3 distinct names hung Splink blocking
  forever, stalling every CI eval run.
- Why dropped: an ignore rule that matches source is a deletion you don't
  notice.
- Replaced by: narrower rules plus the `no-blanket-data-ignore` guard
  (pre-commit and `check.py guards`). The 1,500-row fixture still needs
  regeneration (recorded BLOCKED in `dc4d65b`).
- Records: AGENTS.md §"Rules that are mechanically enforced",
  docs/architecture/known_problems.md §18.1, TODO.md eval skip-guard note.

### A decorated function lied about its signature (before 2026-08)

- Tried: `retry_on_transient` without `functools.wraps`.
- Measured: `inspect.signature(connector.extract)` saw the decorator's
  `(*args, **kwargs)`, so `_accepts_pk_columns` was always `False` — keyset
  pagination never activated on any connector, on any run, silently.
- Why dropped: invisible until something introspects the wrapper.
- Replaced by: `@functools.wraps` on all decorators.
- Record: docs/architecture/state_and_graph.md §4.

<!-- verified: b11913f -->
## LLM over-reach

### The destination schema grew by invention (found 2026-09, Phase 0)

- Tried: let field mapping create new destination columns for unmappable
  fields (prompted, not enforced: a prompt saying "prefer a new column" was
  obeyed).
- Measured: a manual inspection found the destination `company` table grown
  from 14 columns to 43 with invented columns.
- Why dropped: the destination schema is a contract for downstream readers;
  code growth per run is unbounded drift.
- Replaced by: `map`/`skip` only — an LLM-proposed `new_column` is refused in
  code (`src/mcp_server/tools/map_fields.py`), unmappable fields land in
  `unmapped_fields`.
- Records: AGENTS.md §"Rules that are mechanically enforced" (BUG A),
  `4d33e0c:README.md` §Status ("Harness foundation" bullet),
  docs/verification/BASELINE_PRE_CHANGE.md.

### LLM metadata non-determinism changed schema shape between identical runs (Phase O, 2026)

- Tried: nothing — this was observed. Two runs of identical data produced
  identical candidate pairs (28,170), clusters (2,482) and row counts, but 15
  destination columns in one run and 13 in the other (the LLM folded
  `customer_id` differently).
- Why it matters: "re-run the same merge" was a coin flip on schema shape.
- Replaced by: run profiles pinning the four non-deterministic LLM decisions
  (`src/orchestrator/profiles.py::PINNED_KEYS`).
- Record: docs/architecture/llm_and_profiles.md §12.

### Per-row LLM scoring was never the plan (design, kept as a boundary)

- Boundary: every LLM call is O(schema) or O(borderline pairs), never
  O(rows) — "more LLM influence, not more LLM per row". Five call sites,
  listed in docs/architecture/overview.md §0. No measured failure; recorded
  so a future change doesn't cross it "reason not recorded" applies to any
  earlier per-row experiment — none is documented.

<!-- verified: b11913f -->
## Matching that merged too much

### Union-find over all above-threshold edges (before Phase L)

- Tried: chain every pair scoring above the bar into one cluster.
- Measured: one weak bridge merged whole connected components; merging on
  "not sure" evidence measurably destroyed distinct people.
- Replaced by: confident-edges-only clustering with WNP pruning, conflict
  repair on exclusive identifiers, and triangle support; borderline pairs go
  to the matches gate instead of an auto-merge (`_build_clusters`).
- Record: docs/architecture/data_pipeline.md §7.

### Average-linkage cohesion cut and name-coherence splits (Phase L era, later dropped from the main path)

- Tried: post-repair average-linkage cut on every component; splitting
  clusters whose names looked incoherent.
- Measured: a name-based split destroyed real merges (name coherence is a
  quality flag now, P16, not a cut); the cohesion cut left the main path
  (`_split_component` passes `min_cohesion=0`; the helpers remain only for a
  non-zero parameter).
- Why dropped: over-splitting cost real merges; precision is bought from WNP
  and repair instead.
- Record: docs/architecture/data_pipeline.md §7 ("The average-linkage
  cohesion cut … no longer part of the main path").

### Unique-identifier veto wired to one code path only (Phase O.2, caught by a unit test)

- Tried: thread `extra_unique_ids` through `_score_pair` only.
- Measured: on datasets under the 30-pair model threshold, the heuristic path
  never received the rule — two records sharing a name but declaring
  different member IDs merged anyway.
- Replaced by: both paths receive the declared ids.
- Record: docs/architecture/data_pipeline.md §7.

### `u` from the EM's own blocked candidates (before P13)

- Tried: take the disagreement rate `u` from the unsupervised EM.
- Measured: the EM only sees blocked look-alikes, so `u` came out far too
  high and every agreement was under-weighted.
- Replaced by: `_fit_match_model` draws 3,000 random unblocked pairs
  (seeded, reproducible) for `u`; `m` is fitted on candidates and `u`
  swapped in afterwards.
- Record: docs/architecture/data_pipeline.md §7 (P13).

<!-- verified: b11913f -->
## State, checkpointing, resume

### Row data inside LangGraph state (before Phase N)

- Tried: carry extracted rows in the checkpointed state dict.
- Why dropped: SQLite would serialize a 43-million-row list after every node.
- Replaced by: the per-run DuckDB spool (`src/orchestrator/spool.py::RunSpool`).
- Record: docs/architecture/data_pipeline.md §5.

### Spool deletion by in-memory membership (Part 1 era)

- Tried: delete spool files for runs no longer in `_active_workflows`.
- Measured: a run parked at a HITL gate lost its spool while a new run was
  starting — the in-process dict is not a liveness record.
- Replaced by (symptom-level): a 6-hour age guard. The root cause (run state
  in process memory) is still open and documented as future risk §19.2/§19.3.
- Record: docs/architecture/known_problems.md §19.2–19.3.

### HITL gate bodies on resume (2026, historical bug)

- Tried: putting gate side effects in the gate node body.
- Measured: with `interrupt_before`, the gate body never runs on resume —
  only the router does, so resume-time work silently didn't happen.
- Replaced by: resume-time logic in shared helpers called by
  `WorkflowManager.resume_workflow` (e.g. `apply_band_decisions`).
- Records: AGENTS.md §"HITL resume trap",
  docs/architecture/orchestration_and_ui.md §13.

### Cost ledger keyed on a constant session name (Phase O.5)

- Tried: accumulate tokens under `session_name = "merge-engine"`.
- Measured: every per-run cost query returned 0 calls while the semantic
  cache correctly logged 18 lookups for the run.
- Replaced by: the real `run_id` threaded through `llm_config`
  (`src/orchestrator/graph.py::get_initial_state`).
- Record: docs/architecture/llm_and_profiles.md §11.

### Helper misindented inside the client class (2026)

- Tried: inserting `_estimate_tokens` mid-class in `client.py`.
- Measured: Python ended the class at the dedent — `call_json`/`call_batch`
  became module functions; 5 tests failed with a missing attribute, nothing
  raised at import.
- Replaced by: placement tests + the lesson that wrong indentation in a class
  body is a silent structural bug.
- Record: docs/architecture/llm_and_profiles.md §11.

<!-- verified: b11913f -->
## Rejected dependencies (measured or checked, with reasons)

| Tried | Result | Replaced by / outcome | Record |
|---|---|---|---|
| OpenMetadata as the metadata store | needs 4+ services minimum for a catalog UI this project would still wrap | own metadata tables (ADR 0011 model) | docs/decisions/0010-reject-openmetadata.md |
| DataHub as infrastructure | worse footprint (GMS, Elasticsearch, MySQL, Kafka, ZooKeeper…) | its source/dataset/column model adopted into PostgreSQL | docs/decisions/0011-reject-datahub-adopt-its-model.md |
| Neo4j for traversal | graphs here are thousands of nodes, not millions | PostgreSQL + networkx | docs/decisions/0012-reject-neo4j.md |
| Informatica | commercial product, never installable here | capability benchmark only | docs/decisions/0013-informatica-benchmark-only.md |
| HierGAT reference code | PyTorch 1.4 / Python 3.7 research code, unmaintained | relational signal adopted natively (B.5) | docs/decisions/0017-reject-hiergat.md |
| RELATER reference code | Python 2, 2-commit history | `_relational_agreement` natively | docs/decisions/0018-reject-relater-code-adopt-idea.md |
| Utopia (Rust KG system) | this repo's own `kg` schema already is its decision ledger | reference pointer only | docs/decisions/0019-utopia-reference-only.md |
| AWS Ontop accelerator | Neptune/Bedrock cloud coupling | Ontop kept as a portable OBDA reference if a SPARQL need appears | docs/decisions/0020-ontop-study-not-aws-accelerator.md |
| `semantica` rule engine | pre-1.0, dragged an unrelated audio/CV dependency tree, failed to install | native rules-as-data engine (B.4) | docs/decisions/0021-semantica-immature-native-rule-engine.md |
| Databricks destination connector | unreachable, untested, no live instance to verify | connector deleted 2026-09-23; rebuild is new work | docs/architecture/known_problems.md §20 item 15, `4d33e0c:README.md` §Status |
| Splink 5.x | broke the Linker/DuckDBAPI surface `splink_*.py` use (9 mypy errors in CI) | pinned `>=4,<5` | `pyproject.toml` splink extra comment |
| numpy 2.5 stubs | PEP 695 syntax halted the whole `mypy src` run silently (93 files unchecked) | pinned narrowly in `pyproject.toml` | `pyproject.toml` numpy comment |

<!-- verified: b11913f -->
## CI, build, and environment

### "Mocked" integration tests making live LLM calls (2026-09)

- Tried: nothing deliberately — a fixture fell through to the production
  `config.yaml`, which pointed at a LAN vLLM box with no LLM timeout.
- Measured: the CI test stage hung 30 minutes while passing locally in 64s.
- Replaced by: test config isolation, LLM timeouts; CI green for the first
  time after four independent root causes (also: 47 unlinted ruff errors,
  the lost eval fixture, CI installing 5 of 8 extras).
- Record: `4d33e0c:README.md` §Status ("CI, cleanup and tooling" bullet), git log 2026-09.

### Docker image shipped a missing import (2026)

- Tried: `requirements.txt` maintained by hand alongside `pyproject.toml`.
- Measured: it silently dropped `networkx`; the image raised
  `ModuleNotFoundError` on the metadata graph view — and because that import
  is lazy, the app booted fine, so a boot-and-curl smoke test passed.
- Replaced by: generated requirements (`scripts/generate_requirements.py`),
  the requirements/pyproject drift guard, and the docker workflow's import
  resolution assertion.
- Record: `4d33e0c:README.md` §"Continuous integration", `Dockerfile` comments.

### The app bound to 127.0.0.1 only (Part 1.6.C)

- Tried: default uvicorn bind.
- Measured: the Docker boot test failed — a container's port-forwarding
  cannot reach a loopback-only bind.
- Replaced by: 0.0.0.0 bind with the auth caveat (API is unauthenticated —
  keep it localhost/trusted-network).
- Record: `4d33e0c:README.md` §Status ("Configurability, investigation UI,
  portability" bullet),
  docs/architecture/known_problems.md §19.8.

### Undeclared `python-dotenv` (found live 2026-08-10)

- Tried: rely on transitive installation for dotenv loading.
- Measured: a from-scratch bootstrap left every `${ENV_VAR}` placeholder in
  `config.yaml` unexpanded; the symptom was a spurious "invalid API key"
  error that was really "the key was never read from .env at all".
- Replaced by: explicit declaration + the M4 (declared-deps-used) discipline.
- Record: `pyproject.toml` python-dotenv comment.

### A performance gate anchored to one machine's speed flipped CI red (found 2026-12-20)

- Tried: the p16 quadratic-cost gate with an absolute-time threshold
  `big < 16*small + 0.5s`, calibrated on the local machine (5k 0.5s,
  20k 4s, 40k 14s).
- Measured: on fast CI runners the 0.5 s slack exceeded the whole 40k-name
  runtime (0.64 s), so the quadratic blow-up slipped under it every run and
  the strict xfail flipped to a loud unexpected-pass — red CI with nothing
  fixed.
- Why dropped: the threshold encoded one machine's speed, not the claim.
- Replaced by: the scale-free ratio `big < 20*small` (linear ≈ 8x,
  quadratic ≈ 64x) — it fails on any hardware that is actually quadratic
  and flips loud only when the cost truly becomes near-linear.
- Record: commit b11913f, `tests/part1/test_p16_attack.py` (C5 note on
  the assert records owner approval 2026-12-20).

### Even the scale-free time ratio flipped CI red — replaced by counted operations (FIX-56, 2026-12-20)

- Tried: the p16 giant-cluster cost gate re-anchored to the scale-free
  wall-clock ratio `big < 20*small` (the replacement above).
- Measured: fail/pass/fail/fail across runs on 2026-12-20 — the quadratic
  scan saturates at ~27.8x against the 20x threshold (1.4x margin), and the
  saturation point itself is a memory-hierarchy artifact that moves with the
  hardware, so the ratio is only speed-independent in its units, not in its
  value. Any wall-clock threshold on this curve is machine-dependent.
- Why dropped: acceptance law — the gate must not pass or fail based on
  runner speed; a noisy margin around the assertion's boundary is the same
  defect re-anchored, not fixed.
- Replaced by: counted operations — `sys.setprofile` c_call events sum the
  characters `str.find` scans over joined-text haystacks during one
  `quality_signals` call. The count is a pure function of the corpus
  (~2n x total_text today), identical on every machine; the strict xfail now
  flips exactly when the scan stops being quadratic, never when the runner
  changes.
- Record: FIX-56, `tests/part1/test_p16_attack.py::test_r2_giant_cluster_cost_is_near_linear_past_ten_thousand_names`
  (C5 note records the owner-approved rework; `.handoff/FIX_ROUND.md`
  2026-12-20 FIX-56).

### Newly gated tier's failures read as regressions (2026-12-20)

- Tried: reading the 29 failures the newly gated `tests/part1/` tier
  produced as regressions from the guard wiring.
- Measured: machine-checked against a clean worktree of base commit
  316c041, 27 of them failed identically there — the tier was documented
  "implemented, unverified", and the gate had only exposed pre-existing
  debt.
- Why dropped: a tier that was never gated cannot "fail"; it can only
  reveal.
- Replaced by: owner-chosen strict-xfail (2026-12-20 Q&A) — a trim-only
  `xfail(strict=True)` ledger in `tests/part1/conftest.py`; a test that
  starts passing flips to a loud XPASS instructing the line be deleted.
  Trap found on the way: the p14_6c parent re-runs its child test in a
  subprocess, where the child's own xfail makes the exit code 0 — so the
  parent is excluded from the ledger and the debt stays visible only as the
  child's xfail.
- Record: commit f50519a, `tests/part1/conftest.py`.

<!-- verified: b11913f -->

## Tooling invocation traps (found 2026-12-20, prompt-4 batch)

- Tried: `ulimit -v 12000000` around `pytest tests/unit` as a memory cap.
- Measured: the run died at ~86% with exit 127 and no pytest traceback —
  pandas/multiprocessing workers reserve virtual address space the cap
  forbids, long before real RSS matters. Don't cap this suite with `-v`;
  the unbounded run is the honest one (2086/2086 green).
- Tried: `markdownlint-cli2 docs` (directory argument) to reproduce CI.
- Measured: it linted raw `.pdf` bytes as markdown (tens of thousands of
  fake errors) and files CI never scans. CI passes explicit globs
  (`docs/**/*.md`) — reproduce with the same globs, not a directory.

### Attack-test vocabulary scraped from live docs (found 2026-12-20)

- Tried: chasing `test_d1_attack[20]`'s strict-XPASS as a state leak.
- Measured: it is not a leak — the test's VOCAB/WTS weights are scraped
  from `docs/**/*.md` at import, so doc content changes can move the
  scored cliff bands and flip this xfail to XPASS(strict). A docs-only
  change can therefore re-trip this alarm; check the corpus before
  suspecting the matcher.

## Reporting that lied

### `completed` treated as proof (measured 2026-09-24)

- Tried: trust the workflow status as the run's verdict.
- Measured: one run finished `completed` having discarded 9,556,382 candidate
  pairs unexamined, left 78 of 99 `company.name` values NULL, and produced
  zero field mappings for 8 of 16 entities. Separately, the matcher once
  reported `uncompared_pairs = 0` while having dropped 465 pairs.
- Why dropped: no stage can fail a run on its *results* — only on an
  exception. Status reports intent, not outcome.
- Replaced by: mandatory independent verification per task (AGENTS.md §"Live
  verification is mandatory"); pre-load invariants that refuse a bad load
  before writing; the write-the-scorer-before-the-run rule.
- Record: AGENTS.md §"Live verification is mandatory".

### Chat-rendered benchmark numbers (2026-12-06)

- Tried: carrying bench results in chat-rendered tables (they were typed, not
  machine-read).
- Measured: the retracted numbers disagreed with the box's own
  `scores.json` when machine-read again.
- Why dropped: a number in chat has no artifact behind it (D1).
- Replaced by: the committed scorecard, re-verified row-by-row against the
  box's `scores.json`; official numbers come only from that file.
- Record: commit 8dbbdf8 ("erratum — superseded chat-rendered numbers
  retracted"), docs/BENCH_SCORECARD.md.

### A healthy run killed for burning its wall budget (2026-12-10)

- Tried: treating "used up its timeout" as "the run is dead".
- Measured: s10dzl2 hit the 102-minute wall while still progressing (memory
  under its cgroup cap, mid-LLM-call, alive); both triple-source attempts died
  at ~102 min — no triple had ever been given a realistic wall.
- Why dropped: it measured the harness, not the system.
- Replaced by: `MAXMIN=300` for triple runs plus the rule "a run that burns
  its wall is a wall problem until proven a hang"; the burn is recorded
  honestly.
- Record: commit 657117b, docs/BENCH_SCORECARD.md run table.

### The bench harness lost in a cleanup (2026-12-10)

- Tried: nothing deliberate — `.tmp/bench_tools/` (drivers, chain scripts,
  run logs) was deleted in manual housekeeping.
- Measured: chain-log evidence for 10 bench rounds is gone; the official
  scorer on the box survived and was line-fingerprint-verified untouched.
- Why it matters: unrecoverable harness code and per-round evidence.
- Replaced by: faithful reconstruction to the documented contract, validated
  by a byte-same-schema smoke run before any number was trusted again.
- Record: `.handoff/FIX_ROUND.md` (2026-12-10 harness-loss entry), commit
  19eb1d2.

<!-- verified: b11913f -->

## The bench round and the real-user runs (2026-11-25 → 2026-12-19)

### Null/blank values counted as identity evidence (F10, measured 2026-12)

- Tried: scoring an agreement when two records share a blank field or a
  shared registrable domain with distinct URL paths.
- Measured: a null-key mega-cluster confirmed by replay, with truth-derived
  pre/post measurements on the run's own pairs (and an OOM process note).
- Why dropped: blanks are missing data, not evidence; counting them merged
  unrelated companies into one cluster.
- Replaced by: blanks contribute no evidence; shared domain + distinct paths
  is not identity (`src/mcp_server/tools/resolve_entities.py`, commit
  d2d4c66, test `tests/unit/test_f10_empty_string_not_evidence.py`).
- Records: docs/BENCH_ISSUES.md, `.handoff/FIX_ROUND.md` (F10 verdict entry).

### The identity picker judged on the shortest column (D4/F9, 2026-12)

- Tried: `null_identity_share` picked the "name" column by shortest mean
  length.
- Measured: it chose `city_name` over `ceoname` on the diffbot spool — the
  reproduced estimator (0.95 / 0.386) matched the spool counts exactly, so a
  gate block was partly an estimator bug, not a data problem.
- Why dropped: it measured the wrong column and blocked review on a
  measurement error.
- Replaced by: the picker judges on the densest naming column, shortest only
  among equal shares (commit 178de34); verified in production — diffbot's
  fake 0.95 gone (docs/BENCH_SCORECARD.md footnote 24, commit 5312bfe).
- Record: docs/BENCH_ISSUES.md.

### Gate thresholds proposed from a pinned all-zero population (F8/I-11, 2026-12)

- Tried: proposing the final-gate ceilings from the run's stored population.
- Measured: with an all-zero pinned population the proposals came out
  degenerate (sane-looking thresholds unrelated to the run's actual offenders).
- Why dropped: a proposal not computed from what moved is a fake measurement.
- Replaced by: relative ceilings propose from the run's movers only (commit
  e7ac763, test `tests/unit/test_f8_p10_degenerate_proposals.py`).
- Record: docs/BENCH_ISSUES.md, `.handoff/FIX_ROUND.md`.

### The approve-anyway dead end (real-user issue #11, 2026-12-19)

- Tried: letting an operator confirm past a failing guardrail.
- Measured: the guardrail fired correctly (13.5% largest-cluster share vs the
  1.57% ceiling, 118 flagged clusters vs 0.5) and blocked; but the
  approve-anyway path ended the run as "failed unrecoverably" with no retry or
  override route — the operator could only start over.
- Why dropped: a safety layer that works plus a UX dead end is still a dead
  end; the safety verdict itself stands (nothing was written).
- Replaced by: pending — the gate-UX redesign spec
  (`.handoff/FIXER_patch_gate_ux_redesign.md`, fixer ledger item); no code
  yet.
- Records: `.handoff/REALUSER_issue11_approve_anyway_dead_end.md`,
  `.handoff/DECISION_whole_database_er_mode.md` §26, commit 7d297d7.

### The empty-contract dead mapping verdict (real-user issue #4, 2026-12)

- Tried: trusting a mapping verdict that reported success.
- Measured: with an empty destination contract the pipeline was structurally
  incapable of proposing schema changes (stub-stripped candidates, empty
  prompt block, guard only at load time) — a silent, key-only success path.
  Root cause confirmed by three independent agent audits.
- Why dropped: a verdict that can never fail is not a check.
- Replaced by: pending in the fixer ledger (mapping/contract block, items
  19–30).
- Record: `.handoff/REALUSER_issue4_empty_contract_dead_verdict.md`.

### Config keys that configured nothing (real-user issue #6, 2026-12)

- Tried: setting LLM `timeout`/`max_retries` in `config/config.yaml`.
- Measured: the keys were dropped by the whitelist on the way into
  `LLMConfig` — the config silently lied about its effect (the second
  consecutive item found "verified" without an execution probe).
- Why dropped: a knob that turns nothing is worse than no knob.
- Replaced by: owner-directed config mitigation shipped (60→180 s, 2→4
  retries, commit 217169e); the forwarding fix is a ledger item
  (`.handoff/FIXER_patch_timeout_whitelist.md`).
- Record: `.handoff/REALUSER_issue6_timeout_config_dead_key.md`.

### The preflight writability chicken-and-egg (real-user issue #3, 2026-12)

- Tried: preflight probing destination writability by creating a probe table.
- Measured: the probe requires the target schema to pre-exist; the only
  `CREATE SCHEMA` in the codebase sits on the write-time connector path — a
  first run into a fresh schema cannot pass its own preflight.
- Why dropped: it rejects valid first runs.
- Replaced by: pending — a one-line fix was proposed and recorded, not
  implemented (owner no-code decision, fixer wave owns it).
- Record: `.handoff/REALUSER_issue3_preflight_writable_schema.md`.

### LLM votes paid for nothing (real-user issue #8, 2026-12)

- Tried: charging LLM adjudication on the ER path as if it decided outcomes.
- Measured: votes that could not change any result (paid-noop), while the
  already-built algorithm tiers sat unwired and one matcher config was dead.
- Why dropped: token spend without decision effect violates the point of the
  LLM budget (O(borderline pairs), not O(noop)).
- Replaced by: DECISION 17 priority re-scope (algorithm-first); the wiring is
  ledger work.
- Record: `.handoff/REALUSER_issue8_er_paid_noop_llm_and_dead_algorithms.md`.

### The db-catalogue as a relationship oracle (2026-12, measured verdict)

- Tried: reading another team's db-catalogue (dbig) for foreign-key /
  relationship facts to feed our gates.
- Measured: 5 true / 16 false claims checked, plus an all-false cross-source
  rate live; FK blindness on ClickHouse/Mongo on our side too.
- Why dropped: it is not a relationship oracle; trusting it would poison
  gates.
- Replaced by: using it as a schema/role/defect catalogue only, with a
  do-not-depend list recorded.
- Record: `.handoff/DECISION_whole_database_er_mode.md` §10 (commit e644567).

### The phantom dependency drop (2026-12, retracted after byte-check)

- Tried: reading a 12–19-row dependency-gate diff as silently dropped joins.
- Measured: a byte-check showed the renames were the designed I-1 rule
  (destination contract wins the entity name); the phantom hypothesis was
  retracted.
- Why it matters: two consecutive findings had been marked verified without
  an execution probe — the correction only landed because someone checked
  bytes.
- Record: `.handoff/FIX_ROUND.md` (DECISION G-9 entry, commit ee7f009).

<!-- verified: b11913f -->
## Open items with no lesson learned yet

- Resolution at 43M-row scale: never measured; 20k records in 39 s is the
  best measured (docs/architecture/known_problems.md §19.1).
- The eval fixture regeneration is still BLOCKED (`dc4d65b`); baseline
  matcher numbers date from the full fixture.
- Cross-source matching is the bench's measured weak axis (the gleif pair
  scored xw 0/5052 and 0/5102 predicted cross-source matches on the first
  pass, 0.528/0.627 F1 at best on the final pass); no lesson yet, the fixer
  ledger (54 entries, FIX-1…FIX-55, `.handoff/FIX_MASTER_LEDGER.md`) is the
  next attempt.
- License not chosen (owner decision pending since 2026-11-26; still absent
  as of 2026-12-19).

<!-- verified: b11913f -->

## Line-pinned lint baselines are merge-hostile under concurrent agents (2026-12-20 fix wave)

The wave ran four agents in one worktree; every commit re-lints the STAGED
snapshot repo-wide, and the arch baseline pins violations by file:LINE — so
any split that lands the baseline before (or after) the file whose lines it
pins fails the hook honestly, and partial commits become a chicken-and-egg.
Two rules follow: (1) land a line-pinned baseline update in the SAME commit
as the file whose line numbers it tracks, and stage exactly the self-consistent
set; (2) when updating pins, re-grep the CURRENT line, do not trust the agent's
number — it drifts within a single ruff-format run. Longer-term: key baseline
entries by content hash or violation text instead of line number.

## Decider separate-rules must measure evidence strength, not text difference (2026-12-20 fix wave)

The §C rules extracted from the wf_c45822d1 incident, implemented verbatim,
destroyed true duplicates in OTHER domains: `_conflicting_facts` treated
word-list INEQUALITY of summary/description as a fact conflict (any two
differently-FORMATTED copies of one payload became "proven distinct"), and
R3-sibling read a divergent suffix token where the identifier was merely
re-rendered with different separators ("23WXNE" vs "23WX NE" — the split
duplicate class). The 339-pair c458 replay stayed GREEN through both defects:
that corpus contains no formatting-variant true duplicates. The pre-D2
contract suite caught it (family/split dup reach collapsed 26→14 of 55).
Laws: a PROVEN-separate gate fires on CONFLICT (majority-disjoint token sets;
genuinely different identifiers after separator-squashing), never on mere
difference; and every decider change is validated against ALL pinned ER
contract suites (pre_d2, p6, p20, p21), not only the harness of the incident
that motivated it — one incident's corpus pins one incident's lesson.

## Never run repo-wide formatters over evidence directories (2026-12-20 fix wave)

`ruff format .handoff` reformatted python code blocks inside owner-authored
evidence markdown (REALUSER adjudication sheet). Evidence files are
byte-verbatim append-only artifacts; restored by checkout. Rule: formatters
run on `src tests scripts` paths only — never `.` when `.handoff`/evidence
dirs live in the repo. The damage is cosmetic until someone diffs evidence
against the owner's original — then it is trust damage.

## Include every NEW test file in orchestrator sweep lists (2026-12 fix wave)

A targeted sweep of 27 curated files passed while the full suite still caught 3 failures in tests/unit/test_fix_mapping_slice_2026_12.py — a test file a subagent had just created and that no sweep list named yet. When integrating a slice, discover new test files from the diff (git diff --name-only BASE -- tests) and add them to the sweep; curation drifts faster than the tree changes.

## Resolve-cache returns OLD-CODE results after you change laws (2026-12 round-2)

resolve_entities caches its result in logs/spool/_resolve_cache.duckdb keyed by
a CONTENT hash of (records, rules, subject) — code is not in the key. Every
replay/probe after a scoring-law change silently returned the pre-change
clusters, and the probe numbers looked like a law that "did not take". Set
MERGE_ENGINE_DISABLE_RESOLVE_CACHE=1 for every forensics/probe/replay process,
and treat an unchanged replay metric over a code change as cache until proven
otherwise. Same trap class as the D13 golden: measure the code, not the cache.

## Module-scope monkeypatch is process pollution (2026-12 round-2)

A new E2E test stubbed the resolve cache with module-level assignments
(`RC.get = lambda: None` at import). Every test collected after it in the
same process silently saw a dead cache — two cache unit tests failed in the
full suite while passing alone, and the failing pair moved with collection
order. Suite-level "isolation" bugs wear the same face as real regressions.
Never reassign shared singletons at module import in a test file; use an
autouse `monkeypatch` fixture so the patch is taken back, and when a test
fails in-suite but not alone, diff the FIRST failing collection prefix, do
not "investigate the code under test".
