# ruff: noqa: E402, E731, SIM115, B905
# Judge the NEW-wave replay output against the adjudication ground truth. (v2)
import collections
import json
import random
import re
import sys

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
import duckdb

from src.mcp_server.tools.entity_adjudication import _registrable_domain

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"
site = lambda v: _registrable_domain(v or "")[0].lower()

import sqlite3

import psycopg2
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

ser = JsonPlusSerializer()
qc = sqlite3.connect(
    "file:/home/bayern/Projects/merge-engine/data/checkpoints.db?mode=ro", uri=True
)
r = qc.execute(
    "SELECT type,value FROM writes WHERE thread_id='wf_c45822d1' AND channel='origins' ORDER BY length(value) DESC LIMIT 1"
).fetchone()
orig = ser.loads_typed((r[0], bytes(r[1])))[0]["connection"]
pg = psycopg2.connect(
    host=str(orig["host"]),
    port=int(orig["port"]),
    user=str(orig["user"]),
    password=str(orig["password"]),
    dbname=str(orig["database"]),
)
pg.set_session(readonly=True, autocommit=True)


def rid(r):
    return f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}"


def fetch(full):
    cur = pg.cursor()
    cur.execute(f"SELECT * FROM {full}")
    cols = [d[0] for d in cur.description]
    out = []
    for idx, row in enumerate(cur.fetchall()):
        rec = dict(zip(cols, row))
        rec["_origin_id"] = "origin_1"
        rec["_origin_table"] = full
        rec["_origin_id_row"] = f"#{idx}"
        out.append(rec)
    return out


recs_cur = {
    "company": json.load(open(S + "records_company.json")),
    "company_investor": fetch("diffbot.companyinvestor"),
    "relation_ship_type": fetch("diffbot.companyrelation"),
}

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
NEW = json.load(open(S + "new_wave_results.json"))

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
        for k in ("companyid", "investmentid", "investorcompanyid", "description", "summary"):
            if f.get(k):
                d.setdefault(k, str(f[k]))
        if f.get("website"):
            d.setdefault("domain_raw", str(f["website"]))
    idx_key = collections.defaultdict(list)
    for r in recs:
        nm = (r.get(cfg["name"]) or "").lower()
        idx_key[(nm, site(r.get("website") or ""))].append(r)
    idx_cid = collections.defaultdict(list)
    if cfg["cidkey"]:
        for r in recs:
            if r.get(cfg["cidkey"]):
                idx_cid[(r[cfg["cidkey"]], (r.get(cfg["name"]) or "").lower())].append(r)
    remap = {}
    used = set()
    # deterministic order: companyid-anchored first (strongest), then rest
    order = sorted(oldfp.keys())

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
        pick = cands[0]
        used.add(rid(pick))
        remap[oid] = rid(pick)

    for oid in order:  # pass 1: strong id anchors
        fp = oldfp[oid]
        if cfg["cidkey"] and fp.get(cfg["cidkey"]):
            nm = (fp.get(cfg["name"]) or "").lower()
            assign(oid, [x for x in idx_cid.get((fp[cfg["cidkey"]], nm), []) if rid(x) not in used])
    for oid in order:  # pass 2: name+site fingerprints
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


V = {}
P = "origin_1:diffbot.company:"
clold = {c["cluster_id"][:8]: set(c["record_ids"]) for c in OLD["company"]["clusters"]}

# ---------- (a) DISH ----------
evict0 = {P + x for x in ("#953", "#1794", "#1831", "#2264", "#2551", "#2895", "#2936", "#3301")}
C0, C1 = clold["708fa8ae"], clold["c1a801fd"]
C0_keep = C0 - evict0
dish_cid = None
cnt = collections.Counter()
for oid in C0_keep:
    n = REMAP["company"].get(oid)
    cid = cl_of["company"].get(n)
    if cid:
        cnt[cid] += 1
dish_cid = cnt.most_common(1)[0][0] if cnt else None
dish_size = next(
    (len(c["record_ids"]) for c in NEW["company"]["clusters"] if c["cluster_id"] == dish_cid), 0
)
core_kept = sum(
    1 for oid in C0_keep if cl_of["company"].get(REMAP["company"].get(oid, "")) == dish_cid
)
c1_leak = sum(1 for oid in C1 if cl_of["company"].get(REMAP["company"].get(oid, "")) == dish_cid)
evict_in = sum(
    1 for oid in evict0 if cl_of["company"].get(REMAP["company"].get(oid, "")) == dish_cid
)
c1_part = sorted((len(g) for g in grp("company", sorted(C1))), reverse=True)
V["a_dish"] = dict(
    dish_cluster_size=dish_size,
    C0keep=len(C0_keep),
    C0keep_in_dish_cluster=core_kept,
    C1_members_in_dish_cluster=c1_leak,
    evicted8_in_dish_cluster=evict_in,
    C1_top_subclusters=c1_part[:5],
    C1_size=len(C1),
)

# ---------- (b) directvdealer ----------
C2 = clold["e07d2a58"]
c2_part = sorted(grp("company", sorted(C2)), key=len, reverse=True)
V["b_directvdealer"] = dict(
    members=len(C2),
    subclusters=len(c2_part),
    sizes=[len(g) for g in c2_part][:10],
    scotty_pair_merged=same("company", P + "1589", P + "828"),
)

# ---------- (c) Boeing ----------
C7 = clold["f29fadf2"]
c7_part = sorted((len(g) for g in grp("company", sorted(C7))), reverse=True)
V["c_boeing"] = dict(
    members=len(C7),
    sizes=c7_part,
    all_9_together=c7_part[0] == 9,
    mesa_fire_with_boeing=same("company", P + "1383", P + "134"),
)

# ---------- (d) splits ----------
C3, C5, C6 = clold["fae7b98a"], clold["ffaf0765"], clold["f3372e8a"]
c3_part = grp("company", sorted(C3))
allowed3 = {frozenset({P + "2069", P + "3046"})}
bad3 = [sorted(g) for g in c3_part if len(g) > 1 and frozenset(g) not in allowed3]
lm = {P + x for x in ("#2865", "#324", "#3248", "#3567", "#3150", "#3242", "#3893", "#860")}
atk = {P + x for x in ("#1219", "#260", "#3610")}
lmpart = sorted((len(g) for g in grp("company", sorted(lm))), reverse=True)
atk_into_lm = sum(1 for a in atk if same("company", a, P + "2865"))
star = {P + x for x in ("#1676", "#2635", "#2717", "#3317", "#3330", "#3750", "#3863", "#711")}
cg = {P + "1578", P + "2207"}
evict6 = set(C6) - star - cg
starp = sorted((len(g) for g in grp("company", sorted(star))), reverse=True)
evict_into_star = sum(1 for x in evict6 if same("company", x, P + "1676"))
gd = clold["855b3f43"]
gd_part = sorted((len(g) for g in grp("company", sorted(gd))), reverse=True)
V["d_splits"] = dict(
    C3_subclusters=len(c3_part),
    C3_illegal_merges=bad3,
    LM_top=lmpart[0] if lmpart else 0,
    LM_core=len(lm),
    ATK_pulled_into_LM=atk_into_lm,
    Star_top=starp[0] if starp else 0,
    Star_core=len(star),
    evicted_into_Star=evict_into_star,
    GD5_kept=all(x == 5 for x in gd_part[:1]),
)
# roman-numeral 10 (relation cluster b8566289)
rp = {c["cluster_id"][:8]: set(c["record_ids"]) for c in OLD["relation_ship_type"]["clusters"]}
C20 = rp.get("b8566289", set())
RP = "origin_1:diffbot.companyrelation:"
if C20:
    r20 = sorted((len(g) for g in grp("relation_ship_type", sorted(C20))), reverse=True)
    V["d_splits"]["roman10"] = dict(
        members=len(C20),
        sizes=r20,
        exact_dup_pair_merged=same("relation_ship_type", RP + "#1991", RP + "#2035"),
    )
else:
    V["d_splits"]["roman10"] = "not found"

# ---------- (e) Techstars ----------
tech = []
for line in open("/home/bayern/tmp/fixwave-verify/.handoff/REALUSER_adjudication_wf_c45822d1.md"):
    if "Techstars" in line and "Ventures" in line and line.strip().startswith("| P"):
        nums = re.findall(r"#(\d+)", line)
        if len(nums) == 2:
            tech.append(
                (
                    "origin_1:diffbot.companyinvestor:#" + nums[0],
                    "origin_1:diffbot.companyinvestor:#" + nums[1],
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

# ---------- (f) true duplicates ----------
fp_c = evidence_fps(OLD["company"])


def ns(oid):
    f = fp_c.get(oid, {})
    return (f.get("name") or "").lower(), site(f.get("domain") or f.get("domain_raw") or "")


dupe_edges = []
for p in OLD["company"]["retained_pairs"]:
    if float(p[2]) != 1.0:
        continue
    a, b = p[0], p[1]
    na, sa = ns(a)
    nb, sb = ns(b)
    if na and na == nb and sa and sa == sb:
        dupe_edges.append((a, b))
random.seed(20261220)
samp = random.sample(dupe_edges, min(10, len(dupe_edges)))
fm = [same("company", a, b) for a, b in samp]
kept = tot = 0
for a, b in dupe_edges:
    s = same("company", a, b)
    if s is None:
        continue
    tot += 1
    kept += 1 if s else 0
V["f_true_dupes"] = dict(
    sampled=len(samp),
    sample_still_merged=sum(1 for x in fm if x),
    sample_broken=sum(1 for x in fm if x is False),
    remappable_edges=tot,
    kept_all=kept,
    **{
        "edges_at_1.0_same_name_site": len(dupe_edges),
        "recall_all_1.0_dup_edges": round(kept / tot, 4) if tot else None,
    },
)

# ---------- global counts ----------
V["counts"] = dict(
    new_clusters=len(NEW["company"]["clusters"]),
    old_clusters=len(OLD["company"]["clusters"]),
    auto_matched=NEW["company"].get("auto_matched"),
    auto_excluded=NEW["company"].get("auto_excluded"),
    adjudication_counts=NEW["company"].get("adjudication_counts"),
    clustering_seconds=NEW["company"].get("clustering_seconds"),
    largest_component=NEW["company"].get("largest_component_size"),
    pending_new=len(NEW["company"].get("pending_merge_candidates") or []),
    old_total_records=OLD["company"]["total_records"],
)
json.dump(V, open(S + "verdicts.json", "w"), indent=1, default=str)
print(json.dumps(V, indent=1, default=str))
