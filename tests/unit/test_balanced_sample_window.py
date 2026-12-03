"""F1b — the mapper's sample window must see EVERY origin, not just the
first 500 records.

Measured (D4): extraction is origin-sequential and the node samples
`records[:500]` — on s3gleifn that window was 100 % enheter, so every
gleif-side column had empty sample_values, the value-evidence phase found
no anchors and returned 0 silently, and the LLM prompt carried blank
samples. Round-robin the window per `_origin_id` inside the same cap.
"""

from __future__ import annotations

from src.orchestrator.nodes.map_fields_node import _balanced_sample_window


def _recs(origin: str, n: int) -> list[dict]:
    return [{"_origin_id": origin, "v": i} for i in range(n)]


def test_later_origin_is_not_starved_by_a_big_first_origin() -> None:
    records = _recs("enheter", 600) + _recs("gleif", 300)
    window = _balanced_sample_window(records, 500)
    assert len(window) <= 500
    by_origin: dict[str, int] = {}
    for rec in window:
        by_origin[rec["_origin_id"]] = by_origin.get(rec["_origin_id"], 0) + 1
    assert by_origin.get("gleif", 0) > 0, "the pre-fix window carried ZERO gleif records"
    assert by_origin["gleif"] >= 150, "a 300-record origin must land ~half the window"


def test_small_origins_are_fully_covered_before_big_origin_fills() -> None:
    records = _recs("big", 600) + _recs("tiny", 5) + _recs("other", 5)
    window = _balanced_sample_window(records, 500)
    got: dict[str, list] = {}
    for rec in window:
        got.setdefault(rec["_origin_id"], []).append(rec["v"])
    assert got.get("tiny") == list(range(5))
    assert got.get("other") == list(range(5))
    assert len(window) <= 500


def test_single_origin_window_is_the_plain_prefix_slice() -> None:
    records = _recs("only", 50)
    assert _balanced_sample_window(records, 500) == records
    assert _balanced_sample_window(records, 10) == records[:10]


def test_within_origin_order_is_preserved() -> None:
    records = _recs("a", 100) + _recs("b", 100)
    window = _balanced_sample_window(records, 60)
    a_vals = [r["v"] for r in window if r["_origin_id"] == "a"]
    assert a_vals == sorted(a_vals), "sample the FIRST records per origin, not random ones"


def test_records_without_origin_metadata_still_pass_through() -> None:
    records = [{"v": i} for i in range(20)]
    assert _balanced_sample_window(records, 5) == records[:5]
