"""Cross-run vector cache for pinned embeddings (embeddings-wave S1).

Mirrors ``resolve_cache`` doctrine exactly (that module's docstring is the
origin of these rules): storage is a dedicated DuckDB file alongside the
per-run spools, keyed by content — never by run identity — so a hit is only
ever safe, never approximate.

The key binds everything a stored vector depends on
(``vector_key``: format version, model id, dimensions, text). An embedding
vector is meaningful only for that exact triple: a model swap or a dims
bump is a full re-embed by owner law (``EmbeddingConfig.dimensions``
comment in config.yaml — "bump only together with a full re-embed, never
mid-corpus"), and a key that ignored either would replay old-model vectors
as if the new model had produced them.

This module stores NO judgment — only raw model output (the vector). The
matching decisions built on top of it must still be covered by
``resolve_cache.content_hash``'s ``model_pins`` payload (S1): the vector
cache makes embedding cheap, it never makes a matching decision cached.

Every read/write degrades to a miss / no-op on any failure (corrupt file,
missing ``duckdb``, lock contention): a miss means the text is re-embedded,
which is always correct, only slower. This must never be the thing that
breaks a merge run. Loud one-line warnings only — a model *endpoint*
failure is a different, loud path (the client raises; see
``embedding_client``), and never routes through here.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger("merge-engine.tools.embedding_cache")

# Same directory as resolve_cache's file (not imported from orchestrator.spool
# — same layering rationale documented there: keep in sync by convention).
_SPOOL_DIR = Path("logs") / "spool"
CACHE_PATH = _SPOOL_DIR / "_embedding_cache.duckdb"

# Bump when the stored shape or the key recipe changes, so an entry written
# by old code can never be misread as new. Not a precision-relevant value.
_CACHE_FORMAT_VERSION = 1

# Field separator for the key preimage: invisible, never in JSON-legal model
# ids or texts after encoding, and distinct from the separator any future key
# would use — keys are domain-separated by construction, not by luck.
_KEY_SEP = "\x1f"

_CACHE_FORMAT_VERSION_STR = str(_CACHE_FORMAT_VERSION)


def vector_key(model_id: str, dimensions: int, text: str) -> str:
    """sha256 over (format version, model id, dimensions, text).

    ``dimensions`` is in the key even though a well-behaved endpoint cannot
    return a different width under the same model id: a *stored* vector of
    the wrong width is exactly the incomparable-geometry failure
    ``EmbeddingClient.embed`` refuses to mix, so the cache must not mix it
    either.
    """
    preimage = _KEY_SEP.join((_CACHE_FORMAT_VERSION_STR, model_id, str(int(dimensions)), text))
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


def _connect() -> Any:
    import duckdb

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(CACHE_PATH))
    con.execute(
        "CREATE TABLE IF NOT EXISTS embedding_cache ("
        "  vector_key VARCHAR PRIMARY KEY,"
        "  model_id VARCHAR,"
        "  dimensions INTEGER,"
        "  created_at TIMESTAMP DEFAULT current_timestamp,"
        "  vector JSON"
        ")"
    )
    return con


def _reads_disabled() -> bool:
    # Own switch: the ANN/matching code under test must exercise its real
    # vector path, exactly as MERGE_ENGINE_DISABLE_RESOLVE_CACHE forces the
    # matching cache to miss. Both are honoured: forensic scripts set the
    # resolve one to prove "the shipped code path itself produced this".
    return bool(
        os.environ.get("MERGE_ENGINE_DISABLE_EMBEDDING_CACHE")
        or os.environ.get("MERGE_ENGINE_DISABLE_RESOLVE_CACHE")
    )


def get_many(texts: list[str], model_id: str, dimensions: int) -> dict[str, list[float]]:
    """Cached vectors for ``texts``; anything absent (or unreadable) is a miss.

    A stored vector whose length disagrees with ``dimensions`` is treated as
    a miss and skipped — a corrupt row must degrade the same way a missing
    one does (re-embed), never poison a cosine computation.
    """
    if not texts or _reads_disabled():
        return {}
    keys = {text: vector_key(model_id, dimensions, text) for text in texts}
    found: dict[str, list[float]] = {}
    try:
        with _connect() as con:
            placeholders = ", ".join("?" for _ in keys)
            rows = con.execute(
                f"SELECT vector_key, vector FROM embedding_cache "
                f"WHERE vector_key IN ({placeholders})",
                list(keys.values()),
            ).fetchall()
        by_key = {row[0]: row[1] for row in rows}
        for text, key in keys.items():
            raw = by_key.get(key)
            if raw is None:
                continue
            vector = json.loads(raw)
            if not isinstance(vector, list) or len(vector) != dimensions:
                continue
            found[text] = [float(v) for v in vector]
    except Exception as exc:  # never let a cache read break a merge run
        logger.warning("embedding_cache read failed (%s) — treating all lookups as misses.", exc)
        return {}
    return found


def put_many(vectors: dict[str, list[float]], model_id: str, dimensions: int) -> None:
    """Store freshly embedded vectors. Best-effort: a write failure is
    logged, not raised — the caller already paid for the embed."""
    if not vectors:
        return
    try:
        with _connect() as con:
            for text, vector in vectors.items():
                if len(vector) != dimensions:
                    continue  # never store an off-width vector under an on-width key
                con.execute(
                    "DELETE FROM embedding_cache WHERE vector_key = ?",
                    [vector_key(model_id, dimensions, text)],
                )
                con.execute(
                    "INSERT INTO embedding_cache (vector_key, model_id, dimensions, vector) "
                    "VALUES (?, ?, ?, ?)",
                    [
                        vector_key(model_id, dimensions, text),
                        model_id,
                        int(dimensions),
                        json.dumps(vector),
                    ],
                )
    except Exception as exc:  # never let a cache write break a merge run
        logger.warning("embedding_cache write failed (%s) — continuing uncached.", exc)
