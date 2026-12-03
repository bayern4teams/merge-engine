# D1 — GLEIF cross-source recall 0.000: where every truth cross pair dies (BENCH agent, 2026-12-02)

Runs diagnosed: `gleif_norway s2gleifn` (`20261129-1221_5f842f7`, xw 0/5052) and
`gleif_sirene s2gleifs` (`20261129-1248_5f842f7`, xw 0/5102). Within-source recall was
0.396 / 0.602 on the same runs — and recall it is worth noting the within-source
merging is itself wildly over-merged (pairwise precision 0.0008 / 0.0052 from the box
scores.json), so this is not "within works, across doesn't" in quality terms; the app
merges a lot *inside* each origin and *nothing across*.

**Headline: cross pairs are NOT lost at blocking and NOT lost at load. 99.1 % /
99.96 % of the truth cross pairs ARE candidate pairs, and they score EXACTLY
`match_prior` (0.00076 / 0.00044) — because after the canonical projection their
comparison intersection is EMPTY. All 96,899 (norway) / 47,822 (sirene) cross-origin
candidates have zero shared comparable field names except the ETL-held-out
`updated_at`. Every one falls below the auto-exclude line (0.7 — fitted priors 0.00076 /
0.00044). The death point is
the comparison projection (C0a canonical hints are English-substring-only) fed by a
second root: the enheter/sirene origin is essentially unmapped (10 of 11 wrong mapping
entries are `expected→UNMAPPED` on the Norwegian side), and the one destination column
that could carry the registry crosswalk (`registration_number`) is dead on BOTH sides:
enheter's `orgnr` is skipped, and gleif's `reg_authority_entity_id` was mis-mapped to
`company.entity_id` — the cluster-id column the contract forbids touching.**

## Method (repro)

The runs' own extraction is cached (`logs/spool/wf_*.duckdb`, `rows_company` = every
record payload with `_origin_id/_origin_table`, plus `_resolve_cache.duckdb` result
JSON). `.handoff/d1_instrument.py` replays the app's REAL functions in-process on
those records: `_generate_candidate_pairs` (blocking), `_build_comparison_vector`
(canonical projection + comparison), and `MatchModel.from_params(run params)`
(scoring). Blocking replay is deterministic and yields a SUPERSET of the app's pairs
(294,639 vs 271,091; 160,798 vs 149,661) because my replay's token keys include the
ETL metadata columns the app holds out of matching — strictly weaker for membership,
which is the honest direction for a "did blocking ever see it" claim.

Per-pair truth lists: box `truth/hard_pairs.csv` `must_merge & cross_origin`
(5,052 / 5,102 — the registry-link pairs: GLEIF `reg_authority_entity_id` == the Brreg
orgnr / INSEE siren).

## (a) Blocking — emits them, almost always

Token blocking is schema-agnostic (every token of every value; attribute names never
read), so the identical company names co-block the pairs even though the columns are
named differently.

| run | truth xw pairs | in candidate set | lost at blocking |
|---|---|---|---|
| gleif_norway | 5,052 | **5,008 (99.1 %)** | 44 |
| gleif_sirene | 5,102 | **5,100 (99.96 %)** | 2 |

The lost pairs are exactly one shape: the ONLY thing linking the pair is the registry
number, and the two sides format it differently — `enheter.orgnr = "816121892"` vs
`gleif.reg_authority_entity_id = "816 121 892"` — which share no *token*
(`_WORD_RE` tokens), and those pairs' legal names also differ (renamed companies:
`RELMO LOGISTIKK OG MONTASJE AS` vs `ECO MATERIALS COLLECT AS` under the same orgnr).
A digits-normalizing key on id-looking values would re-block them; 0.04–0.9 % of the
pair mass, not where the headline comes from.

## (b) Column mapping — the second origin never gets mapped (I-9 shape, language-attributed)

From the runs' `human_review_mappings` gate payload (per-origin counts) and box
`scores.json` wrong lists:

* gleif_norway s2gleifn: 14 map rows — 12 gleif + 2 enheter (`ansatte`, `orgform`);
  28 unmapped. `scores.json` mapping: 34/45 correct; **10 of the 11 wrong entries are
  `enheter.enhet.{orgnr,navn,orgform_beskrivelse,forr_adresse,forr_sted,forr_nr,
  forr_land,reg_dato,stiftelsesdato,er_konsern}: expected X, got UNMAPPED`** — exactly
  the I-9 `expected→UNMAPPED` shape, and every one is a Norwegian column name whose
  English counterpart DOES exist in the destination contract (`orgnr→registration_number`,
  `navn→legal_name`, `post_sted→city`…). The mapper's own reason rows: "No matching
  destination column found" — it is doing English-substring/vocabulary matching against
  `navn/adresse/sted`, and losing.
* The 11th wrong entry is the inverse shape and the crosswalk killer:
  `gleif.gleif_lei.reg_authority_entity_id: expected company.registration_number,
  got company.entity_id` — the identity column that HOLDS the crosswalk key was mapped
  onto the destination's cluster-id column (forbidden per the destination contract —
  no source column may map to the cluster id; google_v1 review precedent).
* gleif_sirene: same picture (mapping 28/33; mapped side all gleif).

So (b) has two parts: the I-9 language gap on origin 2, and a mis-mapped identity
column on origin 1. Both kill `registration_number` as a landing column — and the
load-side evidence (d) shows it is NULL in **all 7,848 / 12,031 destination rows**.

## (c) Fit / scoring — the structural death point

`_build_comparison_vector` (BUG B/C0a) projects both records onto the canonical
comparison schema first, then compares the intersection. The projection vocabulary
(`_CANONICAL_FIELD_HINTS`, resolve_entities.py:174) is English substrings: `name`,
`address`, `street`, `city`, `country`, `email`, `phone`, `website`… No Norwegian or
French column name hits it: `navn` ∌ "name", `post_adresse` ∌ "address",
`epost` ∌ "email", `hjemmeside` ∌ "homepage", `denomination` ∌ "name". gleif's English
names DO hit (`legal_name`, `city→address`, `country→address`).

Measured on the runs' cached data:
* **96,899 / 47,822 cross-origin candidates have EMPTY data-field intersection
  (100 % of them, both runs)**, except the ETL-held-out `updated_at`.
* All 5,008 / 5,100 truth cross pairs that are candidates: comparison vector =
  `{updated_at: disagree}` only; model probability = **the fitted
  match_prior itself** (0.000757 norway; 0.000435 sirene — updated_at is not a model
  field, contributes 0) — vs the band
  `[auto_exclude 0.7, auto_match 0.95)`. **100 % AUTO-EXCLUDE, 0 REVIEW-BAND, 0
  AUTO-MERGE.** They never reach the LLM review band, never reach the matches gate.

Note for the fixer: the fitted `match_prior=0.00076` (init estimate 0.335) is an
I-10-flavoured EM collapse, but it is NOT the cause — ANY prior below 0.7 excludes a
zero-evidence pair. Fixing the prior alone changes nothing here; the vector itself must
stop being empty. The `updated_at` "disagree" is also harmless-looking but real
evidence-pollution: ETL metadata held out of matching still lands in the comparison
vector (it just isn't a model field).

Why within-source recall works: both sides carry the SAME raw names (`navn` vs `navn`),
so the raw-name intersection is non-empty and the comparator works. The failure is
specifically "compare two origins that named their columns differently" — which is
every cross pair in these suites.

## (d) Crosswalk / load — records DO reach the destination; as identity-less near-empty rows

Box `bm_dst_gleif_norway_...` queried directly (`merge_engine_entity_map` 15,718 rows;
`company` 7,848 rows):

* Every truth pair's two records sit in DIFFERENT destination rows (of course — zero
  cross clusters were ever built: `retained_pairs` 0/28,765 cross-origin; clusters
  7,848, cross-origin clusters 0).
* The second-origin row reaches the destination but is content-free except its 2
  mapped columns. Example (truth pair `enheter:enhet:825400532` +
  `gleif:gleif_lei:8945001ECD0TVZTDVY87`, same entity per registry link):
  * enheter row: `org_form='AS'`, `ansatte='174'`, **every other column NULL**
    (no lei, no registration_number, no legal_name — orgnr/navn were UNMAPPED);
  * gleif row: legal_name/city/postal/country/status all populated;
    **registration_number NULL** (reg_authority_entity_id → entity_id mis-mapping).
* `registration_number` is NULL in **all 7,848 rows** — the crosswalk key never
  survives anywhere. `lei` likewise exists only on gleif-side rows.
* Over-inserts 7,848 vs 5,000 truth entities (= 7,848 app clusters vs 5,000 truth
  entities: the cross merge simply never happened; the extra mass is the within-source
  over-merge fighting the truth-split — 2214 / 923 over-merged per footnote 17).

**Destination cell accuracy 0.0 is a SCORER ARTIFACT, not app emptiness** — important
so the fixer doesn't chase it: `score.py`'s `score_destination` keys destination rows
by the `id` column (`rows = {str(r.get("id"))…}`), but these suites' contract DDL
names the cluster-id column `entity_id` (gleif/pagila/diffbot-style DDL; google_v1/dblp
suites use `id`, where the same code scores fine). Result:
`entities_without_own_row = 5000 of 5000`, every golden cell counted against a missing
row, `cell_accuracy = 0.0` regardless of content — which demonstrably exists (2,434
rows carry `legal_name`, addresses, statuses). Scores stay as emitted per the owner
gate; recorded here as an owner observation (harness-side, playbook/ is read-only to
me). Same shape will affect EVERY entity_id-style suite's destination cell column.

## Chain summary per sampled truth pair (both runs)

```
blocking(emits, 99%+) -> canonical projection(empty intersection: no shared field
language) -> FS score = match_prior(0.0008) -> AUTO-EXCLUDE band -> no cross cluster
-> load writes both origins as separate rows; second-origin row ~content-free;
registration_number dead everywhere
```

## What this pins for the F1 fix design (no fixes proposed as owner, just the chain)

1. The comparator's comparison language is the load-bearing wall: either the
   projection must go through the field mapping (destination columns as the shared
   language — currently it uses neither the mapping nor values' semantics) or the
   canonical hint vocabulary must become language-aware.
2. (b) and (c) are independent multipliers of the same disease (English-substring name
   matching, once in map_fields, once in _CANONICAL_FIELD_HINTS). Fixing one without
   the other still leaves empty vectors OR unmapped origins.
3. The registry identity key is the natural deterministic-key shortcut the engine
   already has for domain/ticker — but a deterministic key needs BOTH sides mapped to
   a shared destination column, so it inherits fix #2.
4. The mis-mapped `reg_authority_entity_id → entity_id` is a small, concrete bug either
   way (contract violation: source column mapped to the cluster-id column).
5. Cell-accuracy 0.0 in the scorecard rows must be re-read as the scorer-DDL artifact
   above; do not spend fixer time "restoring content accuracy".

Repro: `.handoff/d1_instrument.py` (usage: `.venv/bin/python d1_instrument.py
<local-run-dir> <xw-pairs-file> <out.json>`; pair files from
`truth/hard_pairs.csv` cross_origin must_merge). Summary JSONs:
`.tmp/bench_tools/d1_gleifn.summary2.json`, `.tmp/bench_tools/d1_gleifs.summary.json`.
