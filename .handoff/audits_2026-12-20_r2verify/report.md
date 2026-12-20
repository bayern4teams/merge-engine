# Independent re-verification — fixer round 2, branch fix/full-wave-2026-12 @ ae0e394

Verifier: independent replay (round-2 archival scripts, retargeted to the
fixwave-verify2 tip worktree; nothing trusted from the fixer's artifacts
except as a diff target). Date: 2026-12-20.

## Method

- Code: /home/bayern/tmp/fixwave-verify2 @ ae0e394e29f1 (READ-ONLY; main
  worktree /home/bayern/Projects/merge-engine confirmed at the same tip, so
  the fixer's own run executed the same code).
- Scripts: committed .handoff/forensics_replay_new_wave/scripts/{driver.py,
  eval2.py}, copied to ~/.hermes/cache/scratch/r2verify/ and retargeted
  (sys.path/cwd -> fixwave-verify2; S -> r2verify; adjudication sheet ->
  fixwave-verify2/.handoff).
- Inputs: fresh r2verify scratch; shared fixtures (state_channels.json,
  records_*.json, gt_clusters_oldids.json, remap_company.json) copied from
  replay_new_wave and verified BYTE-IDENTICAL to the fixer's r2wave copies.
- Env: MERGE_ENGINE_DISABLE_RESOLVE_CACHE=1 exported (resolve cache keys on
  content, not code) plus the driver's RC.get/put stubs. Interpreter
  /home/bayern/Projects/merge-engine/.venv/bin/python. Source DB read-only
  (creds via checkpoints.db, as in the driver). One full driver pass
  (company+investor+relation, shipped config, LLM off), ~12 min.
- Audit: committed .handoff/audits_2026-12-20/keep_pair_mass_p24.py run
  against MY new_wave_results.json (its SCRATCH fallback never fired — gt +
  remap present locally).

## Verdicts (claim -> result)

Strongest result first: my full clustering partitions (sets of record-sets)
are SET-IDENTICAL to the fixer's r2wave/new_wave_results.json for all three
entities — every downstream number below follows from that.

| # | Claim | Verdict | My number |
|---|---|---|---|
| 1 | Shipped config block cap default now 0 | REPRODUCED | config_loader.py:177 `block_max_size: int = 0`; driver prints `block_max_size: 0` |
| 2 | company 2,724 clusters / auto_matched 130,366 / excluded 318,094 | REPRODUCED | identical (632.5s vs 620.2s wall) |
| 3 | clause (f) identical-dup recall 219/219, sample 10/10 merged, recall 1.0 over 40,978 1.0-dup edges | REPRODUCED | remappable 219, kept_all 219, sample_merged 10, sample_broken 0, recall 1.0 |
| 4 | Keep-pair-mass 97.4% (83,287/85,488) | REPRODUCED | 83287/85488 = 97.4% |
| 4a | C0 DISH core 98.7% | REPRODUCED | 49770/50403, top cluster 316/318 |
| 4b | C1 weknowdish 95.5% | REPRODUCED | 33421/34980, top 259/265 |
| 4c | C2/C3 allowed pairs 0/1 (SPLIT-ALL enforced) | REPRODUCED | 0/1 and 0/1 |
| 4d | C4 General Dynamics 5/5 (10/10 pairs) | REPRODUCED | 10/10, top 5 |
| 4e | C5 Lockheed 8/8 (28/28) | REPRODUCED | 28/28, top 8 |
| 4f | C6 Star 21/28 (top 7/8), C&G 1/1 | REPRODUCED | 21/28 top 7; CG 1/1 |
| 4g | C7 Boeing 9/9 (36/36) | REPRODUCED | 36/36, top 9 |
| 5 | False merges into the 26 flagged clusters = 0 | REPRODUCED | FALSE-MERGE: 0 clusters fuse >1 sheet cluster; no new false merge found |
| 6 | SPLIT-ALL glue = 0 | REPRODUCED | C2 directvdealer 0 co-clustered rows/0 pairs; C3 satellite-parts 0/0 |
| 7 | directvdealer 29 -> 29 singletons | REPRODUCED | members 29, subclusters 29, all sizes 1 |
| 8 | DISH brand vs retailer separated | REPRODUCED | 0 C1 members, 0 evicted rows in the brand cluster; brand_retailer_separated=true |
| 9 | company_investor auto_matched ~1,071; Techstars-class pairs reach human:R3-brand-extension, NOT auto-merged | REPRODUCED | matched=1071, excluded=10563, adjud has human:R3-brand-extension:1; eval2 e_techstars: 22 pairs, 0 merged, 22 separated; sheet rows P159.. = NEEDS-HUMAN x22 (binding will honored) |
| 10 | relation_ship_type 6,175 clusters / 0 merges | REPRODUCED | clusters=6175 matched=0 excluded=268743, adjud separate:R1-scope 11533 |
| 11 | Roman-10 all separate | REPRODUCED | 10 members, all singletons; expected exact-dup pair absent in corpus (fixer's disclosed round-1 drift note stands) |
| 12 | Boeing "9 singles" eval2 clause-c discrepancy | REPRODUCED as disclosed | eval2's in-memory remap covers only evidence-pair rows, so c_boeing reads 9 singles; the fingerprint-remap audit (9/9) is the measured truth — fixer disclosed this in round2_final_appendix.md; both artifacts behave identically here |

## Evidence files (this dir)

- driver_verify.out (log; blocking counts match fixer's line-for-line)
- new_wave_results.json, verdicts.json, eval2_verify.out
- mine_lines.txt / fixer_lines.txt (driver summary diff: wall-times only)
- verdicts.json vs r2wave/verdicts.json: single diff = clustering_seconds
  (16.6 vs 15.45, wall-clock)

## Conclusion

EVERY claimed number REPRODUCED, zero DIFFERS, zero new false merges found
in the 26 flagged sheet clusters. The replay is bit-stable: identical shared
fixtures + tip code + cache disabled => identical partitions for all three
entities. The only disclosed soft spot remains the fixer's own: eval2's
clause-(c) view is blind to singleton keep rows (methodology gap, stated in
the appendix, not hidden), and the Boeing clause wording vs sheet C7 tension
is the fixer's disclosed law-10 judgment, which I confirmed against the
binding sheet's C7 enumeration.
