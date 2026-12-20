"""keep-pair-mass over the binding sheet's company KEEP groups (P2-4 metric).

Methodology (stated for review; the verifier's headline 65.7% Pass-B / 1.4%
Pass-A came from the same ground truth with their own grouping):

  * The 26 sheet clusters (C0..C25) mix KEEP-MERGED groups, SPLIT/SPLIT-ALL
    anti-groups, and non-company types. For the COMPANY metric only the
    sheet-adjudicated KEEP sub-entities count:
      C0 core   = cluster members minus the 8 sheet-evicted dealer rows
      C1        = all 265 (KEEP-MERGED)
      C2        = Scotty's pair {#1589,#828} only (SPLIT-ALL otherwise)
      C3        = {#2069,#3046} only
      C4        = all 5   (KEEP-MERGED)
      C5        = Lockheed Martin 8 (id list from the sheet)
      C6        = 'Star Satellite' 8 + 'C & G Satellite' 2 (sheet lists)
      C7        = all 9   (KEEP-MERGED)
  * Old -> new record identity rides remap_company.json (fingerprint map,
    targets are stable row ids of records_company.json; ambiguous 'multi'
    targets are byte-duplicate rows that now share a cluster, so any choice
    is cluster-equivalent).
  * mass = same-cluster pairs / all within-group pairs (combinatorial).

Usage: python keep_pair_mass_p24.py <new_wave_results.json>
       (expects gt_clusters_oldids.json + remap_company.json +
        records_company.json next to it or in the r2wave scratch dir)
"""

import collections
import json
import math
import os
import sys

SCRATCH = "/home/bayern/.hermes/cache/scratch/r2wave"


def load(name, wave_dir):
    for d in (wave_dir, SCRATCH):
        p = os.path.join(d, name)
        if os.path.exists(p):
            with open(p) as f:
                return json.load(f)
    raise FileNotFoundError(name)


def main(wave_path):
    wave_dir = os.path.dirname(os.path.abspath(wave_path))
    gt = load("gt_clusters_oldids.json", wave_dir)
    rm = load("remap_company.json", wave_dir)
    with open(wave_path) as f:
        nw = json.load(f)
    place = {}
    for c in nw["company"]["clusters"]:
        for m in c["record_ids"]:
            place[m] = c["cluster_id"]

    def gget(pref):
        (k,) = [k for k in gt if k.startswith(pref)]
        g = gt[k]
        return g["ids"] if isinstance(g, dict) else g

    def old(i):
        for ids in (gget(k) for k in gt):
            for x in ids:
                if x.endswith(f":#{i}"):
                    return x
        return None

    c0_evict = {old(i) for i in (953, 1794, 1831, 2264, 2551, 2936, 2895, 3301)}
    groups = {
        "C0 core": [x for x in gget("708fa8ae") if x not in c0_evict],
        "C1": gget("c1a801fd"),
        "C2 Scottys": [x for x in (old(1589), old(828)) if x],
        "C3 Starblayzer": [x for x in (old(2069), old(3046)) if x],
        "C4": gget("855b3f43"),
        "C5 LM": [x for x in map(old, (2865, 324, 3248, 3567, 3150, 3242, 3893, 860)) if x],
        "C6 Star": [x for x in map(old, (1676, 2635, 2717, 3317, 3330, 3750, 3863, 711)) if x],
        "C6 CG": [x for x in map(old, (1578, 2207)) if x],
        "C7 Boeing": gget("f29fadf2"),
    }
    K = T = 0
    for label, ids in groups.items():
        mapped = [rm[x]["new"] for x in ids if x in rm and rm[x]["new"] in place]
        cnt = collections.Counter(place[x] for x in mapped)
        kept = sum(math.comb(v, 2) for v in cnt.values())
        tot = math.comb(len(mapped), 2)
        top = cnt.most_common(1)[0][1] if cnt else 0
        print(f"{label}: mapped {len(mapped)}/{len(ids)} kept {kept}/{tot} top-cluster {top}")
        K += kept
        T += tot
    print(f"COMPANY KEEP-PAIR-MASS = {K}/{T} = {100.0 * K / T:.1f}%")

    # SPLIT-ALL anti-groups: the owner marked these rows as DISTINCT firms
    # sharing one scraped domain/name — co-clustering two of them is a false
    # merge (acceptance: none).
    splits = {
        "C2 directvdealer": gget("e07d2a58"),
        "C3 satellite-parts": gget("fae7b98a"),
    }
    for label, ids in splits.items():
        cnt = collections.Counter(
            place[rm[x]["new"]] for x in ids if x in rm and rm[x]["new"] in place
        )
        glued = sum(v for v in cnt.values() if v > 1)
        pairs = sum(math.comb(v, 2) for v in cnt.values())
        print(f"SPLIT-ALL {label}: rows co-clustered with a peer: {glued}, pairs {pairs}")

    # FALSE-MERGE audit: any new cluster that holds members of TWO different
    # sheet clusters is a fusion the owner never adjudicated. Report all of
    # them (the acceptance is zero).
    own = {}  # new record -> set of old sheet clusters it came from
    for cl_key, g in gt.items():
        ids = g["ids"] if isinstance(g, dict) else g
        for x in ids:
            if x in rm and rm[x]["new"] in place:
                own.setdefault(place[rm[x]["new"]], set()).add(cl_key[:8])
    fused = {cid: ks for cid, ks in own.items() if len(ks) > 1}
    print(f"FALSE-MERGE: {len(fused)} new clusters fuse members of >1 sheet cluster")
    for cid, ks in sorted(fused.items(), key=lambda kv: -len(kv[1]))[:12]:
        rows = sum(
            1 for c in nw["company"]["clusters"] if c["cluster_id"] == cid for _ in c["record_ids"]
        )
        print(f"  {cid[:8]} (rows={rows}) mixes clusters {sorted(ks)}")


if __name__ == "__main__":
    main(sys.argv[1])
