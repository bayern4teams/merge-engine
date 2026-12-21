"""Unit tests for the embeddings-wave S1 cache surface.

1. embedding_cache — the vector store mirroring resolve_cache doctrine
   (content-keyed, degrade-to-miss, model+dims bound into the key).
2. resolve_cache — the S1 addition: ``model_pins`` in the content hash and
   the format-version bump that forces pre-pins entries to cold-miss.

No network, no endpoint: these tests run with serving DOWN (the current
owner-ops state) and stay green — the probe scripts are the serving gates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.mcp_server.tools import embedding_cache, resolve_cache

_MODEL = "test-embed-model"
_DIMS = 4


@pytest.fixture(autouse=True)
def _isolated_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Own cache file per test; the global test-suite cache bypass is turned
    back off so the caches under test are actually exercised."""
    monkeypatch.setattr(embedding_cache, "CACHE_PATH", tmp_path / "emb_cache_test.duckdb")
    monkeypatch.setattr(resolve_cache, "CACHE_PATH", tmp_path / "resolve_cache_test.duckdb")
    monkeypatch.delenv("MERGE_ENGINE_DISABLE_EMBEDDING_CACHE", raising=False)
    monkeypatch.delenv("MERGE_ENGINE_DISABLE_RESOLVE_CACHE", raising=False)


def _rec(rid: str, **fields: Any) -> dict[str, Any]:
    origin, table, row = rid.split(":")
    return {"_origin_id": origin, "_origin_table": table, "_origin_id_row": row, **fields}


class TestVectorKey:
    def test_deterministic(self) -> None:
        assert embedding_cache.vector_key(_MODEL, _DIMS, "abc") == embedding_cache.vector_key(
            _MODEL, _DIMS, "abc"
        )

    def test_bound_to_model_id(self) -> None:
        assert embedding_cache.vector_key(_MODEL, _DIMS, "abc") != embedding_cache.vector_key(
            "other-model", _DIMS, "abc"
        )

    def test_bound_to_dimensions(self) -> None:
        # a dims bump is a full re-embed by owner law: keys must not collide.
        assert embedding_cache.vector_key(_MODEL, _DIMS, "abc") != embedding_cache.vector_key(
            _MODEL, _DIMS + 1, "abc"
        )

    def test_bound_to_text(self) -> None:
        assert embedding_cache.vector_key(_MODEL, _DIMS, "abc") != embedding_cache.vector_key(
            _MODEL, _DIMS, "abd"
        )

    def test_domain_separated_against_naive_concat(self) -> None:
        # ("ab","c") vs ("a","bc") style ambiguity must not collide across
        # field boundaries — the separator makes this structural.
        assert embedding_cache.vector_key("m", _DIMS, "x") != embedding_cache.vector_key(
            f"m{embedding_cache._KEY_SEP}x", _DIMS, ""
        )


class TestGetPut:
    def test_round_trip_is_exact(self) -> None:
        vectors = {"boeing": [1.0, 2.5, 3.25, 4.125], "airbus": [0.0, 0.1, 0.2, 0.3]}
        embedding_cache.put_many(vectors, _MODEL, _DIMS)
        got = embedding_cache.get_many(["boeing", "airbus", "miss"], _MODEL, _DIMS)
        assert got["boeing"] == vectors["boeing"]  # float-exact JSON round trip
        assert got["airbus"] == vectors["airbus"]
        assert "miss" not in got

    def test_empty_inputs(self) -> None:
        assert embedding_cache.get_many([], _MODEL, _DIMS) == {}
        embedding_cache.put_many({}, _MODEL, _DIMS)  # no-op, no raise

    def test_model_isolates_entries(self) -> None:
        embedding_cache.put_many({"t": [1.0, 2.0, 3.0, 4.0]}, _MODEL, _DIMS)
        assert embedding_cache.get_many(["t"], "another-model", _DIMS) == {}

    def test_disable_env_forces_miss(self, monkeypatch: pytest.MonkeyPatch) -> None:
        embedding_cache.put_many({"t": [1.0, 2.0, 3.0, 4.0]}, _MODEL, _DIMS)
        monkeypatch.setenv("MERGE_ENGINE_DISABLE_EMBEDDING_CACHE", "1")
        assert embedding_cache.get_many(["t"], _MODEL, _DIMS) == {}
        monkeypatch.delenv("MERGE_ENGINE_DISABLE_EMBEDDING_CACHE")
        # The switches are deliberately INDEPENDENT: forcing the matching
        # cache cold must not implicitly force vector misses (tests and
        # forensics may legitimately need one cold and the other warm).
        monkeypatch.setenv("MERGE_ENGINE_DISABLE_RESOLVE_CACHE", "1")
        assert embedding_cache.get_many(["t"], _MODEL, _DIMS) != {}

    def test_corrupt_file_degrades_to_miss(self, tmp_path: Path) -> None:
        embedding_cache.put_many({"t": [1.0, 2.0, 3.0, 4.0]}, _MODEL, _DIMS)
        embedding_cache.CACHE_PATH.write_bytes(b"definitely not duckdb")
        assert embedding_cache.get_many(["t"], _MODEL, _DIMS) == {}
        embedding_cache.put_many({"u": [1.0, 2.0, 3.0, 4.0]}, _MODEL, _DIMS)  # no raise

    def test_unwritable_path_never_raises(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        blocked = tmp_path / "blocked"
        blocked.mkdir()
        monkeypatch.setattr(embedding_cache, "CACHE_PATH", blocked)  # a dir is not a database
        embedding_cache.put_many({"t": [1.0, 2.0, 3.0, 4.0]}, _MODEL, _DIMS)
        assert embedding_cache.get_many(["t"], _MODEL, _DIMS) == {}

    def test_off_width_stored_row_treated_as_miss(self) -> None:
        # Poison a row under a valid key with the wrong width: must degrade
        # like a miss, never poison a cosine computation.
        key = embedding_cache.vector_key(_MODEL, _DIMS, "t")
        embedding_cache.put_many({"t": [1.0, 2.0]}, _MODEL, 2)
        with embedding_cache._connect() as con:
            wrong = json.dumps([1.0, 2.0, 3.0])
            con.execute(
                "INSERT INTO embedding_cache (vector_key, model_id, dimensions, vector) "
                "VALUES (?, ?, ?, ?)",
                [key, _MODEL, _DIMS, wrong],
            )
        assert embedding_cache.get_many(["t"], _MODEL, _DIMS) == {}


class TestResolveCacheModelPins:
    def test_format_version_bumped_off_one(self) -> None:
        # v1 entries predate model pins entirely: they must cold-miss, which
        # the payload-embedded version bump achieves.
        assert resolve_cache._CACHE_FORMAT_VERSION != 1

    def test_model_pins_change_the_hash(self) -> None:
        records = [_rec("o1:t:1", name="Boeing")]
        args: Any = ("company", records, {}, None, None, True)
        plain = resolve_cache.content_hash(*args)
        pinned = resolve_cache.content_hash(
            *args,
            model_pins={"embedding": {"model": _MODEL, "dimensions": _DIMS}},
        )
        assert pinned != plain

    def test_pin_content_change_invalidates(self) -> None:
        records = [_rec("o1:t:1", name="Boeing")]
        args: Any = ("company", records, {}, None, None, True)
        pin_a = resolve_cache.content_hash(
            *args, model_pins={"embedding": {"model": _MODEL, "dimensions": _DIMS}}
        )
        pin_b = resolve_cache.content_hash(
            *args, model_pins={"embedding": {"model": "swapped-model", "dimensions": _DIMS}}
        )
        pin_c = resolve_cache.content_hash(
            *args, model_pins={"embedding": {"model": _MODEL, "dimensions": _DIMS + 1}}
        )
        assert len({pin_a, pin_b, pin_c}) == 3

    def test_none_and_empty_pins_agree(self) -> None:
        records = [_rec("o1:t:1", name="Boeing")]
        args: Any = ("company", records, {}, None, None, True)
        assert resolve_cache.content_hash(*args) == resolve_cache.content_hash(*args, model_pins={})
