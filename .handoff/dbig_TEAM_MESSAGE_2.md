# Message to the db-catalogue (dbig) team — #2 (2026-12-17): four planned integrations; what's yours, what's ours

Follow-up to our first message (9 asks, incl. #1 random sampling, #2 polymorphic edges, #3 RI-defect report, #6 have our origins catalogued?). We just evaluated our dependency-review gate on a real run and decided four improvements (G-1..G-4). Splitting ownership honestly so neither team duplicates work:

**G-1 — per-edge evidence panel (numbers from you, rendering from us).**
For catalogued sources your builder already computes containment / value-overlap / null-ratio / cardinality per candidate edge. Ask: expose these VALUES — not just tiers — in the API responses (`/v1/catalogue/search` candidates and/or `/v1/planner/join-paths`), each with `sample_size` and `as_of`. Then our review screen shows a dbig-sourced evidence column per proposed join. This depends on your answers to msg-1 asks #1 (first-rows sampling bias — an evidence number we can't trust is worse than none), #3 (dangling-target counts per edge), and #6 (our origins actually catalogued — still our biggest prerequisite).
We will ALSO compute a bounded own-data fallback for every number (our gates must stay service-independent by policy), so: give us what you have cheaply; we don't need you to build anything bespoke.

**G-2 — polymorphic-candidate marker = confirm msg-1 ask #2.**
A scan-time marker (`edge kind POLYMORPHIC_CANDIDATE`, discriminator column named, explicitly not-a-FK) is, we believe, a minor addition in your candidate-generation step since you already inspect sibling columns for name evidence. If you emit it, we render it as "not a FK — human decides". Could you confirm feasibility + rough shape?

**G-3 — approved-join promotion = partly yours.**
We're adding per-run-profile edge memory on our side (ours to build, no ask). But msg-1 ask #7 (`POST /v1/builder/decisions` with `{child, parent, decision}`) would let us ALSO push human-approved joins into YOUR catalogue — one decision, both systems stop re-proposing/rejecting it. If that endpoint is cheap, it pays off for both of us.

**G-4 — pagination speed:** ours, no ask.

**Incentive we can offer:** our validation matrix right now covers diffbot, zoominfo, linkedin and diffbot+zoominfo runs — cross-source, exactly where your proposal precision (5/21 true; false candidates 100% cross-source) is unproven. Once those origins are catalogued, every run we do becomes a FREE precision harness for your cross-source proposals: we hold per-pair ground truth (`merge_engine_entity_map`) and can return per-edge true/false stats against your `tentative` candidates. You get measured calibration data; we get better hints. The catch, per our policy: our judgment data evaluates hints; it never overrides the guarantee that model/proposals can't confirm an edge — confirmation stays with declared constraints and human decisions.

Prereq, restated once: can you catalog PostgreSQL `10.10.9.41:5401` (db `testdiffbot`) + the zoominfo/linkedin stacks (ports 8101/8104), and can we get read-only accounts configured however you need? That unblocks everything above.
