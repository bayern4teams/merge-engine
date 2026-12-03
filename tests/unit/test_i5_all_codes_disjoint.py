"""I-5 (F5, owner-decided opt1): code conflict means ALL codes, not any.

The defect (docs/BENCH_ISSUES.md I-5, docs/BENCH_DECISIONS.md §D-A):
`_conflicting_codes` fires only when NEITHER side carries ANY code of the
other. One shared FAMILY token (`120gb`) masks a differing MODEL code
(`MB562LL/A` vs `MB565LL/A`): the pair escapes the PRE-D2 conflict cap and
can score 1.0 — the over-merge direction the mission scores worst (F0.5
bias). Owner decision §D-A: implement opt1, "all-codes-disjoint" —
conflict fires only when each side fails to see ALL of its own codes in
the other's name (the strictest reading of PRE-D2's own sentence). Measured
arm `.handoff/STAGE4.i5-options.json`: abt_buy over-merge 118 -> 74 at
recall -0.0009, dblp_acm / dblp_scholar@8k bit-identical, amazon
immaterial. (Names below are synthetic analogs of the measured shapes —
corpus vocabulary stays out of code.)
"""

from __future__ import annotations

from src.mcp_server.tools.resolve_entities import _conflicting_codes, _score_pair


def _conf(n1: str, n2: str) -> bool:
    return _conflicting_codes({"name": n1}, {"name": n2})


class TestAllCodesDisjoint:
    def test_shared_family_code_no_longer_masks_model_code(self):
        # The I-5 shape (synthetic MB562LL/A vs MB565LL/A): shared family
        # token `120gb`, differing model code. opt1 FIRES the conflict.
        assert _conf("Widget Pro 120GB WX562AB", "Widget Pro 120GB WX565AB") is True

    def test_identical_code_sets_still_never_conflict(self):
        # True duplicates keep their band: every code of each side appears.
        assert _conf("Widget WX562AB", "WX562AB Widget Pro") is False
        assert _conf("Widget WX562AB 120GB", "Widget WX562AB 120GB (2019)") is False

    def test_subset_codes_do_not_conflict(self):
        # One side names only the family; the other adds the model code.
        # Each side's OWN codes all appear in the other -> no conflict.
        assert _conf("Widget 120GB", "Widget 120GB WX562AB") is False

    def test_no_codes_never_conflict(self):
        assert _conf("Plain Widget", "Plain Widget Pro") is False

    def test_year_only_codes_do_not_fire(self):
        # Regression column of §D-A: publication-ish corpora (years, ids)
        # must show the cap never fires.
        assert _conf("Results 2019", "Results 2020") is False


class TestCapApplied:
    def test_family_masked_pair_cannot_auto_merge(self):
        # The acceptance shape (MB562LL/A vs MB565LL/A must NOT auto-merge):
        # everything but the name agrees — the conflict cap holds the pair
        # out of the auto band even with no model in play.
        rec1 = {"name": "Widget Pro 120GB WX562AB", "maker": "Acme"}
        rec2 = {"name": "Widget Pro 120GB WX565AB", "maker": "Acme"}
        assert _score_pair(rec1, rec2, None) < 0.95

    def test_true_duplicate_still_reaches_the_auto_band(self):
        rec1 = {"name": "Widget Pro 120GB WX562AB", "maker": "Acme"}
        rec2 = {"name": "Widget Pro 120GB WX562AB Pro", "maker": "Acme"}
        assert _score_pair(rec1, rec2, None) >= 0.95
