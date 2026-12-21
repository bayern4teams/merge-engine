# FIXER WAVE — ROUND 3: EMBEDDINGS + RERANKER AS THE MAIN SEMANTIC LAYER (S1–S4)

Branch: create `fix/embeddings-wave-2026-12` from current `feat/part1-fixes` tip. Push-only; NEVER merge or push `feat/part1-fixes`; verifier (bench agent) independently replays before merge. Full suite must stay green at every pushed commit; CI + Docs + Rule checks green at the tip; every commit carries its Docs: trailer; `Docs:`-less commits disclosed in `.handoff/FIX_ROUND.md` (law 2).

## READ FIRST (all committed on this branch — the stage details live here, this prompt is only the order of battle)
- `.handoff/arch_emb/plan.md` — the S1–S6 plan: file:line anchors, cache design, S3 mode semantics, thresholds, effort/risk table, S5 boundary list (S5 work = vendoring ITS content into docs/ as law).
- `.handoff/emb_research/report.md` — prior integration study; §2.7/P22 evidence banning embeddings-as-primary-scorer; §6 not-recommended list.
- `.handoff/fix58_forensic/report.md` — why identity path is OFF-LIMITS this wave (law 2) and what round 4 will change there.
- `docs/inference_report_reranker_2026-11-24.md` — FORMAL serving acceptance: model ids (`qwen3-embedding-4b` 2560-dim, rerank model per report), latency/±drift numbers S1 probes must reproduce, endpoint layout :8001/:8002.
- Anchors: `src/llm/embedding_client.py` (protected surface); `Embedding`/`RerankerConfig` in `config/config.yaml` + `src/config_loader.py` (dead knobs to activate); `src/orchestrator/resolve_cache.py` (duckdb cache pattern to mirror; `content_hash`/`_CACHE_FORMAT_VERSION` to extend); `src/orchestrator/nodes/resolve_entities.py:1069-1099` trigram pass + `:1720` union point (ANN template) + `:3987` `_judge_pairs_with_llm` (S3 front site); `tests/eval/golden.py` + `tests/eval/test_matcher_recall.py` (`EXPECTED_GOLDEN_PAIRS = 560`, A/B gate shape to imitate for S2); `tests/eval/test_replay_c458.py` (339 owner verdict pairs + 15 mechanisms — the S3 gate fixture); p22 truth labels currently at `.tmp/benchmark_runs/google_v1/` (S0 vendors them — check `.tmp` FIRST before anything else touches it).
- Wave laws you already follow (C5 annotations, Docs trailers, mypy ratchet, no-threshold-lowering, arch lint) apply unchanged; this prompt adds only the 5 laws above.

## Non-negotiable laws for this wave
1. **Knob-off byte-identical**: every S2/S3/S4 feature ships behind a config knob whose DEFAULT keeps current behavior byte-identical (prove with a fixture comparing old vs new outputs at default). Owner ratifies any default flip; until then the pipeline behaves exactly as today.
2. **Identity stays code.** Do NOT touch the concept-rename/contract-wins path (`entity_aliases.py`, `parse_request` identity resolution) — FIX-58 (F1–F3, see `.handoff/fix58_forensic/report.md`) lands in ROUND 4; the rename-path embedding shortlist is explicitly OUT of this wave. Embeddings may PROPOSE candidates only, never decide.
3. **No silent model fallback.** Endpoint down ⇒ typed, loud failure path exactly as the LLM path does today; never a degraded-quiet mode.
4. **Benchmark gates are real and green in CI/suite before any default flip**; a gate you cannot run (endpoints currently down on 10.10.9.45:8001/8002 — owner has the infra team bringing them up) ships as a skipped-with-reason test that LOUDLY fails-open-to-review, plus a `scripts/` harness the owner/verifier can run the moment serving is back. Record which gates ran live vs deferred.
5. Owner's PONYTAIL_DEBT: `src/llm/embedding_client.py` is protected FIX-17 surface — wire it, never decorate or fork a second client.

## Work order
**S0 — ground-truth custody (first commit):** vendor the p22/google_v1 truth labels from `.tmp/benchmark_runs/google_v1/` into `tests/eval/` (they are about to be lost), with provenance README. Harness rebuild comes in S4.

**S1 — serving, pinning, vector cache:** duckdb embedding cache mirroring `resolve_cache.py` (keys include text-hash + model pin); add `model_pins` (model-id + dims + served vLLM revision from /v1/models metadata when reachable) to `resolve_cache.content_hash` and bump `_CACHE_FORMAT_VERSION`; read the existing Embedding/RerankerConfig sections (currently dead knobs); embed/rerank probe scripts under `scripts/` reproducing the 2026-11-25 acceptance numbers (top-1 0.92–0.93, ±0.0014, 19–46ms) once serving is up. Zero pipeline behavior change.

**S2 — ANN retrieval tier in blocking:** `embedding_candidate_pairs` unioned beside the trigram pass (template: `resolve_entities.py:1069-1099` + `_generate_candidate_pairs:1720` union); FS remains the scorer. Benchmark: recall@budget curve on the 560 golden pairs + planted-pair attack tests must show union ≥ token-only. Gate runs when serving is up; knob default off.

**S3 — reranker Tier-1 band adjudicator:** front `_judge_pairs_with_llm` (`resolve_entities.py:3987`) with the reranker; scores rounded to `evidence_decimals` before ANY threshold; calibration on RAW pre-cap scores (displayed scores are capped/floored — never calibrate on them). Modes behind config: `sort_only` | `auto_merge_only` (merge at high threshold, never auto-split) | `auto_decide` (dual threshold). **Ship default mode = `auto_merge_only`** (owner asymmetric-risk doctrine: over-merge worse than split) with the merge threshold set only after the c458 gate; benchmark gate: reranker precision on the 339 owner pairs ≥ LLM arm AND ≥0.933, full 70,542-pair band ≤5 min wall; middle band stays human/System-2. Evidence stamp per rerank decision (model pin + score + threshold) into the existing evidence trail.

**S4 — embedding shortlists for FIELD MAPPING only (proposals):** restore the p22 bake-off harness in `tests/eval/` using the S0-vended truth; hybrid arm (embed-retrieve + rerank-rerank + current Valentine/LLM) must reach ≥0.933 precision before any auto-accept default; until then shortlists are ranked suggestions in gate payload only. Rename-path shortlist = round 4 (behind F2).

**S5 — model-free boundary doc:** append the S5 list from `.handoff/arch_emb/plan.md` (decide_pair laws, identity/rename laws, dependency tree, FS/blocking internals, guard & split laws, survivorship, negative assertions, embeddings-as-primary-scorer banned by P22 0.814 evidence) to `docs/` as law, with file:lines.

**S6 — NO corpus-store work.** State-3 migration is not in this wave.

## Definition of done (verifier will replay independently — claim nothing you cannot show)
- Full suite green, knob-off byte-identical fixtures green, S0 vendored, CI/Docs/Rule green at tip.
- Each S2/S3/S4: RED-before/GREEN-after evidence, live-gate vs deferred-gate table, cost numbers (embeds/sec, rerank ms/pair) from whatever serving state existed at run time.
- `.handoff/FIX_ROUND.md` updated: per item commits, gates run/deferred, CONSOLIDATED QUESTIONS (anything owner-blocked; do not guess owner defaults beyond what this prompt fixes).
