"""FIX-52 pytest gate for the wf_c45822d1 replay acceptance.

Delegates to scripts/replay_c458_acceptance.py (fixture + adjudicated pair
expectations; run --help there). While the deterministic pair decider
(`mcp_server.tools.entity_adjudication`) is unshipped this gate SKIPS with an
explicit reason — the wave starts with the harness on the wall, not a red CI.
The moment the decider lands, this becomes a hard acceptance gate: any drift
from the owner-adjudicated expectations fails the suite.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/replay_c458_acceptance.py"

_spec = importlib.util.spec_from_file_location("replay_c458_acceptance", SCRIPT)
assert _spec is not None  # path is module-relative; cannot miss
assert _spec.loader is not None
_replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_replay)

_decider, _missing = _replay._load_decider()
pytestmark = pytest.mark.skipif(
    _decider is None,
    reason=f"FIX-52 acceptance gate armed; decider pending ({_missing})",
)


def test_replay_c458_pair_expectations():
    assert _replay.run(as_json=False) == 0, "wf_c45822d1 replay acceptance must be GREEN"
