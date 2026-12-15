# DESIGN REVIEW EXHIBIT — `flagged_clusters` paired slice (truth-annotated)

Prepared for the scheduled flagged_clusters design review (owner ruling 2026-12-11 #4).
Method: reproduced the P10 gate's own `flagged_clusters` with the repo's `quality_signals`
(`src/mcp_server/tools/cluster_quality.py`) fed the run's real `clusters_<etype>` +
`rows_<etype>` payloads — **reproduction is faithful**: reproduced counts equal the gate's
reported numbers exactly (chinook track = 371, zoominfo_linkedin company = 916). Each flagged
cluster is then annotated against benchmark truth (`records.csv` record→entity_id): a flagged
cluster spanning **≥2 truth entities = genuine** (the merge really combined different entities —
the flag caught a real over-merge); spanning **1 truth entity = misfire** (the merge was correct —
the flag is a false positive).

## Headline finding — the discriminative axis is ENTITY TYPE, not chinook-vs-zl

The owner's pairing was "chinook-371 (truth-genuine) vs zoominfo_linkedin-916 (suspected
misfire)." Truth-annotation **confirms chinook but refutes the zl half**:

| suite / entity | flagged | genuine (≥2 truth ents) | misfire (1 truth ent) | genuine rate |
|---|---|---|---|---|
| chinook / track | 371 | **371** | 0 | **100%** |
| chinook / album | 1 | 1 | 0 | 100% |
| zoominfo_linkedin / **company** | **916** | **916** | 0 | **100%** |
| zoominfo_linkedin / **person** | 77 | 2 | **75** | **3%** |

- **chinook-371: CONFIRMED truth-genuine.** All 371 flagged track clusters merge records the
  truth says are different entities (avg cluster size 6.8 — large genuine over-merges). The
  name-coherence flag is doing exactly its job here.
- **zoominfo_linkedin-916 (company): hypothesis REFUTED.** All 916 flagged company clusters are
  **genuine** over-merges (avg size 2.3), not misfires. The "suspected misfire" label does not
  survive truth-annotation — the company-level flag is as discriminative as chinook's.
- **The misfire tail is `person`, not `company`.** zl-person flags are 75/77 (97%) misfires:
  correct person merges being flagged. The discriminative signal is concentrated in the person
  entity, where the name heuristic fires on legitimate variations.

**Therefore the review's "both tails" are entity-type tails, not suite tails:** `company`/`track`
flags are true positives (discriminative); `person` flags are mostly false positives (nuisance).
A single global "flagged_clusters is/ isn't discriminative" verdict would be wrong — the heuristic's
value is entity-dependent, and the review should conclude on that basis.

## Not annotatable (reported honestly, not silently dropped)
zl `experience` (7 flagged) and `location` (75 flagged) carry **no truth annotation**: the benchmark
`records.csv` for this suite covers only `company` + `person`; experience/location records are absent
from truth (zl location clusters key on table `person_location`, experience keys carry a `||` suffix —
neither maps to a truth entity_id). These 82 flags are excluded from the genuine/misfire profile and
flagged here as a **truth-coverage gap**, not treated as genuine or misfire.

## Headline exhibit to bring — closure-vs-output divergence (STAGE4B §3)
From the Stage-4B sweep (`.handoff/STAGE4B.sweep.json`, committed `8949796`): raw-closure curve@0.95
vs the app's official `scores.json` output shows **official ≤ closure on BOTH tp and fp in every
suite** (e.g. gleif_sirene closure fp 54,855 → app-output fp 11,753). The guard/quality/human-review
machinery demonstrably **unwinds** raw-closure over-merges. Consequence for this review: closure-based
precision **understates** app safety, so a flagged_clusters gate judged on raw-closure volume would
over-state the problem. The review should weigh the flag against the app's actual output, not the
raw closure.

## Reproducibility
- Source of flagged sets: run spool `wf_*.duckdb` `clusters_<etype>` (cluster_id + record_ids) and
  `rows_<etype>` (payload → `_display_names`). Functions: repo `quality_signals` / `_display_names`
  (no reimplementation). Truth: run `bench/truth/records.csv`.
- record_id normalization: cluster `chinook:public.track:1` → truth `chinook:track:1` (strip `:public.`).
- Counts above are the gate's own numbers; annotation is deterministic (no sampling, no randomness).
