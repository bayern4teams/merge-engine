# NEW fixer-wave company ER — literal E2E replay on real wf_c45822d1 corpus

**Setup.** Branch-tip code at `/home/bayern/tmp/fixwave-verify` (`fix/full-wave-2026-12`), run via `driver.py`: real `diffbot.company` 3,941 rows re-fetched read-only from the wave's source Postgres (old record ids `#0..#3940` reproduce exactly; all 707 adjudication GT ids remapped, 0 failures), LLM disabled, resolve-cache stubbed off, real config (`config/config.yaml` matching section). Two passes:
- **Pass A — shipped default**: FIX-05 `block_max_size=20` as the code/config ships it.
- **Pass B — control**: identical, `block_max_size=0` (trim OFF), to attribute blocking vs adjudication effects.
- Cross-check: the wave's own pair harness `scripts/replay_c458_acceptance.py` → **339 owner pairs + 9 mechanisms, ALL GREEN**.

**Global:** candidate pairs old 452,756 / A 21,897 / B 452,825 (possible 7,763,770). Company clusters old 2,525 / A 3,663 / B 3,285. Adjudicator rules fire heavily in B (R2-domain-diff 4,916; B1-aggregator human 4,523; B1-name-disagree 79; R3-sibling; R2-name-partial).

## Clauses

**(a) DISH.** Brand-owner (dish.com) vs retailer (weknowdish.com): **separated in both passes** (0 cross-members; 8 evicted members stayed out). Cluster formation: **Pass A FAILS** — dish.com 269 rows → 239 clusters, weknowdish 259 → 184. **Pass B PARTIAL** — C0-keep 318 rows form 7 fragments: **243** (dish.com core) + 24+20+18+6 (dishnetwork.com) — the brand's two domains are kept apart by the R2-domain-diff law; weknowdish **229/265 stay in one cluster**. Pair-mass retained: core 59.6%, retailer 74.6%.

**(b) directvdealer-29 (e07d2a58).** **SPLIT — PASS** in both passes (B1-name-disagree + path-split keys enforced; spot-check confirmed). Pass B has exactly one internal merge: 'Pacific Nw Satellite' × 'Pacific Northwest Satellite' — same dealer, same path, spelling alias (borderline; zero cross-dealer merges). Adjudication-allowed Scotty pair (#1589×#828, different paths) not merged.

**(c) Boeing f29fadf2.** **Mesa Fire stays out: YES** (R3-sibling `separate`). But the GT keep-group collapses: 9 boeing.com rows → only the 2 exact-name 'Boeing' rows merge (B); brand-extension pairs go to human-review band and never cluster. Ground-truth "all 9 together" = FAIL (1/72 keep pairs).

**(d) Star-29 / Lockheed-16 / Roman-10 / AMEKSKOM-18.**
- Star-29 f3372e8a: splits — all 21 evictions honored, 0 false merges into Star; but the adjudication-kept Star-8 core becomes 8 singletons (0/28 keep pairs). **AMEKSKOM-18 fae7b98a: PASS** — 18 → 18 singletons in B, 0 illegal merges (A had one: #3493×#843); STARBLAYZER llc2×llc3 allowed pair not merged.
- Lockheed-16 ffaf0765: atk.com×lockheedmartin.com **fully separated (PASS)**; LM-8 keep-group only 4/8 identical rows retained.
- Roman-10 b8566289 (relation): all 10 separate, R1-payload/R1-scope enforced (relation-wide: 6,175 clusters, ZERO merges, 11,533 pairs separated by R1-scope). The expected keep-merge (#1991×#2035) is **not reproducible — corpus drift**: current `companyrelation` has only ONE 'Concord V Maritime Corp' and no surfaceform-identical duplicate of that edge; 'Braintree IV Maritime (Corp)' rows have different relatedcompanyid (genuinely different edges).

**(e) Techstars-class (22 pairs).** **0/22 merged by R1/R2 — FAIL.** Root cause: live `companyinvestor` records carry the name in `surfaceform`; `_NAME_KEYS`=(personname,name,fullname,legal_name,label,title) + endswith-'name' misses it → `decide_pair` returns `human:B1-unnamed` → silent → heuristic separates. The wave's GREEN harness passes because its fixtures inject `name=` fields that live records never have. (R1 scope itself works — proven by relation R1-scope firings.) GT calls these NEEDS-HUMAN anyway.

**(f) False-split check.** Population: 40,978 old retained 1.0-edges with identical name+site; 219 remappable. **Pass A: 0/10 random pairs merged, 3/219 kept overall — recall 1.4% — catastrophic.** **Pass B: 10/10, 219/219 — recall 100%.**

## Verdict table (26-cluster GT, company-adjacent 10)
| cluster | separation correct | keep-group retained | verdict |
|---|---|---|---|
| C0 DISH-326 | ✓ (retailer+8 evicted out) | 59.6% (243+frags) | partial |
| C1 weknowdish-265 | ✓ | 74.6% (229-in-1) | partial |
| C2 dealer-29 | ✓ | n/a (split-all) | **pass** (1 borderline alias) |
| C3 AMEKSKOM-18 | ✓ | allowed pair unmerged | **pass** |
| C4 GD-5 | — | 0/5 rows together | **fail** |
| C5 LM-16 | ✓ ATK out | 4/8 | partial |
| C6 Star-29 | ✓ | 0/8 core | partial→fail |
| C7 Boeing-9 | ✓ Mesa out | 2/9 | **fail** |
| C20 roman-10 | ✓ | N/A (pair absent in corpus) | pass* |
| Techstars ×22 | n/a (GT=human) | 0/22, decider name-blind | fail (clause) |

Strict full-match B: **2/8**; with partial credit 5/8; adjudication keep-pair-mass retained **65.7%** (B) vs **1.4%** (A); false merges into flagged clusters in B: **0**.

## Most concerning regression
**The shipped default `block_max_size=20` (FIX-05) silently destroys recall**: 95% of candidate pairs never scored, byte-identical duplicate rows split (1.0-edge recall 1.4%, 10/10 random true-dup pairs broken, DISH/WeKnowDish clusters disintegrate) — and the wave's pair-level acceptance harness cannot see it because it never runs blocking. Any run on a corpus with a >20-row same-prefix block inherits this. Second regression: `surfaceform` invisibility makes the whole investor/relation decider layer name-blind on live records; third: with blocking fixed, the domain/sibling laws still over-split every cross-URL brand group the GT wants kept (Boeing 2/9, GD 0/5, LM 4/8, Star 0/8, dish.com≠dishnetwork.com).
