# FIX-58 forensic report — destination alias hijacks source-root entity identity (issue #12)

READ-ONLY investigation. Tip examined: 03d25b7 (+3 bench-doc commits b7efcc7/f7efc24/5a9635d on top).
No repo writes, no commits, no app :7881 contact. Checkpoints + destination DB queried read-only.
LLM budget used: 6 of 10 (3 replays of wf_757fb7c8's parse prompt + 3 of wf_d917f2c7's, temperature 0.2 from the `llm_config` channel).

## 0. Verdict (one paragraph)

The hijack is **deterministic and engine-side**, injected by the interaction of three commits, the
decisive one being the fixer-wave commit **466d470 (FIX-28 law-2)**. The destination schema
`v8_diffbot` contains BOTH `company` and `company_alias` (and `person`/`person_alias`). FIX-28's
`provisioned_tables()` filters out any table whose single-column PK is itself an FK ("item-based
fact" law). In this mobin-v8 class-table-inheritance family, the *true leaf entity tables*
`company`, `person`, `contract`, `product` have `id PK` that is also `FK → entity(id)` — so law-2
misclassifies them as DB-provisioned and removes them from the destination contract that
`parse_request._finish` reconciles entity names against. With `company` absent from the contract,
the pre-existing I-1 "destination contract wins the name" rename (84ec8df) token-matches the LLM's
name `company` onto the first surviving compound table, `company_alias` (concept_matches'
compound-token fallback, 2026-07-30), and rewrites `target_entities` / `explicit_target_entities` /
`entity_tables` keys to the alias names. `analyze_dependencies` (unchanged since pre-wave) keys the
dependency tree by `target_entities`, so the tree roots become `company_alias`/`person_alias` and
`company`/`person` vanish. Pre-wave, the contract still contained `company`, the exact-match pass
of `resolve_dest_table` won, the rename folded away (`k != v` filter), and the tree was correct.

## 1. Exact code path (file:line call chain)

All lines at tip 03d25b7.

```
discover_schemas  → state["schemas"] (source only)
parse_request (src/orchestrator/nodes/parse_request.py)
  :226  deterministic_groups = group_tables_into_entities(schemas)      # source-only, deterministic
  :230  contract_tables = _destination_contract_tables(state)
        :58-95  _destination_contract_tables
          :79   listed = connector.list_tables()
          :84   provisioned = provisioned_tables(connector, listed)     # <-- FIX-28, ADDED BY 466d470
          :85-89  return [t for t in listed if not bookkeeping and t not in provisioned]
  :436  result = await client.call_json(request_parsing prompt)         # LLM: group_names, explicit_groups,
        :446-459  name_map, explicit_keys (NO destination names in this prompt — see §1a)
  :506  _finish(name_map, explicit_keys, merge_scope, notes)
    :296-322  resolved_names (collision-safe display names, LLM-controlled)
    :324-326  target_entities / entity_tables / explicit_target_entities keyed by LLM names
    :346-382  I-1 CONTRACT-WINS RENAME BLOCK  (84ec8df, 2026-11-26; widened by 466d470)
      :352-354  subject_word = merge_scope["scope_type"]            # 'none' in both runs → strip inert
      :356-359  resolved = resolve_dest_table_seq(
                     dest_resolution_variants(name, subject_word), contract_tables)   # 466d470 form
                  src/orchestrator/utils/entity_aliases.py
                    :272-286 resolve_dest_table_seq  -> :230-238 resolve_dest_table
                        :232-234 exact pass  (misses: 'company' was FILTERED OUT of contract)
                        :235-237 concept pass -> :194-227 concept_matches
                            :225-226 compound-token fallback: 'company_alias'.split('_')
                                 → token 'company' matches company ALIAS_GROUP → True
                  renames['company'] = 'company_alias'   (:360-361)
      :367  renames = {k:v for k,v ... if k != v}         # pre-wave: 'company'->'company' dropped HERE
      :375-382  entity_tables folded onto new keys; target_entities / explicit_target_entities remapped
analyze_dependencies (src/orchestrator/nodes/analyze_dependencies.py)   # UNCHANGED 8897a8c→HEAD
  :62   target_entities = state["target_entities"]        # already ['company_alias',...,'person_alias']
  :238-242 dependency_analysis prompt embeds json.dumps(target_entities) as the node-name universe
  → dependency_tree roots = company_alias / person_alias; company/person absent (as recorded).
```

Where `explicit_target_entities` is produced: parse_request.py:326 (LLM `explicit_groups` → group
keys → display names) then remapped by the rename block at :380-382. The user-typed words
"companies and persons" never enter directly — the LLM picks the *source* group keys, and the
deterministic rename block then converts `company`→`company_alias`, `person`→`person_alias`.

**1a. Does any prompt contain destination table names? NO.** `request_parsing` gets only
`{user_request}` + `{group_catalog}` (parse_request.py:268-270; `_build_group_catalog` :110-136
renders SOURCE origin.tables + columns only). `dependency_analysis` gets `{target_entities}` +
source schema summary + coverage matrix (analyze_dependencies.py:238-242). Destination names enter
entity identity exclusively through the post-LLM deterministic rename, not through prompts.
(Secondary: `analyze_dependencies._table_may_be_related` :968-985 feeds *source* tables to the LLM
via `concept_matches('company_alias', table)`, which token-back-matches every company* source table
— recall pollution downstream of the hijack, not the injection itself.)

## 2. Deterministic reproduction (internal functions called directly, recorded inputs)

Recorded inputs pulled read-only from `data/checkpoints.db` (`JsonPlusSerializer.loads_typed`,
`writes` table): `wf_757fb7c8.json`, `wf_d917f2c7.json`, `wf_c45822d1.json` in this scratch dir.
Scripts: `repro_fix58.py`, `quantify_fix58.py`, `pg_structure.py`, `dump_threads.py` (same dir).

Live destination introspection (read-only session) against `10.10.9.41/final_db.v8_diffbot`
(identical destination dict as recorded in all three threads):
- Schema has 43 relations incl. base tables `company`, `person`, `company_alias`, `person_alias`.
- PK-is-FK (FIX-28 law-2 hit): `company(id PK)→entity`, `person(id PK)→entity`,
  `contract(id PK)→entity`, `product(id PK)→entity`.
- `provisioned_tables()` returns exactly: `['company','contract','entity','entity_history','person','product']`
  (law1 ancestor `entity`; law2 item-keyed `company, contract, person, product`; law3 `entity_history`).

Direct call-level proof (`repro_fix58.py` section A, no LLM):

| concept (LLM name) | variants | resolve vs NOW contract (FIX-28 filter) | resolve vs PRE-WAVE contract (no filter) |
|---|---|---|---|
| `company` | `['company']` | **`company_alias`** | `company` (exact → rename dropped) |
| `person` | `['person']` | **`person_alias`** | `person` |
| `company_industry` | `[...]` | None | None |
| `industry` | `['industry']` | `company_classification` | `company_classification` (FIX-19 alias add) |

`concept_matches('company','company_alias') = True` solely via the compound-token fallback
(`_group_of('company_alias') is None` → token `'company'` ∈ company group).

Full-node reproduction: `parse_request` run offline with recorded state (empty `_profile_cache`,
destination live-read read-only) **reproduced the recorded broken output exactly**:
`target_entities = ['company_alias', 'company_contact', 'company_employee_category', 'company_experience',
'company_financial', 'company_industry', 'company_investment_round', 'company_investor',
'relation_ship_type', 'company_technographic', 'company_location', 'person_alias']`,
`explicit = ['person_alias','company_alias']`.

## 3. Non-determinism quantification (offline LLM replays, temp 0.2, model qwen3.8-flash-next @ 10.10.9.45:8000)

Task asked for 3 replays of wf_757fb7c8's parse_request prompt:

| attempt | target set | byte-identical |
|---|---|---|
| 1 | company_alias…person_alias (12 names, as recorded) | ✔ |
| 2 | identical to 1 | ✔ |
| 3 | identical to 1 | ✔ |

Bonus 3 replays of wf_d917f2c7's prompt: all 3 identical to each other **and** byte-identical to the
recorded target set (`technographics/finance/investor/employee_category/investment_round` naming).
Raw data: `replay_757_three_attempts.json`, `quant_out.txt`.

Conclusion: the parse-request LLM (temp 0.2) is **not** the run-to-run flipper here. The
"byte-identical inputs, different names" claim in the issue's amendment is not borne out: the two
runs had **different `user_request` text** ("merge all companies and persons from the diffbot
scrape…" vs "Merge everything in the entire database…"), and group naming is LLM free-form output
conditioned on that text — request-driven drift, not sampling noise. The genuinely dangerous
nondeterminism remains structural: **entity keys are LLM display names, validated against nothing**,
so any future naming shift (different request, model, temperature, prompt) silently re-keys the
tree, and the *only* parts of the two runs' outputs that were engine-deterministic are exactly the
hijacked roots. The alias hijack reproduces 6/6 attempts and is 100% deterministic.

## 4. Pre-wave vs now — every behavior change that can feed destination names into entity identity

Pre-wave baseline: `8897a8c` (2026-12-20 02:46, last commit before wave; wave = 466d470 @ 04:42 + following).
`git diff 8897a8c HEAD` on `analyze_dependencies.py`, `entity_grouping.py`, `resolve_entities.py`: **empty** —
unchanged. All identity-path changes come from 466d470:

1. **`parse_request._destination_contract_tables` + `provisioned_tables()` (FIX-28 law-2)** —
   *the trigger*. Removes class-table-inheritance leaf tables (`company`,`person`,`contract`,`product`)
   from the contract → exact-match pass can no longer protect a source-root name; alias siblings win.
2. **`parse_request._finish` rename widened (FIX-19/FIX-51)** — `resolve_dest_table(name, …)` →
   `resolve_dest_table_seq(dest_resolution_variants(name, scope_type), …)`. Strict superset; adds
   subject-stripped variants (inert here since `scope_type='none'`; would fire for scoped runs,
   e.g. `company_experience→experience` when subject word is `company`).
3. **`entity_aliases.ALIAS_GROUPS` widened (FIX-19)** — `company_classification`/`companyclassification`
   joined the industry group → any entity named `industry` renames onto `company_classification`
   (observed in wf_d917f2c7). `dest_resolution_variants_auto` (FIX-51) auto-strips `<company|person>_`
   prefixes from unrecognized compounds, widening every resolution site.
4. **`map_fields_node.py:212-223` (FIX-28)** — same provisioned filter applied to mapping candidates,
   so even a correctly-named `company` entity would resolve its write-target to `company_alias` at map
   time (secondary hijack vector on the WRITE path, not just identity).
5. **`er_hooks._table_for_type` (er_hooks.py:476-497, FIX-51)** and
   **`workflow_manager` gate-edit resolution (workflow_manager.py:1043-1049, FIX-51)** — ER ledger keys
   and gate-edited dest bindings now consult `dest_resolution_variants_auto`; protected from this bug
   only because they resolve against the UNfiltered `list_tables()` (exact `company` still present).
6. Pre-existing enablers (not wave changes, listed for completeness): I-1 contract-wins rename
   (84ec8df, 2026-11-26); `concept_matches` compound-token fallback (2026-07-30); tree keying by
   `target_entities` (analyze_dependencies.py:62, long-standing).

## 5. Minimal fix options (ranked)

**F1 — correct FIX-28 law-2 scope (root-cause, 5-line change).** A table whose PK-FK points to a
law-1 supertype ancestor (`entity`) is an *entity-chain leaf the pipeline itself writes*
(`ensure_entity_chain`), not an item-provisioned fact. In `dest_family.provisioned_tables`
(src/mcp_server/tools/dest_family.py:196-211): skip law-2 when `fks[pk]` is contained in the
law-1 ancestor set. Restores `company/person/contract/product` to the contract everywhere
(parse_request AND map_fields), making the exact-match pass win again. Deterministic, source-of-truth
fix; but it does NOT by itself make identity destination-invariant (see F2/F3).

**F2 — deterministic source-canonical identity keys (FIX-58 acceptance law, parse_request._finish).**
Entity identity (`entity_tables` keys, `target_entities`, `explicit_target_entities`) must be a
function of SOURCE groups only. Keep I-1's legitimate insight as a *separate mapping channel*
(e.g. `dest_table_by_entity` recorded alongside), never as identity rename. Minimal-risk variant
that preserves I-1 behavior where it was correct: allow a rename only through **exact identity or
whole-word alias-group match** (`_norm(a)==_norm(b)` or `_group_of(a) is _group_of(b)`), never
through the compound-token fallback. This keeps `paper→publication` (same group) and kills
`company→company_alias` (token leak). One predicate at parse_request.py:356-361.

**F3 — loud RED validation.** After `_finish`: every key of `entity_tables`/`target_entities`/
`explicit_target_entities` must correspond to a deterministic source group (post-rename bookkeeping:
assert the rename map was injective on groups and every post-name has ≥1 source group; a name with
zero source groups, or an explicit target absent from the tree ⇒ set `failure` + escalate, same
disposition as analyze_dependencies.py:85-99 — never silent). Add the gate self-consistency check
from the issue (every entity named in `table_selection_notes` exists as a tree node) at
human_review_deps.

**F4 — LLM-output post-normalization (defense, cheap):** canonicalize `group_names` through
`_group_of`/source table names before use so display names never become keys at all; subsumed by F2
if F2 keys by deterministic group_key.

Recommended combination: **F1 + F2 (whole-word predicate) + F3 gate assertion.** All three are
destination-name-agnostic laws; none special-cases diffbot/mobin.

## 6. Proposed regression test (would have caught this on the wave day)

`tests/part1/test_fix58_alias_root_hijack.py` — fully offline (fixture connector + stub LLM), no live DB:

```python
# Fixture: source schemas recorded from origin_1 (13 diffbot tables incl. company, person);
# fake destination connector.list_tables() returns the v8 contract INCLUDING the root tables,
# PLUS the alias siblings company_alias/person_alias with the law-2 shape (id PK FK->entity)
# so provisioned_tables() exercises the exact exclusion.
# Stub LLMClient.call_json returns the recorded request_parsing JSON for each request text
# (one test per recorded request: explicit 'companies and persons', wildcard).

def test_roots_stay_source_canonical(...):
    out = await parse_request(state)
    assert "company" in out["target_entities"] and "person" in out["target_entities"]
    assert "company_alias" not in out["target_entities"]          # alias never renames a root
    assert "company_alias" not in out["explicit_target_entities"]
    assert set(out["entity_tables"]) == set(deterministic_group_names)  # keys == source groups

def test_two_replays_byte_identical(...):                          # destination-contract invariant
    a = await parse_request(state)
    b = await parse_request(state)                                # stubbed LLM, but also:
    c = await parse_request(state_with_double_width_contract)     # 2x noise tables appended
    assert canonical(a) == canonical(b) == canonical(c)           # json.dumps(sort_keys=True)

def test_non_source_name_is_loud_red(...):
    # LLM stub returns explicit_groups whose post-processed name has no source group
    # (simulate 'company_alias' leaking in) => run sets failure{escalate}, not a silent rename.

def test_law2_spares_entity_chain_leaves(...):                    # unit, dest_family
    prov = provisioned_tables(fake_conn)
    assert not {"company", "person"} & prov                       # PK-FK->law1 ancestor != item fact
```

Plus an end-to-end pin: feed `entity_tables`/`target_entities` to `analyze_dependencies` with the
stubbed dependency LLM and assert `dependency_tree` root set == `{company, person}` and two replays
produce byte-identical `dependency_tree` JSON.

## 7. Artifacts (all under ~/.hermes/cache/scratch/fix58/, none in the repo)

`dump_threads.py`, `pg_structure.py`, `repro_fix58.py`, `quantify_fix58.py` (all read-only);
recorded states `wf_*.json`, `v8_diffbot_tables.json`, replays
`replay_757_three_attempts.json`, `repro_out.txt`, `quant_out.txt`, this `report.md`.
