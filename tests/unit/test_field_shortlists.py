"""S4 hermetic tests — field-mapping embedding shortlists (proposals only).

Fake embed/rerank callables (dependency injection is the module's design);
no serving, no endpoints. Scope laws under test: the module never builds a
client (law 5 — FIX-17 surface stays single), candidate priority follows
caller order on ties (map_fields convention), the rerank arm refuses a
partial answer (law 3), and nothing here touches map_fields or identity
code (S4 scope: field mapping only; rename path = round 4).
"""

from __future__ import annotations

import pytest

from src.mcp_server.tools import field_shortlists as fs


def _fake_embed(table: dict[str, list[float]]):
    def embed(texts):
        return [table[t] for t in texts]

    return embed


SRC = [("email_col", "email_addr user_email"), ("name_col", "company_name title")]
DST = [
    ("company.email", "company.email"),
    ("company.name", "company.name"),
    ("finance.amount", "finance.amount"),
]


def test_cosine_ranking_and_top_k():
    vecs = {
        "email_addr user_email": [1.0, 0.0, 0.0],
        "company_name title": [0.0, 1.0, 0.0],
        "company.email": [1.0, 0.0, 0.0],
        "company.name": [0.0, 1.0, 0.0],
        "finance.amount": [0.0, 0.0, 1.0],
    }
    out = fs.build_field_shortlists(SRC, DST, embed=_fake_embed(vecs), top_k=2)
    assert out["email_col"][0]["dest"] == "company.email"
    assert out["name_col"][0]["dest"] == "company.name"
    # zero-cosine candidates (company.name, finance.amount) are NOT proposed
    assert len(out["email_col"]) == 1
    assert all(e["dest"] != "finance.amount" for e in out["email_col"])


def test_tie_prefers_caller_order_primary_table_first():
    vecs = {
        "a b": [1.0, 0.0],
        "t1.x": [0.7, 0.7],
        "t2.x": [0.7, 0.7],
    }
    out = fs.build_field_shortlists(
        [("s", "a b")], [("t1.x", "t1.x"), ("t2.x", "t2.x")], embed=_fake_embed(vecs), top_k=2
    )
    assert [e["dest"] for e in out["s"]] == ["t1.x", "t2.x"]
    assert out["s"][0]["cosine"] == out["s"][1]["cosine"]


def test_rerank_arm_reorders_and_stamps_scores():
    vecs = {
        "q text": [1.0, 0.0],
        "near": [0.9, 0.1],
        "far": [0.8, 0.2],
    }
    calls = []

    def rerank(query, docs):
        calls.append((query, list(docs)))
        # reranker disagrees with cosine: second candidate wins
        return [0.4, 0.9]

    out = fs.build_field_shortlists(
        [("s", "q text")],
        [("near", "near"), ("far", "far")],
        embed=_fake_embed(vecs),
        top_k=2,
        rerank=rerank,
        rerank_n=2,
    )
    assert [e["dest"] for e in out["s"]] == ["far", "near"]
    assert out["s"][0]["rerank"] == 0.9
    assert out["s"][1]["rerank"] == 0.4
    assert calls[0][0] == "q text"


def test_rerank_partial_answer_raises_loudly():
    vecs = {"q": [1.0, 0.0], "a": [0.9, 0.1], "b": [0.8, 0.2]}

    def bad_rerank(query, docs):
        return [0.5]  # one score for two candidates

    with pytest.raises(RuntimeError, match="partial answer"):
        fs.build_field_shortlists(
            [("s", "q")],
            [("a", "a"), ("b", "b")],
            embed=_fake_embed(vecs),
            top_k=2,
            rerank=bad_rerank,
            rerank_n=2,
        )


def test_empty_inputs_and_zero_cosine():
    assert fs.build_field_shortlists([], DST, embed=lambda t: [], top_k=3) == {}
    assert fs.build_field_shortlists(SRC, [], embed=lambda t: [], top_k=3) == {}

    vecs = {"a b": [0.0, 1.0], "x": [1.0, 0.0]}
    out = fs.build_field_shortlists([("s", "a b")], [("x", "x")], embed=_fake_embed(vecs), top_k=3)
    assert out["s"] == []  # orthogonal = not proposed


def test_module_builds_no_clients_and_map_fields_untouched():
    import inspect

    src = inspect.getsource(fs)
    # (docstring mentions the FIX-17 names; what must be absent is any import
    # or construction — the module receives injected callables only)
    assert "src.llm" not in src
    assert "embedding_client" not in src.split('"""')[2]
    assert "EmbeddingClient(" not in src
    assert "RerankerClient(" not in src
    mf = inspect.getsource(__import__("src.mcp_server.tools.map_fields", fromlist=["map_fields"]))
    assert "field_shortlists" not in mf  # proposals live in the gate payload only
