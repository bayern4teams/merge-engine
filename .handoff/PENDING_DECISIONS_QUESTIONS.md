# OPEN DECISIONS & QUESTIONS FOR OWNER (consolidated 2026-12-19; keep current — every answer gets a dated line here)

## Decisions waiting on you
1. **D-9 id-space invariant** (id/FK columns pipeline-owned, removed from LLM mapping space) — ratify as written?
2. **D-10 destination PATTERN PACK (proposed)** — curated, reviewed rules for generic warehouses (investor→relation_ship+type code; funding round→event+event_type+event_entity; technographics→product(+classification)). This is the only honest way to map mobin's generic design — name-matching cannot. Approve direction? (D-10 depends on Q-A/B/C below.)
3. **Mapping gate of wf_c45822d1** — my recommendation stands: REJECT/HOLD (9 wrong decisions incl. ghost-row fan-out; 5 domains unloadable as-is). Your call.
4. **Fixer GOs (drafted, no code yet):** timeout whitelist (#6), algorithm-first dependencies (D-8), subject-prefix strip (alias bug), enum introspection (G-10), family-map widening + ghost guard + id-exclusion (issue #7). Which ones get GO, and in what order?
5. **dbig message #3** — draft at .handoff/dbig_TEAM_MESSAGE_3.md; send/edit/cut?
6. **Destination structure for the 5 domains** — after Q-B answer: fix by pattern pack vs declare out-of-contract.
7. **Provenance storage** — mobin has NO _source_ids column anywhere; only entity.source_system/source_url (+entity_history). Where do you want per-row origin provenance: add I-1 bookkeeping columns to v8 schemas, accept entity.source_system granularity, or separate id-map table?

## Questions only you can answer
- **Q-A (supertype/inheritance):** mobin has `entity(id,type,...)` supertype and relation_ship/contract_party/event_entity/news_entity all FK to entity_id — but company/person carry their own ids. Does INSERT into company auto-provide an entity row (Postgres INHERITS? trigger?), or must the writer insert entity rows itself? (If the latter, the app MUST gain supertype provisioning — currently it has NO concept of it — and every relation write would FK-fail.)
- **Q-B:** are investor / funding-round / technographics genuinely INTENDED to live in relation_ship / event / product (generic patterns), or out of scope for v8?
- **Q-C:** company_operating_countries, company_primary_contact, person_primary_contact, person_current_employer, person_career_events — tables or views? do they declare FK constraints? (If constraint-free they are invisible to the FK-derived family map by design.)
- **Q-D (enum labels):** run and paste:
  `SELECT t.typname, string_agg(e.enumlabel, ', ' ORDER BY e.enumsortorder) FROM pg_type t JOIN pg_enum e ON e.enumtypid=t.oid GROUP BY 1 ORDER BY 1;`
  (needed to design the enum-domain guard; e.g. does ownership_type contain PUBLIC/PRIVATE?)
- **Q-E:** mobin has no id on person_current_employer/person_career_events — are PKs omitted in the dump or truly absent?

## Answer log
- 2026-12-19g owner: Q7 -> ledger tables MUST live in merge-engine-owned schema (fixer patch, P3 batch; DECISION 16). Q6 -> Option B APPROVED, generality mandatory (pack is per-DESTINATION, any source flows through it); DBA: BOTH investor homes valid -> pack picks; recommended mobin default relation_ship (investor may be company, experience needs person_id).
- 2026-12-19e owner: Q-A 'database do it itself' (supertype auto — provisioning NOT needed; exclude entity tables from candidates). Q-B generic homes intended per DBA, but other destinations may have separate tables -> pattern pack MUST be per-destination config. Q-C those helpers are VIEWS (G-13 base-table guard filed). Q-D enum domains delivered (see DECISION 14; invests_in alternative investor home discovered). Q-E PKs truly absent. Decision 1 D-9 RATIFIED + transform task (normalization repo -> message draft). 2 D-10 APPROVED. 3 run continues as evidence. 4 assistant sets fixer priority (DECISION 14). 5 owner sends msg #3 himself. 6 NOT UNDERSTOOD -> re-explained with example, re-asked. 7 'no column add to destination at all' = D-11 HARD RULE; id-map proposal challenged -> reconsidered: merge_engine_entity_map already exists in target schema; sub-question: are merge_engine_* tables in target schema OK under D-11?
- 2026-12-19: owner delivered mobin_schema_v8 full table/column dump (attachment) — resolved the 32-vs-inventory uncertainty; reclassification in DECISION §13.
