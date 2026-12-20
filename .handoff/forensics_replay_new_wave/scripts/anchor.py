# ruff: noqa: E731, SIM115
# Anchor old #N ids to current ordinals via content fingerprints; verify fixture unchanged.
import collections
import json
import sys

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
import duckdb

from src.mcp_server.tools.entity_adjudication import _registrable_domain

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"
records = json.load(open(S + "records_company.json"))


def rid(r):
    return f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}"


by_rid = {rid(r): r for r in records}
site = lambda v: _registrable_domain(v or "")[0].lower()

rc = duckdb.connect(
    "/home/bayern/Projects/merge-engine/logs/spool/_resolve_cache.duckdb", read_only=True
)
dc = json.loads(rc.sql("SELECT result_json FROM resolve_cache WHERE rowid=15250").fetchone()[0])
pay = json.load(open("/home/bayern/Projects/merge-engine/.tmp/hermes_probe_c45822d1_final.json"))[
    "interrupt_data"
]["data"]

# 1) probe anchors: every pending-pair record's fields vs current row found by companyid
probe_fields = {}  # record_id -> fields dict (all entities)
for pc in pay["pending_merge_candidates"]:
    for rr in pc.get("records", []):
        probe_fields[rr["record_id"]] = rr.get("fields", {})
cur_by_cid = collections.defaultdict(list)
for r in records:
    cur_by_cid[(r.get("companyid"), (r.get("entityname") or "").lower())].append(r)
hit = miss = mismatch = 0
for oid, f in probe_fields.items():
    if not oid.startswith("origin_1:diffbot.company:"):
        continue
    cid, name = f.get("companyid"), (f.get("entityname") or "").lower()
    cands = cur_by_cid.get((cid, name))
    if not cands:
        miss += 1
        continue
    hit += 1
    w_old, w_new = site(f.get("website")), site(cands[0].get("website"))
    if w_old != w_new:
        mismatch += 1
print("probe company anchors: hit", hit, "miss", miss, "site-mismatch", mismatch)

# 2) old fingerprints from evidence (company entity)
oldfp = {}  # old rid -> dict of evidence field values


def note(rid_, k, v):
    d = oldfp.setdefault(rid_, {})
    if k not in d and v not in (None, ""):
        d[k] = str(v)


for c in dc["clusters"]:
    for e in (c.get("match_evidence") or {}).get("pairs", []):
        for side, oid in (("a", e["a"]), ("b", e["b"])):
            for m in e["matched_fields"] + e["mismatched_fields"]:
                note(oid, m["field"], m.get(side))
print("company ids with evidence fingerprints:", len(oldfp))

# merge probe fields (raw names entityname/website/description...)
for oid, f in probe_fields.items():
    if not oid.startswith("origin_1:diffbot.company:"):
        continue
    d = oldfp.setdefault(oid, {})
    d.setdefault("name", f.get("entityname"))
    if f.get("website"):
        d.setdefault("domain_raw", f.get("website"))
    if f.get("description"):
        d.setdefault("description", f.get("description"))
    if f.get("companyid"):
        d.setdefault("companyid", f.get("companyid"))

# index current rows
idx_key = collections.defaultdict(list)  # (name, site) -> rows
idx_cid = collections.defaultdict(list)
for r in records:
    idx_key[((r.get("entityname") or "").lower(), site(r.get("website")))].append(r)
    if r.get("companyid"):
        idx_cid[r["companyid"]].append(r)

used = set()


def match_old_to_current(oid):
    fp = oldfp.get(oid)
    if fp is None:
        return None, "nofp"
    if fp.get("companyid") and fp["companyid"] in idx_cid:
        cands = [
            r
            for r in idx_cid[fp["companyid"]]
            if rid(r) not in used
            and (r.get("entityname") or "").lower() == (fp.get("name") or "").lower()
        ]
        if len(cands) == 1:
            used.add(rid(cands[0]))
            return cands[0], "cid"
        if len(cands) > 1:
            # disambiguate by description if present
            dd = (fp.get("description") or "")[:80]
            best = [r for r in cands if (r.get("description") or "").startswith(dd)] if dd else []
            pick = (best or cands)[0]
            used.add(rid(pick))
            return pick, "cid-multi"
    name = (fp.get("name") or "").lower()
    dom = (fp.get("domain") or "").lower() or site(fp.get("domain_raw") or "")
    cands = [r for r in idx_key.get((name, dom), []) if rid(r) not in used]
    if not cands:
        # evidence 'domain' may hold the full URL (mismatch-level); retry with registrable form
        dom2 = site(fp.get("domain") or fp.get("domain_raw") or "")
        cands = [r for r in idx_key.get((name, dom2), []) if rid(r) not in used]
    if not cands:
        # allow name-only match restricted to the same registrable site of the old domain
        dom3 = site(fp.get("domain") or fp.get("domain_raw") or "")
        for nm2 in ((fp.get("fullname") or "").lower(), name):
            if not nm2:
                continue
            cands = [
                r
                for r in records
                if rid(r) not in used
                and site(r.get("website")) == dom3
                and (r.get("entityname") or "").lower() == nm2
            ]
            if len(cands) == 1:
                break
    if not cands:
        return None, "nocand"
    dd = (fp.get("description") or "")[:80]
    if len(cands) > 1 and dd:
        best = [r for r in cands if (r.get("description") or "").startswith(dd)]
        if best:
            cands = best
    pick = cands[0]
    used.add(rid(pick))
    return pick, ("name-site-multi" if len(cands) > 1 else "name-site")


# 3) remap the 8 company clusters (all members) + company pending-pair ids
gt_clusters = {
    c["cluster_id"][:8]: c["record_ids"]
    for c in dc["clusters"]
    if c["cluster_id"][:8]
    in (
        "708fa8ae",
        "c1a801fd",
        "e07d2a58",
        "fae7b98a",
        "855b3f43",
        "ffaf0765",
        "f3372e8a",
        "f29fadf2",
    )
}
remap = {}
fails = []
for cid8, ids in gt_clusters.items():
    for oid in ids:
        m, how = match_old_to_current(oid)
        if m is None:
            fails.append((cid8, oid, how))
        else:
            remap[oid] = {"new": rid(m), "how": how}
for pc in pay["pending_merge_candidates"]:
    if pc.get("entity_type") != "company":
        continue
    for oid in pc["record_ids"]:
        if oid in remap:
            continue
        m, how = match_old_to_current(oid)
        if m is None:
            fails.append(("pending", oid, how))
        else:
            remap[oid] = {"new": rid(m), "how": how}
tot = len(gt_clusters["708fa8ae"]) + len(gt_clusters["c1a801fd"])
amb = sum(1 for v in remap.values() if "multi" in v["how"])
print("remapped:", len(remap), "fails:", len(fails), "ambiguous(among exact dupes):", amb)
for f in fails[:15]:
    print(" FAIL", f)
json.dump(remap, open(S + "remap_company.json", "w"), indent=1)
json.dump({k: v for k, v in gt_clusters.items()}, open(S + "gt_clusters_oldids.json", "w"))
# how many current rows were consumed / total evidence-covered old ids
print("evidence-covered old ids:", len(oldfp), "current rows consumed:", len(used))
