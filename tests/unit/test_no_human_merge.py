"""No-human merge contract (owner ruling 2026-12-30, ratified).

The ER service has NO human in the merge/no-merge decision path: the gray
band and 2+-over-threshold cases terminate as NOT-the-same (CREATED, fail-
closed toward split — a missed duplicate can be merged later by machine, a
false merge cannot be un-mixed), with the competing rows riding along as
machine-readable hints. The legacy contract §5.4 human flow survives ONLY
behind human_merge_path=True (the merge-engine app's opt-in UI toggle; the
ER service never enables it).
"""

from __future__ import annotations

from typing import Any

from src.orchestrator.er_service import ErService

TDEF = {"thresholds": {"auto_match": 0.9, "review": 0.5}}


def svc(*, human: bool) -> ErService:
    return ErService(None, human_merge_path=human)  # type: ignore[arg-type]


def cand(rid: str, score: float, name: str = "x") -> dict[str, Any]:
    return {"id": rid, "score": score, "attributes": {"name": name}}


ITEM: dict[str, Any] = {"attributes": {"name": "x"}}


def decide(s: ErService, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return s._decide_from_candidates("companies", TDEF, ITEM, candidates)


# ── human-free (the deployed default) ────────────────────────────────────


def test_gray_band_terminates_as_created_with_hints() -> None:
    s = svc(human=False)
    out = decide(s, [cand("c1", 0.7)])
    assert out["decision"] == "CREATED"
    assert out["unmerged_candidates"] == [cand("c1", 0.7)]
    assert "AMBIGUOUS" not in str(out)


def test_two_over_threshold_terminates_as_created_with_both_hints() -> None:
    s = svc(human=False)
    out = decide(s, [cand("c1", 0.95), cand("c2", 0.93)])
    assert out["decision"] == "CREATED"
    assert [c["id"] for c in out["unmerged_candidates"]] == ["c1", "c2"]


def test_single_over_threshold_still_matches() -> None:
    s = svc(human=False)
    out = decide(s, [cand("c1", 0.95), cand("c2", 0.6)])
    assert out["decision"] == "MATCHED"
    assert out["id"] == "c1"


def test_below_review_created_plain() -> None:
    s = svc(human=False)
    out = decide(s, [cand("c1", 0.2)])
    assert out == {"decision": "CREATED", "candidates_below_review": 1}


# ── human path (UI toggle ON) — byte-identical legacy §5.4 ───────────────


def test_human_path_band_ambiguous_legacy_shape() -> None:
    s = svc(human=True)
    out = decide(s, [cand("c1", 0.7)])
    assert out == {"decision": "AMBIGUOUS", "candidates": [cand("c1", 0.7)], "differing_fields": []}


def test_human_path_two_over_ambiguous_legacy_shape() -> None:
    s = svc(human=True)
    out = decide(s, [cand("c1", 0.95), cand("c2", 0.93)])
    assert out["decision"] == "AMBIGUOUS"
    assert out["candidates"] == [cand("c1", 0.95), cand("c2", 0.93)]
    assert "unmerged_candidates" not in out


def test_human_path_single_over_matches() -> None:
    s = svc(human=True)
    out = decide(s, [cand("c1", 0.95)])
    assert out["decision"] == "MATCHED"
    assert out["id"] == "c1"
