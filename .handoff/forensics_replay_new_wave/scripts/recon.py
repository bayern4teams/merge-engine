# ruff: noqa: E402, SIM102, SIM115, B905
# Reconstruct rows_company from the live source Postgres, verify #N ordinals against old-wave anchors.
import json
import sqlite3
import sys

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
import duckdb
import psycopg2
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"
ser = JsonPlusSerializer()
con = sqlite3.connect(
    "file:/home/bayern/Projects/merge-engine/data/checkpoints.db?mode=ro", uri=True
)


def decode(ch):
    r = con.execute(
        "SELECT type,value FROM writes WHERE thread_id='wf_c45822d1' AND channel=? ORDER BY length(value) DESC LIMIT 1",
        (ch,),
    ).fetchone()
    return ser.loads_typed((r[0], bytes(r[1]))) if r and r[1] is not None else None


state = {
    ch: decode(ch)
    for ch in (
        "schemas",
        "field_mappings",
        "entity_tables",
        "table_roles",
        "destination",
        "merge_scope",
        "matching_rules",
    )
}
json.dump({k: v for k, v in state.items()}, open(S + "state_channels.json", "w"), default=str)

# --- source rows (read-only) ---
pg = psycopg2.connect(
    host="10.10.9.41", port=5401, user="postgres", dbname="testdiffbot"
)  # password via PGPASSWORD env (from run's checkpoint origin config)
pg.set_session(readonly=True, autocommit=True)
cur = pg.cursor()
cur.execute("SELECT * FROM diffbot.company")
cols = [d[0] for d in cur.description]
rows = cur.fetchall()
print("source rows:", len(rows), "cols:", cols)

records = []
for idx, r in enumerate(rows):
    rec = {c: v for c, v in zip(cols, r)}
    rec["_origin_id"] = "origin_1"
    rec["_origin_table"] = "diffbot.company"
    rec["_origin_id_row"] = f"#{idx}"
    records.append(rec)

# --- anchors: old resolve payload cluster membership (authoritative id set) ---
rc = duckdb.connect(
    "/home/bayern/Projects/merge-engine/logs/spool/_resolve_cache.duckdb", read_only=True
)
dc = json.loads(rc.sql("SELECT result_json FROM resolve_cache WHERE rowid=15250").fetchone()[0])
old_ids = set()
for c in dc["clusters"]:
    old_ids.update(c["record_ids"])
new_ids = {f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}" for r in records}
print("old id set:", len(old_ids), "reconstructed id set:", len(new_ids))
print("missing from reconstruction:", sorted(old_ids - new_ids)[:10], len(old_ids - new_ids))
print("extra in reconstruction:", sorted(new_ids - old_ids)[:10], len(new_ids - old_ids))
rbi = {f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}": r for r in records}

# --- anchors: probe pending pairs carry per-record fields ---
pay = json.load(open("/home/bayern/Projects/merge-engine/.tmp/hermes_probe_c45822d1_final.json"))[
    "interrupt_data"
]["data"]
ok = bad = 0
bads = []
for pc in pay["pending_merge_candidates"]:
    for rr in pc.get("records", []):
        rid = rr.get("record_id", "")
        if not rid.startswith("origin_1:diffbot.company:"):
            continue
        if rid not in rbi:
            bad += 1
            bads.append(("MISSING", rid))
            continue
        f = rr.get("fields", {})
        rec = rbi[rid]
        for k, v in f.items():
            if k in ("entityname", "website", "companyid", "description") and v not in (None, ""):
                if str(rec.get(k) or "") != str(v):
                    bad += 1
                    bads.append((rid, k, str(rec.get(k))[:60], str(v)[:60]))
                    break
        else:
            ok += 1
print("probe field anchors ok:", ok, "bad:", bad)
for b in bads[:10]:
    print("  BAD", b)

# --- anchors: old cluster match_evidence name values ---
import random

random.seed(7)
ev_ok = ev_bad = 0
ev_bads = []
samples = random.sample([c for c in dc["clusters"] if c.get("match_evidence")], 40)
for c in samples:
    for e in c["match_evidence"]["pairs"][:20]:
        for side, rid in (("a", e["a"]), ("b", e["b"])):
            rec = rbi.get(rid)
            if rec is None:
                ev_bad += 1
                ev_bads.append(("MISSING", rid))
                continue
            for m in e["matched_fields"]:
                # 'name'-ish canonical fields compare against entityname/fullname raw values
                if (
                    m.get("field") in ("name", "entityname", "company_name")
                    and m.get("a")
                    and m.get("b")
                ):
                    v = m[side]
                    if str(v) not in (
                        str(rec.get("entityname") or ""),
                        str(rec.get("fullname") or ""),
                        "",
                    ):
                        ev_bad += 1
                        ev_bads.append(
                            (rid, m["field"], str(v)[:40], str(rec.get("entityname"))[:40])
                        )
                    else:
                        ev_ok += 1
                    break
print("match_evidence name anchors ok:", ev_ok, "bad:", ev_bad)
for b in ev_bads[:6]:
    print("  BAD", b)

# --- adjudication sheet named anchors ---
checks = {
    "#1043": "DISH Satellite TV",
    "#1383": None,
    "#2779": "Saatellite",
    "#953": "Satellite Depot",
}
for n, frag in checks.items():
    rec = rbi.get("origin_1:diffbot.company:" + n)
    print(n, rec.get("entityname"), "|", str(rec.get("website"))[:60], "| expect ~", frag)

json.dump(records, open(S + "records_company.json", "w"), default=str)
print("records written to", S + "records_company.json")
