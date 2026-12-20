# ruff: noqa: E731, SIM115
# Evaluate BOTH passes (A = shipped config block cap 20, B = cap OFF) against ground truth.
import collections
import json
import os
import random
import re
import sys

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
import duckdb

from src.mcp_server.tools.entity_adjudication import _registrable_domain

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"
site = lambda v: _registrable_domain(v or "")[0].lower()

recs_cur = {
    "company": json.load(open(S + "records_company.json")),
    "company_investor": json.load(open(S + "records_company_investor.json")),
    "relation_ship_type": json.load(open(S + "records_relation.json")),
}
for e in recs_cur:  # re-tag ordinals exactly as in the replay (heap order + #idx)
    for idx, r in enumerate(recs_cur[e]):
        r["_origin_id"] = "origin_1"
        r["_origin_table"] = {
            "company": "diffbot.company",
            "company_investor": "diffbot.companyinvestor",
            "relation_ship_type": "diffbot.companyrelation",
        }[e]
        r["_origin_id_row"] = f"#{idx}"


def rid(r):
    return f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}"


rc = duckdb.connect(
    "/home/bayern/Projects/merge-engine/logs/spool/_resolve_cache.duckdb", read_only=True
)
OLD = {
    e: json.loads(rc.sql(f"SELECT result_json FROM resolve_cache WHERE rowid={r}").fetchone()[0])
    for e, r in (("company", 15250), ("company_investor", 15244), ("relation_ship_type", 15245))
}
pay = json.load(open("/home/bayern/Projects/merge-engine/.tmp/hermes_probe_c45822d1_final.json"))[
    "interrupt_data"
]["data"]
probe_fields = {}
for pc in pay["pending_merge_candidates"]:
    for rr in pc.get("records", []):
        probe_fields[rr["record_id"]] = rr.get("fields", {})


def evidence_fps(old):
    fp = {}

    def note(r_, k, v):
        d = fp.setdefault(r_, {})
        if k not in d and v not in (None, ""):
            d[k] = str(v)

    for c in old["clusters"]:
        for e in (c.get("match_evidence") or {}).get("pairs", []):
            for side, oid in (("a", e["a"]), ("b", e["b"])):
                for m in e["matched_fields"] + e["mismatched_fields"]:
                    note(oid, m["field"], m.get(side))
    return fp


CFG = {
    "company": dict(prefix="diffbot.company:", name="entityname", cidkey="companyid"),
    "company_investor": dict(
        prefix="diffbot.companyinvestor:", name="surfaceform", cidkey="investmentid"
    ),
    "relation_ship_type": dict(prefix="diffbot.companyrelation:", name="surfaceform", cidkey=None),
}


def build_mapper(entity):
    cfg = CFG[entity]
    recs = recs_cur[entity]
    oldfp = evidence_fps(OLD[entity])
    for oid, f in probe_fields.items():
        if cfg["prefix"] not in oid:
            continue
        d = oldfp.setdefault(oid, {})
        d.setdefault(cfg["name"], str(f.get(cfg["name"]) or f.get("entityname") or ""))
        for k in ("companyid", "investmentid", "description", "summary"):
            if f.get(k):
                d.setdefault(k, str(f[k]))
        if f.get("website"):
            d.setdefault("domain_raw", str(f["website"]))
    idx_key = collections.defaultdict(list)
    idx_cid = collections.defaultdict(list)
    for r in recs:
        nm = (r.get(cfg["name"]) or "").lower()
        idx_key[(nm, site(r.get("website") or ""))].append(r)
        if cfg["cidkey"] and r.get(cfg["cidkey"]):
            idx_cid[(r[cfg["cidkey"]], nm)].append(r)
    remap = {}
    used = set()
    order = sorted(oldfp)

    def assign(oid, cands):
        if not cands:
            return
        fp = oldfp[oid]
        dd = (fp.get("description") or fp.get("summary") or "")[:80]
        if len(cands) > 1 and dd:
            best = [
                x
                for x in cands
                if str(x.get("description") or x.get("summary") or "").startswith(dd)
            ]
            if best:
                cands = best
        used.add(rid(cands[0]))
        remap[oid] = rid(cands[0])

    for oid in order:
        fp = oldfp[oid]
        if cfg["cidkey"] and fp.get(cfg["cidkey"]):
            assign(
                oid,
                [
                    x
                    for x in idx_cid.get(
                        (fp[cfg["cidkey"]], (fp.get(cfg["name"]) or "").lower()), []
                    )
                    if rid(x) not in used
                ],
            )
    for oid in order:
        if oid in remap:
            continue
        fp = oldfp[oid]
        nm = (fp.get(cfg["name"]) or "").lower()
        if not nm:
            continue
        dom = (fp.get("domain") or "").lower()
        cands = [x for x in idx_key.get((nm, dom), []) if rid(x) not in used]
        if not cands:
            dom2 = site(dom or fp.get("domain_raw") or "")
            cands = [x for x in idx_key.get((nm, dom2), []) if rid(x) not in used]
        assign(oid, cands)
    return remap


REMAP = {e: build_mapper(e) for e in OLD}

PASSES = {"A_shipped_cap20": json.load(open(S + "new_wave_results.json"))}
if os.path.exists(S + "new_wave_results_passb.json"):
    PASSES["B_cap_off"] = json.load(open(S + "new_wave_results_passb.json"))


def metrics(NEW):
    V = {}
    cl_of = {}
    for e in NEW:
        m = {}
        for c in NEW[e]["clusters"]:
            for r_ in c["record_ids"]:
                m[r_] = c["cluster_id"]
        cl_of[e] = m

    def same(entity, a, b):
        na, nb = REMAP[entity].get(a), REMAP[entity].get(b)
        if na is None or nb is None:
            return None
        ca, cb = cl_of[entity].get(na), cl_of[entity].get(nb)
        if ca is None or cb is None:
            return False
        return ca == cb

    def grp(entity, ids):
        part = collections.defaultdict(list)
        for oid in ids:
            n = REMAP[entity].get(oid)
            cid = cl_of[entity].get(n) if n else None
            part[cid or ("solo", oid)].append(oid)
        return list(part.values())

    P = "origin_1:diffbot.company:"
    clold = {c["cluster_id"][:8]: set(c["record_ids"]) for c in OLD["company"]["clusters"]}
    evict0 = {
        P + x for x in ("#953", "#1794", "#1831", "#2264", "#2551", "#2895", "#2936", "#3301")
    }
    C0, C1 = clold["708fa8ae"], clold["c1a801fd"]
    C0_keep = C0 - evict0
    cnt = collections.Counter()
    for oid in C0_keep:
        cid = cl_of["company"].get(REMAP["company"].get(oid))
        if cid:
            cnt[cid] += 1
    dish_cid = cnt.most_common(1)[0][0] if cnt else None
    dish_size = next(
        (len(c["record_ids"]) for c in NEW["company"]["clusters"] if c["cluster_id"] == dish_cid), 0
    )
    c1_part = sorted((len(g) for g in grp("company", sorted(C1))), reverse=True)
    V["a_dish"] = dict(
        dish_cluster_size=dish_size,
        C0keep=len(C0_keep),
        C0keep_in_dish_cluster=cnt[dish_cid] if dish_cid else 0,
        C1_members_in_dish_cluster=sum(
            1 for oid in C1 if cl_of["company"].get(REMAP["company"].get(oid)) == dish_cid
        ),
        evicted8_in_dish_cluster=sum(
            1 for oid in evict0 if cl_of["company"].get(REMAP["company"].get(oid)) == dish_cid
        ),
        C1_top_subclusters=c1_part[:5],
        C1_size=len(C1),
        brand_retailer_separated=sum(
            1 for oid in C1 if cl_of["company"].get(REMAP["company"].get(oid)) == dish_cid
        )
        == 0,
    )
    C2 = clold["e07d2a58"]
    c2_part = sorted(grp("company", sorted(C2)), key=len, reverse=True)
    V["b_directvdealer"] = dict(
        members=len(C2),
        subclusters=len(c2_part),
        sizes=[len(g) for g in c2_part][:8],
        scotty_pair_merged=same("company", P + "1589", P + "828"),
    )
    C7 = clold["f29fadf2"]
    c7 = sorted((len(g) for g in grp("company", sorted(C7))), reverse=True)
    V["c_boeing"] = dict(
        members=9,
        sizes=c7,
        all_9_together=c7[0] == 9,
        mesa_fire_with_boeing=same("company", P + "1383", P + "134"),
    )
    C3, C5, C6 = clold["fae7b98a"], clold["ffaf0765"], clold["f3372e8a"]
    c3_part = grp("company", sorted(C3))
    bad3 = [
        sorted(g)
        for g in c3_part
        if len(g) > 1 and frozenset(g) != frozenset({P + "2069", P + "3046"})
    ]
    lm = {P + x for x in ("#2865", "#324", "#3248", "#3567", "#3150", "#3242", "#3893", "#860")}
    atk = {P + x for x in ("#1219", "#260", "#3610")}
    lmp = sorted((len(g) for g in grp("company", sorted(lm))), reverse=True)
    star = {P + x for x in ("#1676", "#2635", "#2717", "#3317", "#3330", "#3750", "#3863", "#711")}
    evict6 = set(C6) - star - {P + "1578", P + "2207"}
    stp = sorted((len(g) for g in grp("company", sorted(star))), reverse=True)
    c6_all = sorted(grp("company", sorted(C6)), key=len, reverse=True)
    c5_all = sorted(grp("company", sorted(C5)), key=len, reverse=True)
    V["d_splits"] = dict(
        C3_subclusters=len(c3_part),
        C3_illegal_merges=bad3,
        LM_top=lmp[0] if lmp else 0,
        ATK_pulled_into_LM=sum(1 for a in atk if same("company", a, P + "2865")),
        C5_components=[len(g) for g in c5_all][:8],
        Star_top=stp[0] if stp else 0,
        evicted_into_Star=sum(1 for x in evict6 if same("company", x, P + "1676")),
        C6_components=[len(g) for g in c6_all][:10],
    )
    rp = {c["cluster_id"][:8]: set(c["record_ids"]) for c in OLD["relation_ship_type"]["clusters"]}
    C20 = rp.get("b8566289", set())
    RP = "origin_1:diffbot.companyrelation:"
    r20 = sorted((len(g) for g in grp("relation_ship_type", sorted(C20))), reverse=True)
    dup_pair = same("relation_ship_type", RP + "#1991", RP + "#2035")
    V["d_roman10"] = dict(
        members=len(C20),
        sizes=r20,
        exact_dup_pair_merged=dup_pair,
        roman_siblings_all_separate=all(x == 1 for x in r20)
        if dup_pair is False or dup_pair is None
        else all(x <= 2 for x in r20),
    )
    tech = []
    for line in open(
        "/home/bayern/tmp/fixwave-verify/.handoff/REALUSER_adjudication_wf_c45822d1.md"
    ):
        if "Techstars" in line and "Ventures" in line and line.strip().startswith("| P"):
            nums = re.findall(r"#(\d+)", line)
            if len(nums) == 2:
                tech.append(
                    (
                        ("origin_1:diffbot.companyinvestor:#" + nums[0]),
                        ("origin_1:diffbot.companyinvestor:#" + nums[1]),
                    )
                )
    tech = list(dict.fromkeys(tech))
    tm = [same("company_investor", a, b) for a, b in tech]
    V["e_techstars"] = dict(
        pairs=len(tech),
        merged=sum(1 for x in tm if x),
        separated=sum(1 for x in tm if x is False),
        unmapped=sum(1 for x in tm if x is None),
        new_clusters=len(NEW["company_investor"]["clusters"]),
        old_clusters=len(OLD["company_investor"]["clusters"]),
    )
    fp_c = evidence_fps(OLD["company"])

    def ns(oid):
        f = fp_c.get(oid, {})
        return (f.get("name") or "").lower(), site(f.get("domain") or f.get("domain_raw") or "")

    dupe = []
    for p in OLD["company"]["retained_pairs"]:
        if float(p[2]) != 1.0:
            continue
        a, b = p[0], p[1]
        na, sa = ns(a)
        nb, sb = ns(b)
        if na and na == nb and sa and sa == sb:
            dupe.append((a, b))
    remapp = [(a, b) for a, b in dupe if REMAP["company"].get(a) and REMAP["company"].get(b)]
    random.seed(20261220)
    samp = random.sample(remapp, min(10, len(remapp)))
    fm = [same("company", a, b) for a, b in samp]
    kept = sum(1 for a, b in remapp if same("company", a, b))
    V["f_true_dupes"] = dict(
        remappable=len(remapp),
        sample_merged=sum(1 for x in fm if x),
        sample_broken=sum(1 for x in fm if x is False),
        kept_all=kept,
        edges_dupe=len(dupe),
        **{"recall_all_1.0_dup_edges": round(kept / len(remapp), 4) if remapp else None},
    )
    V["counts"] = dict(
        clusters=len(NEW["company"]["clusters"]),
        auto_matched=NEW["company"].get("auto_matched"),
        auto_excluded=NEW["company"].get("auto_excluded"),
        adjud=NEW["company"].get("adjudication_counts"),
        pending=len(NEW["company"].get("pending_merge_candidates") or []),
        largest=NEW["company"].get("largest_component_size"),
        clustering_stats={k: NEW["company"].get(k) for k in ("clustering_seconds",)},
    )
    return V


OUT = {name: metrics(NEW) for name, NEW in PASSES.items()}
json.dump(OUT, open(S + "verdicts.json", "w"), indent=1, default=str)
for name, V in OUT.items():
    print("=====", name)
    print(json.dumps(V, indent=1, default=str))
