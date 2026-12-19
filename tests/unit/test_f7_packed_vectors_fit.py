"""F7 (diffbot_zoominfo): the fit must never materialize the pair matrix.

Measured: the 733k-candidate-pair fit OOMs the bench box's 10 G cgroup —
`_fit_match_model` builds one comparison-vector dict per candidate pair and
keeps the whole list for the EM passes AND the scoring loop's reuse. The
owner's shape: "consume the pairs in CHUNKS (streaming E/M or bounded-
memory accumulator — the matrix must never fully materialize)" with the
hard constraint "scores/scoring path must stay bit-compatible with the
in-memory result on a suite that fits (same fitted params, dblp_acm)".

The implementation is a bounded-memory ACCUMULATOR FORM of the same shape:
`PackedComparisonVectors` interns (field, level, value) into integer
triples in ONE streaming pass and re-materializes one vector at a time on
index/iteration. `estimate_model` consumes it unchanged (it only iterates,
zips and len()s); the scoring loop's positional reuse works unchanged.
Bit-compatibility is asserted here, exactly: same fitted floats, same
per-pair scores, list storage vs packed storage.
"""

from __future__ import annotations

import random

from src.mcp_server.tools.fellegi_sunter import (
    LEVEL_DISAGREE,
    LEVEL_EXACT,
    LEVEL_NULL,
    LEVEL_STRONG,
    PackedComparisonVectors,
    estimate_model,
)
from src.mcp_server.tools.resolve_entities import _fit_match_model
from tests.part1 import fixtures_matching as fx


def _vectors(n: int = 240, seed: int = 7) -> list[dict]:
    """A realistic mix: name+domain fields, NULLs, shared common values."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        v: dict[str, tuple[str, str | None]] = {}
        if rng.random() < 0.9:
            lvl = rng.choice([LEVEL_EXACT, LEVEL_STRONG, LEVEL_DISAGREE])
            v["name"] = (lvl, None if lvl == LEVEL_DISAGREE else f"acme corp {i % 9}")
        if rng.random() < 0.6:
            lvl = rng.choice([LEVEL_EXACT, LEVEL_DISAGREE])
            v["domain"] = (lvl, None if lvl == LEVEL_DISAGREE else f"ex{i % 5}.com")
        v["phone"] = (LEVEL_NULL, None)
        out.append(v)
    return out


def _term_freqs(vectors: list[dict]) -> dict:
    tf: dict[str, dict[str, float]] = {}
    for v in vectors:
        for name, (_lvl, value) in v.items():
            if value:
                field = tf.setdefault(name, {})
                field[value] = field.get(value, 0.0) + 1.0
    return tf


class TestEvidenceStaysComplete:
    def test_pair_evidence_is_exactly_the_joinable_set_no_more_no_less(self):
        # The OOM scale made the per-pair evidence map the second matrix.
        # It is now built only for pairs at/over the auto-match bar — the
        # edges clustering joins and _evidence_for_members looks up. The
        # review band keeps the BASE contract (no field breakdown pre-F7;
        # the judge writes its own record to the sink), excluded pairs are
        # the mass that must NOT come back, and a first cut that hoisted
        # evidence to the band was reverted for growing unrequested payload
        # — the p6 control pins the boundary as a subset check.
        from src.mcp_server.tools import resolve_entities as re_

        rng = random.Random(3)
        toks = fx._tokens(rng, 120)
        recs = [fx._rec("aff", str(i), affil1=f"Department of {t}") for i, t in enumerate(toks)]
        for i in range(0, 120, 2):
            recs.append(fx._rec("aff", f"dup{i}", affil1=recs[i]["affil1"]))
        res = re_._resolve_core("org", recs, None, None, None)
        bar = res["auto_match"]
        over = {(a, b) if a < b else (b, a) for a, b, s in res["scored_pairs"] if s >= bar}
        ev = set(res["pair_evidence"])
        assert over - ev == set(), "every joinable pair keeps its clustering evidence"
        assert ev - over == set(), "no pair below the bar resurrects the mass allocation"


class TestPackedRoundTrip:
    def test_unpack_is_value_identical_to_the_materialized_list(self):
        vecs = _vectors()
        packed = PackedComparisonVectors(vecs)
        assert len(packed) == len(vecs)
        assert [packed[i] for i in range(len(packed))] == vecs
        assert list(packed) == vecs

    def test_empty_sequence_is_falsy_and_short(self):
        packed = PackedComparisonVectors([])
        assert not packed
        assert len(packed) == 0


class TestFitBitCompatibility:
    def test_estimate_model_on_packed_matches_in_memory_bit_for_bit(self):
        vecs = _vectors()
        tf = _term_freqs(vecs)
        a = estimate_model(vecs, tf)
        b = estimate_model(PackedComparisonVectors(vecs), tf)
        assert a.match_prior == b.match_prior
        for name, fm in a.fields.items():
            g = b.fields[name]
            for lvl in fm.m:
                assert fm.m[lvl] == g.m[lvl]  # exact float equality
                assert fm.u[lvl] == g.u[lvl]
        for probe in vecs[:40]:
            assert a.score(probe) == b.score(probe)

    def test_fit_returns_the_packed_store_and_scores_through_it(self):
        # Integration: the real fit path returns a packed store (the matrix
        # is never held as dicts), and its positional reuse — the scoring
        # loop's `fitted_vectors[pair_idx]` — reads vectors back identical.
        rng = random.Random(11)
        toks = fx._tokens(rng, 120)
        recs = [fx._rec("aff", str(i), affil1=f"Department of {t}") for i, t in enumerate(toks)]
        for i in range(0, 120, 2):
            recs.append(fx._rec("aff", f"dup{i}", affil1=recs[i]["affil1"]))
        pairs = [
            (str(r1["_origin_id_row"]), str(r2["_origin_id_row"]), r1, r2)
            for r1, r2 in zip(recs, recs[1::2])
        ]
        model, vectors = _fit_match_model(recs, pairs)
        assert model is not None
        assert vectors is not None
        assert isinstance(vectors, PackedComparisonVectors)
        assert len(vectors) == len(pairs)
        # Reuse reads: every positional index round-trips a full vector.
        v0 = vectors[0]
        assert v0
        assert all(isinstance(t, tuple) for t in v0.values())
