"""FIX-52 replay-acceptance harness for wf_c45822d1 (RED until the A-block lands).

Replays the 339 owner-adjudicated pending pairs + 15 forensics mechanism cases
from tests/eval/fixtures/replay_c458.json through the production pair decider
`src.mcp_server.tools.entity_adjudication.decide_pair` (R1 scope gate, R2 name+
org-domain, R3 sibling guard — .handoff/REALUSER_adjudication_wf_c45822d1.md §C)
and prints a per-class verdict table.

Usage:  python scripts/replay_c458_acceptance.py [--json]
Exit 0 only when every adjudicated expectation is met (GREEN acceptance).
Exit 1 while the decider is missing (RED by design) or any expectation fails.

This script is the proof-of-correctness gate the ledger demands for the A/D
blocks (owner's 'verified proof' law); CI stays green because pytest gates on
tests/eval/test_replay_c458.py, which skips while the decider is unshipped.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/eval/fixtures/replay_c458.json"


def _load_decider():
    sys.path.insert(0, str(ROOT))
    try:  # RED phase: the decider module is added by the FIX-09..12 commits
        import importlib

        mod = importlib.import_module("src.mcp_server.tools.entity_adjudication")
    except ImportError as exc:
        return None, exc
    if not hasattr(mod, "decide_pair"):
        return None, ImportError("entity_adjudication exposes no decide_pair")
    return mod.decide_pair, None


def _records(pair: dict) -> tuple[dict, dict]:
    a, b = dict(pair["a"]), dict(pair["b"])
    # The adjudication sheet prints payload-identity strings (mailbox, address) in
    # the display-name column; R1's payload comparisons read the canonical fields.
    payload_field = {
        "company_contact": "contactstring",
        "company_location": "addressfull",
    }.get(pair["entity"])
    if payload_field:
        for side in (a, b):
            side.setdefault(payload_field, side.get("name", ""))
    return a, b


def run(as_json: bool = False) -> int:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    decide, missing = _load_decider()
    pairs = fixture["pairs"]
    if decide is None:
        print(
            f"RED: pair decider not importable ({missing}); {len(pairs)} adjudicated "
            "expectations + 15 mechanism cases pending on the A-block."
        )
        return 1

    fails: list[str] = []
    by_class: Counter[str] = Counter()
    for pair in pairs:
        a, b = _records(pair)
        d = decide(pair["entity"], a, b)
        got = d.decision
        ok = (
            (pair["expect"] == "separate" and got == "separate")
            or (pair["expect"] == "merge" and got in ("merge", "merge_proposal"))
            or (pair["expect"] == "human" and got == "human")
        )
        by_class[f"{pair['expect']}:{'ok' if ok else 'FAIL'}"] += 1
        if not ok:
            fails.append(
                f"{pair['pair_id']} ({pair['entity']}) expect={pair['expect']} "
                f"got={got} rule={getattr(d, 'rule', '?')} a={a.get('name')!r} b={b.get('name')!r}"
            )

    mech_ok = 0
    for case in fixture["mechanism_cases"]:
        deployed = case["deployed"]
        if deployed.get("final") is None and deployed.get("after_three_way") is None:
            continue  # no deployed merge to pin
        merged_deployed = bool(deployed.get("det_match") or (deployed.get("final") or 0) >= 0.95)
        if not merged_deployed:
            continue
        a, b = dict(case["a"]), dict(case["b"])
        etype = case["case"].split("/")[0]
        d = decide(etype, a, b)
        # Round 1 pinned EVERY forensics-flagged deployed merge as WRONG. Two
        # of those pairs are sheet KEEP-members (C0 core on both DISH domains;
        # C7 all-9 at company granularity) — the forensics objected to the
        # deployed PROMOTION PATH, not the sheet's own verdict. Those cases
        # carry an explicit sheet_expect + sheet_cite in the fixture; the
        # rest keep the round-1 separate pin unchanged.
        expect = case.get("sheet_expect", "separate")
        if expect == "merge":
            ok = d.decision in ("merge", "merge_proposal")
        else:
            ok = d.decision == "separate"
        by_class[f"mechanism:{'ok' if ok else 'FAIL'}"] += 1
        mech_ok += ok
        if not ok:
            fails.append(
                f"mechanism {case['case']}: expect={expect} got {d.decision} (rule={d.rule})"
            )

    if as_json:
        print(json.dumps({"classes": dict(by_class), "fails": fails}, indent=2))
    else:
        for key, n in sorted(by_class.items()):
            print(f"  {key:24s} {n}")
        print(f"mechanism pins replayed: {mech_ok}")
        if fails:
            print("\nFAILURES:")
            for f in fails[:40]:
                print("  ✗", f)
        verdict = (
            "GREEN — replay acceptance met"
            if not fails
            else f"RED — {len(fails)} expectation failures"
        )
        print(f"\n{verdict}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(run(as_json="--json" in sys.argv))
