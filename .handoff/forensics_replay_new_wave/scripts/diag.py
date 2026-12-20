# ruff: noqa: E402, SIM115, B905
import json
import sys

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
import os

os.chdir("/home/bayern/tmp/fixwave-verify")
import logging

logging.disable(logging.CRITICAL)
from src.mcp_server.tools.entity_adjudication import decide_pair

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"
recs = json.load(open(S + "records_company.json"))
by = {}
for r in recs:
    by.setdefault((r.get("entityname") or "").lower(), []).append(r)


def show(label, a, b):
    if not a or not b:
        print(label, "-> missing")
        return
    d = decide_pair("company", a, b)
    print(label, "->", d.decision, "|", d.rule, "|", str(d.rationale)[:130])
    print(
        "    A:",
        a.get("entityname"),
        "|",
        a.get("website"),
        "  B:",
        b.get("entityname"),
        "|",
        b.get("website"),
    )


dd = [r for r in by.get("dish satellite tv", []) if "dish.com" in (r.get("website") or "")]
show("DISH x DISH (dish.com)", dd[0], dd[1])
wk = [r for r in recs if "weknowdish" in (r.get("website") or "").lower()]
print("weknowdish rows:", len(wk), [r.get("entityname") for r in wk[:3]])
show("DISH x WEKNOWDISH", dd[0], wk[0] if wk else None)
bo = [r for r in recs if (r.get("entityname") or "") == "Boeing"]
bs = [r for r in recs if "Boeing Satellite" in (r.get("entityname") or "")]
mf = [r for r in recs if "Mesa Fire" in (r.get("entityname") or "")]
print("Boeing rows:", len(bo), "BoeingSat:", len(bs), "Mesa:", len(mf))
show("Boeing x BoeingSat", bo[0], bs[0])
show("Boeing x Mesa", bo[0], mf[0] if mf else None)
gd = by.get("general dynamics", [])
show("GD x GD", gd[0], gd[1] if len(gd) > 1 else None)
lm = [r for r in recs if (r.get("entityname") or "") == "Lockheed Martin"]
atk = [r for r in recs if "Alliant" in (r.get("entityname") or "")]
print("LM rows:", len(lm), "ATK:", [(r.get("entityname"), r.get("website")) for r in atk[:3]])
show("LM x ATK", lm[0], atk[0] if atk else None)
show("LM x LM", lm[0], lm[1] if len(lm) > 1 else None)
st = by.get("star satellite", [])
show("Star x Star", st[0], st[1] if len(st) > 1 else None)
# aggregator domain pair: two distinct directvdealer paths
dv = [r for r in recs if "directvdealer.com/" in (r.get("website") or "")]
show("Dealer1 x Dealer2 (directvdealer paths)", dv[0], dv[1] if len(dv) > 1 else None)
dv0 = [
    r
    for r in recs
    if (r.get("website") or "").lower().rstrip("/")
    in ("directvdealer.com", "www.directvdealer.com")
]
show("BareDomain x PathDealer", dv0[0] if dv0 else None, dv[0])
# investor
import sqlite3

import psycopg2
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

ser = JsonPlusSerializer()
qc = sqlite3.connect(
    "file:/home/bayern/Projects/merge-engine/data/checkpoints.db?mode=ro", uri=True
)
rr = qc.execute(
    "SELECT type,value FROM writes WHERE thread_id='wf_c45822d1' AND channel='origins' ORDER BY length(value) DESC LIMIT 1"
).fetchone()
orig = ser.loads_typed((rr[0], bytes(rr[1])))[0]["connection"]
pg = psycopg2.connect(
    host=str(orig["host"]),
    port=int(orig["port"]),
    user=str(orig["user"]),
    password=str(orig["password"]),
    dbname=str(orig["database"]),
)
pg.set_session(readonly=True, autocommit=True)
cur = pg.cursor()
cur.execute("SELECT * FROM diffbot.companyinvestor")
cols = [d[0] for d in cur.description]
irows = [dict(zip(cols, row)) for row in cur.fetchall()]
json.dump(irows, open(S + "records_company_investor.json", "w"), default=str)
t = [r for r in irows if (r.get("surfaceform") or "") == "Techstars"]
tv = [r for r in irows if (r.get("surfaceform") or "") == "Techstars Ventures"]
print("Techstars investor rows:", len(t), "Ventures:", len(tv))
for pair, lbl in (
    ((t[0], tv[0]), "Techstars x Techstars Ventures"),
    ((t[0], t[1]), "Techstars x Techstars"),
):
    d = decide_pair("company_investor", *pair)
    print(lbl, "->", d.decision, "|", d.rule, "|", str(d.rationale)[:130])
# relation exact duplicate pair (Concord V) & roman siblings
cur.execute("SELECT * FROM diffbot.companyrelation")
cols = [d[0] for d in cur.description]
rrows = [dict(zip(cols, row)) for row in cur.fetchall()]
json.dump(rrows, open(S + "records_relation.json", "w"), default=str)
cc = [r for r in rrows if "Concord" in (r.get("surfaceform") or "")]
print("Concord rows:", len(cc), [(r.get("surfaceform"), r.get("relationtype")) for r in cc[:6]])
if len(cc) >= 2:
    import itertools

    dups = [
        (x, y)
        for x, y in itertools.combinations(cc, 2)
        if (x.get("surfaceform") == y.get("surfaceform"))
    ]
    for x, y in dups[:1]:
        d = decide_pair("relation_ship_type", x, y)
        print("Concord dup pair ->", d.decision, "|", d.rule, "|", str(d.rationale)[:130])
    if len(cc) >= 2:
        d = decide_pair("relation_ship_type", cc[0], cc[1])
        print("ConcordA x ConcordB ->", d.decision, "|", d.rule, "|", str(d.rationale)[:130])
