# Embeddings + Reranker as the main semantic approach — incremental implementation plan

READ-ONLY research deliverable. Tip examined: **faa423d** (`feat/part1-fixes`; emb_research's
b7efcc7 line refs spot-checked and still valid: `_judge_pairs_with_llm` :3987,
`trigram_candidate_pairs` :1667, `_generate_candidate_pairs` :1720, `_AUTO_MATCH/.70/.MAX_LLM_PAIRS`
:88/:89/:235 — all confirmed at this tip). No repo writes.

North star = the repo's own Part-3 "State 3" (`docs/archive/TECHNICAL_REPORT_2026-09-26.md`
:3371–4195): corpus store (§3.2) → ANN retrieval on cached embeddings (§3.6 D-28/D-29) → Tier 0
FS+tokenIDF → Tier 1 System-1 → Tier 2 System-2, decision memory (§3.9), review queue (§3.7),
survivorship view (§3.4), projection (§3.1/§3.15). Owner direction: semantic models become the
MAIN approach for the semantic parts — but **behind Tier 0, never replacing it** (:3729), and
**benchmark-before-adopt** (D-29 :3754; D-53 precedent: P22 arm B lost 0.814 vs 0.933 precision).

## Ground truth found this run (verified live)

| Fact | Evidence |
|---|---|
| Endpoints **configured but DOWN** | `config/config.yaml:98-113`: `qwen3-embedding-4b` @ `10.10.9.45:8001/v1` (dims 2560, measured 2026-11-23), `qwen3-reranker-4b` @ `:8002/v1`. Curl 2026-12-21: `:8001`/`:8002` → HTTP 000 (connection failed); `:8000` (LLM) up (401-with-key behavior). |
| Reranker quality proven **when served** | `docs/inference_rerank_acceptance_2026-11-25.md`: exact-name top-1 0.9217, controls spread 0.92, order drift ≤0.0014, 19–46 ms/call. Fix was **server-side** (yes/no-logit + judge template) — a naive redeploy can regress it. |
| Clients exist, zero callers | `src/llm/embedding_client.py` (211 lines; batched embed + dim-drift guard; Cohere-style rerank). `EmbeddingConfig/RerankerConfig` `src/utils/config_loader.py:206/:234` — "config + typed access only"; FIX-17 ruling: wire behind flag + benchmark, never decorative (`docs/PONYTAIL_DEBT.md:158`). |
| Union-blocking template exists | `resolve_entities.py:1069-1099`: trigram pass gated by `matching.trigram_blocking_enabled` (config.yaml:139-143), results unioned via `extra_pairs` into `_generate_candidate_pairs` (:1720) — "unioned, deduped, **never a replacement**", failure = loud skip. The ANN tier plugs into exactly this slot (it "is already scheduled as Part 3's ANN retrieval tier", report :785). |
| Cache infra to mirror | `src/mcp_server/tools/resolve_cache.py`: duckdb `logs/spool/_resolve_cache.duckdb` (:49), never-breaks-the-run degrade-to-miss doctrine, `content_hash` (:72) = records+rules+subject+blocking_keys+llm_requested — **no model identity anywhere**; `_CACHE_FORMAT_VERSION = 1` (:57). `fingerprint.py` hashes schema shape only. |
| Band facts | Gray band [0.70, 0.95]; LLM tier: 1 pair/call, `_MAX_LLM_PAIRS=200`, concurrency 4, P8 middle-of-band sort, uncalibrated p (P13), evidence `method:"llm"` with `components{model,floor,llm}`; failure path keeps heuristic score, loud log (:4058). wf_c45822d1 band = **70,542 pairs**, 1,141 LLM-judged; rerank full band ≈ 22–54 min single-stream, **3–5 min @ 8–16 concurrency**. |
| Benchmark assets exist | 339 owner-adjudicated pairs + 15 mechanism cases: `tests/eval/fixtures/replay_c458.json` (verified: 339/15) via `scripts/replay_c458_acceptance.py`, gate `tests/eval/test_replay_c458.py` (currently skips until the pair decider lands — it lands with FIX-52). Golden recall harness `tests/eval/test_matcher_recall.py` (560 pairs, `last_gate.json` precedent). Planted-pair attacks `tests/part1/test_p20_attack.py`. |
| p22 ground truth **at risk** | Bake-off harness `p22_bakeoff.py` confirmed absent (repo **and** `.tmp`). Labels live in `.tmp/benchmark_runs/google_v1/*/bench/truth/mapping.csv` — ephemeral scratch. |
| Part-3 "have" list | Ledger tables (`merge_engine_entity_map/:merge_audit/:extraction_state`) created **in the destination schema** (`postgresql_destination.py:1273/:1306/:1383` — the exact §3.1 defect); `er_model`, `er_field_history` (P21k/D-64, `er_hooks.py:441-464`), `er_entity_version/er_redirect/er_idempotency` (:1602-1628); decision memory FIX-36 opt-in (`orchestrator/nodes/resolve_entities.py:798-858`, env `MERGE_ENGINE_DECISION_MEMORY`) — file-based, keyed by pair ids, **not** unified-corpus fields (D-23 unmet); review queue + splits-invalidation + band summary in `human_nodes.py`. No negative-assertion store anywhere (grep: zero hits). No `merge_engine` database. |

---

## Stages (each ships + benchmarks independently; none waits for corpus migration)

### S1 — Serving prerequisites + pinning + vector cache  ⟨~1–1.5 d dev + owner ops⟩
- **Serving (owner/ops):** restart two vLLM pooling instances on 10.10.9.45 (vllm-pooling-serving
  skill: v0.31+ `--task embed` / `--task score`), reusing the **exact fixed 2026-11-25 rerank
  deployment args** (yes/no-logit + judge template) or the reranker silently re-breaks. Re-run
  `docs/inference_rerank_acceptance_2026-11-25.md` probe set as the serving gate.
- **Models:** keep the pinned ids in config (`qwen3-embedding-4b`/`qwen3-reranker-4b`, dims 2560
  — a dims bump == full re-embed, never mid-corpus).
- **Config keys to add** (all under `matching:`, default OFF, D-53-gated): `ann_blocking_*`
  (enabled/min_records/topk/similarity), `rerank_band_*` (enabled/max_pairs/sort_only|adjudicate/
  accept thresholds unset until measured). Precedent: `trigram_blocking_*` keys.
- **Vector cache:** new module mirroring `resolve_cache.py` — duckdb `logs/spool/_embedding_cache.duckdb`,
  key `sha256(model_id ‖ dimensions ‖ text)`, same degrade-to-miss doctrine (~120 LoC).
- **Model pinning:** add `model_pins` {embedding.model+dims, reranker.model} to
  `resolve_cache.content_hash` payload and bump `_CACHE_FORMAT_VERSION` 1→2 (a hit must stay
  "safe, never approximate"); record served id + dims in the run profile (`fingerprint.py`
  currently hashes schema shape only).
- **Acceptance:** smoke script — embed 5 texts twice → byte-identical vectors; rerank probe set
  reproduces the 2026-11-25 acceptance numbers; **zero behavior change** to any pipeline run
  (still zero callers); cache module unit-tested on corrupt-file → miss.

### S2 — ANN retrieval tier in blocking  ⟨~2–3 d⟩
- **Where:** new `embedding_candidate_pairs(records, topk, threshold)` called beside the trigram
  gate (`resolve_entities.py:1069-1099`), unioned into `_generate_candidate_pairs`'s
  `extra_pairs` (:1720+). Retrieval only — **FS stays the scorer** (§2.7: embeddings rejected as
  primary scorer; §3.6 disjunctive union [R1]: recall is the union, cost is the sum).
- **Memory:** ~4k×2560 float32 ≈ 40 MB matrix, ~40 GFLOP BLAS — trivial under the 10 G cage; the
  real line item is downstream pairs (k=10 → ~20k added), bounded by `pair_budget: 600000` and
  `CandidatePairBudgetExceeded` (raises, never truncates).
- **Benchmark gate:** on `tests/eval` golden 560 pairs, recall@pair-budget curve **ANN-union ≥
  token-only** at every budget (target to beat: PC 0.96–0.99 / RR 0.76–0.90, report :797), + new
  p20-style planted-pair test: planted pairs survive blocking with the knob ON, cluster output is
  **byte-identical to today with the knob OFF**, added-pair count ≤ k·N, ANN failure = loud skip.
- **Acceptance (one line):** union-curve ≥ token-only on the golden set + planted-pair tests green
  + OFF-state byte-identical; numbers appended to a `last_gate.json`-style record.

### S3 — Reranker as Tier-1 gray-band adjudicator  ⟨~3–4 d incl. eval arms⟩
- **Where:** new `_prefilter_band_with_reranker` feeding the same band that
  `_judge_pairs_with_llm` (`resolve_entities.py:3987`) consumes today. Two arms:
  **(a) sort-only:** replace the P8 middle-of-band heuristic with rerank ordering (cost <1% of a
  run, spends the 200-pair LLM budget where it can change outcomes);
  **(b) adjudicate (post-calibration):** dual thresholds auto-decide the confident majority, LLM
  gets the residue; evidence entries `method:"rerank"` with `components{model,rerank,floor}`
  beside `method:"llm"`. Rerank score enters `scored_pairs` as a **score** — clustering laws and
  auto-merge bars unchanged (a model never overrides `decide_pair`).
- **Determinism:** round rerank scores to `matching.evidence_decimals` before any comparison
  (±0.0014 drift); fail = keep heuristic score + loud log (mirror :4058), never auto-exclude;
  model pins already in `content_hash` via S1.
- **Benchmark (concrete, pass/fail):** run the c458 replay (339 owner-adjudicated pairs):
  1. **Precision:** on adjudicated band pairs the reranker auto-decides, precision ≥ the LLM
     arm's precision measured on the same pairs **and** ≥ 0.933 (the D-53 "precision must not
     drop" bar); F0.5 reported on the auto-merge side (D-15 mode rule). Fail ⇒ arm (b) does not
     ship; arm (a) may.
  2. **Coverage:** the whole 70,542-pair band of a wf_c45822d1-class replay reranked in one run,
     wall-clock ≤ 5 min at sanctioned concurrency, with `_MAX_RERANK_PAIRS` cap defaulting so the
     rerank tier never exceeds 10% of the LLM tier's wall time per run.
  3. **Calibration first:** thresholds fitted only on **raw pre-cap scores** — review-displayed
     scores are capped/floored; calibrating on displayed numbers would silently skew the cuts
     (P13 open item).
- **Acceptance (one line):** `test_replay_c458.py` gate GREEN with reranker-arm precision ≥
  LLM-arm and ≥0.933, full-band coverage ≤5 min, knob-OFF replay byte-identical.

### S4 — Embedding candidate shortlist: field mapping + name-concept proposals  ⟨~4–6 d, gated⟩
- **First task: restore the p22 harness.** Vendor `google_v1` `mapping.csv` (133 cols) into
  `tests/eval/fixtures/` (`.tmp` is ephemeral — this is a data-loss risk today) and rebuild the
  bake-off under `tests/eval/`. Re-run with the **hybrid arm** (report's own upgrade path :2007:
  embed-retrieve top-k dest cols + rerank order, ahead of the LLM; acceptance still through
  `_incompatible_with_column`/`taken` guards, unmatched → `unmapped_fields` D-33).
  **Gate:** auto-accept only after hybrid-arm precision ≥ 0.933; until then the shortlist only
  *orders* what heuristic/LLM decide.
- **Name-concept (issue-12 bug class):** stage i — offline drift report (embed source+dest+LLM
  names, flag cosine≥θ where ALIAS_GROUPS is silent → human adds alias; zero runtime risk, file
  artifact). Stage ii — online shortlist feeding `parse_request.py:346-382` rename **only after
  FIX-58 F1+F2(whole-word law)+F3(RED gate) have landed**; the model never renames; replay
  acceptance: shortlist must never rank `company_alias` above `company` for concept `company`,
  and the FIX-58 byte-identical-tree test keeps passing. `entity_aliases.py` stays pure.
- **Acceptance (one line):** hybrid p22 arm measured ≥0.933 before any auto-accept; drift report
  ships; online rename shortlist gated on F2/F3 merge + issue-12 fixture replay green.

### S5 — What CANNOT be model-based (deterministic-code boundary, file:line)
| Never a model | Where |
|---|---|
| §C pair laws R1/R2/R3/B1 (FIX-58 identity) | `entity_adjudication.decide_pair` (imported `resolve_entities.py:41-53`, called :687) |
| Contract-wins rename + identity targeting (F2 whole-word law) | `parse_request.py:346-382`; `entity_aliases.resolve_dest_table:230-238`, compound-token fallback :225-226 (the leak itself) |
| Destination contract law-2 scope (F1) | `dest_family.provisioned_tables:196-211` |
| Table→entity grouping ("no LLM involved" header invariant) | `entity_grouping._table_key:105`, `group_tables_into_entities:135`; dependency-tree keying `analyze_dependencies.py:62,238-242` (byte-identical-tree acceptance) |
| FS EM fit + token blocking/purging/meta-blocking + CEP | `resolve_entities._fit_match_model:492`, `_generate_candidate_pairs:1720` (§2.19: three measured results) |
| Splink default promotion | `tests/unit/test_splink_default_invariant.py` + `tests/eval/last_gate.json` (measured-gate pattern to copy) |
| Cluster repair/split laws | pending-pair invalidation (`human_nodes.py` `pending_invalidated_by_splits`), mega-cluster transitive-merge patches |
| Survivorship chain + field history (class-first composition, UUIDv7 total order) | §3.13 protocol; `unify_entity_group` ; `er_hooks.py:441-464` emit point |
| Field-taxonomy class assignment (§3.5 class 4 = evidence against match) | must stay measured features, never a name/model list |
| Negative assertions (§3.8, not yet built) | replay-on-every-run code, not a model judgment |
| Embedding-as-primary-scorer | §2.7/:4131 — scalar similarity cannot express "Model X1 vs X2" [KAR]; P22 arm B 0.814 vs 0.933 |

### S6 — Delta to true State 3 (corpus store) — schedule: **after** S1–S3 evidence, never a blocker
Already implemented (ledger skeleton, §3.15): `merge_engine_entity_map`/`merge_audit`/`extraction_state`
(`postgresql_destination.py:1273-1383` — but **in the destination schema**, the exact §3.1 D-21
defect); `er_model`, `er_field_history` (`er_hooks.py:441-464`), `er_entity_version`/`er_redirect`/
`er_idempotency` (:1602-1628); decision memory FIX-36 (opt-in, pair-keyed — §3.9 partial, D-23
keying unmet); review queue + band summary (`human_nodes.py:490-560`); the ANN slot + union
doctrine (S2 fills it).
Still missing: separate `merge_engine` DB (D-21) · UNIFY stage + union-schema builder + cross-origin
field equivalence (§3.2, "nothing in the repository does this") · UUIDv7 generator · lineage
columns · corpus-as-crosswalk + `entity_id` (§3.3) · survivorship **view** + projection step
(§3.4/D-01) · negative-assertion table (§3.8) · pin/ignore values (§3.12) · taxonomy classifier
(§3.5) · referent resolution + NIL + CSV/XLSX channel (§3.11) · decision memory re-keyed to
unified-corpus fields.
Effort: corpus store = multi-week, the report's own "largest structural addition"; S1–S5 are the
stages that pay while it is built.

## Cross-cutting risks
1. **Serving is the critical path** — both model endpoints are down today; every rerank/embed
   number in the repo was measured on a deployment the owner stood up and can break by
   redeploying without the fixed scoring config.
2. **Threshold calibration on capped scores** — band scores shown to reviewers are capped/floored;
   calibrate rerank cuts on raw pre-cap scores (P13).
3. **Shared GPU box** — LLM timeout at 180 s is the congestion scar; cap rerank concurrency and
   wall time; fail-visible → heuristic kept, never silent fallback (FIX-17/owner rule).
4. **Cache invalidation** — any model-backed matching without `model_pins` in `content_hash` +
   format-version bump lets stale-model results replay as fresh.
5. **Embedding drift** — dims guard exists in `EmbeddingClient`; dims/model bump == full cache
   wipe + re-embed, atomically.
6. **Benchmark-data fragility** — p22 truth in `.tmp`; vendor it first (S4 step 0).
7. **Generality** — every cut is a `matching:` config number derived from a labeled bake-off, no
   vendor literals anywhere (report's one absolute prohibition, :4133).

## The three decisions only the owner can make
1. **Serving & pin policy:** stand the two pooling instances back up on 10.10.9.45 with the
   fixed rerank deployment, and rule whether the pin is (model-id + dimensions) — current config
   posture — or the served vLLM revision must also land in fingerprint/profile and cache keys.
2. **D-53 authority grant:** after the c458 gate, does the reranker get dual-threshold
   **auto-decide** power over band pairs (shrinking the LLM to the residue), or is it limited to
   budget-targeting sort + evidence? Plus the `_MAX_RERANK_PAIRS`/wall-clock budget on the shared
   GPU box.
3. **Ground-truth custody & ordering:** vendor the google_v1 truth + restored p22 harness into
   `tests/eval/`, and confirm that FIX-58 F2/F3 (whole-word law + RED gate) must merge **before**
   any online embedding shortlist touches the rename path (proposals-first offline report can ship
   either way).
