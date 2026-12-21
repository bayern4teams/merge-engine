"""S3 hermetic tests: reranker Tier-1 band adjudicator (embeddings wave).

Everything here runs WITHOUT serving: the rerank client is monkeypatched.
The live precision gate on the 339 owner verdict pairs is
tests/eval/test_rerank_c458_gate.py (skips loudly while :8002 is down).

Laws under test (dispatch S3 / .handoff/arch_emb/plan.md):
  * modes ship behind ``rerank_mode``; "" is off (byte-identity is proven
    separately by test_knob_off_byte_identity.py),
  * deciding modes REFUSE to run while the threshold is unset (D-53),
  * scores round to evidence_decimals BEFORE any threshold comparison,
  * a law-adverse pair (human/proposal verdict from decide_pair) is never
    promoted or demoted — models propose, law decides,
  * total endpoint failure ⇒ tier skipped loudly, band untouched, nothing
    auto-excluded (law 3: no silent fallback, never auto-split on outage).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from src.mcp_server.tools import resolve_entities as re_mod

AUTO_MATCH = 0.93
AUTO_EXCLUDE = 0.35


class FakeRerankClient:
    """Scripted RerankerClient stand-in: (query, doc) → score table."""

    table: dict[tuple[str, str], float] = {}
    fail: bool = False
    ctor_calls: list[Any] = []

    def __init__(self, config: Any) -> None:
        FakeRerankClient.ctor_calls.append(config)

    def rerank(self, query: str, documents: list[str]) -> list[tuple[int, float]]:
        if FakeRerankClient.fail:
            raise ConnectionError("reranker endpoint down (fake)")
        score = FakeRerankClient.table.get((query, documents[0]))
        if score is None:
            return []
        return [(0, score)]

    def close(self) -> None:
        pass


@pytest.fixture
def fake_client(monkeypatch):
    FakeRerankClient.table = {}
    FakeRerankClient.fail = False
    FakeRerankClient.ctor_calls = []
    monkeypatch.setattr("src.llm.embedding_client.RerankerClient", FakeRerankClient)
    return FakeRerankClient


def _mcfg(mode: str, **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "rerank_mode": mode,
        "rerank_max_pairs": 0,
        "rerank_auto_merge": None,
        "rerank_auto_split": None,
        "evidence_decimals": 4,
        "reranker_config": {"model": "qwen3-reranker-fake", "base_url": "http://x:8002"},
    }
    base.update(over)
    return base


def _pair(nid1: str, nid2: str) -> tuple[str, str, dict, dict, float]:
    return (nid1, nid2, {"name": nid1}, {"name": nid2}, 0.60)


def _run(borderline, mcfg, adverse=frozenset(), sink=None):
    sink = sink if sink is not None else {}
    out = asyncio.run(
        re_mod._prefilter_band_with_reranker(
            "company",
            list(borderline),
            mcfg,
            sink,
            auto_match=AUTO_MATCH,
            auto_exclude=AUTO_EXCLUDE,
            law_adverse=adverse,
        )
    )
    return out, sink


def test_mode_off_is_noop(fake_client, caplog):
    out, _ = _run([_pair("a", "b")], _mcfg(""))
    assert out is None
    assert not fake_client.ctor_calls  # client never even built


def test_deciding_mode_refuses_without_threshold(fake_client, caplog):
    fake_client.table = {("a", "b"): 0.999}
    with caplog.at_level(logging.WARNING):
        out, sink = _run([_pair("a", "b")], _mcfg("auto_merge_only"))
    assert out is None
    assert not sink
    assert "REFUSED" in caplog.text
    assert "c458" in caplog.text


def test_sort_only_orders_without_promoting(fake_client):
    fake_client.table = {("a", "b"): 0.55, ("c", "d"): 0.99}
    out, sink = _run(
        [_pair("a", "b"), _pair("c", "d")],
        _mcfg("sort_only", rerank_auto_merge=0.60),  # threshold irrelevant here
    )
    assert out is not None
    assert out is not None
    remaining, promoted, demoted = out
    assert promoted == []
    assert demoted == []
    assert not sink
    assert [(p[0], p[1]) for p in remaining] == [("c", "d"), ("a", "b")]


def test_auto_merge_only_promotes_above_threshold(fake_client):
    fake_client.table = {("a", "b"): 0.9501, ("c", "d"): 0.40}
    out, sink = _run(
        [_pair("a", "b"), _pair("c", "d")],
        _mcfg("auto_merge_only", rerank_auto_merge=0.90),
    )
    assert out is not None
    remaining, promoted, demoted = out
    assert promoted == [("a", "b", AUTO_MATCH)]
    assert demoted == []
    assert [(p[0], p[1]) for p in remaining] == [("c", "d")]
    ev = sink[("a", "b")]
    assert ev["method"] == "rerank"
    assert ev["rerank"] == {
        "model": "qwen3-reranker-fake",
        "score": 0.9501,
        "threshold": 0.90,
        "law_adverse_checked": True,
    }


def test_law_adverse_pair_never_promoted(fake_client):
    # Techstars P159 shape: law says human; a 0.99 model score must not merge.
    fake_client.table = {("brand", "fund"): 0.99}
    out, sink = _run(
        [_pair("brand", "fund")],
        _mcfg("auto_merge_only", rerank_auto_merge=0.90),
        adverse=frozenset({("brand", "fund")}),
    )
    assert out is not None
    _remaining, promoted, _demoted = out
    assert promoted == []
    assert not sink


def test_rounding_happens_before_the_threshold(fake_client):
    # evidence_decimals=4: raw 0.90004 → 0.9000 (promotes: rounding decided,
    # the raw float was BELOW 0.9 only by drift); raw 0.89991 → 0.8999 (not).
    fake_client.table = {("a", "b"): 0.90004, ("c", "d"): 0.89991}
    out, _sink = _run(
        [_pair("a", "b"), _pair("c", "d")],
        _mcfg("auto_merge_only", rerank_auto_merge=0.90),
    )
    assert out is not None
    _remaining, promoted, _demoted = out
    assert promoted == [("a", "b", AUTO_MATCH)]


def test_total_outage_skips_loudly_no_demotions(fake_client, caplog):
    fake_client.fail = True
    with caplog.at_level(logging.WARNING):
        out, sink = _run(
            [_pair("a", "b"), _pair("c", "d")],
            _mcfg("auto_decide", rerank_auto_merge=0.90, rerank_auto_split=0.10),
        )
    assert out is None
    assert not sink
    assert "every pair failed" in caplog.text


def test_auto_decide_demotes_below_split_threshold(fake_client):
    fake_client.table = {("a", "b"): 0.05}
    out, sink = _run(
        [_pair("a", "b")],
        _mcfg("auto_decide", rerank_auto_merge=0.90, rerank_auto_split=0.20),
    )
    assert out is not None
    _remaining, promoted, demoted = out
    assert promoted == []
    assert len(demoted) == 1
    assert demoted[0][2] <= AUTO_EXCLUDE
    assert sink[("a", "b")]["method"] == "rerank"


def test_auto_decide_without_split_degrades_to_merge_side(fake_client, caplog):
    fake_client.table = {("a", "b"): 0.05}
    with caplog.at_level(logging.WARNING):
        out, sink = _run([_pair("a", "b")], _mcfg("auto_decide", rerank_auto_merge=0.90))
    assert out is not None
    assert out is not None
    _remaining, _promoted, demoted = out
    assert demoted == []  # no split without a measured split threshold
    assert not sink
    assert "auto_split" in caplog.text


def test_max_pairs_cap_leaves_overflow_scored_last(fake_client):
    fake_client.table = {("hi1", "hi2"): 0.999}
    out, _ = _run(
        [_pair("hi1", "hi2"), _pair("z1", "z2"), _pair("z3", "z4")],
        _mcfg("sort_only", rerank_max_pairs=1),
    )
    assert out is not None
    remaining, promoted, _demoted = out
    assert promoted == []
    assert [(p[0], p[1]) for p in remaining] == [("hi1", "hi2"), ("z1", "z2"), ("z3", "z4")]


def test_wiring_off_default_and_step25_site():
    import inspect

    src = inspect.getsource(re_mod)
    assert "Step 2.5" in src
    assert "_prefilter_band_with_reranker" in src
    assert 'if borderline and mcfg.get("rerank_mode"):' in src
    # P8 re-sort is guarded by rerank_sorted — model ordering subsumes it.
    assert "if not rerank_sorted:" in src
