#!/usr/bin/env python3
"""Owner/verifier harness — embeddings wave S3 gate (reranker precision).

Runs the pinned rerank model over the 339 owner-adjudicated pairs in
tests/eval/fixtures/replay_c458.json (the same fixture the LAW replay
uses) and sweeps the merge threshold:

  * pair text is built exactly as the pipeline builds it
    (resolve_entities._ann_embed_text), scored exactly as production does
    (rerank(query=text_a, documents=[text_b])), rounded to
    evidence_decimals BEFORE comparison;
  * candidate threshold = the LOWEST sweep threshold whose merged set
    reaches precision >= 0.933 on owner verdicts (dispatch S3), with the
    merged-set size and recall reported next to it;
  * owner-verdict classes: expect=merge is a true merge; expect=separate
    is a false merge; expect=human counts AGAINST precision when merged
    (over-merge is the asymmetric risk — the middle band stays human).

Exit codes: 0 = gate green (threshold exists), 1 = gate red (no threshold
reaches the floor), 2 = endpoint unreachable — fix serving and rerun.
The pytest mirror (tests/eval/test_rerank_c458_gate.py) SKIPS loudly with
reason while this harness cannot run, so a default flip to a deciding
rerank mode can never be CI-green without a live measurement.

Cost numbers (DoD): rerank latency per pair and wall time are printed.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRECISION_FLOOR = 0.933  # dispatch S3 — stated here, sweep only REPORTS
DECIMALS = 4  # matches config evidence_decimals; keep in lockstep
SWEEP = [round(0.50 + 0.01 * i, 2) for i in range(51)]  # 0.50 .. 1.00


def _endpoint(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="S3 reranker precision gate on the c458 owner pairs")
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument(
        "--model",
        default=None,
        help="model pin sent in the rerank request (record it in the gate receipt); "
        "defaults to config/config.yaml reranker.model — derived, never drifted",
    )
    ap.add_argument("--json", type=Path, default=None, help="write report JSON here")
    ap.add_argument(
        "--per-pair",
        type=Path,
        default=None,
        help="also write a jsonl answer sheet (pair_id, ground_truth, raw_score) "
        "for offline threshold/calibration comparison against model sheets",
    )
    args = ap.parse_args()

    # Lockstep with config BY CONSTRUCTION (Wave C): endpoint, model and key
    # come from the reranker section; --host/--port/--model override for
    # ad-hoc probing only. The gate LOGIC (floor, sweep) is untouched.
    sys.path.insert(0, str(ROOT))
    from src.utils.config_loader import load_config

    try:
        reranker_cfg = load_config().reranker
    except Exception:
        reranker_cfg = None
    if reranker_cfg is not None:
        from urllib.parse import urlparse

        parsed = urlparse(str(reranker_cfg.base_url))
        args.host = args.host or parsed.hostname or "10.10.9.45"
        args.port = args.port or parsed.port or 8002
        args.model = args.model or str(reranker_cfg.model)
    else:
        args.host = args.host or "10.10.9.45"
        args.port = args.port or 8002
        args.model = args.model or "qwen3-reranker-4b"
        reranker_cfg = None

    if not _endpoint(args.host, args.port):
        print(
            f"UNREACHABLE: reranker endpoint {args.host}:{args.port} is down.\n"
            "This gate CANNOT be measured without serving — fix serving and "
            "rerun. Do NOT flip rerank_mode to a deciding mode before this "
            "script exits 0 on a live endpoint.",
            file=sys.stderr,
        )
        return 2

    sys.path.insert(0, str(ROOT))
    from src.llm.embedding_client import RerankerClient
    from src.mcp_server.tools.resolve_entities import _ann_embed_text

    fixture = json.loads((ROOT / "tests/eval/fixtures/replay_c458.json").read_text("utf-8"))
    pairs = fixture["pairs"]
    client = RerankerClient(
        {
            "model": args.model,
            "base_url": f"http://{args.host}:{args.port}/v1",
            # the gateway needs the Bearer credential from the SAME config
            # section the base_url was derived from (never a second source)
            "api_key": str(getattr(reranker_cfg, "api_key", "") or "") if reranker_cfg else "",
            "timeout": getattr(reranker_cfg, "timeout", 30) if reranker_cfg else 30,
        }
    )
    scores: dict[str, float | None] = {}
    t0 = time.perf_counter()
    failures = 0
    try:
        for pair in pairs:
            a, b = dict(pair["a"]), dict(pair["b"])
            try:
                ranked = client.rerank(_ann_embed_text(a), [_ann_embed_text(b)])
            except Exception as exc:
                failures += 1
                print(f"  {pair['pair_id']}: rerank failed: {exc}", file=sys.stderr)
                scores[pair["pair_id"]] = None
                continue
            scores[pair["pair_id"]] = round(float(ranked[0][1]), DECIMALS) if ranked else None
    finally:
        client.close()
    wall = time.perf_counter() - t0

    scored: list[tuple[dict, float]] = []
    for p in pairs:
        s = scores[p["pair_id"]]
        if s is not None:
            scored.append((p, s))
    if not scored:
        print("RED: every pair failed — endpoint answered connect but not score.", file=sys.stderr)
        return 2
    merged_expect = sum(1 for p in pairs if p["expect"] == "merge")
    print(
        f"\n{len(scored)}/{len(pairs)} pairs scored "
        f"({failures} failures) in {wall:.1f}s — "
        f"{wall / max(len(scored), 1) * 1000:.1f} ms/pair serial."
    )
    rows = []
    best = None  # lowest threshold meeting the floor = maximal recall
    for th in SWEEP:
        merged = [(p, s) for p, s in scored if s >= th]
        if not merged:
            continue
        tp = sum(1 for p, _ in merged if p["expect"] == "merge")
        precision = tp / len(merged)
        recall = tp / max(merged_expect, 1)
        rows.append(
            {
                "threshold": th,
                "merged": len(merged),
                "true_merge": tp,
                "false_merge_separate": sum(1 for p, _ in merged if p["expect"] == "separate"),
                "false_merge_human": sum(1 for p, _ in merged if p["expect"] == "human"),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
            }
        )
        if precision >= PRECISION_FLOOR and best is None:
            best = rows[-1]
    print(
        f"{'threshold':>9} {'merged':>7} {'TP':>4} {'FP-sep':>7} {'FP-hum':>7} {'prec':>7} {'recall':>7}"
    )
    for r in rows:
        print(
            f"{r['threshold']:>9.2f} {r['merged']:>7} {r['true_merge']:>4} "
            f"{r['false_merge_separate']:>7} {r['false_merge_human']:>7} "
            f"{r['precision']:>7.4f} {r['recall']:>7.4f}"
        )
    report = {
        "fixture": "replay_c458.json",
        "pairs_scored": len(scored),
        "failures": failures,
        "wall_seconds": round(wall, 2),
        "ms_per_pair": round(wall / max(len(scored), 1) * 1000, 2),
        "precision_floor": PRECISION_FLOOR,
        "sweep": rows,
        "candidate_threshold": best,
    }
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", "utf-8")
        print(f"report written: {args.json}")
    if args.per_pair:
        with args.per_pair.open("w", encoding="utf-8") as fh:
            for p in pairs:
                s = scores[p["pair_id"]]
                fh.write(
                    json.dumps(
                        {
                            "pair_id": p["pair_id"],
                            "ground_truth": p["expect"],
                            "model_name": args.model,
                            "raw_logit": None,
                            "raw_score": s,
                            "calibrated_probability": None,
                            "error_status": None if s is not None else "rerank_failed",
                        }
                    )
                    + "\n"
                )
        print(f"per-pair scores written: {args.per_pair}")
    if best is None:
        print(
            f"\nRED: no threshold on {SWEEP[0]:.2f}..{SWEEP[-1]:.2f} reaches "
            f"precision >= {PRECISION_FLOOR}. The reranker may ORDER the band "
            "(sort_only) but must not auto-merge. Owner decision required.",
            file=sys.stderr,
        )
        return 1
    print(
        f"\nGREEN: candidate rerank_auto_merge = {best['threshold']:.2f} "
        f"(precision {best['precision']:.4f} >= {PRECISION_FLOOR}, "
        f"merged {best['merged']}, recall {best['recall']:.4f}). "
        "Set matching.rerank_auto_merge ONLY after the owner records this "
        "number and the verifier replays this script."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
