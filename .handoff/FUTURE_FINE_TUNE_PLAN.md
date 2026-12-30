# Future track — fine-tuned company-match scorer (DO NOT FORGET)

Status: PARKED IDEA, owner-directed 2026-12-30 ("write down this idea, we must
not forget it at all; I will tell you what I want to do later"). No schedule,
no budget, no export approved yet. This file is the memory; any future model
discussion must start here.

## The seat this idea targets
One swappable model seat in the ER pipeline: pair-level same/different scoring
inside the gray confidence band. Laws that never change: code decides, models
propose; hard precision floor (over-merge worse than split); thresholds only
ever gate-derived; every candidate re-runs the 339-pair gate
(`tests/eval/fixtures/replay_c458.json`: 301 separate / 23 human / 15 merge).

## Baselines to beat (measured, 2026-12-28/30)
- Production holder: `pagani/jina-reranker-v3.5` @ 0.77 → precision 1.0 /
  recall 0.2 on the gate, ~21 ms/pair, 0 failures
  (`tests/eval/rerank_c458_last_gate.json`, `wave_c_gateway_2026-12-28.json`).
- Eliminated: `pagani/vela3-lite` `/v1/systemone` — precision 0.0536,
  anti-monotone with margin, templated `same_p=0.8568` across distinct pairs.
- Win condition for any fine-tune: materially lift recall at precision ≥ 0.933
  on the same gate; comparable or better latency (online ≤100 ms/pair).

## The idea (agreed shape, pending owner go)
Fine-tune a SMALL cross-encoder (≤2B) for the pair-scoring seat.
NOT a chat-LLM fine-tune (that is vela3's failure class with a budget).

Training-data law we already agreed: fine-tune on a MIXTURE, never one set:
- WDC-style company registries, abt_buy, amazon_google (bench box, public):
  `/home/benchmark/data/public/` + answer keys `/home/benchmark/suites/merge-engine/`
- diffbot / linkedin / zoominfo pairs from our own benchmark pipeline
- owner-labeled pairs (currently 339 gate + ~216 p22 hard pairs — NOT enough
  alone; pipeline must first grow a mixed labeled corpus to 10k–50k pairs)
- STRICT rule: gate set never enters training data (leakage = fake precision);
  one benchmark held out entirely as cross-domain evaluation.

## Data-export status (owner decisions, 2026-12-30)
- NOW: serve-only. Told infra: "we don't have pre-labeled data to give now".
- Labeled pair tables (gate 339 / eval ~3k / fine-tune corpus 10k–50k) exist
  ONLY here: `tests/eval/fixtures/` (repo) + bench box `data/` & `suites/`.
- Future export levels (eval-only vs fine-tune corpus) are an OWNER decision,
  deferred. Revisit when (a) infra shows a promising zero-shot candidate that
  still misses the bar, or (b) a fine-tune is proposed with compute + timeline.

## Persian / multilingual — corrected finding (2026-12-30)
Verified: our ER data is 100% English/Latin (0 Persian chars in gate fixture
and in 160 sampled bench files). "Good at Persian" is NOT a current model
requirement — it was my ungrounded inference, corrected in the infra message.
If/when Persian client DBs arrive, the agreed direction is: normalization +
transliteration expansion in the PREPROCESSING layer (our existing normalizer
+ libpostal at 10.10.9.41:6901), plus multilingual model family as a
nice-to-have. Revisit this file's assumptions at that time.

## Open items the owner will decide later
1. Export level when export becomes relevant (eval-only / corpus / none).
2. Whether infra or we run the fine-tune (their GPUs, our corpora + gate).
3. Trigger point: after zero-shot serve-only round, or independent of it.
4. Which mixture weights (public vs owner pairs) — needs the R2 research
   digest (deleg_852868d3) as input.
