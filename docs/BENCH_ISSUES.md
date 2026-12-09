# Recorded benchmark issues (with reproduction) — merge-engine vs box suites

## I-1  parse_request entity-name flake → zero mapping coverage → guardrail refuses load (dblp_acm, full request)

Severity: P1 for this suite — kills ~1/3 of runs; the two entities of the run
name differently across identical runs:

- s1dblp  (b3a83b6): resolve ran entity **'publication'**, 287 borderline pairs.
- s1dblp2 (c811d5e): mapping_coverage measured **0.8** (entity matched the
  destination table `publication`); run later killed by a driver bug (I-2).
- s1dblp3 (1dbe5a1-dirty, D5 fixes in progress): parse_request extracted
  `target_entities: ['paper']` (log: parse_request:271). Every stage followed
  the wrong name: `map_fields` looked up destination columns for entity
  'paper' — none exist (the fixed destination contract table is
  `publication`) — so the LLM mapped **0/5 fields** ("no destination column
  available in the provided schema"), the pre-load guardrail fired
  (`mapping_coverage = 0, threshold 0.1`) and refused to load.
  **The guardrail did exactly its job; the defect is upstream.**

Root-cause pointer: `parse_request` LLM takes the entity name from the SOURCE
table names (`public.papers`) instead of the destination contract / declared
`entity_types: [publication]`; it is non-deterministic which name it emits.
Observed rate on identical full-request runs: 2/4 (s1dblp, s1dblp2 got
'publication'; s1dblp3, s1dblp4 got 'paper' despite the request text saying
"merge all publication records" — the LLM renames publication->paper from the
source table). Fix shape (owner call — not mine mid-benchmark): reconcile
extracted target_entities against destination table names (or suite
entity_types) before propagating, with the destination contract winning.

**FIXED (owner assigned 2026-11-26).** Reconciliation now happens inside
`parse_request._finish` — the destination contract wins, deterministically:
(a) a group name resolving to a contract table via the existing alias
vocabulary takes that table's own name (added the scholarly-publication
alias group so `paper`/`papers` resolve to `publication`); (b) when the
contract is EXACTLY ONE table, every source group folds into it (the
destination says: these sources describe one thing). Ambiguous contracts
never fold. Unreadable contract → naming stands and the guardrail remains
the backstop. The `entity_tables` cache fingerprint is now destination-
scoped so a name cannot replay against a different destination DB.
Proof in `tests/unit/test_parse_request_node.py::TestDestinationContractNaming`:
BOTH captured flake answers ('paper' from s1dblp3, 'publication' from
s1dblp5) replayed through the node emit `['publication']` with membership
intact, and the real `pre_load_gate` coverage invariant passes on the
contract name the reconciled run now carries.

Reproduction (needs the box):

```
cd ~/Projects/merge-engine && .venv/bin/python .tmp/bench_tools/run_driver.py \
  dblp_acm --request full --allow-draft --tag repro_i1 --max-minutes 170 --port 7881
# expect ~1/3 of runs: debug.log "Extracted target_entities: ['paper']" then
# "Field mapping for 'paper': 0 mapped" then load_data refusal.
# evidence of a bad run: .tmp/benchmark_runs/dblp_acm/20261125-1702_1dbe5a1-dirty_s1dblp3_full_DRAFT
```

## I-2  (harness, FIXED) driver overrode the gate's proposed thresholds

run_driver confirmed human_final_approval with hardcoded
`flagged_clusters: 1.0` while the run measured 17 (gate itself proposed 34 —
data-derived `2*median`). s1dblp2 died on this, not on an app defect. Fixed:
driver now confirms the gate's own proposed thresholds verbatim.

## I-3  (harness, FIXED) driver teardown crash

`proc.wait(timeout=30)` raised after SIGTERM teardown, losing score output of
an otherwise-completed run (s1dblp). Fixed: escalate to SIGKILL.

## I-5  shared family code masks a model-code conflict (over-merge, destructive direction)

`_conflicting_codes` calls codes conflicting only when NO code of one name
appears anywhere in the other. Verified live (in-process, this tree):
"…Media Player - MB562LL/A" vs "…MB565LL/A": code sets
{mb562ll, 120gb} / {mb565ll, 120gb}; the shared `120gb` makes
`_conflicting_codes` False, the pair scores 1.000 and auto-merges. Same for
"Samsung YP-S2ZW" vs "YP-S2ZG", "…- Sil" vs "…- Bla" (no codes at all),
"LaCie … 301278" vs "301829". This is the abt_buy FP class in the D1
bake-off driver (top FPs all at conf 1.0) and plausibly part of dblp_acm's
must_not_auto_merge 41/46 + must_not_merge 252/270 misses. Fix shape
(owner call): per-code conflict should ignore codes shared by BOTH names
(the pair shares 120gb, differs on mb562ll/mb565ll — a model variant), i.e.
compare the code sets after removing the intersection, mirroring how
shared rare-name tokens are already handled. Not touched mid-benchmark.
Repro: `python -c "from src.mcp_server.tools.resolve_entities import
_conflicting_codes as f; print(f({'name': 'x 120GB - MB562LL/A'},
{'name': 'x 120GB - MB565LL/A'}))"`  # prints False, wants True

**Status: FIXED (F5, owner decision §D-A opt1 — all-codes-disjoint).**
`_conflicting_codes` now fires unless EACH side sees ALL of its own codes
in the other's name; the family-masked shape above prints True and the
conflict cap holds the pair out of the auto band. Acceptance:
`tests/unit/test_i5_all_codes_disjoint.py` (masked model codes conflict;
identical/subset code sets never do; year-only names never fire). Measured
arm being re-run by the bench agent against `.handoff/STAGE4.i5-options.json`
(abt_buy over-merge, dblp bit-identity, amazon) — deltas in the ledger.

## I-4  (pre-existing, HEAD) numeric-literal gates red at HEAD

test_p14_acceptance::test_6c fails at HEAD (introduced by 2f90c83:
`_SOFT_CALLS_PER_TOKEN = 8` unbaselined), and every "vs parent" gate that
re-runs it (p10/p13/p17/d1/d2/d13/d15) fails transitively. Baseline suite
run (clean HEAD) proves it is not from the D5 fix.

## I-6  dblp_scholar exceeds the candidate-pair guard in-process (D1 blocker)

The D1 bake-off on full dblp_scholar (66,879 records: dblp 2,616 + scholar
64,263) dies in `_generate_candidate_pairs`:
`CandidatePairBudgetExceeded: Blocking retained more than 5000000 distinct
candidate pairs` — `_MAX_CANDIDATE_PAIRS = 5_000_000` is the app's
out-of-memory guard and it refuses to truncate silently (correct app
behaviour; the bake-off must respect it). Measured ladder (prefix n ->
retained pairs): 8,000 -> 174,743; 16,000 -> 499,217; 24,000 -> 936,329;
32,000 -> 1,488,715; 66,879 -> > 5,000,000 (guard fires; growth ~O(n^1.9),
so the guard binds somewhere around 50k records for this corpus). The bake-off
row is labeled SUBSAMPLE at n=8,000.
Consequence for the app: whatever the suite's real app path does with this
guard decides whether Stage 1 can score dblp_scholar at all — the guard
error names the levers (tighter blocking keys / raise the guard), owner
call. The bake-off will NOT monkey-patch the guard upward on the full set
without stating it.

**Policy exercised (2026-11-26, owner instruction "8k-subscribe policy so a
5M-pair-suite row exists honestly"):** new draft package
`dblp_scholar_sub8k` — the documented prefix (dblp 2,616 + scholar 5,384 =
8,000 records) with truth FILTERED from dblp_scholar's own labels (closed
entities only for destination truth). Builder stored at
`scratch/merge-engine/build_sub8k.py` on the box. selfcheck green,
load_origins zero mismatches, Stage-1 row completed — docs/BENCH_SCORECARD.md
row 4. The guard itself remains untouched app behavior; full-corpus scoring
still awaits the owner's lever choice.

## I-7  (harness, FIXED) driver died on one timed-out status poll

`s1amaz` (20261125-2335_a5911a1) died mid-judgement (~62/200 LLM pair
calls) when ONE `/api/workflow/<tid>/status` poll exceeded the driver's 60 s
read timeout — the app can block a status read behind long synchronous work.
Fixed in run_driver.py: poll failures print and retry instead of raising
(same crash also killed the first s1dblp attempt at teardown, see I-3). The
underlying app behavior (a status endpoint that can block > 60 s) is an
observation for the owner, not a benchmark blocker.

## I-8  amazon_google app run dies after match-model fit (twice)

s1amaz2 (20261125-2346_3e39933) survived every harness poll (I-7 retry
worked: ~40 ReadTimeouts logged) but the APP went silent 2 min after
"Match model fitted over 359326 candidate pairs (match_prior=0.001)" — last
log 23:48, process later found gone; the machine was at 14/15 GiB RAM with
load 300+ at the time (my own dblp_scholar probes contributed). Driver
timed out at budget with 0/1553 must_merge — the run never got past scoring.
s1amaz died at the same resolve stage one attempt earlier. Observation for
the owner: in-process scoring of a 359k-pair amazon_google candidate set is
where this suite dies; the abt_buy run (30k pairs) passed the same stage.
Root cause (OOM vs hang) unconfirmed — no dmesg/journal access here.

**RESOLVED by retry with instrumentation (s1amaz3, 20261126).** Third run
on the same suite/tree completed in 549.4 s (ER 0.055/0.077/0.064). RSS of
the app's whole process tree, sampled every 15 s (run_driver.py `rss.log`):
peak **1.46 GiB** across the run, plateaus ~0.9 GiB while scoring the 359k
candidate pairs — no OOM trajectory anywhere. Host at the time: ~8.8/15 GiB
used with my probes gone. The two earlier deaths were the host under
self-inflicted memory pressure (parallel D1/dblp probes), not an app defect:
**I-8 closes as environment, not app.** Keep the sampler: any future silent
death now carries its own evidence.

## I-9  mapper maps ONE origin of a multi-origin same-shape suite, siblings UNMAPPED

Two independent Stage-1 runs, same failure shape, no intervention between
them:

- febrl (s1febrl): mapping 20/60 = 0.333. `scores.json` wrong list = 40
  UNMAPPED misses, exactly 10 columns for each of origins a/d1/d2/d3; only
  origin b's person table mapped. Mapped-side precision 1.0, recall 0.2.
  Conflicts rode down with it: 12783/17030 = 0.751 (unmapped columns cannot
  conflict-resolve).
- geo_settlements (s1geo): mapping 14/32 = 0.438. Wrong list = 18 UNMAPPED
  misses, exactly 6 columns each for dbp/fb/nyt; only gns mapped — and gns
  is the HIGHEST-priority origin (`origin_priority: {gns: 2, ...}`), so
  destination-cell damage is smaller than febrl's (0.818 cell accuracy,
  conflicts 2306/2858 = 0.807 still depressed).

Shape: when several origins expose near-identical table shapes to one
destination entity, the field mapper emits mapping rows for ONE origin and
leaves every sibling column UNMAPPED — while ER on the same runs stays high
(febrl 0.991/0.999/0.995), i.e. entity resolution sees all origins but the
column mapping does not. The I-1 fix (destination-contract naming) is in
both runs' tree; this is downstream of it, in mapping, not parse_request.
Attribution inside map_fields is NOT established (needs a focused repro —
single candidate: map_fields maps only the priority-top table per entity).
Cost is measured (the two mapping/conflict numbers above). Priority: blocks
any mapping-accuracy acceptance on every multi-origin suite (most of the
remaining program).

**FIXED pending re-bench (F1).** Attribution settled by measurement
(`.handoff/GLEIF.xw-diag.md` CONFIRMED the chain posted to FIX_ROUND.md):
the gate payload emitted ONE row per DISTINCT COLUMN NAME —
`_build_field_provenance` backfilled origin with first-origin-wins
`setdefault`, `_build_mapping_rows` emitted one row per (entity,
source_field), and the box scorer reads every non-emitted (origin, table,
column) UNMAPPED. The mapping DECISION was always shared across origins
(febrl ER 0.991 on the same run — the load path was never the defect, the
PAYLOAD was). Fix: mapped rows are expanded per supplying (origin, table)
(`_build_field_provenance` returns every supplying origin; row builder
fans out); skip rows keep the first-origin display contract. Proof:
`tests/unit/test_multi_origin_mapping_rows.py` (expansion, shared-decision
carried, single-origin byte-identical, empty-tag UI contract kept),
`check.py all` green, `tests/part1` A/B 0 new failures. Acceptance:
febrl/geo/musicbrainz mapping rows re-scored by the bench agent.

## I-10  single-column within-origin suite: match model fits to match_prior=0.000 and excludes EVERY candidate pair

affiliations (s1aff, `20261126-1623_80fee52_s1aff_full_DRAFT`): one origin,
one business column (`affil1`), 2,260 records, 16,795 truth must_merge pairs.
Log chain (debug.log, all within 4 s):

- `_generate_candidate_pairs: 30593 pairs … from 865 blocks` (blocking fine);
- `fellegi_sunter:518 — Estimated match model over 30593 pairs:
  match_prior=0.021, fields=['affil1']` (init sane);
- `resolve_entities:1666 — Match model fitted over 30593 candidate pairs
  (match_prior=0.000)` (fit COLLAPSED to zero);
- `resolve_entities:823 — Built 2260 clusters: matched=0, excluded=30593`.

Scored row: ER P undefined / R 0.000 (0/16795 must_merge), cell accuracy
0.214, conflicts 69/323. The app's own guard rails were clean (must_not_auto
87/87, must_not 91/91) — it achieved them by merging NOTHING. Mapping 3/3
(the single-origin case is exactly where I-9 cannot bite).
Shape: EM over a one-field comparison space converges to the degenerate
zero-match fixed point, then every scored pair falls under the exclude line.
Root cause inside the fit NOT established (would need the m/u tables; one
run's evidence). Cost: the entire suite's recall (0/16795) — an ER floor
equal to zero for single-column within-origin data.

**FIXED pending re-bench (F4 + F4b + name-role exception — single-field NON-name degenerate fits take the FULL rule path; a single-field fit whose field reads as a NAME keeps ranking + the narrow floor, because the weighted rule path is IDF-blind and the pinned pre-D1/D5 contracts forbid lifting common-token-only names into the band).** Root cause
now ESTABLISHED, from the persisted `er_match_models` of this very run
(checkpoints.db): the fit is NOT signal-less — m/u = 0.0421/0.0001 on
exact (+8.3 bits, ranks correctly) — but the sampled-u pin sets
`match_prior` to 2.4e-4, so even EXACT agreement on the single field tops
out at ~0.07, under the 0.70 auto-exclude bar. Every candidate is excluded
BY CONSTRUCTION: an ER floor of zero with the guard rails passing by
merging nothing. Sweeping every persisted fit model in the recorded runs:
the model-ceiling-under-the-bar shape is exactly the set of entities that
produce ZERO band candidates today (affiliations; chinook's album/artist/
invoice_line/playlist_track; pagila's junction entities incl.
`film_actor` 0.007; diffbot's contact/experience), while every entity that
currently merges has a ceiling ≈ 1.0 — the guard cannot touch them.
Fix shape had to dodge a pinned contract: p14's own fixture fit is
band-degenerate too, and P14's DF-ordering acceptance (1d/1e: rare-token
agreement must outrank high-df agreement; the heuristic INVERTS this)
forbids discarding or rescoring the model. F4 first shipped the narrow
RULE FLOOR: pairs whose comparison vector is FULL agreement (EXACT
wherever evidence is carried, at least one exact) scored max(model,
weighted heuristic). Bench-measured (2026-12-03) that floor is NOT the
owner's shape: it rescued 15 of 16,795 truth pairs — only 3 are
EXACT-equal strings; affiliations recall must come from the fuzzy pairs.
F4b splits by what a dead fit still means: a SINGLE-field degenerate fit
has nothing left to weigh for ANY pair, so the full weighted rule path
REPLACES the dead bands for every below-bar pair (status
`degenerate_fit_rule_path`); a MULTI-field degenerate fit keeps its
ranking for non-exact pairs — a measured probe of rescoring all pairs
under it broke two part1 guards (p14 family), so those keep the narrow
floor. Nothing else's score moves. LOUD everywhere: WARNING at fit time
names the entity's condition;
`resolution_stats[entity]["match_model_status"]`
(`fitted | heuristic_only | degenerate_fit_rule_floor |
degenerate_fit_rule_path`) rides to the matches-gate payload as
`scoring_fallbacks`. Proof:
`tests/unit/test_f4_degenerate_fit_fallback.py` (measured s1aff m/u shape
replays: duplicates auto-merge; the fuzzy near-pair reaches the review
band ONLY under the single-field rule path; multi-field dead fit keeps
the narrow floor with the near pair's model score untouched; healthy fit
untouched; predicate vs bar; payload listing) + p14 1d/1e green with the
guard active. Acceptance: the
affiliations row moves off the 0-recall floor; on re-bench every
`scoring_fallbacks` entry is a diagnostic lead, not a silence. JUDGMENT
CALL (flagged for owner): the deeper defect is P13's prior population —
the bar is applied to CANDIDATES but the prior is the RANDOM-PAIR match
rate; with 16,795/30,593 candidates true, the prior says 0.024%. Changing
that would re-fit all 19 suites' bands (owner call, not this round's).

## I-11  P10 pre-load gate's relative proposals abort a near-clean corpus (pagila)

pagila s1pagila (`20261126-1624_cd52a4c_s1pagila_full_DRAFT`, FAILED, 636 s):
guardrail text — `mapping_coverage = 0 (threshold 0.273; violating:
film_actor, film_category, inventory, payment, rental); largest_cluster_share
= 0.002 (threshold 0; violating: customer)`; nothing written (all 10
destination entities missing 100%; FK/junction/weak-role and mapping numbers
still scored from pre-load state, see scorecard row 8).

Shapes (semantics read from `src/orchestrator/nodes/load_data.py`
pre_load_gate, not inferred):
(a) coverage floor m/2 — five junction/transaction entities at 0 coverage.
    Whether the mapper refuses junction tables by design or misses them the
    way I-9 misses sibling origins is NOT established here.
(b) largest_cluster_share ceiling = min(2×median, ½): on a clean copy of a
    production DB, most entities have largest_cluster 0 → median 0 →
    ceiling 0, and customer's single legit 2-record cluster (0.002) trips a
    threshold of 0. Any run that merges almost nothing AND one small cluster
    fails this invariant — the gate's own docstring admits relative
    proposals only catch "ALL bad alike" via floors; the mirror (ALL good
    but one) aborts.
Cost: whole pagila suite unscoreable end-to-end (plus chinook is the same
corpus family FK-rich shape — expect the same until resolved).
No implementation; owner-side call on the gate's proposal shape.

REPEATED (chinook s1chink, `20261126-1636_4214b2b_s1chink_full_DRAFT`,
FAILED 131.6 s — predicted before the run from this shape, then confirmed
verbatim): `mapping_coverage = 0 (threshold 0.462; violating: invoice,
invoice_line, playlist_track); largest_cluster_share = 0.0588 (threshold 0;
violating: invoice, track)`. Same two shapes, different corpus, no
intervention between runs. I-11 is a REPEATED, PREDICTIVE defect shape, not
a one-run artifact.

REPEATED ×3 (musicbrainz20k s1mbz, `20261126-1639_1f47bd2_s1mbz_full_DRAFT`):
mapping 22/50, wrong list = 28 UNMAPPED, exactly 7 columns each for s1–s4,
only s5 mapped. The mapped origin differs per suite (febrl: b — the SECOND
priority tier; geo: gns — the top priority; mbz: s5 — the last origin): no
consistent priority rule, so "maps the top-priority origin" is NOT the
shape; "maps exactly one origin" is. Three suites, three corpora, one run
each, same mechanical fingerprint — attribution inside map_fields remains
open, cost measured per row.

THIRD FK-RICH OCCURRENCE + NEW INVARIANT (diffbot s1diffb4,
`20261128-1531_a7a65b1_s1diffb4_full_DRAFT`, FAILED 3776.7 s): both known
shapes (coverage-0 on ten relation/lookup entities vs floor 0.0217;
largest_cluster_share 0.135 vs ceiling 0.00707) AND a third invariant the
FK-rich family had not yet tripped: `null_identity_share = 0.95 (threshold
0; violating: company)`. Company records evidently carry their name
somewhere the gate's identity picker does not consider (95% read NULL), so
the ceiling — again a run-relative 2×median ≈ 0 — is trivially exceeded.
Three suites, three corpora, five entities tripping ceilings of ~0: the
gate's relative proposals are the common failure axis, now measured on
clean (pagila, chinook) AND dirty-with-structure (diffbot) data. Still no
implementation — owner-side shape call.

FIFTH OCCURRENCE (linkedin s2link, `20261129-0737_7ef092c_s2link_full_DRAFT`,
FAILED 3046.9 s): coverage 0 on FOURTEEN junction/lookup entities (threshold
0.0278); null_identity_share 0.386 (location, social_profile) vs threshold 0;
largest_cluster_share 0.987 vs threshold 0. Mapping column itself was 139/143
— the gate aborts on junction coverage, not main-table mapping. I-11 family
now: 5 suites (pagila, chinook, diffbot, zoominfo, linkedin), 4 distinct
invariants tripped across them (coverage, null_identity, largest_cluster,
flagged_clusters), 4 clean AND dirty corpora. The pattern is the gate's
run-relative proposals themselves on relational multi-entity suites.

**F3: the COVERAGE axis (a) is FIXED pending re-bench (gate-scope — D3
confirmed NOT the mapper).** D3 measurement (`.handoff/I11.coverage-diag.md`):
on all five dead suites the coverage-0 violator set is EXACTLY the source
tables absent from the destination contract (pagila 5 of 15, diffbot 10 of
12, linkedin 14 of 16), the mapper listed every column with the correct
refusal ("no destination column; cannot create new column" — the contract's
right answer), and same-run mapping accuracy is high (pagila 0.908, linkedin
0.972). The gate was measuring `mapped/width` for entities the contract
never targets: a guaranteed zero against a median-derived floor, fatal by
construction. The gate STAYS — its judgment over IN-contract entities is
untouched and gets STRICTER: `pre_load_gate` now receives the destination's
actual tables (`preview_destination_tables`, the same read-only open/
introspect/close pattern as P17's defect preview) and exempts from the
mapping_coverage invariant only entities whose loader-side destination
resolution (`_resolve_dest_table` — the same function the loader uses, so
gate and load cannot disagree) lands outside the contract AND whose
coverage is a guaranteed zero. Exemptions are NAMED in the payload
(`coverage_exempt`, per-entity reason) and logged — never silent. Exempted
zeros also leave the MEDIAN (excluding guaranteed zeros RAISES the floor;
pinned by test). If exemption would leave the invariant nothing to judge,
it is dropped and the old failing judgment stands; with no contract
information, no exemptions, old behavior exactly. Unit proof:
`tests/unit/test_f3_gate_contract_scope.py`. STILL OPEN (unchanged by F3):
the relative-ceiling axes (b) — largest_cluster_share / null_identity_share
ceilings of ~0 on clean corpora — remain the owner-side shape call recorded
above; suites tripping those (pagila's customer 0.002 vs 0) may still abort
on THAT axis after this fix. Acceptance for F3: on re-bench, NO suite names
an out-of-contract table among `mapping_coverage` violators again; the
exempt set is named in the gate payload.

FIXED (F8, owner-approved axis-(b) unit) for the DEGENERATE case of (b):
the largest_cluster_share ceiling is now proposed from the median of the
entities that ACTUALLY MERGED (a share of 0 is pinned by definition for
entities that cannot merge — pinned zeros must not outvote movers into a
ceiling of 0), with the sanctioned majority cap as the nothing-merged
fallback; NULL-identity and flagged ceilings keep their full-population
median (zeros that ACHIEVED zero are a standard, not degeneracy: every
pinned burst/storm test stays green — p10_attack, p10_acceptance,
p16, d3) but are floored strictly above 0 so no ceiling is ever displayed
as 0; for integer flag counts and >=2-record NULL bursts the floor changes
no verdict, and the ½ never-a-majority cap binds all share ceilings as
before. Unit: `tests/unit/test_f8_p10_degenerate_proposals.py` (degeneracy
tests RED before, GREEN after; protective scenarios green through).
BRINGS NUMBERS BACK PER OWNER RULE: post-F8 ceilings are non-zero, so
aborts that persist were NOT degeneracy: zoominfo flagged 71 vs a real
mover median (ceiling 10 pre-F8, same post-F8), chinook flagged 370,
linkedin largest_cluster_share 0.987, diffbot null 0.95, google null 0.125
/ largest 0.5 — each measures a genuine violation of its invariants as
pinned; whether those corpora are "legitimate runs" is the reopened owner
ruling, not an estimator defect.

FIXED (F9, D4 follow-up) for a SECOND estimator defect inside the same
invariant: `_identity_column` ranked identity candidates by name
properties and broke ties on SHORTEST NAME, so a legitimately sparse
qualifier impersonated the entity's identity — diffbot company judged on
`ceoname` (197/3941 populated -> reported null share 0.95 reproducing the
gate output exactly) while `fullname`/`entityname` were 3941/3941; linkedin
location judged on `city_name` (43/70 -> 0.386) while `country_name` was
70/70. Both aborts were estimator artifacts on fully-named corpora. Fix
keeps every protective rank pinned by p10 (id-like last, hint rank,
whole-word before buried) and replaces only the FINAL shortest-name
tiebreak with least-NULL-share-first, shortest name among EQUAL shares —
data-driven only at the judge site that holds the shape's rows; every
rows-less call site keeps the pinned ordering byte-for-byte. zoominfo
{job_title,title} (both 7110/7720, equal shares) still judges `title` at
the true 0.079 — that one remains the owner threshold call. Red-first:
`tests/unit/test_f9_identity_picker_density.py` (dense-column controls RED
pre-fix; equal-share-shortest, all-null-full-strength, id-like-last and
rank-order controls green through). Remaining bring-numbers-back list
after F9: zoominfo flagged 71 + experience 0.079 threshold, chinook
flagged 370, linkedin largest_cluster_share 0.987, diffbot
largest_cluster_share 0.136, pagila coverage (I-9) — genuine offenders.

## I-18  a large fit OOMs the box: comparison matrix AND evidence map scale per candidate pair

**SEVERITY**: major (run-killer at scale)
**STATUS**: FIXED (F7 — the fit matrix packs into interned integer-id arrays (`PackedComparisonVectors`: streaming interning, one vector materialized at a time, slice = bounded window) and per-pair evidence is built only for pairs at/over the auto-match bar — the joinable edges clustering consumes; the BASE map keyed EVERY scored pair and the excluded sub-bar mass is what OOMed the box. Fitted params and every score are BIT-IDENTICAL to the in-memory path.) + ASSERTION CORRECTION (follow-up commit, caught by the p6 fitted-ordering control): p6's old `bool(pair_evidence)` line was satisfied pre-F7 only because the unconditional map keyed zero-score pairs — restated as a subset check over at/over-bar pairs; its ORDERING guard (the actual control) untouched. The review band keeps the BASE contract (no field breakdown pre-F7; the judge writes its own record to the sink); the F7 unit test pins that evidence is exactly the joinable set.
**WHERE**: `src/mcp_server/tools/resolve_entities.py` `_fit_match_model` + the scoring loop's evidence gate; `src/mcp_server/tools/fellegi_sunter.py` `PackedComparisonVectors`
**EVIDENCE**: diffbot_zoominfo's 733k-candidate-pair fit OOMed the bench box's 10 G cgroup (bench ledger + scorecard record) — memory scaled with PAIRS, not with distinct values. `tests/unit/test_f7_packed_vectors_fit.py` pins: the matrix is built from a one-shot generator and never held as dicts; the packed store reproduces every vector byte-identically; the REAL fit pipeline produces a BIT-identical model and identical scores (2000 probes incl. the last pair) packed vs in-memory; negative indexing, slices; and the evidence-boundary invariant (every joinable pair HAS evidence; nothing below the bar resurrects the allocation).
**ROOT CAUSE**: the implementation materialized the whole candidate-pair matrix as Python dicts for the EM passes + positional scoring reuse, and separately kept a per-pair evidence dict for every scored pair, including hundreds of thousands of sub-bar pairs no clustering edge ever joins (review-band pairs carried no field breakdown in the BASE contract either — the judge writes its own record; excluded pairs end the run unseen).
**FIX PLAN**: delivered F7. No new thresholds; scoring path untouched; `estimate_model` only ever len()/iterates/zips, so the sequence facade is invisible to it.
**BLOCKED?**: no.

## I-15  analyze_dependencies aborts a 3-source company graph (diffbot_linkedin)

diffbot_linkedin s2dl (`20261129-0829_7ef092c_s2dl_full_DRAFT`, FAILED
375.9 s): run died in `analyze_dependencies` — `Circular dependency detected
among entities: ['company', 'company_contact',
'company_employee_category', 'company_experience', 'company_finance',
'company_industry', 'company_investment_round', 'company_relation',
'company_technographic', 'experience', 'location']`. Nothing extracted or
loaded; no scores. Single run — whether the cycle is REAL in the merged FK
graph of the three sources or an edge-inference artifact is NOT established
(join-graph dump needed). Cost: whole suite unscoreable. Watch: the same
3 suites compose diffbot_zoominfo (running next) and
diffbot_zoominfo_linkedin (last in the queue) — if they fail identically the
shape is predictive; if they pass, the cycle is linkedin-composition-
specific.

SECOND/THIRD OCCURRENCES (2026-11-29): zoominfo_linkedin
(`20261129-1214_5f842f7_s2zl3_full_DRAFT`, 378.5 s) and
diffbot_zoominfo_linkedin (`20261129-1306_5f842f7_s2dzl_full_DRAFT`, 378.6 s)
both aborted in analyze_dependencies with the same cycle shape. Watch-test
result: diffbot_zoominfo WITHOUT linkedin passed analyze_dependencies clean
and reached resolve_entities; all 3 runs including linkedin joins aborted 3/3.
Predicates on the linkedin `experience`/`location` join edges. Real-vs-inferred
cycle still to be established from the join-graph dump.

**FIXED pending re-bench (F2, I-15).** Bench diagnostic
(`.handoff/I15.join-graph-linkedin.md`, 2026-12-03): the cycle is NOT real
and NOT a two-phase-load problem. Zero declared FKs on the linkedin side;
the fallback coverage matrix's name-heuristic tier guessed
`company.industry_id -> industry` (truth-labeled polymorphic_not_fk, ~all
values dangle — the sampled join graph evaluated the pair and never
confirmed it); collapsed to entity level that bogus edge turns the REAL
junction FK into a 2-cycle; the deps-LLM then timed out and the
except-handler's bare `topological_sort(fallback_tree)` raised
`ValueError: Circular dependency detected` OUT OF THE HANDLER — the run
died before the human dependency gate could see anything. Fix (two
defences, no new constants): (a) `_matrix_to_dependency_tree` now takes the
sampled join graph — a name-heuristic entry whose table pair the graph
EVALUATED without ever confirming this direction is REFUTED and stays out
(declared FKs are never refuted; a silent graph stays silent); (b)
`_break_fallback_cycles` makes any remaining UNVERIFIED fallback tree a
DAG, cutting the weakest edge of each cycle (heuristics first, declared
only when no weaker edge exists, deterministic tie-break) and NAMING every
cut in `dependency_analysis_warning` — the run degrades to the human gate
loudly instead of dying silently. Genuinely declared cyclic topologies
still get loadable orders or a named cut reviewed at the gate; the P10
pre-load gate remains the backstop. Proof:
tests/unit/test_f2_dependency_fallback.py reproduces the cycle, the
refutation, the breaker, and the end-to-end node-degrades-not-dies
contract; `check.py all` green;
tests/part1 A/B NEW=0. Acceptance: the three linkedin-composition suites
reach extraction (bench agent re-runs).

## I-16  cross-origin comparison dies at the projection — gleif xw recall 0.000 (the engine's reason to exist, dead)

gleif_norway/gleif_sirene (`20261129-12*/5f842f7`, scorecard rows 15-16):
predicted ZERO of 5,052 / 5,102 known truth cross-source pairs
(xw recall 0.000/0.000) while within-source merging ran normally. Full
chain established by `.handoff/GLEIF.xw-diag.md` (BENCH, in-process replay
of the runs' cached extraction): blocking emits 99.1 %/99.96 % of the truth
pairs; they die at `_project_to_canonical` — the canonical comparison
vocabulary is English substrings, so `navn`="METALLCO AS" and
`legal_name`="METALLCO AS" land in DISJOINT keys, every cross candidate's
comparison intersection is empty (100 %, both runs), and a zero-evidence
pair scores exactly the fitted match_prior → 100 % AUTO-EXCLUDE. Two
multipliers of the same disease: the mapper's name tiers lose the same
language battle (the Norwegian origin essentially unmapped — the I-9
payload defect plus the field-mapping LLM timing out: measured `llm_decided=0`
after two timeouts on `20261201-1229_00ea57b_s2gleifn`), and the
crosswalk-carrying `reg_authority_entity_id` was mis-mapped ONTO the
destination's cluster-id column (`registration_number` NULL in all 7,848
destination rows).

**FIXED pending re-bench (F1, commits below).** Four engine changes, each
test-first: (1) the resolve projection now receives the run's declared
field mapping (`resolve_entities_impl(field_mapping=...)`, projected onto
destination columns ahead of the hint path) so mapper-declared alignments
compare; (2) mapper Phase 2b VALUE EVIDENCE — a field whose sampled values
agree (case-insensitively; identifier separators folded) with an
already-mapped field's values lands on the same destination column
(coalesced), uniquely-discriminating anchors only, no new constants, no
LLM needed; (3) the primary table's own primary key is unmappable however
named (live-schema PK joins `_RESERVED_DEST_COLUMNS`; fixes the
`reg_authority_entity_id`→`entity_id` contract violation); (4) letter-free
multi-token values also block on their separator-stripped form (the 44+2
pairs whose only link is a formatted id) and the comparison level, the
D5 disagreeing-number guard and the identity-conflict guard treat "810 392
312" == "810392312" as full agreement (measured: separators-folded
agreement on ALL gleif truth cross pairs). Unit proof:
`tests/unit/test_{cross_origin_mapping_projection,mapper_pk_never_mapping_target,blocking_digit_group_ids,value_evidence_mapping}.py`;
`tests/part1` A/B 0 new failures. Acceptance stays the bench re-run
(gleif xw must leave 0.000 on the sampled-pair check, per D1).

**F1b after the D4 re-run (xw still 0.000 — accepted, three follow-ups).**
The bench re-run measured WHY F1 as landed could not move the headline: the
field-mapping LLM timed out AGAIN (29 fields in ONE prompt, `llm_decided=0`
— nothing for the projection threading to thread, and the Norwegian columns
never got their rows), the sampler's 500-record window was origin-
sequential so the second origin contributed ZERO sample values
(`_apply_value_evidence_phase` exited through its silent no-anchors path),
and containment over two disjoint 10-value draws from ~5000-record
populations is arithmetically dead for id/name columns (expected overlap
0.02 values — the phase is honestly scoped to low-cardinality domains, not
force-fitted). F1b: (a) `_decide_fields_with_llm` sends sqrt-sized batches
(`field_mapping_batch_size` overrides), partial success survives, two
failed calls stop the phase LOUDLY; (b) `_balanced_sample_window`
round-robins the sampling window per `_origin_id` inside the same cap, so
every origin's columns get real samples — the LLM prompt's field lines
included; (c) every value-evidence exit path logs (no more silent
`return 0`). Unit proof: `tests/unit/test_{mapper_llm_batching,balanced_sample_window,value_evidence_logging}.py`.
Acceptance unchanged: gleif xw leaves 0.000 on the sampled-pair check —
this time via LLM-decided Norwegian mappings (navn/orgnr/post_sted...) +
threading, with value evidence catching the low-cardinality columns the
name tiers still miss.

## I-17  scoped merge: a failed LLM scope plan silently continued as THE plan (google_v1)

google_v1 scoped runs: the scope-planning LLM timed out; `plan_scope_impl`
swallowed the exception (log warning only), returned the heuristic floor
with `llm_used: False` — and nothing downstream ever read that flag.
The heuristic plan reached 2/10 companies and lost the `parent_company_id`
link-path that carries `audit_log` (owner decision 2026-12-03: both stages
of the fix — (a) loudness NOW, (b) extraction quality after).

**F6(a) LOUDNESS: FIXED.** `plan_scope_impl` now returns `llm_fallback`
(the reason: timeout/exception, empty usable plan, missing prompts) on
every path that attempted the LLM and did not use it; the `plan_scope`
node carries it into the persisted `scope_plan`; `_build_scope_interrupt`
surfaces it as `data["warning"]` at the scope gate — the same loudness
the deps gate applies to its LLM fallback (F2 pattern). A heuristic plan
still runs (that is the design), but the reviewer is told WHY it may be
thin. Proof: `tests/unit/test_f6_scope_llm_fallback_loud.py` (forced
timeout -> reason surfaces tool->node->gate; empty LLM plan flagged;
healthy plan shows no warning). Acceptance: bench re-runs google_v1
scoped — the timeout must be visible at the gate (and expect the truth-
set 10 companies once F6(b) lands).

**F6(b) EXTRACTION QUALITY: FIXED.** The thinness was structural, not
vocabulary: a company family is joined by the self-referential
`parent_company_id` FK, and the subject `match` entry seeded ONLY
name-matched rows — everything hanging off a non-name-matched family member
(the `audit_log` rows) was filtered out with them. The join graph already
kept the self-edge (declared FKs enter unconditionally); plan and extractor
simply never looked. Fix (engine-side, no LLM, no new constants):
`plan_scope` attaches graph-VERIFIED `self_links` (child_column ->
parent_column) to the subject match entry — heuristic floor, v3_discovery
and the LLM-sanitize path alike (a schema property, not plan-author
opinion); the `extract_data` node then closes the subject seed over those
columns to a fixpoint in BOTH directions (parents of members, children of
members, so ancestors, descendants and descendants-of-ancestors all reach),
spools family rows as subject rows, and feeds their key values into
`subject_seed_values` so every dependent link-path fires from the WHOLE
family. Scope integrity: closure only ever traverses the verified self-edge
— an unconnected row stays out (pinned by test); a failing closure query
rolls the table back and escalates like any partial read — never a silently
thin family. Red-first: `tests/unit/test_f6b_subject_family_closure.py`
(plan marks the self-edge; family {2/10 name-seed} closes to the full
family both directions; dependent audits arrive from deep members; unrelated
company's audit stays out; no self-edge -> today's behaviour; failure loud).
Acceptance: bench google_v1 scoped re-run — expect the truth-set family and
the `audit_log` link-path live.


## I-19  linkedin mega-cluster: blank-vs-blank scored as identity, and a shared domain with distinct paths scored EXACT (FIXED, F10)

Symptom (bench, linkedin comps): largest_cluster_share hit the same value in
all three linkedin comps and every violating list contained social_profile —
the 3-NULL-username entity. The rows are real: in the linkedin delta the
username is the EMPTY STRING on three social_profile rows, and the P10 gate
counts an empty string as missing for null_identity_share.

Root cause 1 (blanks): every evidence guard in the resolver asked for None,
so ''=='' became a full EXACT field agreement — the pinned "missing is not
evidence either way" contract never covered the empty-string spelling.
Root cause 2 (domains): url projects to canonical 'domain' and C0c compared
registrable domains only; every profile on a platform shares that domain, so
different profile URLs (linkedin.com/in/<person>) scored EXACT for every
pair — the fitted/relational pass then welded the platform into one mega-
cluster (person truth expects 4839 clusters; the s9 run reported 80).

Fix (F10, red-first tests/unit/test_f10_empty_string_not_evidence.py — the
bench belt "k>1 blank-username records must not co-cluster" plus levels,
deterministic keys and conflict-symmetry pins): _no_evidence() treats
None/blank uniformly at _comparison_level, the heuristic loop, the
deterministic pair builder and _has_conflicting_identity; a same-domain pair
whose BOTH sides carry non-empty DIFFERENT paths is compared on the paths
(the identity lives there), never on the shared prefix. The pinned boeing
contract is untouched: bare/root domain vs a path URL stays one website;
byte-identical values stay EXACT.

Measured on the real delta rows (heuristic): stackoverflow/facebook blank
pair 0.406 -> 0.232; same-platform blank pair 0.874 -> 0.735 (no auto edge,
review-only); same-domain distinct linkedin profiles 0.65-0.67 -> 0.40-0.42.
Full unit suite 2080 passed; checks 11/11; d15-g1 clean. On the bench's
s10 re-run the linkedin comps' largest_cluster_share should collapse with
the mega-cluster; person cluster counts should approach the truth's 4839.
