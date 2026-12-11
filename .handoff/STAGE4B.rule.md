# Stage 4B — threshold re-sweep on the FIXED tree (pre-registration)

Date written: 2026-12-03, BEFORE any 4B sweep runs (mission pre-registration
rule). Author: BENCH agent.

## Question
Stage 4 (`.handoff/STAGE4.sweep.json`, `STAGE4.calibration.md`, tree `84ec8df`)
found **no τ supported anywhere** — best precision was 0.914 (dblp_acm @ τ=0.99)
— so `_AUTO_MATCH = 0.95` stayed provisional and acceptance items 8/9 stayed
BLOCKED. The engine has since changed (fix round F1–F7: comparison projection
now threads the mapper's field_mapping, I-9 multi-origin mapping rows, guard/
gate changes). Question: **on the fixed tree, does an honest τ\* now exist per
suite, and for which suites?**

## Protocol (IDENTICAL to Stage 4 unless listed as deviation)
- Grid: τ ∈ {0.50, 0.51, …, 0.99} (50 points), one curve per suite.
- Scoring set per suite: the FULL scored-pair set from that suite's
  fix-round run (identical set at every τ), pair scores = the quantity the
  app compares against the bar (`_resolve_core` final pair scores from the
  run's spool), truth = the suite's `truth/hard_pairs.csv` (tp by entity_id).
- Over-merge check: transitive closure of ≥ τ edges; clusters mixing truth
  entities counted, never averaged away.
- LLM adjudication convention unchanged: heuristic scores as spooled.

### Deviations (pre-registered, not post-hoc)
1. **Tree**: every swept run is on a fix-round commit ≥ the F-fix batch it
   tests; the FINAL sweep set is the runs on the final tip used for the
   owner-gate table (same runs ⇒ same scores.json ⇒ no second measurement
   drift). The `tree` sha is recorded in every 4B artifact.
2. **Suite set**: every suite that (a) COMPLETED on the fixed tree and
   (b) has hard_pairs truth with ≥ 10 true pairs is swept. Suites that
   FAILED at a gate are recorded as "not swept — no scored-pair set", not
   silently dropped. Suites that complete only under a labeled SUBSAMPLE
   policy (dblp_scholar_sub8k) are swept and labeled, exactly as in Stage 4.
3. **Comparator arm**: unchanged A_tree definition — but on the fixed tree
   it legitimately INCLUDES the F1 field_mapping projection; that is the
   point of the re-sweep, not a protocol change.

## Decision rule (unchanged from Stage 4, verbatim)
  supported(tau, suite):  precision ≥ 0.95 AND tp ≥ 10 AND recall > 0
  tau*(suite)  = the SMALLEST supported tau.
  If tau* exists for EVERY swept suite: calibrated global bar = max tau*(suite).
  If only SOME suites support a tau*: keep 0.95 global provisional; publish
    per-type calibrated bars only for suites that support one, with the type
    mapping stated; record the rest honestly as "no tau supports 0.95".
  If tau* exists nowhere: 0.95 stays provisional; acceptances 8/9 stay
    BLOCKED with the table as evidence. **No post-hoc bar-fitting to a
    favourite subset.**

## Artifacts
- Result: `.handoff/STAGE4B.sweep.json` (same per-suite schema as
  STAGE4.sweep.json: curve, band, records, true_pairs, supported flags) +
  result table appended to `STAGE4.calibration.md` under a "Stage 4B" header
  (Stage-4 rows are never edited).
- Sweeps run from `.tmp/bench_tools/threshold_sweep.py` (same code path that
  produced Stage 4; only inputs differ).

## Deviations observed while running (append as they happen)
- D1 (2026-12-11): sweep executed on domain tau>=0.70; below 0.70 recorded null. Reason: the fix-round tree spools final scores only for retained (>=0.70) pairs; excluded pairs are <0.70 by construction, so prediction sets are COMPLETE for every tau>=0.70 and the decision rule (needs precision>=0.95) is unaffected.
- D2 (2026-12-11): curve semantics = raw transitive closure of edges>=tau (the pre-registered definition). Official pairwise numbers = app output after guard/quality/human-review unwinding; verification deltas are reported per suite with this explanation, never hidden.
