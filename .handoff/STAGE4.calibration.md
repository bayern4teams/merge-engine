# Stage 4 — threshold calibration from hard_pairs evidence (pre-registration)

Date written: 2026-11-26, BEFORE any sweep ran (mission pre-registration rule).

## Question
`_AUTO_MATCH = 0.95` is marked provisional in `/v1/entity-types` (never
presented as calibrated). Does the benchmark's own `hard_pairs` truth honestly
support 0.95 — or a different number — as the auto-merge bar?

## Data
The four suites already baked-off in-process (identical load as d1_bakeoff):
dblp_acm (full), abt_buy (full), amazon_google (full), dblp_scholar@8000
(documented I-6 SUBSAMPLE prefix). Comparator arm = A_tree = the CURRENT
in-tree `idf_soft_similarity` (post D5/D6 code), scoring `_resolve_core`
final pair scores — the same quantity the app compares against the bar.
LLM adjudication OFF (borderline pairs keep their heuristic score, the same
convention as every D-series bake-off; noted deviation: the app's LLM tier
may lift a handful of borderline pairs above the bar that here stay heuristic).

## Sweep
tau ∈ {0.50, 0.51, …, 0.99} (50 points). For each suite × tau over the full
scored-pair set (identical set at every tau):
  precision = tp/(tp+fp) over pairs scored ≥ tau (truth pairs by entity_id),
  recall    = tp / true_pairs,
  over_merged = clusters (transitive closure of ≥ tau edges) mixing entities.

## Pre-registered decision rule
  supported(tau, suite):  precision ≥ 0.95 AND tp ≥ 10 AND recall > 0
  tau*(suite)  = the SMALLEST supported tau (prefer recall where precision
                 already holds — a bar that is unnecessarily high is as wrong
                 as one that is too low).
  If tau* exists for EVERY suite: calibrated global bar = max tau*(suite)
    (safe everywhere); publish per-type via /v1/entity-types source:"calibrated"
    and move _AUTO_MATCH if the max differs from 0.95 — "the number moves —
    say so with the table."
  If tau* exists only for SOME suites: keep 0.95 global provisional; publish
    per-type calibrated bars ONLY for the suites that support one, with the
    type mapping stated; record the rest honestly as "no tau supports 0.95".
  If tau* exists nowhere: 0.95 stays provisional; the report's acceptances
    8/9 stay BLOCKED with the table as the evidence. No post-hoc bar-fitting
    to a favourite subset.

## Deviations (record as they happen)
- (none yet)

## Result (measured 2026-11-26, tree `84ec8df` = I-1 fix in, D5+D6 in)

| suite | scored pairs | true pairs | P/R at 0.95 (today's bar) | best P at ANY tau | tau* |
|---|---|---|---|---|---|
| dblp_acm | 95,850 | 2,224 | 0.858 / 0.962 | 0.914 (tau 0.99) | none |
| abt_buy | 35,090 | 1,118 | 0.048 / 0.014 | 0.096 (tau 0.94) | none |
| amazon_google | 377,563 | 1,553 | 0.070 / 0.072 | 0.077 (tau 0.99) | none |
| dblp_scholar@8000 | 174,743 | 579 | 0.447 / 0.261 | 0.490 (tau 0.99) | none |

Curves: `.handoff/STAGE4.sweep.json` (50 taus × 4 suites).

**Verdict (pre-registered branch: "tau* exists nowhere"):** `_AUTO_MATCH =
0.95` stays **provisional**; nothing is published as `source:"calibrated"`;
acceptances 8/9 stay BLOCKED with this table as the evidence. The number did
NOT move because no number clears the rule: no threshold on any suite's
score distribution reaches precision ≥ 0.95 with tp ≥ 10 — even tau = 0.99
leaves dblp_acm at 0.914 (201 FP pairs score ≥ 0.99).

What the table actually says (consistent with D1's negative and D5's win):
the precision losses are NOT a bar-placement problem. FPs concentrate in the
same ultra-high score band as TPs (containment-cliff / I-5 code-mask classes
— pairs the comparator genuinely cannot separate), so *no* cut of that axis
separates them; D5's field-conflict cap removed 37 of them precisely because
it is a different axis, not a tighter threshold. The honest calibration
statement for rev. d: the 0.95 bar costs nothing in recall it should keep
(0.962 on dblp_acm) and buys nothing it promises on product suites; keep it,
stop calling it provisional-candidate-for-calibration, and revisit only when
D6+D12 score calibration (Part 3) makes scores comparable across corpora.

Deviation recorded: LLM adjudication OFF for the sweep (pre-registered); the
app's LLM tier can lift a handful of borderline pairs, and the app-side
comparisons agree — app dblp_acm precision 0.925 (scorecard row 1) is also
< 0.95, so the conclusion is the same with LLM on.

---

## Stage 4B — re-sweep on the fix-round fixed tree `657117b` (2026-12-11)

Pre-registration honored: `.handoff/STAGE4B.rule.md` (written 2026-12-03 before any 4B run);

swept from the reconstructed `.tmp/bench_tools/threshold_sweep.py` (original lost in the

2026-12-10 bench_tools deletion — reconstructed to protocol; reconstruction + first-run

leaf-count bug caught BY the built-in verification gate are in the FIX_ROUND ledger).

Suite set: the 12 COMPLETED owner-gate-pass runs; the 9 gate-aborted suites are recorded

'not swept — no scored-pair set', not silently dropped. Stage-4 rows above untouched.

Scores source: resolve_cache `retained_pairs` = final pair scores as spooled, LLM-band

adjudications included. Completeness argument: the run EXCLUDES iff score < 0.70, so the

retained set is exactly the pairs with final score >= 0.70 -> prediction sets are COMPLETE

for every tau >= 0.70. tau < 0.70 recorded null (excluded-pair scores are numeric-unknown;

irrelevant to the decision rule, which needs precision >= 0.95).

Verification gate (curve@0.95 raw-closure vs official scores.json app-output): deltas are

SYSTEMATICALLY official <= closure on BOTH tp and fp — the app's guard/quality/human-review

machinery unwinds raw-closure over-merges (gleif_sirene: closure fp 54855 -> official fp

11753). Decision rule is applied to the pre-registered closure curve; the divergence is

evidence for the flagged/guard design review, NOT post-hoc curve-fitting.


| suite/entity | records | scored (>=0.70) | true pairs | tau* | P/R at tau* | mixed-truth clusters @0.95 | verdict |
|---|---|---|---|---|---|---|---|
| febrl/person | 21000 | 14170 | 13972 | **0.7** | 0.9683/1.0 | 107 | tau* exists |
| geo_settlements/place | 3054 | 1911 | 4391 | **0.7** | 0.9766/0.5028 | 6 | tau* exists |
| affiliations/organisation | 2260 | 9567 | 16795 | **0.99** | 0.9618/0.0165 | 9 | tau* exists |
| amazon_google/product | 4589 | 2561 | 1553 | none | (P@0.95 0.0471) | 342 | no tau supports 0.95 |
| google_v1/company | 16 | 1 | 20 | none | (P@0.95 None) | 0 | no tau supports 0.95 |
| dblp_acm/publication | 4910 | 3092 | 2224 | none | (P@0.95 0.8625) | 96 | no tau supports 0.95 |
| dblp_scholar/publication | 66879 | 22858 | 13763 | none | (P@0.95 0.2658) | 2734 | no tau supports 0.95 |
| gleif_norway/company | 15718 | 29728 | 5105 | none | (P@0.95 0.095) | 1062 | no tau supports 0.95 |
| gleif_sirene/company | 15916 | 22198 | 5205 | none | (P@0.95 0.0858) | 767 | no tau supports 0.95 |
| abt_buy/product | 2173 | 1232 | 1118 | none | (P@0.95 0.0655) | 48 | no tau supports 0.95 |
| dblp_scholar_sub8k/publication | 8000 | 1415 | 579 | none | (P@0.95 0.4559) | 103 | no tau supports 0.95 |
| musicbrainz20k/track | 19375 | 13013 | 16250 | none | (P@0.95 0.8623) | 205 | no tau supports 0.95 |

**Decision-rule outcome (verbatim rule):** tau* exists for SOME suites only (affiliations/organisation @ 0.99, febrl/person @ 0.7, geo_settlements/place @ 0.7). => Global 0.95 bar STAYS PROVISIONAL; acceptance items 8/9 stay BLOCKED. Per-type calibrated bars (with truth-derived type mapping): person 0.70 (febrl), place 0.70 (geo_settlements), organisation 0.99 (affiliations). All other swept entities: no tau supports 0.95 on the closure curve. No favourite-subset fitting: the rule was applied mechanically to all 12 swept suites.
