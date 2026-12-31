# ER service — client integration guide (v1 contract)

Audience: teams calling the deployed Entity-Resolution service.
Service lives at **http://10.10.9.42:7860** (LAN). This guide is the
attachment you need — copy it freely. It contains NO secrets.

## 1. Authentication

Every request carries your team key in a header:

```
X-API-Key: <your-team-key>
```

Ask the platform owner for your key — keys are handed out privately per
team and never sent in chat, email bodies, or commits. If you call more
than one database, you also send the registration name the owner gave
you:

```
X-Registration: <registration-name>
```

Without `X-Registration` you hit the service's default database.
A wrong/missing key is always `401 {"detail":"missing or invalid X-API-Key"}`.

## 2. Endpoints (all under `/v1`)

| Method & path | What it does |
| :--- | :--- |
| `GET /v1/health` | readiness; 200 `{"status":"ok"}` |
| `GET /v1/entity-types` | types this database serves + their fields |
| `POST /v1/entities:resolve` | the core ask: for each item — is this entity already known? |
| `POST /v1/entities:search` | side-effect-free preview of resolve (nothing created/updated/logged) |
| `GET /v1/entities/{type}/{id}` | read one entity (response carries `ETag`) |
| `GET /v1/entities/{type}/{id}/history?since_version=N` | audit trail: every field change with reason |
| `PATCH /v1/entities/{type}/{id}` | update fields (requires `Idempotency-Key` header) |

## 3. resolve — request/response

```bash
curl -s http://10.10.9.42:7860/v1/entities:resolve \
  -H "X-API-Key: <your-team-key>" -H "X-Registration: <reg-name>" \
  -H "Content-Type: application/json" \
  -d '{"items": [
    {"item_id": "row-001", "idempotency_key": "run7-row-001",
     "entity_type": "companies",
     "attributes": {"name": "Acme Industries LLC", "country": "US"}}
  ]}'
```

Per-item answers:

- `{"decision":"CREATED","id":"..."}` — genuinely new; a canonical row now exists under `id`.
- `{"decision":"MATCHED","id":"...","score":0.94,"matched_fields":[...]}` — already known; use `id`.
- `{"decision":"AMBIGUOUS",...}` — **no longer emitted by the deployed service.** Owner ruling 2026-12-30 (ratified): the ER service has no human in the merge/no-merge path. Anything a human used to adjudicate — the gray band (`review` ≤ score < `auto_match`) or two+ candidates over `auto_match` — now terminates as `CREATED` with `unmerged_candidates` (machine-readable hints; the rows were NOT merged) and `differing_fields`. A missed duplicate can be machine-merged later when stronger evidence arrives; a false merge cannot be un-mixed, so ties split.
  The `AMBIGUOUS`/`review_ticket` flow survives only behind the merge-engine app's opt-in human toggle (default OFF), which the ER service never enables.
- **Verification tiers (amendment 2026-12-31, both optional and off unless your overlay enables them):** with `matching.er_exact_match_prepass: true` a byte-equal normalized name + equal-or-both-absent domain matches immediately (`"exact_match": true` in the answer). With `matching.er_rerank_verify: {auto_merge: <gate number>}` every over-threshold candidate is confirmed by the pinned reranker before a `MATCHED` stands: exactly one confirmed → `MATCHED` with `rerank_score`; none/multiple/model-down → `CREATED` with `rerank_rejected` (never a merge on model failure). Clients should treat `exact_match`, `rerank_score`, and `rerank_rejected` as additive informational fields.

Items are independent: one bad item never fails the batch.

## 4. The idempotency law (read this twice)

- Re-sending the **same** `idempotency_key` with the **same** payload replays the stored
  answer — safe retries after any network hiccup. No double-creates, ever.
- Re-sending the same key with a **different** payload → `409 IDEMPOTENCY_PAYLOAD_MISMATCH`.
- Use a fresh `idempotency_key` per real ask (e.g. `run7-row-001`), reuse it only for retries of that ask.
- PATCH also requires `Idempotency-Key` (same semantics).

## 5. PATCH

```bash
curl -s -X PATCH http://10.10.9.42:7860/v1/entities/companies/<id> \
  -H "X-API-Key: <your-team-key>" -H "X-Registration: <reg-name>" \
  -H "Idempotency-Key: enrich-2026-12-30-0001" \
  -H "Content-Type: application/json" \
  -d '{"set": {"notes": "revenue verified 2026-12"}}'
```

Body keys: `set` (fields to write), `add_references`, `add_aliases`,
`inferred_fields`. Unknown field names are rejected per-field, loud.

## 6. Errors you must handle

| Code | Meaning | Do |
| :--- | :--- | :--- |
| 401 | bad/missing key | fix header; check you got the right key |
| 404 `no registration '...'` | typo in `X-Registration` | fix name |
| 409 `IDEMPOTENCY_PAYLOAD_MISMATCH` | key reused with different payload | use a fresh key |
| 429 + `Retry-After` | your rate/concurrency cap | back off as instructed |
| 503 + `Retry-After: 30` | load pause / extension store down — the WHOLE request was rejected, nothing applied | resend everything after the delay |
| 5xx `VALIDATION_FAILED` detail | malformed body | fix payload; nothing was applied |

The service never silently falls back and never partially applies a
batch item it rejected — a 503 means *nothing happened*, safe to replay.

## 7. Limits defaults

64 KB per item, ≤10 s server timeout; per-registration rate caps are off
unless the owner set them for you. A request carries **at most 100 items**
(hard cap — larger inputs come back `400 VALIDATION_FAILED`, nothing
applied); chunk accordingly.

## 8. Getting started checklist

1. Ask the owner for: your team key + registration name + which entity types you serve.
2. `GET /v1/entity-types` — confirm your fields.
3. Test loop: `POST /v1/entities:search` (safe) → then `:resolve` on staging data.
4. Wire retry logic around §4/§6 exactly — the contract guarantees it's safe.
5. Anything loud and unexplained: capture request + response (redact your key) and contact the platform owner.
