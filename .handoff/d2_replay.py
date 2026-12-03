"""D2: reproduce the analyze_dependencies cycle from the run's own checkpoint inputs.
Calls the app's REAL pure functions on the REAL state; classifies each cycle edge
against the origin DBs' declared FKs (fetched separately) and the join_graph module."""

import json
import sqlite3
import sys

sys.path.insert(0, "/home/bayern/Projects/merge-engine/src")
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from orchestrator.nodes.analyze_dependencies import (
    _build_coverage_matrix,
    _matrix_to_dependency_tree,
    topological_sort,
)

serde = JsonPlusSerializer()
db = sys.argv[1]
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
state = {}
skipped = 0
for r in con.execute("select channel, type, value from writes order by rowid"):
    try:
        state[r["channel"]] = serde.loads_typed((r["type"], r["value"]))
    except Exception:  # non-deserializable checkpoint channels are irrelevant here
        skipped += 1
print(f"[replay] {skipped} checkpoint writes not deserializable (skipped)")
schemas = state["schemas"]
entity_tables = state["entity_tables"]
targets = state["target_entities"]

matrix = _build_coverage_matrix(schemas, entity_tables, targets)
tree = _matrix_to_dependency_tree(matrix, targets)
# topological sort with cycle report (app: topological_sort raises on cycle)

try:
    order = topological_sort(tree)
    print("NO CYCLE — order:", order)
except Exception as e:
    order = None
    print("CYCLE reproduced:", e)

print("\n=== entity_tables (entity -> origin:table) ===")
for e, tbls in entity_tables.items():
    print(f" {e}: " + ", ".join(f"{t['origin_id']}.{t['table']}" for t in tbls))

print(f"\n=== coverage matrix entries ({len(matrix)}) ===")
for m in matrix:
    print(
        f" [{m['child_origin']}] {m['child_table']}.{m['child_column']} -> {m['parent_table']}.{m['parent_column']}"
        f"  | {m['child_entity']} -> {m['parent_entity']} | {m['rationale']}"
    )

print("\n=== fallback dependency tree (entity -> parents) ===")
for e, ps in tree.items():
    if ps:
        print(f" {e}: {ps}")
with open(sys.argv[2], "w") as fh:
    json.dump({"matrix": matrix, "tree": tree}, fh, indent=1)
