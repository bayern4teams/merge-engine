"""S2 ANN retrieval tier — hermetic behaviour tests (fake endpoint).

The real embedding endpoint is a private LAN address that is DOWN in this
era (owner ops), so every test here injects a deterministic fake client into
the exported ``embedding_candidate_pairs`` / the impl's client factory. The
LIVE recall gate lives in tests/eval/test_ann_recall_gate.py (skips loudly
while serving is down).

Doctrine pinned here: ANN pairs are UNIONED as proposals (never a
replacement, FS stays the scorer), the vector cache takes the second call,
and enabling the knob never constructs a client on the off path.
"""

from __future__ import annotations

import asyncio
import math
from pathlib import Path

import pytest

from src.mcp_server.tools import embedding_cache
from src.mcp_server.tools import resolve_entities as re_mod


class FakeEmbedClient:
    """Bag-of-characters embedder: deterministic, no network. Cosine between
    near-anagram names lands ~1.0, unrelated text sits far below."""

    model_name = "fake-embed-2026-12"
    dimensions = 26  # a..z counts

    def __init__(self, config=None) -> None:  # mirrors EmbeddingClient(cfg)
        self.embed_calls = 0

    def close(self) -> None:
        pass

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embed_calls += 1
        out = []
        for t in texts:
            vec = [0.0] * self.dimensions
            for ch in t.lower():
                idx = ord(ch) - ord("a")
                if 0 <= idx < self.dimensions:
                    vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


def _rec(rid: str, name: str, **extra) -> dict:
    origin, table, row = rid.split(":")
    return {
        "_origin_id": origin,
        "_origin_table": table,
        "_origin_id_row": row,
        "name": name,
        **extra,
    }


@pytest.fixture(autouse=True)
def _isolated_vector_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embedding_cache, "CACHE_PATH", tmp_path / "emb_test.duckdb")
    monkeypatch.delenv("MERGE_ENGINE_DISABLE_EMBEDDING_CACHE", raising=False)
    # matching cache stays OFF here (vector cache above stays live — the two
    # switches are deliberately independent): a cross-run matching hit would
    # skip candidate generation and make these tests assert nothing.
    monkeypatch.setenv("MERGE_ENGINE_DISABLE_RESOLVE_CACHE", "1")


PLANTED = (_rec("a:t:1", "Beynirmak Group"), _rec("b:t:2", "Makgroupe Beynir"))
FAR = (_rec("c:t:3", "Kwangju Municipal Waterworks"), _rec("d:t:4", "Zephyr QX Holdings"))
# Padding so blocking actually bites (tiny inputs fall back to all-pairs):
PADDING = tuple(_rec(f"p:t:{i}", f"Kwanta Vexmark {i}") for i in range(60))


def _with_padding(pair: tuple[dict, dict]) -> list[dict]:
    return [dict(r) for r in pair] + [dict(r) for r in PADDING]


class TestEmbeddingCandidatePairs:
    def test_planted_cross_block_twin_is_proposed(self) -> None:
        corpus = _with_padding(PLANTED)
        # Token blocking (auto and exact-name) cannot see this pair across a
        # realistic corpus — disjoint tokens, no shared block — while the
        # character-mass of the two names is ~0.97 cosine. The planted blind
        # spot the ANN tier exists to cover.
        for blocking_keys in (None, ["name"]):
            token_edges = {
                (min(a, b), max(a, b))
                for a, b, _, _ in re_mod._generate_candidate_pairs(corpus, blocking_keys)
            }
            planted_edge = ("a:t:1", "b:t:2")
            assert planted_edge not in token_edges, (
                f"planted pair must be invisible to token blocking (keys={blocking_keys})"
            )
        ann_pairs = set(
            re_mod.embedding_candidate_pairs(
                corpus, client=FakeEmbedClient(), top_k=3, similarity=0.8
            )
        )
        assert ("a:t:1", "b:t:2") in ann_pairs, (
            "planted semantic twin must be proposed by the ANN tier"
        )

    def test_far_pairs_are_not_proposed(self) -> None:
        pairs = re_mod.embedding_candidate_pairs(
            [dict(r) for r in FAR], client=FakeEmbedClient(), top_k=2, similarity=0.8
        )
        assert pairs == []

    def test_pairs_are_ordered_and_deduped(self) -> None:
        recs = [
            dict(_rec("a:t:1", "Acme Robotics")),
            dict(_rec("b:t:2", "Robotics Acme Corporation")),
        ]
        pairs = re_mod.embedding_candidate_pairs(
            recs, client=FakeEmbedClient(), top_k=5, similarity=0.2
        )
        assert all(a <= b for a, b in pairs)
        assert len(pairs) == len(set(pairs))

    def test_vector_cache_serves_the_second_call(self) -> None:
        client_a = FakeEmbedClient()
        recs = [dict(r) for r in (*PLANTED, *FAR)]
        re_mod.embedding_candidate_pairs(recs, client=client_a, top_k=2, similarity=0.8)
        assert client_a.embed_calls == 1
        client_b = FakeEmbedClient()
        re_mod.embedding_candidate_pairs(recs, client=client_b, top_k=2, similarity=0.8)
        assert client_b.embed_calls == 0, "second run must be served entirely from the vector cache"

    def test_client_without_pins_is_refused_loudly(self) -> None:
        class NoPins:
            def embed(self, texts):  # pragma: no cover - must not be reached
                raise AssertionError("must not embed before the pin check passes")

        with pytest.raises(RuntimeError, match="pin"):
            re_mod.embedding_candidate_pairs(
                [dict(r) for r in (*PLANTED, *FAR)], client=NoPins(), top_k=2, similarity=0.8
            )


class TestImplUnionWiring:
    def test_off_path_never_constructs_a_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import src.llm.embedding_client as ec

        def _boom(config):
            raise AssertionError("knob-off path must not construct an EmbeddingClient")

        monkeypatch.setattr(ec, "EmbeddingClient", _boom)
        result = asyncio.run(
            re_mod.resolve_entities_impl(
                entity_type="company",
                records=[dict(r) for r in (*PLANTED, *FAR)],
                llm_config=None,
                matching_config=None,
            )
        )
        assert "clusters" in result

    def test_enabled_tier_unions_pairs_into_candidate_generation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import src.llm.embedding_client as ec

        monkeypatch.setattr(ec, "EmbeddingClient", lambda config: FakeEmbedClient())
        captured: dict = {}
        real_gen = re_mod._generate_candidate_pairs

        def spy(records, blocking_keys=None, *, extra_pairs=None, **kw):
            captured["extra_pairs"] = list(extra_pairs or ())
            return real_gen(records, blocking_keys, extra_pairs=extra_pairs, **kw)

        monkeypatch.setattr(re_mod, "_generate_candidate_pairs", spy)
        result = asyncio.run(
            re_mod.resolve_entities_impl(
                entity_type="company",
                records=[dict(r) for r in (*PLANTED, *FAR)],
                llm_config=None,
                matching_config={
                    "ann_blocking_enabled": True,
                    "ann_blocking_min_records": 2,
                    "ann_blocking_top_k": 2,
                    "ann_blocking_similarity": 0.8,
                    "embedding_config": {"model": FakeEmbedClient.model_name, "dimensions": 26},
                },
            )
        )
        assert ("a:t:1", "b:t:2") in captured["extra_pairs"], (
            "the ANN tier's proposal must reach _generate_candidate_pairs as extra_pairs"
        )
        assert "clusters" in result

    def test_enabled_tier_puts_model_pins_in_the_cache_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import src.llm.embedding_client as ec

        monkeypatch.setattr(ec, "EmbeddingClient", lambda config: FakeEmbedClient())
        captured: dict = {}
        real_hash = re_mod.resolve_cache.content_hash

        def spy_hash(*args, **kw):
            captured["model_pins"] = kw.get("model_pins")
            return real_hash(*args, **kw)

        monkeypatch.setattr(re_mod.resolve_cache, "content_hash", spy_hash)
        asyncio.run(
            re_mod.resolve_entities_impl(
                entity_type="company",
                records=[dict(r) for r in (*PLANTED, *FAR)],
                llm_config=None,
                matching_config={
                    "ann_blocking_enabled": True,
                    "ann_blocking_min_records": 2,
                    "ann_blocking_top_k": 2,
                    "ann_blocking_similarity": 0.8,
                    "embedding_config": {"model": FakeEmbedClient.model_name, "dimensions": 26},
                },
            )
        )
        assert captured["model_pins"] == {
            "embedding": {"model": FakeEmbedClient.model_name, "dimensions": 26}
        }

    def test_down_endpoint_is_a_loud_skip_not_a_crash(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        import src.llm.embedding_client as ec

        class DownClient:
            model_name = "fake-embed-2026-12"
            dimensions = 26

            def __init__(self, config):
                pass

            def close(self):
                pass

            def embed(self, texts):
                raise ConnectionError("endpoint down (simulated)")

        monkeypatch.setattr(ec, "EmbeddingClient", lambda config: DownClient(config))
        with caplog.at_level("WARNING"):
            result = asyncio.run(
                re_mod.resolve_entities_impl(
                    entity_type="company",
                    records=[dict(r) for r in (*PLANTED, *FAR)],
                    llm_config=None,
                    matching_config={
                        "ann_blocking_enabled": True,
                        "ann_blocking_min_records": 2,
                        "ann_blocking_top_k": 2,
                        "ann_blocking_similarity": 0.8,
                        "embedding_config": {"model": "fake", "dimensions": 26},
                    },
                )
            )
        assert "clusters" in result
        assert any("ANN blocking SKIPPED" in r.getMessage() for r in caplog.records)
