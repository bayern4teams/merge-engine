# F6b — live acceptance checklist (google_v1 scoped re-run)

For the bench agent; runs inside the s10 → final-pass → Stage-4B sequence
(likely the google_v1 re-run slot). Engine tip must include `5beb269` (F6b).
Nothing here requires engine changes — verification only.

## Launch hygiene
- [ ] clean tip (no `-dirty` stamp), tree committed before launch (standing rule)
- [ ] free-memory check before launch; inter-suite floor ≥2000 MB (blessed)
- [ ] LLM scope plan MAY time out (known ENV behavior) — the F6a warning path
      (`llm_fallback` on the persisted plan + scope-gate warning) is the
      expected outcome, NOT a failure; heuristic plan still applies.

## What F6b changed (what to look for)
1. Plan: subject match entries carry `self_links` (graph-VERIFIED self-edge,
   e.g. company.parent_company_id -> company.id) when the shape has one.
   - [ ] `plan` artifact shows `self_links` on the subject entry (empty list
     + loud log is the honest no-self-edge outcome; absence of both = bug).
2. Extraction: subject seed closes over the self-edge to FIXPOINT both
   directions (ancestors, descendants, descendants-of-ancestors).
   - [ ] subject family count matches the suite's truth family set
     (google_v1: was 2/10 name-seeded companies).
   - [ ] family rows appear as subject rows in the spool.
3. Link-paths: dependent tables (the `audit_log` class) arrive via
   `subject_seed_values` fed from the WHOLE family, not just name-matches.
   - [ ] `audit_log` (and any other dependent link-path) is non-empty and
     its rows trace to deep family members, not only the 2 seeded ones.
4. Scope integrity:
   - [ ] NO rows from unconnected trees leak in (truth has the unrelated
     companies — spot-check one is absent).
   - [ ] closure query failures (if simulated/observed) roll back + escalate
     loud — never a silently thin family.

## Success criteria (scorecard row)
- scope: family = truth family (count + membership), extraction completeness
  up from the 2/10 baseline;
- ER/link-path: `audit_log` link-path present; precision rows hold
  (conflicts 7/7 class performance must not regress);
- no new gate aborts; memory inside the cap.

## Failure triage map (no code from me during HOLD — report, don't fix)
- family still thin + no `self_links` in plan  -> plan-side gap: capture the
  plan JSON + the graph's self-edge evidence, file to fixer.
- `self_links` present but family thin        -> node-side closure: capture
  the two tables' key distributions + the closure log lines.
- leak of unrelated rows                       -> capture the leaking rows'
  self-edge path; this is the scope-integrity pin's job in
  tests/unit/test_f6b_subject_family_closure.py (it passes there — live
  divergence is news).
