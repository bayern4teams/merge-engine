#!/usr/bin/env python3
"""Owner/verifier harness — embeddings wave S4 gate (p22 field-mapping bake-off).

Rebuilds the google_v1 bake-off on the S0-vended truth
(tests/eval/fixtures/p22_google_v1/truth/mapping.csv — approved_truth_sha256
9aa87b66…) and compares three field-mapping candidate arms per source
column, top-1 against the owner-approved expected mapping (alternatives
count as correct):

  token   — snake-token overlap baseline (no serving needed)
  embed   — embedding cosine shortlist top-1  (needs :8001 + vector cache)
  hybrid  — embed top-N re-scored by the reranker (needs :8001 AND :8002)

Gate law (dispatch S4): the HYBRID arm must reach precision >= 0.933 before
ANY auto-accept of embedding shortlists becomes a pipeline default. Until
then these lists are ranked suggestions in this report's payload only —
map_fields consumes nothing. The rename path is round 4, not here.

Exit codes: 0 = hybrid green (>= floor), 1 = hybrid red,
2 = inputs missing (sources and/or serving down) — fix and rerun.

Sources: the run's raw_data/db_*.sqlite are NOT vendored (they live in the
bench workspace; --benchmark-root points at the directory containing
raw_data/). Destination vocabulary comes from the vended destination/ddl.sql.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "eval" / "fixtures" / "p22_google_v1"
PRECISION_FLOOR = 0.933  # dispatch S4 — the harness only REPORTS


def _token_arm(src_tokens: set[str], candidates: list[str]) -> str | None:
    best, best_score = None, 0
    for cand in candidates:
        overlap = len(src_tokens & set(re.split(r"[._]", cand.lower())))
        if overlap > best_score:
            best, best_score = cand, overlap
    return best if best_score else None


def main() -> int:
    ap = argparse.ArgumentParser(description="p22 google_v1 field-mapping bake-off")
    ap.add_argument(
        "--benchmark-root",
        type=Path,
        default=None,
        help="dir containing raw_data/db_{core,finance,crm}.sqlite (bench workspace)",
    )
    ap.add_argument("--json", type=Path, default=None, help="write gate payload JSON here")
    args = ap.parse_args()

    sys.path.insert(0, str(ROOT))

    mapping_path = FIXTURE / "truth" / "mapping.csv"
    if not mapping_path.exists():
        print(f"RED: vended truth missing at {mapping_path}", file=sys.stderr)
        return 1
    rows = list(csv.DictReader(mapping_path.read_text("utf-8").splitlines()))
    expected = {
        (r["origin"], r["table"], r["source_column"]): r["expected"]
        for r in rows
        if r["expected"] != "UNMAPPED"
    }
    unmapped_keys = {
        (r["origin"], r["table"], r["source_column"]) for r in rows if r["expected"] == "UNMAPPED"
    }
    acceptable = {
        (r["origin"], r["table"], r["source_column"]): {
            a.strip() for a in r["alternatives"].split("|") if a.strip()
        }
        | {r["expected"]}
        for r in rows
        if r["expected"] != "UNMAPPED"
    }

    ddl_text = (FIXTURE / "destination" / "ddl.sql").read_text("utf-8")
    dest_cols: list[str] = []
    for m in re.finditer(r'CREATE TABLE\s+(?:\w+\.)?"?(\w+)"?\s*\((.*?)\);', ddl_text, re.S):
        table, body = m.group(1), m.group(2)
        for line in body.splitlines():
            cm = re.match(r'^"?(\w+)"?\s+\w', line.strip().rstrip(","))
            col = cm.group(1) if cm else ""
            if col and col.upper() not in {
                "PRIMARY",
                "FOREIGN",
                "UNIQUE",
                "CHECK",
                "CONSTRAINT",
            }:
                dest_cols.append(f"{table}.{col}")
    if not dest_cols:
        print("RED: destination/ddl.sql yielded no columns — parser broken.", file=sys.stderr)
        return 1

    root = args.benchmark_root
    if root is None or not (root / "raw_data").is_dir():
        print(
            "INPUTS MISSING: --benchmark-root with raw_data/db_*.sqlite is required "
            "(the sqlite sources are NOT vendored — they live in the bench workspace "
            "on 10.10.9.41). Rerun there with --benchmark-root <bench workspace>.\n"
            "Until this harness runs on real sources AND the hybrid arm is >= "
            f"{PRECISION_FLOOR} precision, embedding shortlists stay gate-payload "
            "suggestions — no auto-accept.",
            file=sys.stderr,
        )
        return 2

    # ---- read source columns + samples ------------------------------------
    from src.mcp_server.tools.field_shortlists import build_field_shortlists

    sources: list[tuple[tuple[str, str, str], str]] = []  # (key, text)
    for db in sorted((root / "raw_data").glob("db_*.sqlite")):
        origin = db.stem  # db_core etc.
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            tables = [
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
                if not r[0].startswith("sqlite_")
            ]
            for table in tables:
                cols = [r[1] for r in con.execute(f"PRAGMA table_info('{table}')")]
                for col in cols:
                    try:
                        samples = [
                            str(r[0])
                            for r in con.execute(
                                f'SELECT DISTINCT "{col}" FROM "{table}" '
                                f'WHERE "{col}" IS NOT NULL LIMIT 3'
                            )
                        ]
                    except sqlite3.Error:
                        samples = []
                    text = " ".join([f"{table} {col}", *samples])
                    sources.append(((origin, table, col), text))
        finally:
            con.close()

    results: dict[str, dict[str, float | int | None]] = {}

    def _score_arm(name: str, picks: dict[tuple[str, str, str], str | None]) -> None:
        tp = mapped = fp_unmapped = 0
        for key, _ in sources:
            pick = picks.get(key)
            if key in unmapped_keys and pick is not None:
                fp_unmapped += 1
            if pick is None or key not in expected:
                continue
            mapped += 1
            if pick in acceptable[key]:
                tp += 1
        merged = mapped + fp_unmapped
        results[name] = {
            "precision": round(tp / merged, 4) if merged else None,
            "recall": round(tp / max(len(expected), 1), 4),
            "top1_selected": merged,
            "correct": tp,
            "wrong_on_unmapped": fp_unmapped,
        }

    # token arm
    _score_arm(
        "token",
        {
            key: _token_arm(set(re.split(r"[._]", text.split(" ")[0])), dest_cols)
            for key, text in sources
        },
    )

    # embed + hybrid arms (need serving)
    from src.utils.config_loader import load_config

    cfg = load_config()
    missing = []
    if cfg.embedding is None or cfg.reranker is None:
        missing.append("embedding/reranker config sections")
    else:
        import httpx

        for section, url in (
            ("embedding", cfg.embedding.base_url),
            ("reranker", cfg.reranker.base_url),
        ):
            if not url:
                missing.append(f"{section} url")
                continue
            try:
                httpx.get(url.rstrip("/") + "/models", timeout=4.0)
            except Exception:
                missing.append(f"{section} endpoint {url}")
    if missing:
        print(
            "INPUTS MISSING: "
            + "; ".join(missing)
            + " — owner ops brings 10.10.9.45:8001/8002 up; rerun when both answer.\n"
            "token-arm partial result: " + json.dumps(results["token"]),
            file=sys.stderr,
        )
        return 2

    from src.llm.embedding_client import EmbeddingClient, RerankerClient
    from src.mcp_server.tools import embedding_cache

    assert cfg.embedding is not None and cfg.reranker is not None  # missing-path returned above
    ecfg = cfg.embedding.model_dump()
    rcfg = cfg.reranker.model_dump()
    eclient = EmbeddingClient(ecfg)
    rclient = RerankerClient(rcfg)
    dims = int(getattr(cfg.embedding, "dimensions", 0) or 0)

    def embed(texts: Sequence[str]) -> list[list[float]]:
        texts = list(texts)
        model = str(ecfg.get("model") or "")
        cached = embedding_cache.get_many(texts, model, dims)
        need = [t for t in texts if t not in cached]
        fresh = eclient.embed(need) if need else []
        if need:
            embedding_cache.put_many(dict(zip(need, fresh, strict=True)), model, dims)
        out: list[list[float]] = []
        fresh_it = iter(fresh)
        for t in texts:
            out.append(cached[t] if t in cached else list(next(fresh_it)))
        return out

    def rerank(query: str, docs: Sequence[str]) -> list[float]:
        docs_l = list(docs)
        ranked = rclient.rerank(query, docs_l)
        by_doc = {docs_l[idx]: score for idx, score in ranked}
        return [by_doc.get(d, 0.0) for d in docs_l]

    dest_texts = dest_cols
    try:
        embed_lists = build_field_shortlists(
            [(repr(k), t) for k, t in sources],
            [(c, c) for c in dest_texts],
            embed=embed,
            top_k=cfg.matching.field_shortlist_top_k,
        )
        _score_arm(
            "embed",
            {k: (v[0]["dest"] if (v := embed_lists.get(repr(k))) else None) for k, _t in sources},
        )
        hybrid_lists = build_field_shortlists(
            [(repr(k), t) for k, t in sources],
            [(c, c) for c in dest_texts],
            embed=embed,
            top_k=cfg.matching.field_shortlist_top_k,
            rerank=rerank,
            rerank_n=cfg.matching.field_shortlist_rerank_n,
        )
        _score_arm(
            "hybrid",
            {k: (v[0]["dest"] if (v := hybrid_lists.get(repr(k))) else None) for k, _t in sources},
        )
    finally:
        eclient.close()
        rclient.close()

    print(
        f"\n{'arm':>7} {'precision':>9} {'recall':>7} {'top1':>5} {'correct':>7} {'FP-unmapped':>11}"
    )
    for arm, r in results.items():
        print(
            f"{arm:>7} {r['precision']!s:>9} {r['recall']!s:>7} "
            f"{r['top1_selected']:>5} {r['correct']:>7} {r['wrong_on_unmapped']:>11}"
        )
    payload = {
        "fixture": "p22_google_v1",
        "approved_truth_sha256": "9aa87b66fdba88b6ef3854fa0099757f17705f384fa6a4360447942463a7d5a1",
        "expected_mappings": len(expected),
        "precision_floor": PRECISION_FLOOR,
        "arms": results,
        "embedding_model": ecfg.get("model"),
        "reranker_model": rcfg.get("model"),
    }
    if args.json:
        args.json.write_text(json.dumps(payload, indent=2), "utf-8")
        print(f"gate payload written: {args.json}")
    hyb = results["hybrid"]["precision"]
    if hyb is None or hyb < PRECISION_FLOOR:
        print(
            f"\nRED: hybrid arm precision {hyb} < {PRECISION_FLOOR}. Shortlists stay "
            "gate-payload suggestions; auto-accept stays banned; owner decision required.",
            file=sys.stderr,
        )
        return 1
    print(
        f"\nGREEN: hybrid arm precision {hyb} >= {PRECISION_FLOOR}. Auto-accept MAY be "
        "ratified by the owner — nothing in this repo flips by itself (law 1)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
