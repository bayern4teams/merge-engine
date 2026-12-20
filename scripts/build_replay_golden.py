"""Build the golden replay fixture for the wf_c45822d1 acceptance harness (FIX-52).

Reads ONLY committed evidence (read-only) and emits a deterministic JSON fixture:
  - .handoff/REALUSER_adjudication_wf_c45822d1.md  (26 cluster verdicts + 339 pair verdicts)
  - .handoff/forensics_c458/final.json             (12 mechanism cases with field values)

Why a fixture and not the raw spool: `logs/spool/wf_c45822d1.duckdb` is NOT on this
machine (verified at wave open, see FIX_ROUND 2026-12-20). The adjudication sheet is
the owner-reviewed ground truth, so it is the authoritative expectation source; the
fixture carries per-pair record attributes exactly as the evidence records them.

Id convention: run ids `origin_1:diffbot.<entity>:#N` shorten to `<entity>:#N` here;
the pair tables in the sheet identify every pair by `#N` plus name/website/companyid
prefixes, which is all the scorer-level replay needs.

Run:  python scripts/build_replay_golden.py   (rewrites the fixture; committed output)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / ".handoff/REALUSER_adjudication_wf_c45822d1.md"
FORENSICS = ROOT / ".handoff/forensics_c458/final.json"
OUT = ROOT / "tests/eval/fixtures/replay_c458.json"

# section header -> entity, from the sheet's B.x headings
_SECTION_ENTITY = {
    "B.1": "company",
    "B.2": "company_employee_category",
    "B.3": "relation_ship_type",
    "B.4": "company_technographic",
    "B.5": "company_location",
    "B.6": "company_contact",
    "B.7": "company_investor",
    "B.8": "company_experience",
    "B.9": "company_industry",
    "B.10": "company_financial",
    "B.11": "person",
    "B.12": "company_investment_round",
}

# verdict -> expectation code used by the harness
_VERDICT_EXPECT = {
    "AUTO-KEEP-SEPARATE": "separate",
    "AUTO-MERGE-CANDIDATE": "merge",
    "NEEDS-HUMAN": "human",
}

_ID_NAME = re.compile(r"#(\d+) (.*)$")
_WEBSITE_SPLIT = " \u00b7 "  # ' · ' separates name from website in the B.1 cell
_CID = re.compile(r"companyid \((\w{8})\S* \u2260 (\w{8})")
_SAME_CO = re.compile(r"[Ss]ame company (\w{8})")


def _parse_side(cell: str) -> dict[str, str]:
    """'#1024 Directorate of Defense Territory of the Di · —' -> {id,name,website}."""
    cell = cell.strip()
    m = re.match(r"#(\d+)\s?(.*)$", cell)
    if not m:
        raise ValueError(f"unparsable pair cell: {cell!r}")
    rid, rest = m.group(1), m.group(2).strip()
    name, website = rest, ""
    if _WEBSITE_SPLIT in rest:
        name, website = (p.strip() for p in rest.split(_WEBSITE_SPLIT, 1))
        if website == "\u2014":  # em dash = no website
            website = ""
    return {"rid": f"#{rid}", "name": name, "website": website}


def _parse_pairs(lines: list[str]) -> list[dict]:
    pairs = []
    entity = None
    for line in lines:
        head = re.match(r"#### (B\.\d+) (\S+)", line)
        if head:
            entity = _SECTION_ENTITY.get(head.group(1))
            assert entity == head.group(2), f"section/entity drift {head.groups()}"
            continue
        if not line.startswith("| P"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or not re.fullmatch(r"P\d+", cells[0]):
            continue
        pid, conf, a_cell, b_cell, verdict, evidence = (
            cells[0],
            cells[1],
            cells[2],
            cells[3],
            cells[4],
            cells[5],
        )
        try:
            conf_f = float(conf)
        except ValueError:  # B.0 summary tables share the '| P' prefix; only B.x detail rows parse
            continue
        rec = {
            "pair_id": pid,
            "entity": entity,
            "deployed_conf": conf_f,
            "a": _parse_side(a_cell),
            "b": _parse_side(b_cell),
            "verdict": verdict,
            "expect": _VERDICT_EXPECT[verdict],
            "evidence": evidence,
        }
        cid = _CID.search(evidence)
        if cid:
            rec["a"]["companyid_prefix"], rec["b"]["companyid_prefix"] = cid.group(1), cid.group(2)
        else:
            same = _SAME_CO.search(evidence)
            if same:
                rec["a"]["companyid_prefix"] = rec["b"]["companyid_prefix"] = same.group(1)
        pairs.append(rec)
    return pairs


def _parse_clusters(text: str) -> list[dict]:
    clusters = []
    for m in re.finditer(
        r"### (Cluster C\d+) \u00b7 `([0-9a-f]{8})[^\u2026]*\u2026` \u00b7 (\S+) \u00b7 size=(\d+)[^\n]*\n"
        r"(.*?)(?=\n### |\n---|\Z)",
        text,
        re.S,
    ):
        body = m.group(5)
        verdict = re.search(r"\*\*verdict: (KEEP-MERGED|SPLIT|SPLIT-ALL)\*\*", body)
        members = re.search(r"\*\*member ids \((\d+)\):\*\* ([^\n]+)", body)
        clusters.append(
            {
                "cluster": m.group(1),
                "prefix": m.group(2),
                "entity": m.group(3),
                "size": int(m.group(4)),
                "verdict": verdict.group(1) if verdict else None,
                "members": [s.strip() for s in members.group(2).split(",")] if members else [],
            }
        )
    return clusters


def _mechanism_cases() -> list[dict]:
    """The 12 forensics cases: full field values for both sides + deployed components."""
    data = json.loads(FORENSICS.read_text(encoding="utf-8"))
    cases = []
    for entity_group, group in data.items():
        if not isinstance(group, dict):
            continue
        for label, case in group.items():
            if not isinstance(case, dict) or "a" not in case or "b" not in case:
                continue
            fields = {"a": {}, "b": {}}
            for key in ("matched", "mismatched"):
                for f in case.get(key) or []:
                    if isinstance(f, dict) and {"field", "a", "b"} <= f.keys():
                        fields["a"][f["field"]] = f["a"]
                        fields["b"][f["field"]] = f["b"]
            cases.append(
                {
                    "case": f"{entity_group}/{label}",
                    "a_id": case["a"],
                    "b_id": case["b"],
                    "a": fields["a"],
                    "b": fields["b"],
                    "deployed": {
                        k: v
                        for k, v in case.items()
                        if k
                        in (
                            "det_match",
                            "domain_conflict",
                            "model_raw",
                            "after_scorepair",
                            "anchor",
                            "names",
                            "after_three_way",
                            "final",
                            "deployed_w",
                            "rule_heuristic",
                            "after_three_way",
                        )
                    },
                }
            )
    return cases


def main() -> int:
    text = SHEET.read_text(encoding="utf-8")
    sec_b = text[
        text.index("## B. Pending-pair adjudications") : text.index("## C. Automation proposal")
    ]
    sec_d = text[text.index("## D. Cluster") :]
    pairs = _parse_pairs(sec_b.splitlines())
    clusters = _parse_clusters(text)
    moot = re.findall(r"\|\s(P\d+)\s\|[^|]+\|[^|]+\|\s*\*\*(MOOT|LIVE)\*\*", sec_d)
    fixture = {
        "provenance": {
            "built_by": "scripts/build_replay_golden.py",
            "sources": [
                ".handoff/REALUSER_adjudication_wf_c45822d1.md",
                ".handoff/forensics_c458/final.json",
            ],
            "note": (
                "wf_c45822d1.duckdb spool absent on this machine at wave open; expectations are the "
                "owner-reviewed adjudication sheet. Do not hand-edit: rebuild with the script."
            ),
        },
        "pairs": pairs,
        "clusters": clusters,
        "pair_status_after_splits": dict(moot),
        "mechanism_cases": _mechanism_cases(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(fixture, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        f"wrote {OUT.relative_to(ROOT)}: {len(pairs)} pairs, {len(clusters)} clusters, "
        f"{len(fixture['mechanism_cases'])} mechanism cases, {len(moot)} split-status pairs"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
