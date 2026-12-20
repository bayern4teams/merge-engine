"""Round-2 P2-2: full-path E2E acceptance — blocking -> decide_pair ->
clustering -> guards — on synthetic deterministic fixtures (LLM off, no
network, no corpus data).

Why this file exists (round-2 punch list): the pair-level harness
(tests/eval/test_replay_c458.py) injects `name=` fields and never runs
blocking, so the two largest shipped regressions of the wave — a block cap
that split byte-identical duplicates, and a decider that was name-blind on
live rows carrying the name in `surfaceform` — were structurally invisible to
it. This test drives the REAL pipeline function with raw records, exactly as
a run does. Every fixture is synthetic and general (law: rules general,
fixtures are fixtures); each scenario is the c458 adjudication class it
ports from, named in its comment.

Red-at-tip disclosures (round-2): scenarios 2 (cap recall), 3 (brand
extension clustering), 4 (name-field resolution) and 6 (brand/retailer +
brand cross-domain) are expected RED at 15cc57e — see FIX_ROUND r2 evidence.
"""

import asyncio

import pytest

from src.mcp_server.tools import resolve_cache as RC
from src.mcp_server.tools.resolve_entities import resolve_entities_impl
from src.utils.config_loader import MatchingConfig


# Deterministic offline path: no resolve cache reads/writes anywhere.
# Per-test monkeypatch (NOT module scope — a module-level assignment would
# leak a dead cache into every later test in the process; docs/LESSONS).
@pytest.fixture(autouse=True)
def _no_resolve_cache(monkeypatch):
    monkeypatch.setattr(RC, "get", lambda *a, **k: None)
    monkeypatch.setattr(RC, "put", lambda *a, **k: None)


def _run(entity, records, field_mapping=None):
    async def _go():
        return await resolve_entities_impl(
            entity_type=entity,
            records=records,
            llm_config=None,
            known_cluster_ids=None,
            matching_rules=None,
            subject=None,
            process_pool=None,
            connector=None,
            matching_config=MatchingConfig().model_dump(),  # shipped config
            relationship_index=({} if entity == "company" else None),
            llm_semaphore=None,
            field_mapping=field_mapping,
        )

    return asyncio.run(_go())


def _rec(table, idx, **fields):
    return {
        **fields,
        "_origin_id": "origin_e2e",
        "_origin_table": table,
        "_origin_id_row": f"#{idx}",
    }


def _rid(r):
    return f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}"


def _cluster_of(res):
    out = {}
    for c in res["clusters"]:
        for rid in c["record_ids"]:
            out[rid] = c["cluster_id"]
    return out


# ── 1. true duplicates survive at the SHIPPED config (ports clause (f)) ──


def test_identical_duplicates_merge_at_shipped_config():
    """Byte-identical (same name + same website) rows beyond the old cap size
    must land in ONE cluster with the config exactly as shipped. Ports the
    replay's clause (f): the shipped block cap split 95% of these pairs."""
    n = 60  # deliberately beyond every historical cap default
    recs = [
        _rec(
            "e2e.company",
            i,
            entityname="Acme Widgetworks",
            website="https://acme-widgetworks.example",
        )
        for i in range(n)
    ]
    res = _run("company", recs)
    cl = _cluster_of(res)
    ids = [_rid(r) for r in recs]
    groups = {cl.get(i) for i in ids if cl.get(i)}
    assert len(groups) == 1, f"identical rows fragmented into {len(groups)} clusters"
    biggest = max((len(c["record_ids"]) for c in res["clusters"]), default=0)
    assert biggest == n


def test_planted_exact_dupes_never_trimmed_at_any_cap(monkeypatch):
    """A block far beyond the cap, holding planted exact duplicates, loses
    ZERO exact-duplicate pairings at any cap setting (P2-1 similarity-first
    trim: the cap trims singletons, never members of an exact/near-exact
    duplicate pair)."""
    from src.mcp_server.tools import resolve_entities as mod

    recs = []
    # one giant shared-token block: every row shares the block token 'satcom'
    for i in range(80):
        recs.append(
            _rec(
                "e2e.company",
                i,
                entityname="Satcom One" if i % 2 == 0 else f"Satcom filler {i}",
                website="https://satcom-one.example"
                if i % 2 == 0
                else f"https://filler-{i}.example",
                # shared filler token pulls every row into the same block
                alldescriptions="satcom regional network",
            )
        )
    dup_ids = [_rid(r) for i, r in enumerate(recs) if i % 2 == 0]
    for cap in (0, 2, 20):  # cap off, absurdly small, and the historical default
        stats: dict = {}
        pairs = mod._generate_candidate_pairs(
            recs, None, stats=dict(stats), block_max_size=(cap or None)
        )
        got = {tuple(sorted(p[:2])) for p in pairs}
        missing = []
        for i in range(len(dup_ids)):
            for j in range(i + 1, len(dup_ids)):
                if tuple(sorted((dup_ids[i], dup_ids[j]))) not in got:
                    missing.append((dup_ids[i], dup_ids[j]))
        assert not missing, f"cap={cap}: {len(missing)} exact-dup pairs never compared"


# ── 2. brand extension clusters with its brand (ports Boeing-9 / GD-5) ──


def test_brand_extension_same_domain_clusters_with_brand():
    """GT class: 'OrgCore' rows and 'OrgCore Defense Division' rows on the
    SAME registrable domain belong together (adjudication keep-groups), while
    a genuinely different entity behind a path on the same host
    (class: 'Mesa Fire' on boeing.com/features) stays out of the cluster."""
    recs = (
        [
            _rec("e2e.company", i, entityname="Orgcore", website="https://orgcore.example")
            for i in range(4)
        ]
        + [
            _rec(
                "e2e.company",
                10 + i,
                entityname="Orgcore Defense Division",
                website="https://www.orgcore.example",
            )
            for i in range(3)
        ]
        + [
            _rec(
                "e2e.company",
                20,
                entityname="Mesa Fire Training Center",
                website="https://orgcore.example/about/mesa-fire",
            )
        ]
    )
    res = _run("company", recs)
    cl = _cluster_of(res)
    core = cl.get("origin_e2e:e2e.company:#0")
    assert core, "core brand row ended up nowhere"
    for i in range(3):
        rid = f"origin_e2e:e2e.company:#{10 + i}"
        assert cl.get(rid) == core, f"brand-extension row {rid} split from its brand"
    assert cl.get("origin_e2e:e2e.company:#20") != core, "path-different entity joined the brand"


# ── 3. the decider must find the name wherever the origin keeps it ──


def test_name_in_label_column_is_not_nameblind():
    """Ports the Techstars-class failure: live investor rows carry the name in
    `surfaceform`; the old _NAME_KEYS tuple missed it and the decider answered
    human:B1-unnamed, silently separate. The decider must resolve the label
    column generically and MERGE byte-identical duplicate rows."""
    a = _rec(
        "e2e.investor",
        1,
        investmentid="inv-0001",
        investorcompanyid="co-aaaa",
        surfaceform="Accelerator One",
        summary="Startup accelerator",
    )
    b = _rec(
        "e2e.investor",
        2,
        investmentid="inv-0001",
        investorcompanyid="co-aaaa",
        surfaceform="Accelerator One",
        summary="Startup accelerator",
    )
    res = _run("company_investor", [a, b])
    cl = _cluster_of(res)
    assert cl.get("origin_e2e:e2e.investor:#1") == cl.get("origin_e2e:e2e.investor:#2"), (
        "byte-identical label-column rows did not merge — name-field blindness"
    )


def test_decider_rule_for_label_column_pair_is_not_unnamed():
    from src.mcp_server.tools.entity_adjudication import decide_pair

    a = {
        "investmentid": "inv-0001",
        "investorcompanyid": "co-aaaa",
        "surfaceform": "Accelerator One",
        "summary": "Startup accelerator",
    }
    d_same = decide_pair("company_investor", a, dict(a))
    assert d_same.rule != "B1-unnamed", "decider is name-blind on the label column"
    b = {**a, "investorcompanyid": "co-bbbb", "investmentid": "inv-0002"}
    d_diff = decide_pair("company_investor", a, b)
    # different investor company: identity/scope laws decide, never B1-unnamed
    assert d_diff.rule != "B1-unnamed"


def test_brand_vs_fund_extension_is_never_automerged():
    """Sheet P159..P180 (binding, NEEDS-HUMAN x22: 'owner decides ONCE'):
    'Brand' vs 'Brand Ventures' rows — even with byte-identical summaries —
    are brand vs fund arm, plausibly distinct legal entities. The fix for
    name-blindness must NOT auto-merge them; the law must SEE the pair and
    answer human."""
    from src.mcp_server.tools.entity_adjudication import decide_pair

    brand = {
        "investmentid": "inv-0001",
        "investorcompanyid": "co-aaaa",
        "surfaceform": "Accelerator One",
        "summary": "Startup accelerator",
        "types": '["OrganizationInvestor"]',
    }
    fund = {
        "investmentid": "inv-0002",
        "investorcompanyid": "co-bbbb",
        "surfaceform": "Accelerator One Ventures",
        "summary": "Startup accelerator",
        "types": '["OrganizationInvestor"]',
    }
    d = decide_pair("company_investor", brand, fund)
    assert (d.decision, d.rule) == ("human", "R3-brand-extension"), (
        f"brand vs fund extension must stay NEEDS-HUMAN (owner decides), got {d.decision}:{d.rule}"
    )
    res = _run(
        "company_investor", [_rec("e2e.investor", 1, **brand), _rec("e2e.investor", 2, **fund)]
    )
    cl = _cluster_of(res)
    assert cl.get("origin_e2e:e2e.investor:#1") != cl.get("origin_e2e:e2e.investor:#2"), (
        "brand row and fund row were auto-fused — law 10 violation"
    )


# ── 4. relation edges: identical rows dedup, cross-company never fuses ──


def test_relation_identical_rows_merge_and_cross_company_stays_separate():
    def edge(i, companyid, related, rtype="subsidiary", surface="Fabricworks"):
        return _rec(
            "e2e.relation",
            i,
            companyid=companyid,
            relatedcompanyid=related,
            relationtype=rtype,
            surfaceform=surface,
            summary="Synthetic fabric manufacturer",
        )

    e1 = edge(1, "co-x", "co-fab")
    e2 = edge(2, "co-x", "co-fab")  # byte-identical duplicate edge
    e3 = edge(3, "co-y", "co-fab")  # SAME edge shape, different company scope
    res = _run("relation_ship_type", [e1, e2, e3])
    cl = _cluster_of(res)
    r1, r2, r3 = (
        "origin_e2e:e2e.relation:#1",
        "origin_e2e:e2e.relation:#2",
        "origin_e2e:e2e.relation:#3",
    )
    assert cl.get(r1), "identical relation row 1 landed in no cluster"
    assert cl.get(r1) == cl.get(r2), "identical relation rows did not merge"
    assert cl.get(r3) != cl.get(r1), "cross-company edge fused"


# ── 5. dealer hub: shared path-domain dealers never fuse (ports clause (b)) ──


def test_dealers_sharing_a_host_domain_stay_separate():
    recs = []
    for i in range(12):
        recs.append(
            _rec(
                "e2e.company",
                i,
                entityname=f"Dealershop {i} Satellite",
                website=f"https://dealer-hub.example/stores/{i}",
            )
        )
    res = _run("company", recs)
    cl = _cluster_of(res)
    ids = [_rid(r) for r in recs]
    groups = {cl.get(i) for i in ids if cl.get(i)}
    assert len(groups) <= 1 or len(groups) == len([i for i in ids if cl.get(i)]), (
        "distinct dealers on one host domain fused"
    )
    for i in range(12):
        for j in range(i + 1, 12):
            a, b = ids[i], ids[j]
            assert not (cl.get(a) and cl.get(a) == cl.get(b)), f"dealers {i}/{j} fused"


# ── 6. brand vs retailer across the brand's two domains (ports clause (a)) ──


def test_brand_across_own_domains_together_retailer_never():
    """GT class DISH: the brand's rows on its own two registrable domains
    belong in ONE cluster; the retailer (different domain, related name,
    class: weknowdish) must NEVER join. Brand-owner vs retailer is the
    worst possible over-merge (owner law)."""
    recs = (
        [
            _rec("e2e.company", i, entityname="Satdish Network", website="https://satdish.example")
            for i in range(6)
        ]
        + [
            _rec(
                "e2e.company",
                10 + i,
                entityname="Satdish Network",
                website="https://www.satdish-network.example",
            )
            for i in range(5)
        ]
        + [
            _rec(
                "e2e.company",
                20 + i,
                entityname="We Know Satdish Deals",
                website="https://weknowsatdish.example",
            )
            for i in range(6)
        ]
    )
    res = _run("company", recs)
    cl = _cluster_of(res)
    brand_a = cl.get("origin_e2e:e2e.company:#0")
    assert brand_a, "brand core did not cluster"
    for i in range(5):
        rid = f"origin_e2e:e2e.company:#{10 + i}"
        assert cl.get(rid) == brand_a, f"brand row on its second domain split: {rid}"
    for i in range(6):
        rid = f"origin_e2e:e2e.company:#{20 + i}"
        assert cl.get(rid) != brand_a, "retailer fused into the brand cluster"


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
