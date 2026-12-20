# ruff: noqa: E402, SIM115, B905
# E2E replay: NEW fixer-wave pipeline on reconstructed wf_c45822d1 corpora (LLM off, deterministic path).
import asyncio
import json
import logging
import os
import sys
import time

sys.path.insert(0, "/home/bayern/tmp/fixwave-verify")
os.chdir("/home/bayern/tmp/fixwave-verify")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

S = "/home/bayern/.hermes/cache/scratch/replay_new_wave/"

from src.mcp_server.tools import resolve_cache as RC

RC.get = lambda *a, **k: None  # no read
RC.put = lambda *a, **k: None  # no write to the live cache
import psycopg2

import src.mcp_server.tools.resolve_entities as R
from src.mcp_server.tools.metadata_classification import metadata_columns_by_table
from src.utils.config_loader import load_config

cfg = load_config()
mcfg = cfg.matching.model_dump()
mcfg["block_max_size"] = 0  # PASS-B control: FIX-05 trim OFF
print("matching config:", mcfg)

state = json.load(open(S + "state_channels.json"))
metadata = metadata_columns_by_table(state["schemas"])

import sqlite3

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

ENT = {  # entity -> (table, origin_table_str as seen in record ids)
    "company": "diffbot.company",
    "company_investor": "diffbot.companyinvestor",
    "relation_ship_type": "diffbot.companyrelation",
}


def fetch_records(entity):
    full = ENT[entity]
    cur = pg.cursor()
    cur.execute(f"SELECT * FROM {full}")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    recs = []
    for idx, r_ in enumerate(rows):
        rec = {c: v for c, v in zip(cols, r_)}
        rec["_origin_id"] = "origin_1"
        rec["_origin_table"] = full
        rec["_origin_id_row"] = f"#{idx}"
        recs.append(rec)
    return recs


def without_metadata(records):
    out = []
    for rec in records:
        cols = metadata.get((str(rec.get("_origin_id")), str(rec.get("_origin_table", "")).lower()))
        if cols and any(k.lower() in cols for k in rec):
            rec = {k: v for k, v in rec.items() if k.lower() not in cols}
        out.append(rec)
    return out


def comparison_field_mapping(entity):
    fm = (state.get("field_mappings") or {}).get(entity) or {}
    own_tables = {entity.lower()}
    out = {}
    for src_, info in fm.items():
        if isinstance(info, dict):
            column = info.get("dest_column")
            table = info.get("dest_table") or entity
        else:
            column, table = str(info), entity
        if column and str(table).lower() in own_tables:
            out[str(src_)] = str(column)
    return out


async def main():
    results = {}
    for entity in ENT:
        raw = fetch_records(entity)
        recs = without_metadata(raw)
        fm = comparison_field_mapping(entity)
        print(f"== {entity}: {len(recs)} records, field_mapping={fm}", flush=True)
        t0 = time.time()
        res = await R.resolve_entities_impl(
            entity_type=entity,
            records=recs,
            llm_config=None,
            known_cluster_ids=None,
            matching_rules=None,
            subject=None,
            process_pool=None,
            connector=None,
            matching_config=mcfg,
            relationship_index=({} if entity == "company" else None),
            llm_semaphore=None,
            field_mapping=fm or None,
        )
        print(
            f"== {entity} done in {time.time() - t0:.1f}s clusters={len(res['clusters'])} "
            f"matched={res.get('auto_matched')} excluded={res.get('auto_excluded')} "
            f"adjud={res.get('adjudication_counts')}",
            flush=True,
        )
        results[entity] = res
    json.dump(results, open(S + "new_wave_results_passb.json", "w"), default=str)
    print("written new_wave_results_passb.json")


asyncio.run(main())
