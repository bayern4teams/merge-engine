# ROUND 3 REVIEWER REPORT — embeddings + reranker wave (branch fix/embeddings-wave-2026-12)

Box: /home/bayern/Projects/merge-engine, branch fix/embeddings-wave-2026-12
(created from feat/part1-fixes tip d03eae1). Wave dispatch:
`.handoff/FIXER_PROMPT_ROUND3_EMBEDDINGS.md` (S0–S6, 5 laws).
All numbers below are verbatim from the artifacts named, not re-derived.

## 1. Commits (git log --oneline origin tip d03eae1..HEAD)

    4458ada  test(r3): S0 — vendor p22 google_v1 ground truth into tests/eval
    74f2cf3  fix(r3): S1 — vector cache + model-pin-aware content hash + serving probes
    7b74408  feat(r3): S2+S3 — ANN retrieval tier + reranker Tier-1 band, knob-off byte-identical
    d19ff8e  feat(r3): S4+S5 — field-mapping shortlists (gate-payload only) + model-free boundary law doc
    324de00  docs(r3): ROUND 3 final proof lines, push-state disclosure, Q16
    <HEAD>   docs(r3): reviewer report — this file (its SHA is unquotable here:
             self-reference; read it with `git rev-parse HEAD` on this box)

    git log --merges = empty. No force-push. feat/part1-fixes untouched (never pushed/merged).
    Every commit carries a Docs: trailer.

## 2. Headline verification (verbatim artifact lines)

- Full suite at tip: `4186 passed, 29 skipped, 84 xfailed, 35 warnings in 756.03s (0:12:36)` — 0 failed.
- Knob-off byte-identity fixture (law 1): green at every stage; golden output hash
  `e635f8004e0ec3d2162175b91fce6c5392ab88b3ed9228dd4d6a1c9e584f5d2c`
  (tests/eval/test_knob_off_byte_identity.py, fixed 12-record synthetic corpus, stable across runs).
- LAW replay acceptance: `GREEN — replay acceptance met` (scripts/replay_c458_acceptance.py).
- check.py: types / arch / lint / docs all pass at tip; pre-commit hook battery
  (ruff, mypy-ratchet, arch lint, EOF, portability) passed on every commit.
- p15 F2 (no new module numerics) + p6 word-list laws: green AFTER two law-driven
  repairs (sort sentinel float("inf"); rerank modes derived from the config
  Literal via get_args — no second enumeration in code).

## 3. What each stage shipped

S0 — tests/eval/fixtures/p22_google_v1/: 133-row truth/mapping.csv (approved_truth_sha256
9aa87b66…), truth_delta/, benchmark.yaml, destination/ddl.sql (added at S4, disclosed in
fixture README; SHA256SUMS regenerated), 10/10 recorded runs verified byte-identical
(diff -rq) before vendoring.

S1 — src/mcp_server/tools/embedding_cache.py (duckdb, key sha256(fmt‖model_id‖dims‖text),
degrade-to-miss, own disable switch INDEPENDENT of the resolve-cache switch);
resolve_cache: content_hash gains model_pins, _CACHE_FORMAT_VERSION 1→2 (stale pin-less
entries cold-miss). Zero behavior change at default knobs.

S2 — ANN retrieval tier in blocking: resolve_entities.embedding_candidate_pairs (numpy
cosine, row-chunked, served through S1 vector cache), UNIONED beside trigram candidates
(never replaces; FS remains the scorer — §2.7/P22 arm-B 0.814 receipt). Knobs
matching.ann_blocking_* default OFF; similarity value is a labeled placeholder (Q15).
Matching-cache key now carries model pins (model swap ⇒ cold-miss).

S3 — reranker Tier-1 band adjudicator: _prefilter_band_with_reranker as Step 2.5 in front
of _judge_pairs_with_llm. rerank_mode default "" (off). Scores round to
evidence_decimals BEFORE any threshold comparison. auto_merge_only/auto_decide REFUSE to
run while rerank_auto_merge is unset (thresholds only from the c458 gate — D-53).
law_adverse_pairs (uncapped human/proposal decide_pair verdicts) may be ordered but NEVER
promoted/demoted (P159 law). Evidence stamp method="rerank" + model + score + threshold.
Endpoint failure ⇒ tier skipped loudly, nothing demoted, P8 heuristic kept.

S4 — src/mcp_server/tools/field_shortlists.py (clients INJECTED — FIX-17 surface never
forked) + scripts/p22_field_mapping_bakeoff.py (token/embed/hybrid arms vs 93 expected
mappings + 40 UNMAPPED counted against precision; floor 0.933 reported). map_fields
imports NEITHER module nor any client — asserted by tests/unit/test_field_shortlists.py
(import-surface test). Shortlists are gate-payload proposals ONLY.

S5 — docs/model_free_boundaries.md: the boundary table re-anchored to today's file:lines
(plan anchors corrected, e.g. decide_pair is entity_adjudication.py:714) + the six stage
laws this wave added. check.py docs green (doc-rot validates citations).

S6 — no corpus-store work (per dispatch).

## 4. Gate table — ran live vs deferred (law 4)

| gate | artifact | state |
|---|---|---|
| knob-off byte-identity | tests/eval/test_knob_off_byte_identity.py | RAN GREEN |
| ANN hermetic (planted cross-block pair, cache, outage) | tests/eval/test_ann_retrieval_tier.py | RAN GREEN |
| rerank hermetic (11 tests: modes, law-adverse, rounding, outage, caps) | tests/eval/test_rerank_tier.py | RAN GREEN |
| shortlist hermetic + import-surface (6 tests) | tests/unit/test_field_shortlists.py | RAN GREEN |
| ANN recall@budget union>=token-only (560 golden pairs) | tests/eval/test_ann_recall_gate.py | DEFERRED — :8001 down, LOUD skip |
| rerank precision >=0.933 on 339 c458 owner pairs | tests/eval/test_rerank_c458_gate.py + scripts/rerank_c458_gate.py | DEFERRED — :8002 down, LOUD skip |
| p22 hybrid arm >=0.933 precision | tests/eval/test_p22_field_shortlist_gate.py + scripts/p22_field_mapping_bakeoff.py | DEFERRED — sources on bench box + serving down, LOUD skip |
| serving acceptance probes (2026-11 numbers) | scripts/probe_embedding_serving.py, scripts/probe_reranker_acceptance.py | DEFERRED — loud nonzero while down |

Cost numbers (embeds/sec, rerank ms/pair): NOT MEASURABLE at this run time — both
endpoints down since before wave start; the harnesses print them automatically when
serving exists. Down-state exit paths were verified instead (probes exit loud).

## 5. Open items for the reviewer / owner (also in .handoff/FIX_ROUND.md)

1. PUSH PENDING — not done, cannot be done from this box right now: all DNS is dead
   (external resolvers time out; LAN resolver 10.10.9.1 refuses; no ICMP) so neither
   remote is reachable; LAN itself is fine. Integrity correction disclosed in 324de00:
   earlier "S0/S1 pushed" ledger wording was UNVERIFIED — no local origin tracking ref
   exists for this branch. On first contact run:
   `git push -u origin fix/embeddings-wave-2026-12` (plain fast-forward; nothing after
   S1 ever left this machine; no force-push, ever) and require CI + Rule checks + Docs
   checks green at the branch tip before merge deliberation (the tip is the
   "docs(r3): reviewer report" commit itself — compare `git rev-parse HEAD` on
   this box).
2. Q14 — default-flip authority: dispatch said ship auto_merge_only; wave law 1 won,
   rerank_mode ships "". Confirm the post-gate flip needs only your ratification.
3. Q15 — ann_blocking_similarity=0.80 is a placeholder, not a law; the live ANN gate
   must set it before enablement. Ratify posture or supply a number.
4. Q16 — p22 sqlite sources are bench-workspace-owned: ratify running the bake-off on
   10.10.9.41 with P22_BENCHMARK_ROOT, or vendor the DBs (size cost).
5. Identity/rename path untouched (FIX-58, round 4) — verified by the boundary doc +
   import-surface tests, not by claim.

## 6. Verifier replay recipe

    git fetch &&    git rev-parse origin/fix/embeddings-wave-2026-12   # must equal local HEAD
    # (the tip is the "docs(r3): reviewer report" commit; compare git log --oneline -1)
    git log --merges d03eae1..HEAD                                  # expect empty
    .venv/bin/python scripts/replay_c458_acceptance.py              # expect GREEN
    TMPDIR=$PWD/.tmp .venv/bin/python -m pytest -q tests/eval/test_knob_off_byte_identity.py
    TMPDIR=$PWD/.tmp .venv/bin/python -m pytest -q \
      tests/eval/test_rerank_tier.py tests/eval/test_ann_retrieval_tier.py \
      tests/unit/test_field_shortlists.py tests/unit/test_embedding_cache.py
    TMPDIR=$PWD/.tmp .venv/bin/python scripts/check.py types   # and: arch, docs, lint
    # when serving is up (10.10.9.45:8001/8002):
    .venv/bin/python scripts/probe_embedding_serving.py
    .venv/bin/python scripts/probe_reranker_acceptance.py
    .venv/bin/python scripts/rerank_c458_gate.py --json /tmp/r3_c458.json
    # on the bench box with sources mounted:
    P22_BENCHMARK_ROOT=<bench workspace> .venv/bin/python \
      scripts/p22_field_mapping_bakeoff.py --json /tmp/r3_p22.json
