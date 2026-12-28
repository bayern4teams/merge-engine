"""S2 LIVE gate — ANN-union recall@budget ≥ token-only on the golden pairs.

Gate law (dispatch law 4): this gate MUST be green before
``matching.ann_blocking_enabled`` may be turned on in any real config.
While the embedding endpoint (:8001) is down — owner ops territory — the
test SKIPS, but the skip is itself the loud fail-open: it prints exactly
what is unproven so a green suite here is never mistaken for "the gate ran".

Runs against the real pinned model through the real EmbeddingClient; results
(union ≥ token-only at each budget + the added-pair bound) are written to
tests/eval/ann_last_gate.json in the last_gate.json measured-gate style.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from src.mcp_server.tools.resolve_entities import (
    _generate_candidate_pairs,
    _record_id,
    embedding_candidate_pairs,
)

GATE_RECORD = Path(__file__).parent / "ann_last_gate.json"

_REACH_TIMEOUT_S = 4.0


def _endpoint_live(base_url: str | None) -> bool:
    if not base_url:
        return False
    try:
        with httpx.Client(base_url=base_url, timeout=_REACH_TIMEOUT_S) as probe:
            probe.get("/models")
        return True
    except Exception:
        return False


@pytest.fixture(scope="module")
def live_embedding():
    from src.utils.config_loader import load_config

    cfg = load_config()
    if cfg.embedding is None:
        pytest.skip(
            "S2 LIVE GATE NOT RUN — no 'embedding' config section; do NOT enable "
            "matching.ann_blocking_enabled before this gate is green."
        )
    if not _endpoint_live(cfg.embedding.base_url):
        pytest.skip(
            f"S2 LIVE GATE NOT RUN — embedding endpoint {cfg.embedding.base_url} unreachable "
            "(owner ops brings 10.10.9.45:8001 up). Until this gate is green, "
            "ann_blocking_enabled must stay OFF and the placeholder similarity "
            "value must not be trusted."
        )
    from src.llm.embedding_client import EmbeddingClient

    client = EmbeddingClient(cfg.embedding)
    try:
        yield client, cfg
    finally:
        client.close()


def _edge(rec_id_a: str, rec_id_b: str) -> tuple[str, str]:
    return (rec_id_a, rec_id_b) if rec_id_a <= rec_id_b else (rec_id_b, rec_id_a)


def test_ann_union_recall_ge_token_only(live_embedding) -> None:  # pragma: no cover — live gate
    from tests.eval.golden import build_golden_pairs

    client, cfg = live_embedding
    pairs = build_golden_pairs()
    if not pairs:
        pytest.skip("golden pair set unavailable")

    records: list[dict] = []
    id_of: dict[str, str] = {}

    def _tag(rec: dict, origin: str) -> str:
        # the id MUST be the pair generators' `_record_id` composite
        # (`origin:table:row`), not the bare origin: with the bare origin
        # every "a"-side record shared one label, the labelled edge set
        # collapsed, and recall computed a VACUOUS 0>=0 (B6-era audit find —
        # it hid because the endpoint this gate targets was always down).
        key = json.dumps(rec, sort_keys=True, default=str)
        if key not in id_of:
            tagged = dict(rec)
            tagged["_origin_id"] = origin
            tagged["_origin_table"] = "golden_staff"
            tagged["_origin_id_row"] = str(len(id_of) + 1)
            id_of[key] = _record_id(tagged)
            records.append(tagged)
        return id_of[key]

    labelled: list[tuple[tuple[str, str], bool]] = []
    for rec_a, rec_b, is_same, _why in pairs:
        id_a = _tag(rec_a, "a")
        id_b = _tag(rec_b, "b")
        labelled.append((_edge(id_a, id_b), is_same))

    token_list = [
        _edge(a, b) for a, b, _, _ in _generate_candidate_pairs([dict(r) for r in records], None)
    ]
    ann_list = embedding_candidate_pairs(
        [dict(r) for r in records],
        client=client,
        top_k=int(cfg.matching.ann_blocking_top_k),
        similarity=float(cfg.matching.ann_blocking_similarity),
    )
    # impl's union order: extra (ANN) pairs first, token pairs after.
    union_list = list(dict.fromkeys([*ann_list, *token_list]))

    true_edges = {edge for edge, same in labelled if same}
    total = len(true_edges)
    if total == 0:
        pytest.skip("no MATCH pairs in the golden set")

    budgets = {
        f"budget_{int(frac * 100)}pct": max(1, int(frac * len(token_list)))
        for frac in (0.25, 0.5, 1.0)
    }
    budgets_report: dict[str, object] = {}
    report: dict[str, object] = {
        "true_match_pairs": total,
        "ann_added_pairs": len(ann_list),
        "budgets": budgets_report,
    }
    failures: list[str] = []
    for name, budget in budgets.items():
        tok = len(true_edges & set(token_list[:budget])) / total
        uni = len(true_edges & set(union_list[:budget])) / total
        budgets_report[name] = {
            "token_only_recall": round(tok, 4),
            "union_recall": round(uni, 4),
        }
        if uni < tok:
            failures.append(f"{name}: union {uni:.4f} < token-only {tok:.4f}")

    added = len(set(ann_list) - set(token_list))
    cap = int(cfg.matching.ann_blocking_top_k) * len(records)
    if added > cap:
        failures.append(f"added-pair bound breached: {added} > top_k*N={cap}")
    report["added_unique_pairs"] = added
    report["added_pair_bound"] = cap
    report["pass"] = not failures
    GATE_RECORD.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    assert not failures, "ANN-union gate failed: " + "; ".join(failures)
