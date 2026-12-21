"""Field-mapping embedding shortlists — PROPOSALS ONLY (embeddings wave S4).

Scope law (dispatch S4): embeddings may shortlist FIELD MAPPING candidates,
and until the p22 bake-off gate (scripts/p22_field_mapping_bakeoff.py,
hybrid precision >= 0.933 on the vendored google_v1 truth) is green and the
owner ratifies, these ranked lists exist ONLY in the gate payload — never
consumed by ``map_fields``, never auto-accepted anywhere in the pipeline.
The rename-path shortlist is round 4 (behind FIX-58/F2); this module must
not be imported from identity/concept-rename code.

Design: dependency-injected ``embed``/``rerank`` callables, so the module
is hermetic in tests (fake callables) and production passes the pinned
FIX-17 ``EmbeddingClient`` (vector-cache-backed) / ``RerankerClient`` —
this module never builds or forks a client itself (law 5). Cosine ranking
in numpy, deterministic order: score desc, then insertion order, with the
destination-table order given by the caller (primary table first — the
same tie-preference convention ``map_fields`` itself uses).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

EmbedFn = Callable[[Sequence[str]], list[list[float]]]
RerankFn = Callable[[str, Sequence[str]], list[float]]


def _unit(vec: list[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float64)
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm else arr


def build_field_shortlists(
    source_fields: Sequence[tuple[str, str]],
    dest_fields: Sequence[tuple[str, str]],
    *,
    embed: EmbedFn,
    top_k: int,
    rerank: RerankFn | None = None,
    rerank_n: int = 0,
) -> dict[str, list[dict[str, Any]]]:
    """Rank destination-column candidates per source field (proposals only).

    Parameters
    ----------
    source_fields : [(key, text)]
        Caller-built canonical text (e.g. ``column_name`` + sample values)
        keyed by the unified field name.
    dest_fields : [(key, text)]
        Destination columns in candidate-priority order (primary table
        first); text built the same way so both sides embed alike.
    embed : callable
        texts -> vectors. Injected; production wires the pinned
        EmbeddingClient through the vector cache. Raises LOUD on endpoint
        failure — this module never swallows it (law 3, no degraded-quiet).
    top_k : int
        Shortlist width kept per source field.
    rerank, rerank_n : optional hybrid arm
        When given, the top ``rerank_n`` cosine candidates per source are
        re-scored by the reranker (query = source text, one docs batch per
        source) and the shortlist is re-ordered by rerank score (ties keep
        cosine order). Rerank scores are NOT calibrated against anything —
        the payload says "suggestion", and that is load-bearing.
    """
    if not source_fields or not dest_fields:
        return {}

    src_keys = [k for k, _t in source_fields]
    dst_keys = [k for k, _t in dest_fields]
    src_vecs = np.stack([_unit(v) for v in embed([t for _k, t in source_fields])])
    dst_vecs = np.stack([_unit(v) for v in embed([t for _k, t in dest_fields])])
    sims = src_vecs @ dst_vecs.T  # (n_src, n_dst); caller order breaks ties

    shortlists: dict[str, list[dict[str, Any]]] = {}
    for i, src_key in enumerate(src_keys):
        order = np.argsort(-sims[i], kind="stable")[: max(top_k, rerank_n)]
        cand_idx = [int(j) for j in order if sims[i][j] > 0.0][: max(top_k, rerank_n)]
        entries: list[dict[str, Any]] = [
            {
                "dest": dst_keys[j],
                "cosine": round(float(sims[i][j]), 6),
                "rerank": None,
            }
            for j in cand_idx
        ]
        if rerank is not None and rerank_n and entries:
            window = entries[:rerank_n]
            scores = rerank(
                source_fields[i][1],
                [dest_fields[j][1] for j in cand_idx[:rerank_n]],
            )
            if len(scores) != len(window):
                raise RuntimeError(
                    f"rerank arm returned {len(scores)} scores for "
                    f"{len(window)} candidates — refusing to shortlist on a "
                    "partial answer (no degraded-quiet mode)."
                )
            for entry, score in zip(window, scores, strict=True):
                entry["rerank"] = round(float(score), 6)
            # stable re-order by rerank score desc; ties keep cosine order
            window.sort(key=lambda e: -(e["rerank"] if e["rerank"] is not None else 0.0))
            entries = window + entries[rerank_n:]
        shortlists[src_key] = entries[: max(top_k, 1)]
    return shortlists
