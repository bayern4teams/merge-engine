# ROUND 4 REVIEWER REPORT — identity, scope-modes, ER-service-as-product, gateway gates
(branch fix/round4-2026-12)

Box: /home/bayern/Projects/merge-engine, branch fix/round4-2026-12 created from
`feat/part1-fixes` tip. Wave dispatch: `.handoff/FIXER_PROMPT_ROUND4.md`
(waves A→B→C, full autonomy, CONSOLIDATED QUESTIONS instead of guessing).
All numbers below are verbatim from the named artifacts — never re-derived
(reporting law). No secrets appear anywhere in this file; env-var NAMES only.

## 1. Commits (oldest first; `git log --oneline <base>..HEAD`)

    032bd51  fix(FIX-58): identity hijack closed at all three links (issue #12)
    54bb477  feat(FIX-57): scope modes end-to-end + O-4 surface parity (issue #11)
    4ffbaab  feat(FIX-57): UI scope-mode picker — payload IS the wire contract (O-4)
    3c1c16a  feat(ER/B1): PATCH Idempotency-Key — replay, typed 409, per-entity keys
    92589d2  feat(ER/B2+B3+B5): selector, per-registration limits, review tickets + runbook
    ce81b81  style(docs): ruff-format canonicalization of fenced python in four existing docs
    5b14262  feat(er): B4 handed-over DB mappings + live-tier order-independence (D-7)
    c55c08f  feat(er): B6 setup/admin surface — REST+MCP+UI one contract, guard+secrecy laws (O-4)
    efa14f6  feat(wave-C): C0 repoint embeddings/reranker to gateway; gates fixed dead-to-live + measured artifacts
    85cd5b9  feat(B7,B8): measured ER image + boot smoke fix; B8 live staging tier
    1c696e3  test(live-harness): wipe EVERY base table in the session sandbox, not
             a hardcoded pair
    <HEAD>   docs(r4): reviewer report — this file (its SHA is unquotable here:
             self-reference; read it with `git rev-parse HEAD` on this box)

    git log --merges = empty. No force-push. `main` and `feat/part1-fixes`
    never pushed/merged by this wave — owner alone merges.
    Every commit carries a Docs: trailer.

    Disclosure (history hygiene): 85cd5b9 + 1c696e3 shipped as 23041aa +
    830cbb8 during the night; both pairs were rebuilt PRE-PUSH
    with Docs: trailers added (allowed: never-published commits). The
    rebuilt trees are byte-identical to the gated ones (`git diff` = 0 lines,
    checked). The nightly ledger/gate logs quote the pre-rebuild SHAs.

## 2. Headline verification (verbatim gate lines)

- Final exact-tree full suite at the pushed tree (`MERGE_ENGINE_LIVE_DB=1`,
  TMPDIR=/tmp, `-p no:randomly`, tests/unit tests/integration tests/part1
  tests/eval):
      1 failed, 4327 passed, 9 skipped, 84 xfailed, 43 warnings in 458.45s (0:07:38)
  The single failure is the disclosed, owner-owned Q17 item:
      FAILED tests/part1/test_p21_live.py::test_g1_batch_load_keeps_enriched_value
  Loud RED by design (see §6), NOT skipped, NOT xfail-marked.
- Same run: `All 1 check(s) passed.` (docs), `All 1 check(s) passed.` (arch),
  `1057 files already formatted`, `All checks passed!` (ruff),
  `All 1 check(s) passed.` (types). Pre-commit battery green on every commit.
- Gate-evidence correction (disclosed, earlier waves): `.env` never contained
  `MERGE_ENGINE_LIVE_DB`, so A2/B1-era "full" gates silently SKIPPED the live
  tier. From the B-batch gate on, every gate command exports it; skip counts
  in this file's numbers reflect that.

## 3. Wave A — identity + scope modes

- FIX-58 (032bd51): three-link hijack chain closed in dest_family.py /
  entity_aliases.py / parse_request.py; acceptance test
  tests/part1/test_fix58_identity_hijack.py; suite 4196 passed / 0 failed.
- FIX-57 (54bb477 + 4ffbaab): scope modes `named|full|tables` per the
  ratified design (.handoff/DESIGN_scope_modes_FIX57.md, ruling O-5). One
  shared wire contract src/orchestrator/scope_modes.py used by REST, MCP and
  UI (O-4 parity: a body that fails on one surface fails identically on the
  others; tests/unit/test_fix57_surface_parity.py matrix). REST sends
  subject+merge_target together ⇒ typed 422 (no silent precedence).
  UI picker sends merge_target, never legacy subject beside it.
  Destination lineage pass-2 fires ONLY when state["merge_target"] is
  present — legacy/no-contract runs stay byte-identical (g1 regression
  taught this the hard way; law 7 loud).

## 4. Wave B — ER service as product (v13)

- B1 (3c1c16a): PATCH `Idempotency-Key` — same-key+same-body replays stored
  result; same-key+different-body → typed 409 IDEMPOTENCY_PAYLOAD_MISMATCH;
  ledger key `patch:<type>:<id>:<key>`; absent header = v1.2 byte-identical.
- B2 (92589d2): non-enrichment `client_kind` gets `review_ticket` on
  AMBIGUOUS (real er_review rows, distinct tickets per ask); enrichment
  default payload byte-identical, no ticket field; PENDING_REVIEW stays dead.
- B3 (92589d2 + c55c08f): optional `X-Registration` selector; absent header =
  config destination + global key, byte-identical; selector NEVER falls back
  to the global key. Connection params stored as ENV-VAR NAMES only; per-DB
  key stored as SHA-256 digest; clear key returned exactly once (activate/
  rotate response). Registration store + registry live only in the central
  owned schema (D-11).
- B4 (5b14262): one Mapping shape + three loaders (conformance report /
  setup-UI upload / DBIG ask-A1 edges) in src/orchestrator/er_mappings.py.
  DBIG rows are LEADS — only live read-only verification (schema-scoped
  information_schema + data probes, COUNT(DISTINCT id) <> COUNT(*) duplicate
  check) flips trusted=true; activation writes the post-verification doc.
  Nothing half-verified is stored trusted (D-7).
- B5 (92589d2): per-registration limits — rate/concurrency default OFF
  (baseline byte-identical), item clamp 64 KB, timeout 10 s, typed 429 +
  Retry-After.
- B6 (c55c08f): one shared admin validator src/orchestrator/er_admin_contract.py
  behind REST admin routes, four MCP mirror tools (er_register_db,
  er_list_dbs, er_db_admin, er_conformance_test) and the UI panel (O-4).
  Admin = service-admin key only; X-Registration on admin routes refused;
  api_key_sha256 never in any response. Fixed a real route-side conformance
  bug (schema-qualified vs bare table names compared in different spaces).
- B7 (85cd5b9 + runbook): docs/ER_SERVICE_RUNBOOK.md (full deploy contract) +
  Dockerfile.er. MEASURED: 199,176,090 B uncompressed, 198,048,396 B gz.
  Boot smoke found a REAL bug: uvicorn bound the container's own loopback →
  published ports hang; fixed via ENV MERGE_ENGINE_HOST=0.0.0.0 in the image
  and documented. /v1/health auth gate live: 401 / 401 / 500-fail-closed.
  DEPLOY on 10.10.9.42: BLOCKED honestly — SSH `template@10.10.9.42`
  Permission denied (publickey,password) for this box. Not bypassed.
- B8 (85cd5b9 + 1c696e3): live staging tier tests/part1/test_b8_staging.py —
  synthetic handed-over stores in the session sandbox; conforming store
  serves end-to-end (CREATED→MATCHED); three deliberately-broken stores each
  break a DIFFERENT gate: absent unified table (conformance refusal,
  disabled, NO key), duplicate ids (D-7 mapping stays trusted=False with
  loud notes), wrong password (typed connect refusal, NO key). Perf
  verbatim in tests/part1/b8_staging_measured.json:
  p50 408.64 / p95 506.76 / p99 558.28 / max 588.66 ms over 200 sequential
  resolves; RSS 202,740 → 202,964 KB (flat, no leak); rows_after 200
  SQL-truth. The 1M-row rebuild belongs on the bench box — SSH there is also
  denied; recorded as owner-follow-up, NOT faked.

## 5. Wave C — gateway gates (consume 10.10.9.28:4000, never operate it)

- C0 repoint (efa14f6): embedding → `pagani/jina-embeddings-v5-text-small`
  (1024d), reranker → `pagani/jina-reranker-v3.5`, keys `${GATEWAY_API_KEY}`.
  `ann_blocking_enabled` stays false, `rerank_mode` stays "" (D-53): the
  arms are pinned by measurement, the knobs stay OFF per law.
- ANN gate (real 1500-row bench golden staff set, not vendored):
  per-arm sweep — winner union@25% 0.960–0.985, union@50% 0.99–0.995 vs
  token-only 0.855/0.94/1.0, leanest added-pair count. Truth lives in
  tests/eval/wave_c_gateway_2026-12-28.json (verbatim artifact).
- Rerank gate on the 339 owner pairs: 339/339 scored, 0 failures; lowest
  floor-meeting threshold 0.77 → precision 1.0, recall 0.2 (receipt:
  tests/eval/rerank_c458_last_gate.json).
- vela3-lite `/v1/systemone` arm: adjudicated all 339 pairs — precision
  0.0536 @ margin 0 down to ~0.04 @ 0.3 vs 0.044 all-merge base rate →
  ELIMINATED for the gray band (curve in the artifact).
- Gate machinery was dead on first-ever live run (pre-existing, fixed
  STRICTER, logic untouched): vacuous bare-vs-composite id scheme; len() on
  an int cap; rerank harness tuple-unpack + retired endpoint (now
  config-derived by construction).
- p22-on-bench half: BLOCKED honestly — SSH to 10.10.9.41 denied for this
  box; bench-local p22 gate stays green meanwhile.

## 6. CONSOLIDATED QUESTIONS / owner decisions (nothing guessed around)

- Q17 (LOUD-RED g1, blocks a literally-green suite): P21 acceptance 5 /
  D-46. Failure-time DB dump proves unify/history elects the source value
  (`US`, rule=priority, enrichment origin -1) but the loader's profile-driven
  per-column overwrite preserves the existing DB value (`DE`) for columns
  absent from a destination profile; g1 declares NO profile. Proven red at
  032bd51, 54bb477, 3c1c16a and every gate since — predates this wave's
  code. Options: (a) g1 destination declares country: overwrite; (b)
  no-profile default = overwrite for non-ER writes; (c) retire g1's
  overwrite half. Not chosen here: load semantics are beyond any item.
- Q18 (deploy access): B7 deploy + 1M-row staging benchmark + p22-on-bench
  all need SSH this box does not have (10.10.9.42 and 10.10.9.41 publickey
  denied). Owner: grant access or run the runbook §2/§8 checklist once.
- Q19 (owner data call): 32 GB `.tmp/benchmark_runs` stage-1 APP outputs
  (Dec 10-11) retained; /home sat at 99% and one preflight unit test flakes
  whenever free space drops below its 512 MB probe. Regenerable caches were
  cleared; benchmark_runs were NOT deleted pending owner decision.
- Disclosed process corrections (not owner actions, audit trail): the
  MERGE_ENGINE_LIVE_DB skip discovery (§2); two Docs:-trailer-less nightly
  commits rebuilt pre-push (§1); B8's enrichment rows exposing the harness
  wipe's hardcoded table list — widened, stricter (commit 1c696e3).

## 7. Replay recipe (verifier)

    git clone … && git checkout fix/round4-2026-12
    set -a && . ./.env && set +a          # [REDACTED] keys already in .env
    export MERGE_ENGINE_LIVE_DB=1 TMPDIR=/tmp
    .venv/bin/python -m pytest -q -p no:randomly tests/unit tests/integration tests/part1 tests/eval
    # expect: only tests/part1/test_p21_live.py::test_g1_batch_load_keeps_enriched_value RED (Q17)
    .venv/bin/python scripts/check.py docs && .venv/bin/python scripts/check.py arch \
      && .venv/bin/python scripts/check.py types && .venv/bin/python -m ruff check .
    # Wave C receipts (read-only re-check, gateway must be up):
    #   tests/eval/wave_c_gateway_2026-12-28.json   — four-arm ANN + vela3 + rerank curves
    #   tests/eval/ann_last_gate.json, tests/eval/rerank_c458_last_gate.json — last gate receipts
    #   tests/part1/b8_staging_measured.json        — p95 + RSS verbatim

## 8. What is NOT claimed

No merge into feat/part1-fixes/main (owner's call). No 'deployed' claim for
B7 (built + measured + smoke-proven; deploy blocked, §6). No 1M-row staging
claim (200-op verbatim curve shipped instead, §4-B8). No gray-band reranker
ENABLED anywhere (mode stays "", threshold pinned for when it is). No bench
DB writes (consent guard honored).
