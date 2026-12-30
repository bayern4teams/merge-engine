# Decision-model candidate dossier — 2026-12-30 (CTO brief response)

Method: three read-only research analysts, ~60 pages fetched live (model
cards, HF API file trees, pinned commits, actual training code in the
DeeAxe pipeline repo). NO downloads, NO production contact. All facts
below carry their source URL. Eval host laws per FIX_ROUND 2026-12-30
ratifications (.47: delete nothing, llama-qwen untouched, owner-approved
steps, /opt/er-inference structure).

## Headline findings

1. **All three collections train on `name | address` ONLY.** AMC2026 (the
   task behind both OpenX and DeeAxe) has NO website/industry/free-text
   field at all; Medallion's cards serialize `"name | address"` per side.
   The CTO's §6D (pair serialization) is therefore the decisive ablation
   axis, not model choice: zero-shot runs MUST feed the trained
   serialization; richer serialization is a fine-tune question.
2. **DeeAxe is the only candidate with fully public training code**
   (hard-negative strata rules, mined-error OOF protocol, exact
   hyperparameters, pinned HF revision + SHA256 verify-on-download).
   kD–kG are precision specialists built exactly for our failure class
   (near-identical distinct companies).
3. **Medallion ce2 is the license-clean strong candidate**: Apache-2.0
   bge-reranker-v2-m3 (568M) retrained on its own hard negatives,
   fully self-contained 4 files, single-logit head. Solves the
   CC-BY-NC-4.0 exposure of the current jina-reranker-v3.5 in one move.
4. **The Medallion XGBoost/sibcal stack is NOT pair-compatible** — every
   tabular component consumes sibling-candidate list features
   (rank/gap/margin, `*_s` summaries); sibcal6.json takes 27 undocumented
   inputs. Verdict: DO NOT port it. Our calibration = our own
   Platt/temperature + bootstrap threshold on gate folds (literature:
   EM models only mildly overconfident; cheap post-hoc calibration
   suffices — arXiv 2509.19557, ICML'21 Calibrate-Before-Use).
5. **OpenX is a recipe, not a scorer**: weights-only repo, no public
   metrics, unpublished code/normalizer (weights useless without it),
   96-token keys-only training, and its `sfadapt` variants were adapted
   on synthetic pairs from TEST-SET inputs (transductive — disqualifying
   as certifiable evidence for any eval built from AMC inputs).
   Harvest methodology; skip as gate candidate.
6. **Qwen3-Reranker-4B judge is NOT a scalar head**: ChatML yes/no
   softmax P('yes') — feasible as an escalation tier (one forward pass,
   bf16 ~9-10 GiB / fp8 ~4.5 GiB co-resident with jina) but score
   distribution differs and quantization shifts it — gate must re-derive
   any judge threshold in the serving precision.

## Zero-shot evaluation order (phases 1–6, on .47, additive-only)

| # | checkpoint | repo @ pin | size | license | head | why |
|---|---|---|---|---|---|---|
| 1 | DeeAxe kD | DeeAxe/business-entity-matching-encoders @ 9b04e5a37a28c9d73cd3dfa9953a399b8e18a81e | 1.11 GB | MIT | e5-base 278M, 1-logit BCE, 128 tok | hard-neg continuation of kA |
| 2 | DeeAxe kG | same pin | 1.11 GB | MIT | " | mined-error of kB |
| 3 | DeeAxe kE / kF | same pin | 1.11 GB ea | MIT | " | other precision specialists |
| 4 | Medallion ce2 | AmritJain/Medallion @ a999519b01e608288f5dd30d8ff63f912d68a4cc | 2.29 GB | **Apache-2.0** | bge-v2-m3 568M 1-logit, 8192 tok (use 512) | hard-neg bge; license-clean seat candidate |
| 5 | Medallion mmBERT seed0/1 | same | 1.26 GB ea | MIT | ModernBERT 307M 1-logit | cheap ensemble members |
| 6 | DeeAxe e5_cont1300k | 9b04e5a | 471 MB | MIT | e5-small 118M | cheapest; co-residency floor |
| 7 | Medallion ce1 | a999519 | 2.29 GB | Apache-2.0 | " | ablation: does ce2's hard-neg pass help? (CTO §5) |
| 8 | DeeAxe kA/kB/kC | 9b04e5a | 1.11 GB ea | MIT | " | seed baselines |
| 9 | Medallion judge r3 | a999519 | 0.13 GB + Qwen3-4B base | Apache-2.0 | yes/no softmax | escalation tier only |
| — | OpenX v7k/v7j/sfadapt | f848ffcf | 1.11 GB ea | MIT | mDeBERTa 1-logit, 96 tok keys | SKIP for gate (no code/metrics, test-set-adjacent weights); record recipe |

Loading contracts verified: DeeAxe = state_dict over pinned e5 base
(e5-base @ d128750597153bb5987e10b1c3493a34e5a4502a), tokenizer pair
`{name} | {address or -}`, NO query/passage prefixes at CE stage, max 128;
Medallion ce2 = fully self-contained (config+weights+fast tokenizer).
Verify SHA256 against the repo SHA256SUMS at download; store provenance
rows into `.47`'s existing docs/MODEL_PROVENANCE.md convention.

## Serving math on .47 (measured: 6.5 GiB of 24 GiB used today)

ce2 bf16 ≈ 1.1 GiB weights + 1.5–2.5 GiB working set → fits trivially.
mmBERT pair +1.2 GiB fp16. DeeAxe any member ≈ 1.06 GiB fp16. All fits
co-resident with er-embed/er-rerank; judge tier fits bf16 but reserve
fp8 + re-gated threshold if chosen. Band-limited scoring (DeeAxe
ce_score --band pattern) keeps 4090 occupancy bounded.

## What we must build ourselves regardless of choice

- Pair-only calibration layer (Platt/temperature on a disjoint split,
  threshold = bootstrap lower bound of precision ≥ 0.933) — no candidate
  ships calibration; none may ship a threshold chosen by its author.
- Serialization ablation: trained-format (name|address) vs richer
  (name|country|website|industry) — richer format is OUT of
  distribution for every published checkpoint; expect degradation
  zero-shot; the real fix is their published continuation recipe
  (1 epoch, lr 1e-5, --init) on OUR serialization once we hold labels
  (UI-toggle labeling faucet feeds this; DeeAxe hard_mix.py strata
  re-tuned to our fields, e.g. same-website-different-name negatives).
- Combined-system accounting per CTO §4: candidate may only ADD matches
  beyond jina's accepted set; never disturb them.
