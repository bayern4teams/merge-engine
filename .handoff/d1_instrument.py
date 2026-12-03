"""D1: pin the death point of truth cross pairs in the gleif runs.
Replays the app's own blocking + comparison + fitted-model scoring in-process
on the run's cached extraction (spool duckdb). Read-only.
Blocking is deterministic given the extracted records -> replaying it with the
real _generate_candidate_pairs yields EXACTLY the app's candidate set (verified:
recomputed == app count, and all cluster-retained pairs are subset members)."""

import glob
import json
import sys

import duckdb

sys.path.insert(0, "/home/bayern/Projects/merge-engine/src")
from mcp_server.tools.fellegi_sunter import MatchModel
from mcp_server.tools.resolve_entities import (
    _build_comparison_vector,
    _cached_projection,
    _generate_candidate_pairs,
    _normalize,
    _record_id,
)

R, truth_xw, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
AUTO_MATCH, AUTO_EXCLUDE = 0.95, 0.7

spool = glob.glob(R + "/logs/spool/wf_*.duckdb")[0]

c = duckdb.connect(spool, read_only=True)
recs, rows_by_id = [], {}
for rid, _o, _t, p in c.execute(
    "select record_id, origin_id, origin_table, payload from rows_company"
).fetchall():
    d = json.loads(p)
    d["_origin_id"], d["_origin_table"], d["_origin_id_row"] = rid.split(":")
    recs.append(d)
    rows_by_id[_record_id(d)] = d

rc = duckdb.connect(R + "/logs/spool/_resolve_cache.duckdb", read_only=True)
res = json.loads(rc.execute("select result_json from resolve_cache").fetchone()[0])
model = MatchModel.from_params(res["match_model_params"])
stats = {}
cands = _generate_candidate_pairs(recs, None, stats)
cand_set = {(a, b) for a, b, _, _ in cands}
cross_cand = [(a, b) for a, b, _, _ in cands if a.split(":")[0] != b.split(":")[0]]
pcache = {}
proj = {
    rid: (set(_cached_projection(rows_by_id[rid], pcache)[0]) - {"updated_at"})
    for rid in rows_by_id
}
cross_empty = sum(1 for a, b in cross_cand if not (proj[a] & proj[b]))

with open(truth_xw) as tf:
    pairs = [line.strip().split("|") for line in tf if line.strip()]


def app_id(t):
    for rid in rows_by_id:
        if rid.startswith(t.split(":")[0] + ":") and rid.endswith(":" + t.split(":")[-1]):
            return rid


n_missing_rec = n_not_cand = n_cand = n_vec = n_auto_excl = n_auto_merg = 0
not_cand_examples, empty_vec_missing = [], []
for a, b in pairs:
    ra, rb = app_id(a), app_id(b)
    if not ra or not rb:
        n_missing_rec += 1
        continue
    key = tuple(sorted((ra, rb)))
    if key not in cand_set:
        n_not_cand += 1
        if len(not_cand_examples) < 15:
            not_cand_examples.append((ra, rb, sorted(proj[ra] & proj[rb])))
        continue
    n_cand += 1
    vec = _build_comparison_vector(
        rows_by_id[ra], rows_by_id[rb], _normalize, pcache, model.token_df
    )
    data_vec = {k: v for k, v in vec.items() if k != "updated_at"}
    if data_vec:
        n_vec += 1
    prob = model.probability(vec)
    if prob < AUTO_EXCLUDE:
        n_auto_excl += 1
    if prob >= AUTO_MATCH:
        n_auto_merg += 1

summary = {
    "run": R.split("/")[-1],
    "records": len(recs),
    "recomputed_candidates": len(cands),
    "app_candidates": res["candidate_pairs"],
    "cross_candidates": len(cross_cand),
    "cross_candidates_empty_data_intersection": cross_empty,
    "truth_xw_pairs": len(pairs),
    "missing_app_record": n_missing_rec,
    "not_in_candidates": n_not_cand,
    "in_candidates": n_cand,
    "in_cand_with_nonempty_data_vector": n_vec,
    "in_cand_auto_excluded": n_auto_excl,
    "in_cand_auto_merged": n_auto_merg,
    "not_cand_examples": not_cand_examples,
}
with open(out_path, "w") as of:
    json.dump(summary, of, indent=1)
print(json.dumps({k: v for k, v in summary.items() if k != "not_cand_examples"}, indent=1))
print("not_cand_examples:", not_cand_examples[:5])
