"""Embedding-serving probe — reproduces the 2026-11-24/25 acceptance checks (S1).

Reads the ``embedding:`` config section, drives it through the REAL
``EmbeddingClient`` (never a fork of it — FIX-17), and re-runs exactly what
``docs/inference_report_reranker_2026-11-24.md`` §2 measured:

  * determinism   — same texts twice -> byte-identical vectors
  * dimensions    — every vector at the configured width (2560 pinned)
  * geometry      — "Samsung Electronics Co"~"Samsung Corp" (measured 0.986)
                    must beat ~"Apple Inc" (measured 0.790), both high
  * latency       — median ms/text (reference: 19 ms, max 22)
  * model pin     — /v1/models served id (+ any served revision metadata it
                    exposes) is recorded for the model_pins payload

The endpoint is a private LAN address (owner ops owns it; down as of this
commit's era). Failure is LOUD and exits nonzero — by law there is no
degraded-quiet mode anywhere near these knobs.

Usage:  python scripts/probe_embedding_serving.py [--json]
Exit 0 only when every check passes.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]

# 2026-11-24 §2 probe texts (entity-name workload — the actual ER workload).
PROBE_TEXTS = [
    "Samsung Electronics Co",
    "Samsung Corp",
    "Apple Inc",
    "The capital of France is Paris.",
    "Novartis AG",
]
# Measured geometry (2026-11-24): .986 / .790 — bands wide enough to catch a
# wrong-pooler regression (the 11-24 reranker failure mode) but not to chase
# float noise; these numbers live HERE, in the harness, never in engine code.
GEOMETRY_MATCH_MIN = 0.90
GEOMETRY_CONTROL_MAX = 0.90
GEOMETRY_ORDER_GAP_MIN = 0.10
# Reference latency from the acceptance record (19 ms/text median); only a
# gross regression fails — GPU contention is the owner's shared box, not a
# serving defect. Multiplier over the 19 ms record:
LATENCY_MULTIPLIER_FAIL = 3.0
ACCEPTED_MEDIAN_MS = 19.0


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from src.llm.embedding_client import EmbeddingClient
    from src.utils.config_loader import load_config

    as_json = "--json" in sys.argv
    report: dict[str, object] = {}
    failures: list[str] = []

    cfg = load_config()
    if cfg.embedding is None:
        print("FAIL: config has no 'embedding' section")
        return 1
    ecfg = cfg.embedding
    report["configured"] = {
        "model": ecfg.model,
        "base_url": ecfg.base_url,
        "dimensions": ecfg.dimensions,
    }

    # --- model pin (recorded for model_pins; a served-id change is a
    #     cache-invalidating event, so report it first) ---
    try:
        with httpx.Client(base_url=ecfg.base_url or "", timeout=10.0) as probe:
            resp = probe.get("/models")
            resp.raise_for_status()
            served = resp.json().get("data", [])
    except Exception as exc:
        print(f"FAIL: embedding endpoint unreachable at {ecfg.base_url}: {exc}")
        print(
            "Serving is owner-ops territory (10.10.9.45:8001); this probe is "
            "the gate to run the moment it is back."
        )
        return 1
    report["served_models"] = served
    served_ids = {m.get("id") for m in served if isinstance(m, dict)}
    if ecfg.model not in served_ids:
        failures.append(
            f"served ids {sorted(str(i) for i in served_ids)} do not include pinned {ecfg.model!r}"
        )

    client = EmbeddingClient(ecfg)
    try:
        # --- determinism + dims + latency, two passes ---
        per_text_ms: list[float] = []
        t0 = time.perf_counter()
        first = client.embed(PROBE_TEXTS)
        per_text_ms.append((time.perf_counter() - t0) * 1000.0 / len(PROBE_TEXTS))
        t0 = time.perf_counter()
        second = client.embed(PROBE_TEXTS)
        per_text_ms.append((time.perf_counter() - t0) * 1000.0 / len(PROBE_TEXTS))

        if first != second:
            failures.append(
                "vectors NOT byte-identical across identical calls (determinism broken)"
            )
        bad_dims = [i for i, v in enumerate(first) if len(v) != ecfg.dimensions]
        if bad_dims:
            failures.append(
                f"vectors at wrong width (config {ecfg.dimensions}) at indexes {bad_dims}"
            )

        # --- geometry sanity ---
        cos_match = _cosine(first[0], first[1])
        cos_control = _cosine(first[0], first[2])
        report["geometry"] = {
            "samsung_samsung": round(cos_match, 4),
            "samsung_apple": round(cos_control, 4),
        }
        if cos_match < GEOMETRY_MATCH_MIN:
            failures.append(
                f"name-vs-name cosine {cos_match:.4f} < {GEOMETRY_MATCH_MIN} — pooling regression?"
            )
        if cos_control > GEOMETRY_CONTROL_MAX:
            failures.append(
                f"control cosine {cos_control:.4f} > {GEOMETRY_CONTROL_MAX} — geometry collapsed?"
            )
        if cos_match - cos_control < GEOMETRY_ORDER_GAP_MIN:
            failures.append("sibling-company advantage over the control company vanished")

        med = statistics.median(per_text_ms)
        report["latency_ms_per_text_median"] = round(med, 2)
        if med > ACCEPTED_MEDIAN_MS * LATENCY_MULTIPLIER_FAIL:
            failures.append(
                f"median {med:.1f} ms/text grossly regressed vs the {ACCEPTED_MEDIAN_MS} ms record"
            )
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
    print("PROBE PASSED — embedding serving matches the 2026-11 acceptance behaviour.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
