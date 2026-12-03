"""F4 (I-10): a band-degenerate fit must not keep the last say over
full-agreement pairs — LOUDLY.

Measured chain (docs/BENCH_ISSUES.md I-10 + the persisted er_match_models
of the s1aff run): the fit is NOT signal-less — m[exact]/u[exact] =
0.0421/0.0001 (+8.3 bits) ranks correctly — but the sampled-u pin drives
match_prior to 2.4e-4, so even EXACT agreement on the run's single field
tops out at ~0.07, under the 0.70 auto-exclude bar. Consequence: every one
of the 30,593 candidates is excluded by construction, recall floor 0
(0/16795 truth), while the guard rails "pass" by merging nothing.

Pinned contract (the model's RANKING stays — the P14 DF-ordering contract
rides on it, and the p14 fixture fit is band-degenerate too, so the guard
may not discard the fit nor rescore non-exact pairs):
  * `_fit_cannot_reach_bands(model, bar)` compares the model's OWN ceiling
    (probability of EXACT agreement on every fitted field) against the
    run's resolved auto-exclude bar — no new constant;
  * when degenerate, pairs whose comparison vector is FULL agreement
    (EXACT wherever evidence is carried, at least one exact) are scored
    max(model, weighted-heuristic) — the rule path the engine already
    trusts for a failed fit, conflict guards included;
  * every other pair keeps the model's score untouched; the fit itself is
    kept for ranking and evidence (model_fitted stays True);
  * loud everywhere: WARNING at fit time, match_model_status in the
    result + resolution_stats, and every non-"fitted" entity listed as
    `scoring_fallbacks` in the matches-gate payload.
"""

from __future__ import annotations

import logging
import random

import pytest

from src.mcp_server.tools import fellegi_sunter as fs
from src.mcp_server.tools import resolve_entities as re_
from src.mcp_server.tools.fellegi_sunter import FieldModel, MatchModel
from tests.part1 import fixtures_matching as fx


def _affiliations_like(n: int = 120) -> list[dict]:
    """One business column, exact duplicate pairs — the s1aff shape."""
    rng = random.Random(7)
    toks = fx._tokens(rng, n)
    recs = [fx._rec("aff", str(i), affil1=f"Department of {t}") for i, t in enumerate(toks)]
    for i in range(0, n, 2):
        recs.append(fx._rec("aff", f"dup{i}", affil1=recs[i]["affil1"]))
    return recs


def _dead_bands_model(prior: float = 1e-4) -> MatchModel:
    """The measured s1aff shape: real field bits (+8.3), prior pinned to
    the floor — its ceiling sits under any sane bar."""
    m = {lvl: 0.0 for lvl in fs._LEVELS}
    u = {lvl: 0.0 for lvl in fs._LEVELS}
    m[fs.LEVEL_EXACT] = 0.0421
    m[fs.LEVEL_DISAGREE] = 0.9579
    u[fs.LEVEL_EXACT] = 0.0001
    u[fs.LEVEL_DISAGREE] = 0.9999
    return MatchModel({"affil1": FieldModel(name="affil1", m=m, u=u)}, prior)


def _reaching_model(prior: float = 0.05) -> MatchModel:
    """Same field bits, sane prior: the ceiling clears the bar."""
    m = {lvl: 0.0 for lvl in fs._LEVELS}
    u = {lvl: 0.0 for lvl in fs._LEVELS}
    m[fs.LEVEL_EXACT] = 0.99
    m[fs.LEVEL_DISAGREE] = 0.01
    u[fs.LEVEL_EXACT] = 0.001
    u[fs.LEVEL_DISAGREE] = 0.999
    return MatchModel({"affil1": FieldModel(name="affil1", m=m, u=u)}, prior)


@pytest.fixture
def forced_fit(monkeypatch):
    def replace(factory):
        monkeypatch.setattr(fs, "estimate_model", lambda *a, **k: factory())

    return replace


class TestBandDegenerateFit:
    def test_full_agreement_pairs_get_the_rule_floor_loudly(self, forced_fit, caplog):
        recs = _affiliations_like()
        forced_fit(_dead_bands_model)
        with caplog.at_level(logging.WARNING, logger="merge-engine.tools.resolve_entities"):
            res = re_._resolve_core("org", recs, None, None, None)
        assert res["match_model_status"] == "degenerate_fit_rule_floor"
        # The fit stays authoritative for ranking and evidence.
        assert res["model_fitted"] is True
        assert res["match_model_params"] is not None
        assert any(
            "band-degenerate" in rec.message and rec.levelno == logging.WARNING
            for rec in caplog.records
        )
        # Exact duplicates (full agreement) reach the auto band via the
        # rule path: |recs| = n uniques + n/2 duplicates -> duplicates = |recs|/3.
        merged = [s for _a, _b, s in res["scored_pairs"] if s >= 0.95]
        assert len(merged) == len(recs) // 3

    def test_only_full_agreement_pairs_ever_leave_exclusion(self, forced_fit):
        recs = _affiliations_like()
        forced_fit(_dead_bands_model)
        res = re_._resolve_core("org", recs, None, None, None)
        # Nothing but the rule-floored exact duplicates climbs over the
        # exclusion line: every other pair keeps the model's (sub-bar)
        # number — the model's ranking is untouched.
        over_bar = [s for _a, _b, s in res["scored_pairs"] if s >= 0.7]
        assert len(over_bar) == len(recs) // 3

    def test_ceiling_clearing_fit_is_business_as_usual(self, forced_fit, caplog):
        recs = _affiliations_like()
        forced_fit(_reaching_model)
        with caplog.at_level(logging.WARNING, logger="merge-engine.tools.resolve_entities"):
            res = re_._resolve_core("org", recs, None, None, None)
        assert res["match_model_status"] == "fitted"
        assert res["model_fitted"] is True
        assert not any("band-degenerate" in r.message for r in caplog.records)
        # The healthy model reaches its bands on its own — the duplicates
        # merge through the untouched probabilistic path (the rule-floor
        # branch is unreachable whenever the flag is off).
        merged = [s for _a, _b, s in res["scored_pairs"] if s >= 0.95]
        assert len(merged) == len(recs) // 3

    def test_predicate_reads_the_models_own_ceiling(self):
        # The bar IS the predicate: whatever the run resolved as its
        # auto-exclude line. Under it, no pair can ever leave exclusion.
        bar = 0.7
        assert re_._fit_cannot_reach_bands(_dead_bands_model(), bar) is True
        assert re_._fit_cannot_reach_bands(_reaching_model(), bar) is False
        # A higher bar can push a real-ceiling model under.
        assert re_._fit_cannot_reach_bands(_reaching_model(), 0.999) is True

    def test_full_agreement_predicate(self):
        v: dict[str, tuple[str, str | None]] = {
            "a": (fs.LEVEL_EXACT, None),
            "b": (fs.LEVEL_NULL, None),
        }
        assert re_._full_agreement_vector(v) is True
        v2: dict[str, tuple[str, str | None]] = {
            "a": (fs.LEVEL_EXACT, None),
            "b": (fs.LEVEL_STRONG, None),
        }
        assert re_._full_agreement_vector(v2) is False
        # All-null carries no identity — nothing for the rule path to state.
        assert re_._full_agreement_vector({"a": (fs.LEVEL_NULL, None)}) is False
        assert re_._full_agreement_vector({}) is False

    def test_untrainable_fit_reports_heuristic_only_status(self, monkeypatch):
        # A fit that fails outright is ALSO a scoring fallback — the status
        # key must exist so nothing downstream reads it as silent.
        recs = _affiliations_like(8)

        def boom(*_a, **_k):
            raise RuntimeError("forced untrainable")

        monkeypatch.setattr(fs, "estimate_model", boom)
        res = re_._resolve_core("org", recs, None, None, None)
        assert res["match_model_status"] == "heuristic_only"
        assert res["model_fitted"] is False


class TestGatePayloadSurfacesFallback:
    def test_matches_gate_lists_scoring_fallbacks(self):
        from src.orchestrator.nodes.human_nodes import _build_matches_interrupt

        state = {
            "clusters": {},
            "resolution_stats": {
                "org": {
                    "match_model_status": "degenerate_fit_rule_floor",
                    "pending_merge_candidates": [],
                },
                "person": {"match_model_status": "fitted"},
            },
        }
        data = _build_matches_interrupt(state)["data"]
        assert data["scoring_fallbacks"] == {"org": "degenerate_fit_rule_floor"}

    def test_no_fallbacks_no_noise(self):
        from src.orchestrator.nodes.human_nodes import _build_matches_interrupt

        state = {
            "clusters": {},
            "resolution_stats": {"person": {"match_model_status": "fitted"}},
        }
        data = _build_matches_interrupt(state)["data"]
        assert data["scoring_fallbacks"] == {}
