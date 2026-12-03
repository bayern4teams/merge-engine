import json
import sys
from collections import defaultdict

R = sys.argv[1]
viol = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] != "-" else []
with open(R + "/gates.jsonl") as f:
    for line in f:
        o = json.loads(line)
        if o.get("node") == "human_review_mappings":
            data = o["status"]["interrupt_data"]["data"]
            rows = data["mapping_rows"]
            ent_map = defaultdict(list)
            for r in rows:
                ent_map[r["entity_type"]].append(
                    (r["action"], r.get("origin_id"), r.get("source_field"), r.get("dest_column"))
                )
            unm = data.get("unmapped_fields") or []
            print("total mapping_rows:", len(rows))
            ents = sorted(
                set(list(ent_map) + [u.get("entity_type") for u in unm if isinstance(u, dict)])
            )
            for e in ents:
                m = [x for x in ent_map.get(e, []) if x[0] == "map"]
                s = [x for x in ent_map.get(e, []) if x[0] != "map"]
                um = [u for u in unm if isinstance(u, dict) and u.get("entity_type") == e]
                tag = "  <<< VIOLATOR" if e in viol else ""
                print(f"  {e}: map={len(m)} other={len(s)} unmapped_listed={len(um)}{tag}")
            if viol:
                for e in viol:
                    print(f"\n-- violator {e}: rows={ent_map.get(e)}")
                    um = [u for u in unm if isinstance(u, dict) and u.get("entity_type") == e]
                    print("   unmapped sample:", json.dumps(um[:4], default=str)[:400])
            break
