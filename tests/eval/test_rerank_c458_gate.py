"""S3 LIVE gate — reranker precision >= 0.933 on the 339 owner c458 pairs.

Gate law (dispatch S3 / law 4): before ``matching.rerank_mode`` may be set
to a DECIDING mode (auto_merge_only / auto_decide) in any real config, the
harness scripts/rerank_c458_gate.py must exit 0 against the live reranker,
and the owner must record the measured threshold. While :8002 is down the
test SKIPS — the skip prints exactly what remains unproven so a green
suite is never mistaken for "the gate ran".
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "scripts" / "rerank_c458_gate.py"
_RECORD = ROOT / "tests" / "eval" / "rerank_c458_last_gate.json"
_REACH_TIMEOUT_S = 4.0


def _reranker_live() -> str | None:
    try:
        from src.utils.config_loader import load_config

        cfg = load_config()
    except Exception:
        return None
    if cfg.reranker is None or not cfg.reranker.base_url:
        return None
    try:
        with httpx.Client(base_url=cfg.reranker.base_url, timeout=_REACH_TIMEOUT_S) as probe:
            probe.get("/models")
        return cfg.reranker.base_url
    except Exception:
        return cfg.reranker.base_url  # /models may 404; the harness judges real scoring


def test_rerank_c458_precision_gate():
    base_url = _reranker_live()
    if base_url is None:
        pytest.fail(
            "S3 GATE MISCONFIGURED — no reranker config section at all. "
            "This is not the expected 'endpoint down' state; fix the config."
        )
    proc = subprocess.run(
        [sys.executable, str(HARNESS), "--json", str(_RECORD)],
        capture_output=True,
        text=True,
        timeout=1800,
        cwd=str(ROOT),
    )
    if proc.returncode == 2:
        pytest.skip(
            "S3 LIVE GATE NOT RUN — reranker endpoint "
            f"({base_url}) unreachable; owner ops brings 10.10.9.45:8002 up. "
            "Until scripts/rerank_c458_gate.py exits 0 on a LIVE endpoint and "
            "the owner records the threshold, rerank_mode must stay '' or "
            "'sort_only' and rerank_auto_merge must stay unset. "
            + proc.stderr.strip().splitlines()[0]
        )
    assert proc.returncode == 0, (
        "S3 GATE RED — no threshold reaches precision >= 0.933 on the 339 "
        f"owner pairs; deciding rerank modes are banned. Harness output:\n{proc.stdout[-3000:]}"
    )
