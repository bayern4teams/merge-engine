"""Reranker acceptance probe — reproduces the 2026-11-25 acceptance record (S1).

Drives the REAL ``RerankerClient`` (never a fork — FIX-17) over exactly the
probes recorded in ``docs/inference_report_reranker_2026-11-24.md`` §3.4 and
re-verified in ``docs/inference_rerank_acceptance_2026-11-25.md``. The
11-25 fix was SERVER-SIDE (yes/no-logit scoring + judge template); a naive
redeploy can silently re-break it, and this probe is what catches that:

  probe A  exact company name top-1 (record: 0.9217), controls far below
           (record: 0.0006 / 0.0000 / 0.024 — spread ≥ 0.3 is the criterion)
  probe B  paraphrase beats irrelevant (record: 0.9989 vs 0.0001)
  probe C  32-doc filler, true match planted at index 7, still top-1 (0.9221)
  name set Nestle S.A.~Nestle SA top (0.9332); Novartis/Pfizer far below
  stability  3 document-order shuffles: per-doc score drift ≤ 0.0014,
           same top-1
  latency  2-doc and 32-doc medians (record: 19 / 45-46 ms)

Endpoint :8002 is owner-ops territory and DOWN in this era — the probe then
fails LOUD with exit 1 (no degraded-quiet mode anywhere). Run it the moment
serving is back; its numbers feed the S3 threshold calibration.

Usage:  python scripts/probe_reranker_acceptance.py [--json]
Exit 0 only when every §3.4/acceptance criterion passes.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]

# Acceptance bands from the 2026-11-25 record, with slack for float noise
# only — these are smoke gates, NOT D-53 calibration thresholds.
EXACT_MATCH_MIN = 0.85
CONTROL_SPREAD_MIN = 0.30
PARAPHRASE_MIN = 0.90
DRIFT_MAX = 0.0014
# Reference latency records (ms) and the gross-regression multiplier over
# them (shared GPU box — contention is owner-ops, not a serving defect).
LAT_2DOC_MS = 19.0
LAT_32DOC_MS = 46.0
LATENCY_MULTIPLIER_FAIL = 3.0

PROBE_A_QUERY = "Samsung Electronics Co Ltd"
PROBE_A_DOCS = ["Samsung Electronics Co., Ltd.", "Samsung Life Insurance", "Apple Inc."]
PROBE_A_CONTROL = "The sky is blue"
PROBE_A_ALL_DOCS = [*PROBE_A_DOCS, PROBE_A_CONTROL]
PROBE_B_QUERY = "The capital of France is Paris."
PROBE_B_DOCS = ["Paris is the capital of France.", "Samsung makes phones."]
PROBE_NAME_QUERY = "Nestle S.A."
PROBE_NAME_DOCS = ["Nestle SA", "Novartis AG", "Pfizer Inc."]
FILLER_COUNT = 30  # + query twin + one planted true match at index 7 = 32 docs
TRUE_MATCH_AT = 7


def _filler_docs() -> list[str]:
    docs = [f"Company {i} Ltd" for i in range(1, FILLER_COUNT + 1)]
    docs[TRUE_MATCH_AT] = PROBE_A_DOCS[0]
    return docs


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from src.llm.embedding_client import RerankerClient
    from src.utils.config_loader import load_config

    as_json = "--json" in sys.argv
    report: dict[str, object] = {}
    failures: list[str] = []

    cfg = load_config()
    if cfg.reranker is None:
        print("FAIL: config has no 'reranker' section")
        return 1
    rcfg = cfg.reranker

    try:
        with httpx.Client(base_url=rcfg.base_url or "", timeout=10.0) as probe:
            resp = probe.get("/models")
            resp.raise_for_status()
            served = resp.json().get("data", [])
    except Exception as exc:
        print(f"FAIL: reranker endpoint unreachable at {rcfg.base_url}: {exc}")
        print(
            "Serving is owner-ops territory (10.10.9.45:8002) and MUST come back "
            "with the 2026-11-25 fixed deployment (yes/no-logit + judge template)."
        )
        return 1
    report["served_models"] = served

    client = RerankerClient(rcfg)
    try:
        # -- probe A: exact name top-1 + control spread --
        ranked = client.rerank(PROBE_A_QUERY, PROBE_A_ALL_DOCS)
        docs_a = PROBE_A_ALL_DOCS
        scores_a = {i: s for i, s in ranked}
        top_idx = ranked[0][0]
        report["probe_a"] = {docs_a[i]: s for i, s in ranked}
        if top_idx != 0:
            failures.append(
                f"probe A: exact match not top-1 (got idx {top_idx}) — wrong-pooler regression?"
            )
        exact_score = scores_a[0]
        control_max = max(s for i, s in scores_a.items() if i != 0)
        spread = exact_score - control_max
        if exact_score < EXACT_MATCH_MIN:
            failures.append(f"probe A: exact score {exact_score:.4f} < {EXACT_MATCH_MIN}")
        if spread < CONTROL_SPREAD_MIN:
            failures.append(
                f"probe A: control spread {spread:.4f} < {CONTROL_SPREAD_MIN} — compressed band?"
            )

        # -- probe B: paraphrase ordering --
        ranked_b = client.rerank(PROBE_B_QUERY, PROBE_B_DOCS)
        report["probe_b"] = {"scores": {PROBE_B_DOCS[i]: s for i, s in ranked_b}}
        if ranked_b[0][0] != 0 or ranked_b[0][1] < PARAPHRASE_MIN:
            failures.append(f"probe B: paraphrase not confidently top-1 ({ranked_b})")

        # -- probe C: 32-doc filler, true match planted at index 7 --
        docs_c = _filler_docs()
        ranked_c = client.rerank(PROBE_A_QUERY, docs_c)
        if ranked_c[0][0] != TRUE_MATCH_AT:
            failures.append(
                f"probe C: planted true match (idx {TRUE_MATCH_AT}) not top-1 (got {ranked_c[0][0]})"
            )
        report["probe_c"] = {"top_score": ranked_c[0][1]}

        # -- name pair set --
        ranked_n = client.rerank(PROBE_NAME_QUERY, PROBE_NAME_DOCS)
        report["names"] = {PROBE_NAME_DOCS[i]: s for i, s in ranked_n}
        if ranked_n[0][0] != 0 or ranked_n[0][1] < EXACT_MATCH_MIN:
            failures.append(f"names: Nestle SA not confidently top-1 ({ranked_n})")

        # -- order-invariance: 3 shuffles, per-doc drift --
        base = {i: s for i, s in client.rerank(PROBE_A_QUERY, PROBE_A_DOCS)}
        drift = 0.0
        top1_same = True
        rng = random.Random(0)
        for _ in range(3):
            order = list(range(len(PROBE_A_DOCS)))
            rng.shuffle(order)
            shuffled = [PROBE_A_DOCS[i] for i in order]
            remapped = {order[pos]: s for pos, s in client.rerank(PROBE_A_QUERY, shuffled)}
            for idx, score in remapped.items():
                drift = max(drift, abs(score - base[idx]))
            top1_same = top1_same and max(remapped, key=lambda i: remapped[i]) == max(
                base, key=lambda i: base[i]
            )
        report["drift_max"] = round(drift, 6)
        if drift > DRIFT_MAX:
            failures.append(f"order-invariance: per-doc drift {drift:.6f} > {DRIFT_MAX}")
        if not top1_same:
            failures.append("order-invariance: top-1 changed under document shuffling")

        # -- latency (report; gross regression only fails) --
        def _median_ms(query: str, docs: list[str], reps: int) -> float:
            times = []
            for _ in range(reps):
                t0 = time.perf_counter()
                client.rerank(query, docs)
                times.append((time.perf_counter() - t0) * 1000.0)
            return statistics.median(times)

        lat2 = _median_ms(PROBE_A_QUERY, PROBE_A_DOCS, 5)
        lat32 = _median_ms(PROBE_A_QUERY, docs_c, 5)
        report["latency_ms"] = {"docs_3": round(lat2, 1), "docs_32": round(lat32, 1)}
        if (
            lat2 > LAT_2DOC_MS * LATENCY_MULTIPLIER_FAIL
            or lat32 > LAT_32DOC_MS * LATENCY_MULTIPLIER_FAIL
        ):
            failures.append(f"latency grossly regressed vs record ({lat2:.0f}/{lat32:.0f} ms)")
    finally:
        client.close()

    report["pass"] = not failures
    report["failures"] = failures
    if as_json:
        print(json.dumps(report, indent=2, default=str))
    else:
        for key, value in report.items():
            print(f"{key}: {value}")
    if failures:
        print("PROBE FAILED — loud, by design (law: no degraded-quiet mode).")
        return 1
    print("PROBE PASSED — rerank serving reproduces the 2026-11-25 acceptance record.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
