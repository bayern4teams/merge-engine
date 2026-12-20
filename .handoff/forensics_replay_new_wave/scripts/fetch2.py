# ruff: noqa: SIM115
import json
import os
import sqlite3
import subprocess

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

ser = JsonPlusSerializer()
con = sqlite3.connect(
    "file:/home/bayern/Projects/merge-engine/data/checkpoints.db?mode=ro", uri=True
)
r = con.execute(
    "SELECT type,value FROM writes WHERE thread_id='wf_c45822d1' AND channel='origins' ORDER BY length(value) DESC LIMIT 1"
).fetchone()
origins = ser.loads_typed((r[0], bytes(r[1])))
os.environ["PGPASSWORD"] = str(origins[0]["connection"]["password"])

pay = json.load(open("/home/bayern/Projects/merge-engine/.tmp/hermes_probe_c45822d1_final.json"))[
    "interrupt_data"
]["data"]
seen = set()
for pc in pay["pending_merge_candidates"]:
    seen.add((pc.get("entity_type"), pc["record_ids"][0].split(":")[1]))
print(seen)
for key, label in (("Techstars", "TECHSTARS"), ("Maritime", "CONCORD")):
    for pc in pay["pending_merge_candidates"]:
        rs = pc.get("records", [])
        if rs and any(key in json.dumps(r.get("fields", {})) for r in rs):
            print(label, json.dumps(rs, default=str)[:1100])
            break

for t in ("companyinvestor", "companyrelation"):
    r = subprocess.run(
        [
            "psql",
            "-h",
            "10.10.9.41",
            "-p",
            "5401",
            "-U",
            "postgres",
            "-d",
            "testdiffbot",
            "-Atc",
            f"select count(*) from diffbot.{t}",
        ],
        capture_output=True,
        text=True,
    )
    print(t, r.stdout.strip() or r.stderr)
