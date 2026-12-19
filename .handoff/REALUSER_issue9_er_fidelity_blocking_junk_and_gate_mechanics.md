# REALUSER issue #9 — ER algorithm fidelity audit vs the literature: engine REAL, four doc/code lies, blocking junk has a named culprit (2026-12-19; 3 agents + independent numeric probes; transcripts deleg_82f3a748)

## Verdict headline
The Fellegi-Sunter/EM core is the REAL published algorithm, not a test-passing shadow. Sub-verdicts (file:line + synthetic-data probes in transcripts):
- m-prob EM: REAL (true E-step/M-step soft counts, Dirichlet MAP prior 20; probe recovered true m=0.92/u=0.03/rate=0.10 from noise) — fellegi_sunter.py:524-623.
- u + P13 sampled-u: REAL/principled (3000 uniform UNBLOCKED pairs, seeded, prior re-expressed as EM_mass/C(n,2)) — matches doc §7 design.
- LLR weights: REAL — log2(m/u) and disagree form verified to 1e-9 by independent probe.
- EM convergence: SIMPLIFIED — fixed 8 iterations, NO convergence check/monotonicity guard (probe: converges by iter ~4 so usually ample; unmonitored budget).
- Calibration: NOT CALIBRATED (documented deferral P13/§2.17); squash _sigmoid_bits is monotone inverse-logit; post-hoc 0.93 caps (:2234,:1948/1969/1978/1989) are NON-monotone rule overrides layered on the model.
- Tests: SIMPLIFIED — properties/regression/snapshots only; NOTHING pins estimate_model to a hand-computed FS posterior (gap; probes filled it ad hoc — belongs in repo tests).

## Four doc/code contradictions found (reviewer-grade honesty findings)
1. ADR-0014 'costed blocking before execution': MISSING in builtin path; splink_matcher.py:274 COMMENT CLAIMS a call site that does not exist (grep: single comment mention). Comment lies.
2. `_MIN_COHESION=0.90` cohesion cut: DEAD in live path — _split_component passes min_cohesion=0 (:3755); rebuild_band_clusters ignores its param; docstring :1139 'same cohesion cut' FALSE. Real protection = WNP prune + triangle support.
3. Identifier-conflict split repair: implemented but fired 0 times all run; '8 split on structure' = triangle-support, not the documented mechanism.
4. Han & Liu purging present as auto-predicate variant only; tunable max-block-size/max-token-length deliberately absent (tests ban magic constants) — leaves NO trim escape hatch (see junk).

## Today's 57k borderline junk: named culprit, measured fix
Blocking=auto tokenizes EVERY payload value including PROVENANCE METADATA: created_at '2026-06-15 04:58:46' -> tokens 2026/06/15 each blocking ALL 20,093 technographic records; confidence digits likewise; location filler 'in/country/true/of/america/the/north/state' 3.3-3.5k each. WNP/ARCS IS real and ran (6,124,721 edges pruned, 85% cut) but its local-mean + either-end + tie-at-mean rules structurally spare hub junk when giant metadata blocks exist. MEASURED on today's spool: block-size trim cap 20 would have eliminated 94.9% of technographic + 42.7% of location junk = 87.0% of the 56,716. Two fixes (principled, no magic number needed): (a) EXCLUDE provenance/metadata-typed values (created_at, confidence, ids already?) from _token_keys — general, source-agnostic; (b) adaptive trim cap (needs escape from the no-constants test rule — owner decision).
- Location junk is DIFFERENT disease: 92% of its band pairs score >=0.85 (near-miss addresses) — trim won't help; calibration/band side does.
- LLM budget reality: 47,994 of tech's 48,194 band pairs NEVER saw the LLM (cap 200/entity).

## The matches gate (live analysis of wf_c45822d1) — what the owner faces
Shows 339 of 70,542 band pairs (50/entity cap; tech 50/48,111). Displayed confidence = PROB units but QUANTIZED to plateaus (36/50 company = 0.93 fuzzy-name cap; 50/50 tech = 0.947; 26/26 investor = 0.726): the score CANNOT rank pairs inside a plateau; it only marks 'uncertain'. No algorithm reason, no llm_probability in payload (confirms P2.5). Unacted pairs = kept APART (correct over-merge-safe default; 'unintended merge not recoverable'). Worst-case over-split cost <=39k dup rows (tech star-shaped <=20k), near-zero if band honestly uncertain. Decision memory: REAL code (sha256 question incl full record content; changed attrs re-ask), but OFF by default and unset in this server env -> THIS run's 339 decisions will NOT persist. Set MERGE_ENGINE_DECISION_MEMORY before next run start.
Owner gate law applied: ignore scores, judge values; 'Directorate of Defense <sub-unit>' suffix-siblings = keep separate (exactly what the 0.93 cap exists for); merge only with discriminating identifier (website/companyid/address+name); name-overlap alone disqualifies; the real over-merge risk = the 26 low-confidence ALREADY-MERGED clusters (280-record DISH franchise cluster) surfaced in payload, not the pending band.

## Fixer priority update (into P-list)
P1.5 (new, cheap, general): strip provenance/metadata values from blocking token keys (kills most technographic-class hub junk, source-agnostic per D-6).
P2.5 unchanged + add: display llm_probability+reason AT the gate.
NEW honesty items for fixer: delete-or-implement ADR-0014 costed-blocking comment; fix/remove dead _MIN_COHESION + lying docstring; add hand-computed FS posterior golden test (probe scripts exist in ~/.hermes/cache/scratch/fs_probe*.py — port into tests).
OPERATIONAL: MERGE_ENGINE_DECISION_MEMORY set for next runs; install pandas in venv (spool speedup); trigram ON decision stands.
