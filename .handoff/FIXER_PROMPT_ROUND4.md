# FIXER WAVE — ROUND 4: ENGINE CORRECTNESS + ER-SERVICE AS A PRODUCT (single verified wave)

Branch: `fix/round4-2026-12` from `feat/part1-fixes` tip. Push-only; NEVER push/merge `feat/part1-fixes`. Full suite green at every pushed commit; CI+Docs+Rule green at tip; Docs: trailer per commit (law-2 disclosures in `.handoff/FIX_ROUND.md`). Verifier replays independently before merge; owner-GO before merge.

## READ FIRST (all on-branch; this prompt is the order of battle, details live there)
- `.handoff/fix58_forensic/report.md` — PROVEN root cause + fix work-order F1/F2/F3 + regression fixture spec (identity hijack `company`→`company_alias`).
- `.handoff/DESIGN_scope_modes_FIX57.md` — ratified three-mode scope design (O-1..O-5; O-5 Option Y supersedes O-1).
- `.handoff/er_service/status.md` — full ER-service readiness audit (endpoint-by-endpoint, file:lines, blockers).
- `.handoff/FIX_MASTER_LEDGER.md` — ALL owner rulings (search "ER-SERVICE", "OWNER RATIFICATIONS", "3a/3b/3c" sections). Rulings are law; where this prompt summarizes them, the ledger is authoritative.
- `docs/er_contract_v13.md` (rev. c) — the enrich-team contract, incl. §4.6 Idempotency-Key and D-49 load-pause semantics.
- `.handoff/dbig_integration/audit_report.md` — DBIG exposed surface (what we may integrate against today).
- `.handoff/arch_emb/plan.md` + `docs/model_free_boundaries.md` — model boundary laws from round 3 (still binding: identity/laws NEVER model-based).

## LAWS (unchanged from prior waves, binding)
No threshold lowering; no diffbot literals (generality D-6); no silent model/LLM fallback; knobs default-off with byte-identity fixtures where applicable; deterministic identity; C5 annotations; arch lint; mypy ratchet; requirements↔pyproject sync; secrets never in tracked files.

## WAVE A — engine correctness (fix exactly as forensics specify; every item RED-before → GREEN-after)
A1. **FIX-58** (highest priority): F1 scope FIX-28 law-2 so a table whose PK-FK targets a SUPER-TYPE referenced by other contract tables (class-table inheritance) is never dropped from the destination contract; F2 identity renames ONLY via exact/whole-word alias-group match — remove the compound-token fallback leak (entity_aliases.py:225-226); F3 loud RED assertion: every identity key / explicit target maps to ≥1 SOURCE entity group (gate-level, so the deps gate can never again present `company_alias` roots silently). Regression fixture: destination contract containing `company_alias`+`person_alias` ⇒ tree roots stay source-canonical, byte-identical replays across runs (see forensic report §5-6 for the exact reproduction scripts).
A2. **FIX-57**: three merge_target modes `named|full|tables` per DESIGN doc (Option Y extraction-time closure via join graph; `full` = declared-none, suppress LLM re-scope; `tables` = auto-include dependency parents, labeled at gate; all-entity destination dedup + scope-aware resolve_cache key + decision-memory replay). IDENTICAL contract on UI/REST/MCP (standing rule; MCP gains workflow-start per design).
A3. Carry any NEW issues the owner has listed since (owner appends before dispatch; otherwise none).

## WAVE B — ER service productization (contract v13 EXACTLY; no new endpoints)
B1. **PATCH Idempotency-Key** replay per §4.6 (store key→response; replays return stored result, never double-bump version/history).
B2. **Dead reviews route**: implement `open_review` wiring OR remove `GET /v1/reviews/{ticket}` + contract note (verifier picks the honest option consistent with docs; no zombie code).
B3. **Registration model** (replaces hand-edited config): unified-DB registrations stored in the merge-engine-owned schema: conn creds (env-expansion, never tracked), per-registration API key, enable/disable, health status, ledger-side-tables bootstrap INSIDE the registered DB, engine verified against live data at registration time. Topology per ledger: support BOTH one-instance-per-DB and one-service-many-DBs (request-selected DB); single global `ER_API_KEY` becomes legacy/fallback only.
B4. **Schema adapter for handed-over DBs**: mapping table→concept / column→field resolved from a stored mapping record per registration. SHIP NOW: (i) conformance checker that hard-refuses non-conforming Postgres DBs with a precise report; (ii) mapping record loadable from a file uploaded in setup UI (minimum-contract C); (iii) DBIG-shaped JSON reader for the same record (A1-endpoint-shaped payload) — the LIVE DBIG call is NOT a dependency; if their endpoint lands later it's config. Postgres unified DBs ONLY (typed refusal otherwise, ruling 3a).
B5. **Limits package (ruling 3b)**: per-key rate limit; batch max per contract; 64 KB/item clamp kept (owner makes it agreed term); 10 s request timeout; memory guard on the per-batch index rebuild (chunked streaming OR refuse-above-N typed error — benchmark on a ≥1M-row synthetic store under 10 G); read routes under read-only DB role (`docs/er_readonly_role.sql`), writer role only for PATCH/resolve writes; TLS reverse-proxy sample config + **source-IP allowlist** middleware (enrich hosts), never expose dashboard `/api/*` through the proxy.
B6. **Setup UI** in main app: ER-service section (register DB+creds, test conformance, per-DB key, enable/disable, health) — UI/REST/MCP identical contract (FIX-57's contract plumbing pattern).
B7. **Ops runbook** `docs/ER_SERVICE_RUNBOOK.md`: deploy (target `develop@10.10.9.42` — DISK 6.4 G FREE: slim multi-stage image, no build cache, documented image size + smoke steps), registration flow, key rotation, load-pause behavior, limits tuning, backup/restore of ledger side-tables.
B8. **Live-tier staging run before "ready" claim**: create a synthetic handed-over Postgres store (non-conforming + conforming variants), run the 18-test live tier + new registration/idempotency/limits tests against it; record p95 + memory curve numbers.

## WAVE C — embeddings live gates (conditional; infra brings :8001/:8002 up)
C1. Run the four deferred gates when serving returns (scripts already on-branch): serving probes, ANN recall@budget (560 golden pairs), rerank c458 339-pair precision ≥0.933, p22 hybrid bake-off **on bench box 10.10.9.41 with P22_BENCHMARK_ROOT** (ruling Q16). If serving is NOT up by fixer finish: ship as-is (loud skips), gates stay verifier-side — DO NOT fabricate numbers.
C2. Q15: ANN similarity value computed from recall@budget curve, shipped as config + curve evidence. Q14 rerank-mode flip is the VERIFIER's action at gate-green — not fixer's.

## DEFINITION OF DONE (verifier replays all of it)
Full suite green; A1 byte-identical-replay fixture green; A2 three modes identical on UI/REST/MCP contract tests; B-gates: live tier against synthetic store green with recorded numbers, idempotency replay proven, limits proven under load, conformance refusal proven; knob-off byte-identity maintained; CI+Docs+Rule green; `.handoff/FIX_ROUND.md` ledger with per-item RED/GREEN + CONSOLIDATED QUESTIONS for anything owner-blocked (do not guess owner values beyond the ledger rulings).
DEFERRED OUT OF ROUND 4 (do not touch): corpus-store State-3, ClickHouse ER path, per-client-team multi-tenant auth beyond per-DB keys, new endpoints beyond v13.
