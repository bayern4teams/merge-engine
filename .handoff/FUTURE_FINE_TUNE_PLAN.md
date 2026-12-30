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

## Research digest appended 2026-12-30 (deleg_852868d3, 4 analysts, 79 pages fetched)
The mixture-recipe got PUBLISHED BACKING, with numbers:
- Cross-encoder is the right seat: 1,215-run factorial study (arXiv 2607.24688) —
  cross-encoders keep a consistent advantage; generative matchers beat them only
  under distribution shift. Ditto (arXiv 2004.00584) fine-tuned PLM hit F1 96.5
  matching 789K x 412K REAL COMPANY records — the direct analog of our seat.
- Fine-tuning ONE set is measurably bad: fine-tuned matchers lose 22–61 F1 on
  cross-dataset transfer (arXiv 2310.11244); on unseen products DeepMatcher
  −16 F1, word-co-occurrence −40 F1, ALL models <0.9 F1 (WIMS2020, Peeters).
  Cure = noisy web-cluster intermediate training (Peeters DI2KG2020: >90 F1 on
  unseen WITHOUT fine-tune) + mixed-corpus pool + active learning: 500–2,000
  AL-picked pairs per new domain beat fully-supervised budgets (ALMatcher,
  Battleship). LLM-as-teacher labeling of a whole training set: ~$6–8 (arXiv
  2606.28823), students 34–459x faster than the teacher.
- Calibration is mandatory before ANY threshold: PLM matchers overconfident
  (ECE up to 0.055), temperature scaling −24% ECE (arXiv 2509.19557); Platt on
  disjoint split <2–3k pairs, isotonic above; threshold = bootstrap LOWER bound
  of precision ≥ 0.933 (our over-merge law ⇒ pessimistic bound).
- Concrete build path (license-clean): sentence-transformers CrossEncoder API +
  BAAI/bge-reranker-v2-m3 (Apache-2.0, JSONL pair fine-tune entrypoints in
  FlagEmbedding) or ms-marco-MiniLM/jina-reranker-v1 (Apache-2.0) for sub-100ms;
  Ditto serialization (COL/VAL fields, pair-TSV) + hard-negative augmentation;
  pre-fine-tune on WDC Products + ER-Magellan mix, owner labels second stage;
  serve via `vllm serve <ckpt> --runner pooling` → /v1/score + /v1/rerank =
  EXACTLY the surface our LiteLLM gateway already consumes.
- LICENSE WARNING for the current production seat: jina-reranker-v2/v3/v3.5 are
  CC-BY-NC-4.0 (non-commercial; commercial use only via Jina cloud/marketplace).
  We are self-hosting v3.5 internally today — OWNER must be aware (internal use
  may be defensible, a commercial product shipping it is not). Apache alternatives
  measured-ready: bge-reranker-v2-m3, gte-multilingual-reranker-base, jina-v1.
- Persian: RESEARCH CONFIRMS the correction — NO public benchmark tests Persian-
  script vs Latin-transliterated matching; jina-v3's tuned-language list omits
  fa entirely; ecosystem solves it as PREPROCESSING (GlobalVoice-fa transliteration
  corpus, 9.8M Finglish→Persian pairs, ALA-LC tables). Plan: half-space/ZWNJ +
  transliteration-folded name variants fed alongside originals; build our own
  Persian↔Latin gate fixture before ever claiming Persian support.
- Anti-pattern confirmed: 'profile accretion' (arXiv 2611.22485) — showing an LLM
  judge more cluster members makes it merge more similarly-named companies; our
  pair-only input + code-decides law is the right defense.
- Negative result kept honest: 'mEHR' could not be resolved to any public
  repo/model/paper; excluded.
