# Benchmark scorecard — merge-engine vs the ground-truth suites

Scored by the box's own tools only (`playbook/merge-engine/tools/score.py` via
`run_driver.py`; google_v1 additionally by its `evaluation/evaluate.py`).
App runs on the laptop against origins on `template@10.10.9.41`. Every score
carries the flag **`provisional-key`** except `google_v1` (owner-final).
`—` = metric not produced for that run. Wall = end-to-end run wall-clock.

| suite | key | tag | wall | pairwise P/R/F1 | cluster F1 | conflict acc | ambig-F1 | relation acc | xw P/R | mapping acc | run id / repro |
|---|---|---|---|---|---|---|---|---|---|---|---|
| google_v1 | **final** | stage0g_scoped | 1997 s | same 0.000/0.000/0.000; related 1.000/0.075/0.138; different 1.000/0.062/0.116 | — | 1.000 (7/7) + abstain 1/1 | 0.000 | 1.000 (2/2 emitted) | 0/0 (see note) | 0.511 | `20261125-1529_2d1101e_stage0g_scoped`; repro in `docs/BENCH_STAGE0.md` |
| google_v1 | final | stage0f_full | 1700 s | not emitted (see BENCH_STAGE0 findings 2–3) | — | 15/16 (driver) | — | — | — | 0.398 in-process arm | `20261125-1451_2d1101e_stage0f_full` |
| dblp_acm | provisional-key | s1dblp5_full | 1229 s | 0.925 / 0.956 / 0.940 | (must_merge 2127/2224; must_not_auto 41/46; must_not 252/270) | 3829/4081 = 0.938 | — | — | — | 0.667 | `20261125-1759_906e9bb_s1dblp5_full_DRAFT`; repro below¹ |
| abt_buy | provisional-key | s1abtbuy_full | 265 s | 0.043 / 0.015 / 0.022 | (must_merge 17/1118; must_not_auto 23/24; must_not 50/124) | 1749/1905 = 0.918 | — | — | — | 0.727 | `20261125-1825_d0cdd42_s1abtbuy_full_DRAFT`; same repro, bench=abt_buy² |
| amazon_google | provisional-key | s1amaz3_full | 549 s | 0.055 / 0.077 / 0.064 (missing 0) | (must_merge 119/1553; must_not_auto 40/295; must_not 252/423) | 2144/3094 = 0.693 | — | — | — | 0.750 | `20261126-1514_84ec8df_s1amaz3_full_DRAFT`; same repro, bench=amazon_google³ |
| dblp_scholar_sub8k | provisional-key | s1ds8k_full | 542 s | 0.458 / 0.257 / 0.330 (missing 0) | (must_merge 149/579; must_not_auto 1/1; must_not 16/17) | 178/180 = 0.989 | — | — | — | 0.667 | `20261126-1535_84ec8df-dirty_s1ds8k_full_DRAFT`; same repro, bench=dblp_scholar_sub8k⁴ |
| febrl | provisional-key | s1febrl_full | 190 s | 0.991 / 0.999 / 0.995 (missing 0) | (must_merge 13953/13972; must_not_auto 76/76; must_not 100/100) | 12783/17030 = 0.751 | — | — | — | 20/60 = 0.333 | `20261126-1614_b5b0dbe_s1febrl_full_DRAFT`; same repro, bench=febrl⁵ |
| geo_settlements | provisional-key | s1geo_full | 111 s | 0.994 / 0.430 / 0.600 (missing 0) | (must_merge 1888/4391; must_not_auto —; must_not 53/55) | 2306/2858 = 0.807 | — | — | — | 14/32 = 0.438 | `20261126-1620_182f347_s1geo_full_DRAFT`; same repro, bench=geo_settlements⁶ |
| affiliations | provisional-key | s1aff_full | 18 s | — / 0.000 / — (missing 0) | (must_merge 0/16795; must_not_auto 87/87; must_not 91/91) | 69/323 = 0.214 | — | — | — | 3/3 = 1.000 | `20261126-1623_80fee52_s1aff_full_DRAFT`; same repro, bench=affiliations⁷ |
| pagila | provisional-key | s1pagila_full | 636 s | FAILED before load — all 10 entities missing 100% (guardrail abort⁸) | (must_not_auto 0/22) | 0/0 | — | FK 1.000/1.000/1.000; junction 0.667/0.667; weak 0.000 | — | 59/65 = 0.908 | `20261126-1624_cd52a4c_s1pagila_full_DRAFT`; run FAILED in load_data, see ⁸ |
| chinook | provisional-key | s1chink_full | 132 s | FAILED before load — all 8 entities missing 100% (guardrail abort⁹) | (must_not_auto 0/331) | 0/0 | — | FK 0.846/1.000/0.917; junction 0.000; weak 0.000 | — | 52/56 = 0.929 | `20261126-1636_4214b2b_s1chink_full_DRAFT`; run FAILED in load_data, see ⁹ |
| musicbrainz20k | provisional-key | s1mbz_full | 410 s | 0.935 / 0.358 / 0.518 (missing 0) | (must_merge 5818/16250; must_not_auto —; must_not 197/200) | 10167/14067 = 0.723 | — | — | — | 22/50 = 0.440 | `20261126-1639_1f47bd2_s1mbz_full_DRAFT`; same repro, bench=musicbrainz20k¹⁰ |
| diffbot | provisional-key | s1diffb4_full | 3777 s | FAILED before load — company/person missing 100% (guardrail abort¹¹) | (must_merge 0/755; must_not_auto 0/101; must_not 0/156) | 0/27 | — | FK 1.000/0.833/0.909; junction 1.000/0.333; weak 0.800/0.667 | — | 115/124 = 0.927 | `20261128-1531_a7a65b1_s1diffb4_full_DRAFT`; run FAILED in load_data, see ¹¹ |
| zoominfo | provisional-key | s1zoom_full | ~2530 s | FAILED before load — no box scores.json (score step lost in SSH dropout¹²) | — | — | — | — | — | — | `20261128-1634_a7a65b1_s1zoom_full_DRAFT`; guardrail abort in final_status.json, see ¹² |
| linkedin | provisional-key | s2link_full | 3047 s | FAILED before load — guardrail abort¹³ | (must pairs not scored — pre-load abort) | cell 0.000 | — | — | — | 139/143 = 0.972 | `20261129-0737_7ef092c_s2link_full_DRAFT`; run FAILED in load_data, see ¹³ |
| diffbot_linkedin | provisional-key | s2dl_full | 376 s | FAILED before extraction — circular dependency¹⁴ | — | — | — | — | — | — | `20261129-0829_7ef092c_s2dl_full_DRAFT`; died in analyze_dependencies, see ¹⁴ |
| diffbot_zoominfo | provisional-key | s2dbz3_full | 1911 s | FAILED mid-resolve — cgroup OOM at MemoryMax=10G¹⁵ | — | — | — | — | — | — | `20261129-1142_5f842f7_s2dbz3_full_DRAFT`; kernel journal oom-kill inside cgroup, see ¹⁵ |
| zoominfo_linkedin | provisional-key | s2zl3_full | 379 s | FAILED before extraction — circular dependency¹⁶ | — | — | — | — | — | — | `20261129-1214_5f842f7_s2zl3_full_DRAFT`; I-15 second occurrence, see ¹⁶ |
| gleif_norway | provisional-key | s2gleifn_full | 1568 s | 0.0008/0.0041/0.0013 (all); xw 0/5052¹⁷ | bcubed F1 0.453; exact-cluster 0.000¹⁷ | — | — | — | 0.000 (0 pred cross-source) | 34/45 = 0.756 | `20261129-1221_5f842f7_s2gleifn_full_DRAFT`; completed, weak ER, see ¹⁷ |
| gleif_sirene | provisional-key | s2gleifs_full | 1057 s | 0.0052/0.0119/0.0073 (all); xw 0/5102¹⁷ | bcubed F1 0.591; exact-cluster 0.000¹⁷ | — | — | — | 0.000 (0 pred cross-source) | 28/33 = 0.848 | `20261129-1248_5f842f7_s2gleifs_full_DRAFT`; completed, weak ER, see ¹⁷ |
| diffbot_zoominfo_linkedin | provisional-key | s2dzl_full | 379 s | FAILED before extraction — circular dependency¹⁶ | — | — | — | — | — | — | `20261129-1306_5f842f7_s2dzl_full_DRAFT`; I-15 third occurrence, see ¹⁶ |
| gleif_norway | provisional-key | s3gleifn_full | 956 s | 0.0012/0.0053/0.0020 (all); xw 0/5052¹⁸ | bcubed F1 0.457; exact-cluster 0.000¹⁸ | — | — | — | 0.000 (0 pred cross-source) | 34/45 = 0.756 | `20261203-0716_7f000f9_s3gleifn_full`; completed, xw STILL 0.000 post-F1, see ¹⁸ |
| gleif_sirene | provisional-key | s3gleifs_full | 678 s | 0.0034/0.0121/0.0054 (all); xw 0/5102¹⁸ | bcubed F1 0.585; exact-cluster 0.000¹⁸ | — | — | — | 0.000 (0 pred cross-source) | 30/33 = 0.909 | `20261203-0733_954acf6-dirty_s3gleifs_full`; completed, xw STILL 0.000 post-F1, see ¹⁸ |
| febrl | provisional-key | s3febrl_full | 1063 s | 0.996 / 0.917 / 0.955 (missing 0; xw 0.992/0.943¹⁹) | bcubed F1 0.982; (must_merge 12815/13972; must_not_auto 76/76; must_not 100/100)¹⁹ | — | — | — | 0.992/0.943 | 60/60 = 1.000 | `20261203-1004_f607eeb_s3febrl_full`; see ¹⁹ |
| geo_settlements | provisional-key | s3geo_full | 328 s | 0.988 / 0.533 / 0.692 (missing 0; xw 0.992/0.533¹⁹) | bcubed F1 0.793; (must_merge 2339/4391; must_not 44/55)¹⁹ | — | — | — | 0.992/0.533 | 32/32 = 1.000 | `20261203-1022_f607eeb_s3geo_full`; see ¹⁹ |
| musicbrainz20k | provisional-key | s3mbz_full | 836 s | 0.903 / 0.337 / 0.491 (missing 0; xw 0.961/0.337¹⁹) | bcubed F1 0.802; (must_merge 5473/16250; must_not 199/200)¹⁹ | — | — | — | 0.961/0.337 | 50/50 = 1.000 | `20261203-1028_f607eeb_s3mbz_full`; see ¹⁹ |
| amazon_google | provisional-key | s3amaz_full | 690 s | 0.073 / 0.059 / 0.065 (missing 0; xw 0.446/0.022¹⁹) | bcubed F1 0.792; (must_merge 92/1553; must_not_auto 59/295; must_not 331/423)¹⁹ | — | — | — | 0.446/0.022 | 12/12 = 1.000 | `20261203-1043_f607eeb-dirty_s3amaz_full` ⚠-dirty; see ¹⁹ |
| dblp_scholar_sub8k | provisional-key | s3ds8k_full | 1191 s | 0.568 / 0.466 / 0.512 (missing 0; xw 0.936/0.555¹⁹) | bcubed F1 0.975; (must_merge 270/579; must_not_auto 1/1; must_not 14/17)¹⁹ | — | — | — | 0.936/0.555 | 12/12 = 1.000 | `20261203-1055_f607eeb-dirty_s3ds8k_full` ⚠-dirty; see ¹⁹ |
| diffbot_linkedin | provisional-key | s3dl_full | 2354 s | FAILED at cgroup cap — oom-kill at MemoryMax=10 G in resolve_entities¹⁹ | — | — | — | — | — | — | `20261203-0750_1755d06_s3dl_full`; I-15 ABORT GONE (F2 verified 1/3 — deps fell back cleanly, pipeline ran 39 min deeper), new death axis, see ¹⁹ |
| zoominfo_linkedin | provisional-key | s3zl_full | 2751 s | FAILED at cgroup cap — oom-kill at MemoryMax=10 G in resolve_entities¹⁹ | — | — | — | — | — | — | `20261203-0830_a8036cb_s3zl_full`; I-15 abort gone (F2 2/3), see ¹⁹ |
| diffbot_zoominfo_linkedin | provisional-key | s3dzl_full | 2817 s | FAILED at cgroup cap — oom-kill at MemoryMax=10 G in resolve_entities¹⁹ | — | — | — | — | — | — | `20261203-0916_66d2d42_s3dzl_full`; I-15 abort gone (F2 3/3), see ¹⁹ |
| gleif_norway | provisional-key | s4gleifn_full | 848 s | 0.265 / 0.733 / 0.390²⁰ | bcubed F1 0.788; (must_merge 3742/5105; must_not 88/151) | — | — | — | 0.460/0.733 | 34/45 = 0.756 | `20261203-1130_c6c756a_s4gleifn_full`; HEADLINE xw 0.000→0.733²⁰ |
| gleif_sirene | provisional-key | s4gleifs_full | 1521 s | 0.157 / 0.493 / 0.239²⁰ | bcubed F1 0.722; (must_merge 2568/5205; must_not 27/32) | — | — | — | 0.697/0.487 | 30/33 = 0.909 | `20261203-1145_c6c756a_s4gleifs_full`; HEADLINE xw 0.000→0.487²⁰ |
| febrl | provisional-key | s4febrl_full | 555 s | 0.991 / 1.000 / 0.995²⁰ | bcubed F1 0.998; (must_merge 13968/13972; must_not_auto 76/76; must_not 100/100) | — | — | — | 0.979/1.000 | 60/60 = 1.000 | `20261203-1211_d9c5d46-dirty_s4febrl_full`; F1c verified; ⚠-dirty tip²⁰ |
| geo_settlements | provisional-key | s4geo_full | 1571 s | 0.995 / 0.434 / 0.605²⁰ | bcubed F1 0.739; (must_merge 1906/4391; must_not 53/55) | — | — | — | 0.997/0.434 | 32/32 = 1.000 | `20261203-1221_5c8ed87_s4geo_full`; F1c verified must_not 53/55²⁰ |
| affiliations | provisional-key | s4aff_full | 21 s | 1.000 / 0.001 / 0.002²⁰ | bcubed F1 0.257; (must_merge 15/16795; must_not_auto 87/87; must_not 91/91) | — | — | — | 0.000/0.000 | 3/3 = 1.000 | `20261203-1247_5c3fb9f_s4aff_full`; F4 floor fires safe but ~inert here (3/16795 EXACT)²⁰ |
| chinook | provisional-key | s4chink_full | — | FAILED in load_data — largest_cluster_share 0.0588 (album, invoice, track) + flagged_clusters 370 — axis-(b)²⁰ | — | — | — | — | — | — | `20261203-1248_5c3fb9f_s4chink_full`; see ²⁰ |
| pagila | provisional-key | s4pagila_full | — | FAILED in load_data — category coverage 0.333 vs stricter median 0.345 + largest_cluster_share 0.002 (customer)²⁰ | — | — | — | — | — | 60/65 = 0.923 | `20261203-1457_3f91f6b-dirty_s4pagila_full` ⚠-dirty(test-only); see ²⁰ |
| zoominfo | provisional-key | s4zoom_full | — | FAILED in load_data — kernel oom-kill at 10 G cap (17 min, after resolve person: 7687 clusters)²⁰ | — | — | — | — | — | — | `20261203-1525_3f91f6b-dirty_s4zoom_full` ⚠-dirty(test-only); see ²⁰ |
| linkedin | provisional-key | s4link_full | — | FAILED in load_data — null_identity_share 0.386 (location, social_profile) + largest_cluster_share 0.987 (experience, ...)²⁰ | — | — | — | — | — | 140/143 = 0.979 | `20261203-1542_dc382b7-dirty_s4link_full` ⚠-dirty(test-only); see ²⁰ |
| diffbot | provisional-key | s4diffb_full | — | FAILED in load_data — null_identity_share 0.95 (company) + largest_cluster_share 0.136 vs 0.00786²⁰ | — | — | — | — | — | 116/124 = 0.935 | `20261203-1627_c899071_s4diffb_full`; see ²⁰ |
| abt_buy | provisional-key | s5abtbuy_full | 241 s | 0.069 / 0.018 / 0.028 | (must_merge 20/1118; must_not_auto 23/24; must_not 65/124) | — | — | — | — | 11/11 = 1.000 | `20261203-1717_c899071_s5abtbuy_full_DRAFT`; F5 live check vs memo — MISMATCH, see ²¹ |
| dblp_acm | provisional-key | s5dblp_full | 577 s | 0.920 / 0.956 / 0.938 | (must_merge 2127/2224; must_not_auto 41/46; must_not 252/270) | — | — | — | — | 12/12 = 1.000 | `20261203-1722_e515aa4_s5dblp_full_DRAFT`; NOT bit-identical to s1dblp5 — see ²¹ |
| google_v1 | final | s5google_full | 573 s | FAILED in load_data — null_identity_share 0.125 (company); largest_cluster_share 0.5 (company_relation, contact, product, staff) | — | — | — | — | — | 120/133 = 0.902 (up from 0.511) | `20261203-1732_e515aa4_s5google_full_DRAFT`; F6a LOUD path not exercised this run, see ²¹ |
| diffbot_zoominfo | provisional-key | s5dbz_full | 2778 s | FAILED in load_data — null_identity_share 0.321 (company, experience); largest_cluster_share 0.0686 vs 0.00694 (company, company_relation, experience, investment_round) | — | — | — | — | — | 157/169 = 0.929 | `20261203-1742_e515aa4_s5dbz_full_DRAFT`; FIRST pass of resolve WITHOUT OOM under 10 G — see ²¹ |
| zoominfo | provisional-key | s5zoom_full | 1106 s | FAILED in load_data — null_identity_share 0.079 + largest_cluster_share 0.0122 vs 0.00117 (experience); flagged_clusters 71 vs 10 | — | — | — | — | — | 41/45 = 0.911 | `20261203-1831_e515aa4_s5zoom_full_DRAFT`; resolve now passes under cap (was s4 oom-kill), see ²¹ |
| chinook | provisional-key | s6chink_full | — | FAILED in load_data — flagged_clusters 370 vs floor 0.5 (album, invoice, track)²² | — | — | — | — | — | 52/56 = 0.929 | `20261206-0938_9250cec_s6chink_full`; see ²² |
| zoominfo | provisional-key | s6zoom_full | — | FAILED in load_data — null_identity_share 0.079 + flagged_clusters (experience)²² | — | — | — | — | — | 41/45 = 0.911 | `20261206-0951_fbe6bfe-dirty_s6zoom_full` ⚠-dirty(fixer WIP); see ²² |
| pagila | provisional-key | s6pagila_full | — | FAILED in load_data — mapping_coverage 0.333 vs median 0.348 (contract)²² | — | — | — | — | — | 59/65 = 0.908 | `20261206-1010_61d8226_s6pagila_full`; see ²² |
| diffbot | provisional-key | s6diffb_full | — | FAILED in load_data — null_identity_share 0.95 (company) + largest_cluster_share²² | — | — | — | — | — | 116/124 = 0.935 | `20261206-1025_61d8226_s6diffb_full`; see ²² |
| diffbot_zoominfo | provisional-key | s6dbz_full | — | FAILED in load_data — null_identity_share 0.321 (company, experience) + largest_cluster_share²² | — | — | — | — | — | 157/169 = 0.929 | `20261206-1201_61d8226_s6dbz_full`; see ²² |
| linkedin | provisional-key | s6link_full | — | FAILED in load_data — null_identity_share 0.386 (location, social_profile) + largest_cluster_share 0.987²² | — | — | — | — | — | 141/143 = 0.986 | `20261206-1407_61d8226_s6link_full`; see ²² |
| diffbot_linkedin | provisional-key | s8dl_full | 9540 s | FAILED in load_data — null_identity_share 0.0309 (social_profile); largest_cluster_share 0.875 vs 0.0179; flagged_clusters 120 | — | — | — | — | — | — | `20261207-1311_1df546b-dirty_s8dl_full` ⚠-dirty(F9 WIP at import); FIRST comp to reach the gate; see ²³ |
| zoominfo_linkedin | provisional-key | s8zl_full | 2910 s | FAILED in load_data — null_identity_share 0.0693 (experience, social_profile); largest_cluster_share 0.875 vs 0.0508; flagged_clusters 911 | — | — | — | — | — | — | `20261207-1528_9d3fde6_s8zl_full`; clean F9 tip; see ²³ |
| diffbot_zoominfo_linkedin | provisional-key | s8dzl_full | 5710 s | FAILED in load_data — null_identity_share 0.0693 (experience, social_profile); largest_cluster_share 0.875 vs 0.0208; flagged_clusters 140 | — | — | — | — | — | — | `20261207-1617_9d3fde6_s8dzl_full`; clean F9 tip; see ²³ |
| diffbot | provisional-key | s9diffb_full | 3050 s | FAILED in load_data — largest_cluster_share 0.136 vs 0.0157 (company, investment_round); flagged_clusters 120 — null_identity_share GONE (was 0.95){f24} | — | — | — | — | — | 116/124 = 0.935 | `20261207-1753_9d3fde6_s9diffb_full`; clean F9 tip; see {f24} |
| linkedin | provisional-key | s9link_full | 2250 s | FAILED in load_data — null_identity_share 0.0309 (social_profile only, real 3/97); largest_cluster_share 0.987 vs 0.377{f24} | — | — | — | — | — | 143/143 = 1.000 | `20261207-1844_7f94e20_s9link_full`; clean F9 tip; mapping record; see {f24} |

**Crosswalk note:** google_v1 crosswalk scoring demands the truth's XW row
ids, which no app run can observe; emitting app cluster ids would be
guaranteed false positives, so predictions omit the kind (recall 0 recorded
honestly). This is a suite/scoring observation for the owner, not a key edit.

¹ **dblp_acm repro:**
`cd ~/Projects/merge-engine && .venv/bin/python .tmp/bench_tools/run_driver.py dblp_acm --request full --allow-draft --tag <tag> --max-minutes 170 --port 7881`
(tree `906e9bb`: D5 cap + D9 stats in). **I-1 flake:** 2 of the 5 identical
launches died before load because `parse_request` renamed the entity
`publication`→`paper` (docs/BENCH_ISSUES.md) — the completed row is a
'publication' draw; treat run-to-run *completability* (not the numbers) as
the flake-affected metric. Numbers note: pairwise F1 0.940,
must_not_auto_merge 41/46, must_not_merge 252/270 on the D5-fixed tree —
the 5+9 misses are over-merges of the forbidden classes (the destructive
direction; per-pair attribution not verified — scores.json carries no pair
detail).

² **abt_buy:** same command with `bench=abt_buy`. Honest headline: this suite
is the app's weakest terrain — pairwise recall 0.015 (17 of 1,118 must_merge
pairs merged). Blocking reached 30,680 candidates from 2.36 M, but true
Abt-Buy duplicates score below the auto bar: long noisy product names with
model-code variants where `_conflicting_codes` is masked by shared family
codes (docs/BENCH_ISSUES.md I-5) while the IDF/name signal is too weak to
carry 0.95 alone. 1,262 borderline pairs exceeded the LLM budget (200);
1,062 kept heuristic scores. The in-process D1 bake-off (four comparator
arms) moves nothing here (best F1 0.0164, A-tree) — the gap is the
comparator's mid band + the code rule, not the soft-compare budget.

³ **amazon_google:** same command with `bench=amazon_google`, tree `84ec8df`
(I-1 fix in). Two earlier attempts died (I-8); the instrumented retry
completed — peak app-tree RSS 1.46 GiB, deaths attributed to host memory
pressure from my own parallel probes, not the app (docs/BENCH_ISSUES.md I-8).
Same product-suite floor as abt_buy: recall 0.077 (119/1553 must_merge),
and I-5 code masking applies here too; destination cell accuracy 0.767,
conflicts 2144/3094 = 0.693 is the suite's noisiest-field load (description).

⁴ **dblp_scholar_sub8k:** the honest 5M-pair-suite row the owner asked for. The
full dblp_scholar corpus hits the app's own 5,000,000-pair OOM guard
(I-6) — instead of monkey-patching the guard, this run uses a new draft
package, `dblp_scholar_sub8k`: the exact D1/`I-6` documented prefix (dblp's
2,616 rows + scholar's first 5,384 = 8,000 records → 174,743 candidate pairs
in the D1 measurement, 152,113 here), with truth FILTERED from dblp_scholar's
own labels (hard pairs need both ends; destination/conflicts cover CLOSED
entities only — survivorship never depends on unloaded records; box
`selfcheck.py` green, `load_origins.py` zero mismatches, owner approval still
pending like every draft). The app row independently corroborates the D1
in-process bake-off on the same prefix (A_tree 0.439/0.259/0.326 vs app
0.458/0.257/0.330). Mapping 8/12: the 4 misses are `dblp.papers.{title,
authors,venue,year}` expected→UNMAPPED by the scorer; the gate payload lists
mapping rows keyed `public.papers` without per-origin attribution, so the
cause (per-origin rows not emitted vs mapper skipping dblp's bare names) is
NOT established from this run — recorded as an observation, not filed.

⁵ **febrl:** first Stage-1 row on a 5-origin suite (21,000 records; truth
pairs collide across files BY DESIGN — `benchmark.yaml` header: rec numbers
repeat, only d1/d2/d3 within-file and a↔b cross-file links are truth). ER is
the mission's best so far (0.991/0.999/0.995, must_merge 13953/13972, every
forbidden-pair guard clean: 76/76 + 100/100). The weak column is mapping
20/60 = 0.333 — `scores.json` wrong list is EXACTLY 40 UNMAPPED misses, 10
columns each for origins `a`, `d1`, `d2`, `d3`: the app mapped only origin
`b`'s person-shaped table and left the four siblings' columns unmapped
(same UNMAPPED-miss shape as footnote 4, at 4× scale; mapped-side precision
1.0, recall 0.2). Conflicts 12783/17030 = 0.751 rides the same cause
(unmapped columns can't resolve). Single-run observation, not filed as an
issue.

⁶ **geo_settlements:** OAEI cross-origin-only suite (4 place lists, 3,054
records). ER precision is the mission's best (0.994) but recall 0.430 —
1888/4391 must_merge. Mapping 14/32 with the SAME one-origin-mapped shape as
footnote 5 (18 UNMAPPED = 6 columns each for dbp/fb/nyt, only gns mapped);
filed as **I-9** once the shape repeated twice. The recall gap was NOT
decomposed this run (I-9 explains mapping/conflicts, not ER recall) —
recorded as measured, attribution open.

⁷ **affiliations:** single-origin, single-column suite — the app merged
NOTHING: fit collapsed to match_prior=0.000, all 30,593 candidate pairs
excluded (matched=0), recall 0/16795. Filed **I-10** with the log chain.
The must_not guards passing 87/87 + 91/91 is vacuous truth (nothing merged
can violate a must-not); reported with that caveat, not as a win.

⁸ **pagila (FAILED row, honest):** 10-entity FK-rich relational suite (15
tables, 121,209 rows loaded from origins cleanly; FK scoring ran off the
origin FKS, 1.000). The run died at the app's OWN pre-load guardrail
(P10): `mapping_coverage = 0 (threshold 0.273; violating: film_actor,
film_category, inventory, payment, rental); largest_cluster_share = 0.002
(threshold 0; violating: customer)` — nothing was written, every destination
entity scored missing 100%. From `load_data.py` pre_load_gate semantics
(verified in code, not guessed): (a) coverage is a FLOOR — five
junction/transaction entities measured 0 coverage against the run-proposed
0.273, the same UNMAPPED shape as I-9 on tables the contract wants loaded;
(b) largest_cluster_share is a CEILING proposed as 2× the cross-entity
MEDIAN (capped ½, `pre_load_gate.ceiling`) — on a near-clean corpus nine
entities have largest = 0, so median = 0 and the ceiling collapses to 0;
customer's single 2-record cluster (share 0.002) then exceeds a threshold of
0. The gate's own docstring warns the symmetric case ("a run whose entities
are ALL bad alike is caught only by the floors"); the mirror failure is what
bit here — a run whose entities are ALL good but one. Mapping column scored
59/65 (its 6 wrong entries are expected-UNMAPPED FK columns the mapper
mapped — the inverse of I-9). must_not_auto 0/22 = all 22 forbidden pairs
landed inside the fitted map before the abort. Filed as **I-11**; no
implementation, owner-side shape call (relative-proposal gates vs
clean-data corpora).

⁹ **chinook (FAILED row, honest):** same corpus family as pagila, same
guardrail, independent run — `mapping_coverage = 0 (threshold 0.462;
violating: invoice, invoice_line, playlist_track); largest_cluster_share =
0.0588 (threshold 0; violating: invoice, track)` (from `final_status.json`).
Both I-11 shapes reproduced exactly as predicted (junction/transaction
entities at coverage 0; near-clean corpus collapsing the largest-cluster
ceiling to 0 which a real small cluster then trips), which is why I-11 is
now a REPEATED shape, not a one-run observation. FK 0.846/1.000 scored from
pre-load state; mapping 52/56; must_not_auto 0/331 inside the fitted map
before the abort.

¹⁰ **musicbrainz20k:** 5-origin track list (19,375 records). ER precision
high (0.935), recall 0.358 (5818/16250 must_merge). Mapping 22/50 = 0.440 —
**I-9's third occurrence**, identical shape again: all 28 wrong entries are
UNMAPPED, exactly 7 columns each for s1–s4, only s5 mapped. ER recall gap
not decomposed here (unmapped columns can suppress comparison fields, but
that attribution needs a focused check — recorded as open).

¹¹ **diffbot (FAILED row, honest):** 13-table company graph (52,841 rows),
third FK-rich suite, third P10 pre-load abort — and the I-11 family GROWS:
`mapping_coverage = 0 (threshold 0.0217; violating: company_relation,
contact, employee_category, experience, finance, industry,
investment_round, investor, location, technographic)` (shape (a), ten
relation/lookup entities), `largest_cluster_share = 0.135 (threshold
0.00707; violating: company, company_relation, investment_round, …`
(shape (b) — with real dedup work present the median is nonzero, so this
time the ceiling is a real number and company's giant cluster exceeds it), and a THIRD invariant this suite exposes:
`null_identity_share = 0.95 (threshold 0; violating: company)` — 95% of
company records carry no usable name-identity under the gate's identity
picking, so the NULL-identity ceiling (2×median, medians near 0 here) is
trivially exceeded. Mapping column 115/124 with all 9 wrong entries
expected-UNMAPPED got mapped (I-9's inverse shape, pagila-like); must_*
hard-pair rows are pre-abort fitted-map counts (0/755 merged). FK/junction/
weak scored from pre-load state (FK 1.000 P / 0.833 R).
Environmental history for this suite, in fairness: three EARLIER attempts
(2026-11-26 s1diffbot, 2026-11-28 s1diffb2, s1diffb3) were killed by session
loss, a host reboot, and the memory watchdog respectively — never an app
failure — so none produced rows; attempt 4 completed honestly and failed on
the app's own gate. Owner policy 2026-11-28: an app-outcome FAILED row needs
no retry.

¹² **zoominfo (FAILED row, honest, PARTIAL evidence):** 4th P10 pre-load
abort — `final_status.json` (local run dir; the app wrote it before the
dropout): `mapping_coverage = 0 (threshold 0.0385; violating: contact,
experience, industry, location); null_identity_share = 0.079 (threshold 0;
violating: experience); largest_cluster_share = 0.0122 (threshold 0.00156;
violating: experience, location); flagged_clusters = 71 (threshold 10;
violating: company, location)` — FOUR invariants in one run, including
`flagged_clusters`, never tripped before. No scorecard columns: the box's
SSH host went unreachable mid-run (17:17–17:36 window; every chain launch
after zoominfo died at rsync with ssh 255), which also destroyed the driver's
box-side mkdir/score step — `scores.json` does not exist on the box. The
failure itself (guardrail abort, ~42 min run) is app-side and evidenced
locally; the scoring gap is environmental. The 7 suites the chain burned
through in that window (linkedin, diffbot_linkedin, diffbot_zoominfo,
zoominfo_linkedin, gleif_norway, gleif_sirene, diffbot_zoominfo_linkedin —
7 launches, all pre-run rsync 255s) are being RE-RUN after the box returned,
with a reachability preflight added to the chain.

¹³ **linkedin (FAILED row, honest):** 5th P10 gate abort, worst coverage
shape yet — `mapping_coverage = 0` on FOURTEEN relation/lookup entities
(threshold 0.0278), plus `null_identity_share = 0.386` (threshold 0;
location, social_profile) and `largest_cluster_share = 0.987` (threshold 0)
— the giant person component seen live in the log (6,111 members over-
threshold at 08:09) landed at 98.7% share for a small entity. Box scores
exist: mapping column 139/143 = 0.972 (only 4 UNMAPPED wrong entries —
mappings themselves were near-perfect; the gate dies on the JUNCTION
entities, not the main tables); destination cell 0.000 (nothing written);
reconciliation fields 11/20. must_* pairs not scored (pre-load abort).

¹⁴ **diffbot_linkedin (FAILED row, honest):** NEW failure family, before
any gate: `analyze_dependencies` reported `Circular dependency detected
among entities: ['company', 'company_contact', … 'experience', 'location']`
at 375.9 s — the dependency analyzer cannot order this 3-source company
graph. Nothing extracted, nothing scored. Whether the cycle is REAL in the
suite's FK graph or an artifact of the analyzer's edge inference is NOT
established from this single run (needs the join-graph dump; noted as an
observation inside I-15).

¹⁵ **diffbot_zoominfo (FAILED row, honest):** third attempt died MID-resolve
at 1911 s of the kernel-enforced `MemoryMax=10G` cgroup (`journalctl`:
`run-p3865884…service: Failed with result 'oom-kill'`, `Memory peak: 10G`,
12:13:54). This is the cap WORKING AS DESIGNED: unlike the 09:10 machine-wide
OOM (12 GB spike → kernel killer → desktop collateral), `avail_mb` stayed
10–17 GB throughout and nothing outside the cgroup was touched. Last app
log line is the Fellegi–Sunter model fit over 733,231 candidate pairs
(12:12:37) — the pair-matrix materialisation is the memory locus. Box RSS
samples peaked 4.1 GB per-process; cgroup peak 10 G across the worker tree.
Attempt-1 (s2dbz, 08:36) has the same shape (no final_status); it predates
the cap and contributed to the 09:10 system OOM. Cap cannot be raised safely:
box total is 27.8 GB with ~10 GB held by the clickhouse/stack baseline.

¹⁶ **zoominfo_linkedin & diffbot_zoominfo_linkedin (FAILED rows, honest):**
I-15 confirmed as a suite-family defect, not a one-off — both aborted in
`analyze_dependencies` at ~378 s with the identical error shape (cycle
among the joined `company` graph: `['company','experience','industry',
'location']` resp. `['company','company_contact',…,'location']`). The
pre-registered watch-test resolves: diffbot+zoominfo WITHOUT linkedin pass
analyze_dependencies (s2dbz3 reached resolve_entities); every run whose
composition includes linkedin's `experience`/`location` joins dies there
(3/3). Still not established whether the cycle is real FK topology or
analyzer edge-inference; I-15 stands as the app bug.

¹⁷ **gleif_norway & gleif_sirene (first COMPLETED cross-source rows):** both
ran end-to-end (1568 s / 1057 s) with honest, weak ER. Pairwise all-pairs
F1 0.0013 / 0.0073 is dominated by cross-source: the app predicted ZERO
cross-source matching pairs (xw recall 0.000 on 5052 / 5102 true cross
pairs) — within-source recall was 0.396 / 0.602. BCubed cluster F1 0.453 /
0.591; exact-cluster 0.000 (no true cluster ever reproduced exactly;
over-merged 2214 / 923, split_true 5000 / 5000). Destination rows over
inserted (7848 vs 5000; 12031 vs 5000) and every scored destination cell
accuracy 0.0 — entity content never lands in the projected columns.
Reconciliation self-report 5/10 on both. gleif_sirene additionally logged
1 false-alarm quality check (`gx_format:country:numeric`). Mapping accuracy
0.756 / 0.848. These are the cleanest evidence yet that ER fails
specifically ACROSS sources, not within.

¹⁸ **gleif F1 re-run (xw headline: 0.000 → 0.000 — F1 did NOT move it).**
Both suites re-run on the F1 tip under the 10 G cap: gleif_norway
`20261203-0716_7f000f9_s3gleifn_full` (clean tree) COMPLETED 956 s;
gleif_sirene `20261203-0733_954acf6-dirty_s3gleifs_full` COMPLETED 678 s
(⚠ `-dirty`: the fixer's uncommitted F2 WIP in `analyze_dependencies.py`
was in the tree at launch; `git diff 7f000f9 954acf6 -- src/` is EMPTY so
engine code was identical, clean-tip re-run queued for the final pass).
xw recall 0.000 BOTH (0/5052, 0/5102; still ZERO predicted cross pairs).
Measured why (run-dir evidence, all three causes independent):
(a) the field-mapping LLM timed out AGAIN (debug.log 07:20:50 retry →
07:23:51 give-up, `Phase 3 complete: llm_decided=0`) — chronic;
(b) `field_mappings['company']` still has NO enheter name/org columns
(13 rows: 11 gleif + ansatte + orgform) — the projection threading had
nothing to thread, exactly the F1 caveat posted to FIX_ROUND.md BEFORE the
fix landed; mapping accuracy 34/45 = 0.756 byte-identical to the OLD run;
(c) the new Phase 2b VALUE EVIDENCE cannot fire on live runs and died on
its SILENT path: extraction is origin-sequential so the `_MAX_SAMPLE_RECORDS=500`
window saw 100 % enheter (500/500) → `legal_name` got ZERO sample_values
→ `if not anchors: return 0` with no log; even with balanced samples the
bar is unreachable: ≤10 uniques/field, containment ≥ 0.85 between fields
drawn from ~5000-record populations has expected intersection 10·10/5000
= 0.02 values (measured containment navn→legal_name anchor 0/10,
orgnr→lei 0/10). Secondary measured effects of F1: sirene mapping
accuracy 0.848→0.909 (PK guard retired the `entity_sub_category`/
`reg_authority_entity_id`→cluster-id contract violations — but
`registration_number` is still UNMAPPED on both suites, crosswalk column
still dead); within-source over-merge GREW (norway recall 0.396→0.509 at
precision 0.0012, 21,964 predicted pairs; must_merge pass 21→27 of 5105;
must_not_merge pass flat 94→96 of 151) — the separator-stripped id match
adds mostly FPs at current bands. bcubed F1 0.453→0.457 / 0.591→0.585.
Destination over-insert unchanged (7898 vs 5000 rows; gleif extracted
10718 vs 5052). Repro of (c): read `logs/spool/wf_*.duckdb`
`rows_company` first-500 order + `_sample_values_agree`, or replay the
checkpoint channels; arithmetic in `.handoff/FIX_ROUND.md`.

¹⁹ **F1+F2 regression batch (5 scored + 3 cgroup-OOM):** launched on
tip `1755d06` (F1+F2 in; F1b/F3 landed mid-chain — later suites consumed
`f607eeb`), single session, 10 G cap. **I-9 ACCEPTANCE VERIFIED**: mapping
accuracy after the per-supplying-origin fan-out is now 60/60 (febrl,
was 20/60), 32/32 (geo, was 14/32), 50/50 (mbz, was 22/50), 12/12 (amazon,
was 0.750), 12/12 (ds8k, was 0.667). ER deltas: dblp_scholar_sub8k F1
0.330→0.512 (P 0.458→0.568, R 0.257→0.466 — biggest jump seen all round,
balanced-window/fit side-effects welcome); amazon_google must_not_auto pass
40/295→59/295, must_not 252/423→331/423, mapping clean, ER still weak
(F1 0.065); febrl REGRESSION on recall 0.999→0.917 (must_merge
13953→12815/13972, −1138) at P 0.996 — over-merge preference says flag not
revert, but the fixer should explain it (fit input changed?); geo REGRESSION
on FORBIDDEN pairs: must_not pass 53/55→44/55 (P 0.994→0.988, R
0.430→0.533) — more forbidden merges, this one is gate-relevant; mbz flat
(0.935/0.358→0.903/0.337). New quality false-alarms on two suites
(mbz `sane_bounds:year`, `uniqueness:id`; amazon `gx_format:price:numeric`,
`not_null:name`) — has_quality_failure=True despite completed runs, watch
axis. `s3amaz`/`s3ds8k` carry ⚠-dirty (fixer WIP in tree at launch; tree
was explicitly clean only for the gleif window — numbers flagged, final
pass re-measures clean). **I-15/F2 VERIFIED 3/3**: all three
linkedin-composition runs passed analyze_dependencies where they previously
aborted at ~379 s (deps-LLM still times out, FallbackTree now degrades to
gate silently-no-more, runs live 39-47 min deeper). New wall: each died by
kernel oom-kill exactly at the 10 G MemoryMax inside resolve_entities
(peak 10G, swap 0; diffbot_linkedin RSS ~4 GB mid-`experience`-entity
resolution, 307,663 candidate pairs fitted) — the cap did its job, machine
safe, this is the linkedin-scale memory axis (I-6 family), NOT a guard
failure. Owner policy: not a MEM_ABORT (floor never breached). The three
suites CANNOT complete under the current cap with the current app memory
profile — owner decision needed (raise cap for linkedin comps, or app-side
chunked resolve like F7 will do for diffbot_zoominfo fits).

²⁰ **F1b/F1c/F3/F4 batch — the gleif HEADLINE + the axis-(b) wall.**
gleif_norway `20261203-1130_c6c756a` COMPLETED 848 s: cross-source P 0.460/
R 0.733 on 5052 truth pairs (0 predicted pre-F1b), bcubed F1 0.788,
must_merge 3742/5105, within recall 0.755 at P 0.0066, over_merged FELL
2214→861 (F1c restored role-keyed caps); mapping still 0.756 with a new
post_*→residential-address error family; must_not 88/151 (−6 vs s2).
gleif_sirene `20261203-1145_c6c756a` COMPLETED 1521 s: xw P 0.697/R 0.487,
bcubed 0.722, must_merge 2568/5205, mapping 0.909. febrl `d9c5d46-dirty`
(FIXER WIP mid-re-commit — flag) verified F1c: 0.9997 recall,
13968/13972, guards 76/76+100/100, bcubed 0.998. geo `5c8ed87` verified:
must_not RESTORED 44→53/55, recall 0.434. affiliations `5c3fb9f`: F4
rule-floor fires LOUD and SAFE (guards 87/87, 91/91) but recall 0.0009 —
measured cause: only 3/16795 truth pairs are EXACT-equal single-field
strings (box-verified join), so a full-agreement floor cannot rescue a
fuzzy-variants truth; owner axis-decision, not a re-run.
FIVE I-11 SINGLES (chinook/pagila/zoominfo/linkedin/diffbot): the
COVERAGE-0 axis is CLEARED 5/5 (first time any of them does real load
work) — all now fail on axes F3 deliberately did not touch:
largest_cluster_share (chinook album/invoice/track 0.0588; pagila customer
0.002-vs-floor-0 [and category 0.333 vs the STRICTER median floor 0.345
that F3's exemption produced — pinned behavior, not a regression]; linkedin
experience 0.987; diffbot 0.136 vs 0.00786) and null_identity_share
(linkedin 0.386; diffbot company 0.95 — the invariant this suite showed
already in s1diffb4). zoominfo died by kernel oom-kill at the 10 G cap
(17 min; post-resolve of 'person', 7687 clusters built) — the I-6 memory
wall now includes a single-origin suite. s4 pagila/zoominfo/linkedin carry
⚠-dirty(test-only): fixer unit-test diff only, src identical at launch.
Chain f4main's parent shell died externally ~12:57 (2 h lost; resumed as
f4resume; false-positive pgrep lesson recorded in the bench skill).

²¹ **F5 LIVE-VERIFICATION MISMATCH (queue rule: flag immediately) + memory wall
breached + axis-(b) is now the single global blocker.**
F5 memo (fixer c899071, "§D-A signature reproduced 4/4") vs LIVE app:
abt_buy over-merged measured 119→**48** (memo predicted →**74**);
dblp_acm NOT bit-identical: P 0.9248→0.9200, F1 0.9403→0.9378,
over_merged 69→**72** — while all three hard-truth sets are byte-identical
(2127/2224, 41/46, 252/270) and mapping improved 0.667→1.000 (I-9).
Direction is favourable on abt_buy (fewer over-merges than predicted;
must_not 50→65/124), but the memo's "absolute match" claim does not hold
against the live runs — fixer's measurements were likely in-process replay,
not app runs. Both readings stand side by side; owner sees the live numbers.
MEMORY WALL BREACHED: diffbot_zoominfo completed full resolve (2778 s) and
zoominfo too (1106 s) under the 10 G cap — the I-18 pack-matrix (aaa5e81)
removed BOTH outstanding OOM deaths (s2dbz3 OOM, s4zoom oom-kill).
AXIS-(b) IS THE GLOBAL WALL: 7 of the suites that now reach the load gate
(chinook, pagila, linkedin, diffbot, zoominfo, google_v1, diffbot_zoominfo)
all fail on null_identity_share / largest_cluster_share / flagged_clusters.
google_v1 additionally: deps-LLM timed out again, F2 fallback clean (no
abort); scope-LLM did NOT fail this run so F6a's LOUD path is UNVERIFIED,
not passing. Bench is PAUSING heavy re-runs (linkedin comps etc.) until the
fixer's next unit addresses axis-(b) or the owner rules on the invariants;
final 20-suite pass held to a green-tree window.

²² **WAVE-1 on F8/F6b tips — the estimator fix CONFIRMED, the wall is real
offenders, not estimator artifacts.** All six axis-(b) suites now complete
resolve+cluster and abort pre-load with the SAME measured values as s4/s5
(chinook 370 flags, zoominfo null 0.079, diffbot null 0.95, linkedin null
0.386/cluster 0.987, dbz null 0.321, pagila coverage 0.333) — while the
THRESHOLDS moved under F8 (relative caps now proposed from movers; floors
strictly >0 per owner). Conclusion: F8 did its job (silent-population veto
gone — thresholds now sane numbers like 2.49e-05 instead of pinned 0);
the remaining aborts are genuine data-shape violations. Owner-gate
'COMPLETED x20' is UNREACHABLE until either clustering improves (why is
95% of diffbot's destination identity NULL? D4 forensics to follow) or the
owner adjusts these thresholds. google_v1/s6google = ENVIRONMENTAL DEATH
(rc=1 in 4 s): fixer's UNCOMMITTED WIP carried a live SyntaxError at
extract_data.py:766 into the launch window (⚠- dirty tip) — app never
booted; re-run queued in wave-2 on clean tip. WIP-contention ping filed to
fixer: push-or-stash before wave windows.

²³ **THE COMPOSITIONS BREACHED — first-ever gate arrival, and a new suspect.**
All three linkedin compositions survived extract+resolve under 10 G
(9540/2910/5710 s) — their entire pre-I-18 history was OOM death inside
resolve — and all three reached the pre-load gate, failing on the SAME
two axes. F9's collapse is visible: linkedin null-identity dropped
0.386→0.0309 (s8dl) with only social_profile left; D4→F9 chain closed in
production. **NEW SUSPECT (numbers, not vibes): largest_cluster_share is
EXACTLY 0.875 in all three runs** despite different diffbot/zoominfo
contents — the only shared component is linkedin, and every run's
violating-entity list includes `social_profile`, whose username column is
the sparse one (3/97 NULL, D4). Hypothesis filed to the fixer: NULL/empty
identity keys clustering into one mega-cluster (null-key merge). The
flagged_clusters counts (911 on zl!) plausibly follow the same mechanism.
This is exactly the input the fixer's pending GENUINE-vs-POLICY
classification table needs. s8dl ran against F9-WIP (-dirty stamp);
s8zl/s8dzl consumed the clean pushed tip 9d3fde6.

²⁴ **F9 VERIFIED IN PRODUCTION (s9, clean tips).** diffbot's fake 0.95
null-identity abort is GONE (abort list now = only the genuine over-merge
axes); linkedin null-identity 0.386→0.0309 with only the real 3/97
social_profile sparsity left; linkedin mapping hit 143/143 = 1.000 — the
I-9 fan-out fix fully landed. Every single-suite blocker is now classified:
estimator bugs (F8+F9) are closed; what remains = (a) real over-merge
(0.136/0.987/comp 0.875×3 — the null-key-merge suspect, footnote ²³),
(b) real source sparsity vs hair-split thresholds (POLICY, owner),
(c) chinook flags + pagila coverage (GENUINE). Bench RECOMMENDS the final
20-suite pass waits for the fixer's null-key verdict — if it is a real
bug, one more fix unit turns the final pass from ≥6 red rows to maybe
0–2, saving a wasted 8-hour pass and a re-pass.

## Suite-level verdicts so far

- **google_v1 (final):** plumbing proven (see `docs/BENCH_STAGE0.md`).
  Bottleneck is scoped-extraction reach (scope plan seeded 2/10 family
  companies; LLM timeouts force heuristic fallback), NOT matching quality:
  everything the app did see it mostly got right (conflicts 7/7, relations
  2/2, `different`/`related` emitted at precision 1.000).
- Crashes/defects recorded with reproduction: dependency LLM timeout
  fallback, scoped link-path seed loss, unprojectable-row mass in the full
  request (BENCH_STAGE0 findings 1–3), blind-approval gate refusal
  (APP_FINDINGS #3/#4, confirmed live and worked around in the driver by
  explicit threshold confirmation).

## Queue (stage order per the suite authors)

dblp_acm (running) → abt_buy, amazon_google, febrl, geo_settlements,
affiliations, pagila, chinook, musicbrainz20k, diffbot, zoominfo, linkedin →
diffbot_zoominfo, diffbot_linkedin, zoominfo_linkedin → gleif_sirene,
gleif_norway → diffbot_zoominfo_linkedin (last).

---

## FINAL OWNER-GATE PASS — 2026-12-10/11, single tip `657117b` (code = F10 `d2d4c66` + docs-only after)

Rules applied verbatim: one clean green tip, zero mid-flight changes (no commits to the
checkout during the pass; every number machine-read from the box `scores.json` /
`final_status.json` via `.tmp/bench_tools/pass_report.py`; every failing suite honestly
red; `provisional-key` flags as always. 21 suites on the box were all run (owner text
says 20 — the extra is `dblp_scholar_sub8k`, the labeled sub-sample variant; counted
openly). POLICY ceilings per owner ruling 2026-12-09 ride the gate's operator-
thresholds path (`api/main.py:809`); zero constant/gate-code changes.²⁰

| suite | verdict | pairwise P/R/F1 (all) | xw F1 | bc F1 | mapping | operator ceiling | gate violations (measured vs threshold) | run id |
|---|---|---|---|---|---|---|---|---|
| febrl | **GREEN** (266s) | 0.991/0.998/0.995 | 0.989 | 0.998 | 60/60 | — | — | `20261210-1814_657117b_fpfebrl_full_DRAFT` |
| geo_settlements | **GREEN** (205s) | 0.995/0.422/0.593 | 0.593 | 0.732 | 32/32 | — | — | `20261210-1819_657117b_fpgeo_full_DRAFT` |
| chinook | **RED** — load-gate abort (319s) | gate refuses: nothing written | — | — | — | — | flagged_clusters 371 vs 0.5 | `20261210-1822_657117b_fpchinook_full_DRAFT` |
| pagila | **RED** — load-gate abort (938s) | gate refuses: nothing written | — | — | — | YES²⁰ | mapping_coverage 0.333 vs 0.348 | `20261210-1828_657117b_fppagila_full_DRAFT` |
| affiliations | **GREEN** (562s) | 0.938/0.029/0.056 | 0.000 | 0.304 | 3/3 | — | — | `20261210-1844_657117b_fpaffil_full_DRAFT` |
| amazon_google | **GREEN** (539s) | 0.074/0.060/0.066 | 0.041 | 0.793 | 12/12 | — | — | `20261210-1854_657117b_fpazgd_full_DRAFT` |
| google_v1 | **GREEN** (778s) | n/a | 0.000 | 0.816 | 121/133 | — | — | `20261210-1903_657117b_fpgoogle_full_DRAFT` |
| dblp_acm | **GREEN** (1426s) | 0.921/0.957/0.938 | 0.969 | 0.979 | 12/12 | — | — | `20261210-1916_657117b_fpdblpacm_full_DRAFT` |
| dblp_scholar | **GREEN** (3280s) | 0.302/0.179/0.225 | 0.479 | 0.944 | 12/12 | — | — | `20261210-1940_657117b_fpdblpsch_full_DRAFT` |
| gleif_norway | **GREEN** (633s) | 0.232/0.697/0.348 | 0.528 | 0.757 | 37/45 | — | — | `20261210-2035_657117b_fpgleifn_full_DRAFT` |
| gleif_sirene | **GREEN** (496s) | 0.201/0.567/0.296 | 0.627 | 0.754 | 28/33 | — | — | `20261210-2046_657117b_fpgleifs_full_DRAFT` |
| linkedin | **RED** — load-gate abort (1073s) | gate refuses: nothing written | — | — | — | YES²⁰ | largest_cluster_share 0.188 vs 0.00666; flagged_clusters 78 vs 0.5 | `20261210-1756_657117b_fplink_full_DRAFT` |
| abt_buy | **GREEN** (319s) | 0.135/0.037/0.058 | 0.060 | 0.669 | 11/11 | — | — | `20261210-2055_657117b_fpabtbuy_full_DRAFT` |
| zoominfo | **RED** — load-gate abort (1196s) | gate refuses: nothing written | — | — | — | YES²⁰ | largest_cluster_share 0.0122 vs 0.0105; flagged_clusters 71 vs 10 | `20261210-2100_657117b_fpzoom_full_DRAFT` |
| diffbot | **RED** — load-gate abort (7430s) | gate refuses: nothing written | — | — | — | — | largest_cluster_share 0.136 vs 0.0108; flagged_clusters 121 vs 0.5 | `20261210-2120_657117b_fpdiffbot_full_DRAFT` |
| dblp_scholar_sub8k | **GREEN** (462s) | 0.487/0.288/0.362 | 0.512 | 0.971 | 12/12 | — | — | `20261210-2325_657117b_fpdblpsub_full_DRAFT` |
| diffbot_zoominfo | **RED** — load-gate abort (4275s) | gate refuses: nothing written | — | — | — | — | null_identity_share 0.079 vs 2.49e-05; largest_cluster_share 0.0686 vs 0.0133; flagged_clusters 143 vs 0 | `20261210-2333_657117b_fpdbz_full_DRAFT` |
| musicbrainz20k | **GREEN** (670s) | 0.911/0.334/0.489 | 0.496 | 0.802 | 50/50 | — | — | `20261211-0046_657117b_fpmb20k_full_DRAFT` |
| diffbot_linkedin | **RED** — load-gate abort (5289s) | gate refuses: nothing written | — | — | — | YES²⁰ | largest_cluster_share 0.115 vs 0.0133; flagged_clusters 121 vs 0.5 | `20261211-0057_657117b_fpdlink_full_DRAFT` |
| zoominfo_linkedin | **RED** — load-gate abort (1934s) | gate refuses: nothing written | — | — | — | YES²⁰ | largest_cluster_share 0.0254 vs 0.0111; flagged_clusters 916 vs 0.5 | `20261211-0226_657117b_fpzlink_full_DRAFT` |
| diffbot_zoominfo_linkedin | **RED** — load-gate abort (6443s) | gate refuses: nothing written | — | — | — | YES²⁰ | largest_cluster_share 0.0543 vs 0.0133; flagged_clusters 141 vs 0.5 | `20261211-0259_657117b_fpdzl_full_DRAFT` |

²⁰ Operator ceilings (owner ruling 2026-12-09, POLICY rows via the gate's operator-
supplied-values path; formula: exact measured from the cited evidence run × 1.05 LLM-
drift tolerance; owner may tighten/veto). Values & evidence: `linkedin` &
`diffbot_linkedin` `null_identity_share ≤ 0.032474` (s10link 0.030928 — 3/97 source-
empty usernames); `zoominfo` ≤ 0.082966 (s5zoom 0.079016 — experience sparsity, F9
forensics); `zoominfo_linkedin` & `diffbot_zoominfo_linkedin` ≤ 0.072718 (s10zl
0.069255); `pagila` `largest_cluster_share ≤ 0.0021042` (s1pagila 0.0020040 — truth
confirms the tiny customer merge). Proof the path works exactly as ruled: in every
ceilinged run the ruled row VANISHED from the violation list and only unruled rows
remained — 4/4 (linkedin, pagila, zoominfo, and all three linkedin comps).

**OPEN POLICY QUESTION for the owner (not self-extended):** `diffbot_zoominfo` is red
partly on `null_identity_share 0.079` — the same zoominfo-sparsity mechanism as the
ruled rows, but dbz was not among the three named. Left red per the letter of the ruling.
