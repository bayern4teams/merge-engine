"""Audit-driven verification tiers (appcheck 2026-12-31 line-by-line audit).

The real-data audit (diffbot/zoominfo probes on the deployed bench stack)
found two failure classes the reranker-less HTTP path cannot handle:

1. Byte-identical vendor display names (case/space/legal-suffix noise) fall
   below the auto bar and die as CREATED — 12/38 audited lines. Deterministic
   law: byte-identical normalized text is decided by CODE, not a model.
2. Same-brand-different-entity pairs (chapter vs national org, authorized
   retailer vs brand) cross the auto bar on raw token weight — 5/7 fresh
   MATCHED audited as false merges. Fix: a rerank VERIFY gate on the single
   over-threshold candidate — model-approved or fail-closed CREATED, never a
   silent pass on model failure (owner no-human ruling).

Both tiers are constructor knobs DEFAULTING OFF: knob-absent behavior is
byte-identical to the ratified no-human contract (pinned here and by the
full existing suite).
"""

from __future__ import annotations

from typing import Any

import pytest

from src.orchestrator import er_service as es
from src.orchestrator.er_service import ErService

TDEF = {"thresholds": {"auto_match": 0.9, "review": 0.5}}


def cand(rid: str, score: float, name: str, website: str = "") -> dict[str, Any]:
    attrs: dict[str, Any] = {"name": name}
    if website:
        attrs["website"] = website
    return {"id": rid, "score": score, "attributes": attrs}


def svc(**kw: Any) -> ErService:
    return ErService(None, **kw)  # type: ignore[arg-type]


def decide(s: ErService, candidates: list[dict[str, Any]], name: str = "x") -> dict[str, Any]:
    return s._decide_from_candidates("companies", TDEF, {"attributes": {"name": name}}, candidates)


# ── exact-match pre-pass ──────────────────────────────────────────────────


def test_prepass_off_unchanged_below_bar() -> None:
    out = decide(svc(), [cand("r2", 0.4, "DISH Satellite TV ")], name="DISH Satellite TV")
    assert out["decision"] == "CREATED"


def test_prepass_case_and_space_identity_matches_low_score_row() -> None:
    s = svc(exact_match_prepass=True)
    out = decide(s, [cand("r2", 0.4, "dish  satellite  tv")], name="DISH Satellite TV")
    assert out["decision"] == "MATCHED"
    assert out["id"] == "r2"
    assert out["exact_match"] is True


def test_prepass_legal_suffix_variants_are_identical() -> None:
    s = svc(exact_match_prepass=True)
    out = decide(s, [cand("r5", 0.4, "Southern Alarm")], name="Southern Alarm LLC")
    assert out["decision"] == "MATCHED"
    assert out["id"] == "r5"


def test_prepass_different_entities_not_matched() -> None:
    s = svc(exact_match_prepass=True)
    out = decide(s, [cand("r9", 0.4, "Montrose Ford of Denver")], name="Montrose Ford")
    assert out["decision"] == "CREATED"


def test_prepass_identical_rows_tie_breaks_on_min_id() -> None:
    s = svc(exact_match_prepass=True)
    out = decide(
        s,
        [cand("r7", 0.4, "Dish Network LLC"), cand("r3", 0.4, "dish network")],
        name="DISH NETWORK",
    )
    assert out["decision"] == "MATCHED"
    assert out["id"] == "r3"  # deterministic code tie-break, not model noise


def test_prepass_domain_conflict_blocks_identity() -> None:
    s = svc(exact_match_prepass=True)
    out = decide(
        s,
        [cand("r1", 0.4, "Southern Alarm Inc", website="southernalarminc.com")],
        name="Southern Alarm",
    )
    # probe carries no domain -> name-only identity allowed only when the
    # candidate has no domain either; here evidence differs -> no shortcut.
    assert out["decision"] == "CREATED"
    s2 = svc(exact_match_prepass=True)
    out2 = s2._decide_from_candidates(
        "companies",
        TDEF,
        {"attributes": {"name": "Southern Alarm", "website": "other.com"}},
        [cand("r1", 0.4, "Southern Alarm", website="southernalarminc.com")],
    )
    assert out2["decision"] == "CREATED"


# ── rerank verify gate ────────────────────────────────────────────────────


class FakeReranker:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.closed = False

    def rerank(self, query: str, documents: list[str]) -> list[tuple[int, float]]:
        out = []
        for i, d in enumerate(documents):
            key = query + "\x1f" + d
            if key not in self.scores:
                raise RuntimeError(f"no fake score for {key!r}")
            out.append((i, self.scores[key]))
        return out

    def close(self) -> None:
        self.closed = True


def fake_client_factory(scores: dict[str, float], calls: list[FakeReranker]) -> Any:
    def factory(_cfg: Any) -> FakeReranker:
        c = FakeReranker(scores)
        calls.append(c)
        return c

    return factory


@pytest.fixture
def patch_client(monkeypatch: pytest.MonkeyPatch) -> Any:
    def apply(scores: dict[str, float]) -> list[FakeReranker]:
        calls: list[FakeReranker] = []
        monkeypatch.setattr(es, "_make_reranker_client", fake_client_factory(scores, calls))
        return calls

    return apply


RV = {"client_config": {"model": "m", "base_url": "http://x"}, "auto_merge": 0.77}


def key(name_a: str, site_a: str, name_b: str, site_b: str) -> str:
    return f"{name_a} | {site_a or '-'}\x1f{name_b} | {site_b or '-'}"


def test_verify_off_by_default_no_client(patch_client: Any) -> None:
    calls = patch_client({})  # empty score table: any call would explode
    out = decide(svc(), [cand("c1", 0.95, "Dav Dept of Wisconsin", "dav-wi.org")], name="DAV")
    assert out["decision"] == "MATCHED"
    assert calls == []


def test_verify_rejects_single_over_candidate_as_created(patch_client: Any) -> None:
    calls = patch_client({key("DAV", "", "Dav Dept of Wisconsin", "dav-wi.org"): 0.31})
    s = svc(rerank_verify=dict(RV))
    out = decide(s, [cand("c1", 0.95, "Dav Dept of Wisconsin", "dav-wi.org")], name="DAV")
    assert out["decision"] == "CREATED"  # false-merge class -> fail-closed
    assert out["rerank_rejected"][0]["id"] == "c1"
    assert calls
    assert calls[0].closed


def test_verify_approves_single_over_candidate(patch_client: Any) -> None:
    patch_client({key("Ports Petroleum", "", "Ports Petroleum", "portspetro.com"): 0.88})
    s = svc(rerank_verify=dict(RV))
    out = decide(s, [cand("c1", 0.95, "Ports Petroleum", "portspetro.com")], name="Ports Petroleum")
    assert out["decision"] == "MATCHED"
    assert out["rerank_score"] == pytest.approx(0.88)


def test_verify_tie_resolved_by_single_passing_candidate(patch_client: Any) -> None:
    patch_client(
        {
            key("Ligado", "", "Ligado Networks", "ligado.com"): 0.91,
            key("Ligado", "", "Ligado Holdings LLC", "x.com"): 0.12,
        }
    )
    s = svc(rerank_verify=dict(RV))
    out = decide(
        s,
        [
            cand("c1", 0.95, "Ligado Networks", "ligado.com"),
            cand("c2", 0.93, "Ligado Holdings LLC", "x.com"),
        ],
        name="Ligado",
    )
    # no-human contract: 2+ over -> CREATED... UNLESS the gate leaves exactly
    # one machine-verified pair standing — then that single verified match is
    # a CODE decision, not a human tiebreak.
    assert out["decision"] == "MATCHED"
    assert out["id"] == "c1"


def test_verify_all_below_bar_terminates_created(patch_client: Any) -> None:
    patch_client(
        {
            key("Ligado", "", "Ligado Networks", "ligado.com"): 0.2,
            key("Ligado", "", "Ligado Holdings LLC", "x.com"): 0.3,
        }
    )
    s = svc(rerank_verify=dict(RV))
    out = decide(
        s,
        [
            cand("c1", 0.95, "Ligado Networks", "ligado.com"),
            cand("c2", 0.93, "Ligado Holdings LLC", "x.com"),
        ],
        name="Ligado",
    )
    assert out["decision"] == "CREATED"


def test_verify_model_down_fails_closed(patch_client: Any) -> None:
    patch_client({})  # every call raises
    s = svc(rerank_verify=dict(RV))
    out = decide(s, [cand("c1", 0.95, "DAV", "dav-wi.org")], name="DAV")
    assert out["decision"] == "CREATED"  # model down -> never merge (ruling)
    assert out["rerank_rejected"][0]["score"] is None


def test_verify_without_threshold_refuses_to_run(patch_client: Any) -> None:
    calls = patch_client({})
    s = svc(rerank_verify={"client_config": {"model": "m", "base_url": "http://x"}})
    out = decide(s, [cand("c1", 0.95, "DAV", "")], name="DAV")
    assert out["decision"] == "MATCHED"  # refused knob = legacy path, loudly
    assert calls == []


def test_scale_knobs_reads_raw_merged_dict_not_pydantic_model(monkeypatch):
    """E2E regression (v0.1.3 500): _scale_knobs must map() over the RAW
    merged config dict; the validated Pydantic Config has no .get and its
    model_dump() cannot see the unmodelled er_scale: section."""
    import src.api.er_routes as er

    raw = {
        "er_scale": {"human_path": False, "max_candidates": 40},
        "matching": {
            "er_exact_match_prepass": True,
            "er_rerank_verify": {"auto_merge": 0.77, "max_pairs": 10},
        },
        "reranker": {"base_url": "http://rr:80/rerank"},
    }
    monkeypatch.setattr("src.utils.config_loader.load_raw_config_dict", lambda *a, **k: raw)
    knobs = er._scale_knobs()
    assert knobs["exact_match_prepass"] is True
    assert knobs["blocking_max_candidates"] == 40
    assert knobs["rerank_verify"]["auto_merge"] == 0.77
    assert knobs["rerank_verify"]["client_config"] == {"base_url": "http://rr:80/rerank"}


def test_scale_knobs_empty_when_config_unreadable(monkeypatch):
    import src.api.er_routes as er

    def boom(*a, **k):
        msg = "no config"
        raise FileNotFoundError(msg)

    monkeypatch.setattr("src.utils.config_loader.load_raw_config_dict", boom)
    assert er._scale_knobs() == {}


def test_matched_answer_carries_tier_provenance() -> None:
    """E2E regression: decide() rebuilds the MATCHED answer; it must not
    drop the tier fields the client guide documents (v0.1.4 finding)."""
    from src.orchestrator.er_service import _matched_answer

    plain = _matched_answer({"id": "r1", "score": 0.9, "matched_fields": ["name"]})
    assert plain == {
        "decision": "MATCHED",
        "id": "r1",
        "score": 0.9,
        "matched_fields": ["name"],
        "_status": 200,
    }
    tiered = _matched_answer(
        {
            "id": "r1",
            "score": 0.9,
            "matched_fields": ["name"],
            "exact_match": True,
            "rerank_score": 0.81,
        },
        reason="MATCH_APPEARED",
    )
    assert tiered["exact_match"] is True
    assert tiered["rerank_score"] == 0.81
    assert tiered["reason"] == "MATCH_APPEARED"
    assert "rerank_rejected" not in tiered


def test_prepass_matches_non_latin_identical_rows() -> None:
    """E2E regression (fullcheck 2027-01-01): the exact-identity prepass
    keyed on ASCII-only name keys, so byte-identical Cyrillic/Arabic/Hangul
    rows fell through to rerank verify — where the model scores short
    identical strings below the gate threshold and vetoed true re-acquisitions.
    Identity is a CODE fact: the prepass must see non-Latin names."""
    svc = ErService(None, exact_match_prepass=True)
    tdef = {"thresholds": {"auto_match": 0.9, "review": 0.5}}
    for name, site in (
        ("СпецАвтоматика", "sa.com.ua"),
        ("أكاديمية النور", ""),
        ("스페이스린텍", "spaceliintech-en.com"),
    ):
        attrs = {"name": name, "website": site}
        cands = [{"id": "r:1", "score": 1.0, "attributes": dict(attrs)}]
        out = svc._decide_from_candidates("companies", tdef, {"attributes": dict(attrs)}, cands)
        assert out["decision"] == "MATCHED", (name, out)
        assert out.get("exact_match") is True, (name, out)


def test_prepass_amp_and_and_are_key_equal() -> None:
    """Audit 2027-01-01: '&'-vs-'and' name variants failed the exact key."""
    svc = ErService(None, exact_match_prepass=True)
    tdef = {"thresholds": {"auto_match": 0.9, "review": 0.5}}
    probe = {"attributes": {"name": "Smith and Jones Holdings", "website": "sj.example"}}
    cands = [
        {
            "id": "r:9",
            "score": 0.95,
            "attributes": {"name": "Smith & Jones Holdings", "website": "sj.example"},
        }
    ]
    out = svc._decide_from_candidates("companies", tdef, probe, cands)
    assert out["decision"] == "MATCHED"
    assert out.get("exact_match") is True


def test_prepass_one_edit_name_with_identical_domain() -> None:
    """Audit 2027-01-01: typo probes died at rerank ~0.67 despite a
    byte-identical non-empty website. Domain is company-owned: a
    one-edit-name + identical-site pair is identity decided by CODE."""
    svc = ErService(None, exact_match_prepass=True)
    tdef = {"thresholds": {"auto_match": 0.9, "review": 0.5}}
    probe = {"attributes": {"name": "Telkomsax", "website": "telkomsat.co.id"}}
    cands = [
        {
            "id": "r:3",
            "score": 0.9,
            "attributes": {"name": "Telkomsat", "website": "telkomsat.co.id"},
        }
    ]
    out = svc._decide_from_candidates("companies", tdef, probe, cands)
    assert out["decision"] == "MATCHED"
    assert out.get("exact_match") is True


def test_near_exact_refuses_without_domain_evidence() -> None:
    """Fail-closed halves of the near-exact rule: no domain, two edits,
    or a different domain must NOT reach the 1-edit identity tier."""
    svc = ErService(None, exact_match_prepass=True)
    tdef = {"thresholds": {"auto_match": 0.9, "review": 0.5}}
    cases = [
        (
            {"name": "Telkomsax", "website": ""},  # no domain evidence
            {"name": "Telkomsat", "website": ""},
        ),
        (
            {"name": "Telkomsxx", "website": "telkomsat.co.id"},  # 2 edits
            {"name": "Telkomsat", "website": "telkomsat.co.id"},
        ),
        (
            {"name": "Telkomsax", "website": "other.example"},  # other domain
            {"name": "Telkomsat", "website": "telkomsat.co.id"},
        ),
    ]
    for p_attrs, c_attrs in cases:
        out = svc._decide_from_candidates(
            "companies",
            tdef,
            {"attributes": p_attrs},
            [{"id": "r:3", "score": 0.9, "attributes": c_attrs}],
        )
        assert not out.get("exact_match"), (p_attrs, c_attrs, out)


def test_prepass_name_that_is_a_legal_suffix_word() -> None:
    """zi fullcheck: the company 'Spa' — its whole name is a legal-suffix
    token, trim-to-empty blanked the key and the byte-identical probe
    self-CREATED. Trim must never erase the entire identity."""
    svc = ErService(None, exact_match_prepass=True)
    tdef = {"thresholds": {"auto_match": 0.9, "review": 0.5}}
    attrs = {"name": "Spa", "website": "spainc.ca"}
    cands = [{"id": "zi:9", "score": 1.0, "attributes": dict(attrs)}]
    out = svc._decide_from_candidates("companies", tdef, {"attributes": dict(attrs)}, cands)
    assert out["decision"] == "MATCHED"
    assert out.get("exact_match") is True
