"""S4 LIVE gate mirror — p22 field-mapping bake-off, hybrid arm >= 0.933.

Runs scripts/p22_field_mapping_bakeoff.py. Skip is the loud fail-open:
until the harness exits 0 on REAL sources + LIVE serving, and the owner
ratifies, embedding field-mapping shortlists are gate-payload suggestions
only — map_fields consumes nothing and no auto-accept exists. The sqlite
sources are not vendored (bench workspace on 10.10.9.41), so locally the
harness exits 2 = missing inputs = skip with reason.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "scripts" / "p22_field_mapping_bakeoff.py"
_RECORD = ROOT / "tests" / "eval" / "p22_bakeoff_last_gate.json"
_BENCH_ROOT = os.environ.get("P22_BENCHMARK_ROOT", "")


def test_p22_field_mapping_hybrid_gate():
    if not _BENCH_ROOT:
        pytest.skip(
            "S4 LIVE GATE NOT RUN — P22_BENCHMARK_ROOT unset and the google_v1 "
            "sqlite sources are not vendored (they live in the bench workspace "
            "on 10.10.9.41). Run scripts/p22_field_mapping_bakeoff.py there "
            "with serving up; until it exits 0 (hybrid precision >= 0.933) "
            "embedding shortlists are proposals only — never auto-accepted."
        )
    proc = subprocess.run(
        [sys.executable, str(HARNESS), "--benchmark-root", _BENCH_ROOT, "--json", str(_RECORD)],
        capture_output=True,
        text=True,
        timeout=3600,
        cwd=str(ROOT),
    )
    if proc.returncode == 2:
        pytest.skip("S4 LIVE GATE NOT RUN — " + proc.stderr.strip().splitlines()[0])
    assert proc.returncode == 0, (
        "S4 GATE RED — hybrid arm below the 0.933 precision floor; shortlists "
        f"stay gate-payload suggestions. Harness output:\n{proc.stdout[-3000:]}"
    )
