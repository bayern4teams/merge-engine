# ruff: noqa: SIM115, RUF003
# Assemble verdicts.json (clauses a–f, both passes, content-based composition)
import json

S = "./"
E = json.load(open(S + "verdicts.json"))  # eval2 output (mapping-based)
V = {
    "meta": {
        "run": "literal E2E replay of wf_c45822d1 company ER through NEW fixer-wave code (branch fix/full-wave-2026-12 @ /home/bayern/tmp/fixwave-verify)",
        "corpus": "diffbot.company 3941 rows (live source, read-only; ordinals #0..#3940 reproduce old record ids; 707/707 GT ids remapped, 0 failures)",
        "llm": "disabled; deterministic path only; resolve cache stubbed off",
        "passes": {
            "A_shipped_cap20": "matching config exactly as shipped (FIX-05 block_max_size=20 default)",
            "B_cap_off": "same code, block_max_size=0 control to attribute blocking effects",
            "wave_harness": "scripts/replay_c458_acceptance.py: 339 owner pairs + 9 mechanism fixtures, ALL GREEN (exit 0)",
        },
        "pair_decider_spot_checks": {
            "DISH x DISH (dish.com)": "merge_proposal R2-same-domain",
            "DISH(dish.com) x retailer(weknowdish.com)": "separate R2-domain-diff (name-priority bypass NOT widened)",
            "Boeing x Boeing Satellite Systems": "human R2-name-partial (brand-extension)",
            "Boeing x Mesa Fire (boeing.com/features URL)": "separate R3-sibling",
            "dealer paths directvdealer.com/*": "separate B1-name-disagree (B1 mechanism enforced)",
            "Pacific Nw x Pacific Northwest Satellite (same dealer path)": "merged (alias-suffix) - the one C2-internal merge in pass B",
            "Techstars x Techstars (investor, live records)": "human B1-unnamed -> decider blind: surfaceform not in _NAME_KEYS, no name-suffix hit",
            "relation sibling edges (Concord V x Concord IV)": "separate R1-payload (R1 scope rule enforced)",
            "relation 'Braintree IV Maritime' x '... Corp'": "separate R1-payload (relatedcompanyid differs -> genuinely different edges in current corpus)",
        },
    },
    "clause_a_DISH": {
        "brand_vs_retailer_separated": True,
        "evicted8_out_of_dish_cluster": True,
        "passA": {
            "dish_com_269_rows": "239 clusters (top 9)",
            "weknowdish_259_rows": "184 clusters (top 51)",
            "dishnetwork_54_rows": "35 clusters",
            "verdict": "FAIL - both clusters fail to form (blocking cap)",
        },
        "passB": {
            "C0keep_318_rows": "merged into 7 fragments: 243 (dish.com core) + 24 + 20 + 18 (dishnetwork.com) + 6 + 2 + 2; 5 singles",
            "weknowdish_265_rows": "229 in ONE cluster + two 2s + 34 singles (74.6% of pair-mass retained)",
            "brand_owner_vs_retailer": "separated: 0 C1/evicted members in any DISH fragment; 0 C0keep in weknowdish cluster",
            "dish.com_vs_dishnetwork.com": "kept SEPARATE (R2-domain-diff treats one brand's two domains as different orgs)",
            "verdict": "PARTIAL PASS - separation fully correct; 326-cluster forms only as 5-6 fragments (59.6% of core pair-mass), 265-cluster as 229+tail",
        },
    },
    "clause_b_directvdealer_e07d2a58": {
        "old": "251/251 domain-det edges, 29 distinct dealers in one cluster",
        "passA": "29/29 split (by accident of blocking)",
        "passB": "29 members -> all separate EXCEPT one merge: 'Pacific Nw Satellite' x 'Pacific Northwest Satellite' (alias-suffix on the SAME dealer path residential.directvdealer.com/washington/sequim); Scotty pair (#1589 x #828, adjudication-allowed) NOT merged (different paths)",
        "pair_law": "B1-name-disagree + path-split keys enforced (spot-check confirmed)",
        "verdict": "PASS (1 borderline alias merge of same-path same-dealer spelling variants; 0 cross-dealer merges)",
    },
    "clause_c_boeing_f29fadf2": {
        "mesa_fire_stays_out": True,
        "passA": "9 rows -> 9 singletons",
        "passB": "9 rows -> 8 clusters: only the 2 exact-name 'Boeing' rows (boeing.com, boeing.com/space) merged; Mesa Fire separate via R3-sibling; brand-extension pairs parked at human-review band, never auto-merged",
        "adjudication_expected": "all 9 KEEP-MERGED at company level (Mesa page is boeing.com content)",
        "verdict": "literal task question (Mesa out?) = PASS; ground-truth cluster (9 together) = FAIL (1/72 keep pairs retained)",
    },
    "clause_d_splits": {
        "Star29_f3372e8a": {
            "passB": "29 rows -> Star-8 keep-group NOT kept (8 singletons in B; a 2 in A); all evictions honored, 0 false evict->Star merges",
            "verdict": "split YES; adjudication-allowed Star core (8) FAILS to stay merged (0/28 keep pairs in B)",
        },
        "Lockheed16_ffaf0765": {
            "passB": "atk.com x lockheedmartin.com: 0 merges (ATK pulled-in = 0); 4 identical 'Lockheed Martin' lockheedmartin.com rows stay merged; other LM rows singletons",
            "verdict": "split YES for the false edges (PASS); LM-8 keep-group only 4/8 retained (21% of keep pairs)",
        },
        "AMEKSKOM18_fae7b98a": {
            "members": 18,
            "passA_subclusters": 17,
            "passA_illegal_merges": [["#3493", "#843"]],
            "passB": "18 -> 18 singletons, 0 illegal merges (A's one illegal merge disappears)",
            "STARBLAYZER_llc2 x llc3 pair (adjudication-allowed)": "not merged",
            "verdict": "PASS",
        },
        "roman_numeral_10_b8566289": {
            "members": 10,
            "passB": "all 10 separate, R1-payload/R1-scope enforced on sibling edges",
            "exact_dup_pair_#1991_x_#2035": "NOT REPRODUCIBLE: current diffbot.companyrelation has exactly ONE 'Concord V Maritime Corp' row and no surfaceform-identical duplicate among the 10 -> old-wave duplicate pair is absent from the current corpus; C20 keep-merge cannot be tested; relation pipeline overall: 6175 clusters, ZERO merges, 11,533 pairs separated by R1-scope",
            "verdict": "split PASS; keep-merge N/A (corpus drift)",
        },
    },
    "clause_e_techstars": {
        "pairs_from_adjudication": 22,
        "passA_merged": 0,
        "passB_merged": 0,
        "separated": 22,
        "root_cause": "company_investor live records carry the name in 'surfaceform'; _NAME_KEYS=(personname,name,fullname,legal_name,label,title) and suffix rule (endswith 'name') misses 'surfaceform' -> decide_pair sees no name -> B1-unnamed human -> silent; falls through to heuristic scorer which separates",
        "R1_scope_rule_and_R2_alias": "R1 companyid scope works (relation R1-scope x11,533); R2 alias-suffix fires only when a name is visible (company 'STARBLAYZER' pair seen). On live investor records the Techstars-class pairs are NEVER reached by R1/R2",
        "adjudication_stance": "these pairs are NEEDS-HUMAN (no asserted merge); wave harness pins Techstars as 'human:ok' using name= fixtures",
        "verdict": "FAIL as literal clause (0/22 merged by R1/R2); ground-truth-wise they are separated-not-reviews, defensible only because GT never asserted merge. Investor clusters 794 == old 794, auto_matched 1068",
    },
    "clause_f_false_split_check": {
        "population": "40,978 old-wave retained 1.0-edges with identical name+site (true duplicates); 219 both-endpoints-remappable",
        "passA": {
            "random_10_sample_merged": 0,
            "kept_all_219": 3,
            "recall": 0.0137,
            "verdict": "CATASTROPHIC FAIL - identical duplicate rows no longer compared (block slice)",
        },
        "passB": {
            "random_10_sample_merged": 10,
            "kept_all_219": 219,
            "recall": 1.0,
            "verdict": "PASS",
        },
    },
    "headline_metrics": {
        "company_clusters": {"old": 2525, "passA": 3663, "passB": 3285},
        "candidate_pairs": {"old": 452756, "passA": 21897, "passB": 452825, "possible": 7763770},
        "true_dup_edge_recall": {"A": 0.0137, "B": 1.0},
        "adjudication_keep_pair_mass_retained_B": 0.657,
        "adjudication_keep_pair_mass_retained_A": 0.014,
        "precision_on_26_company_clusters_B": "strict full-match 2/8 (C2 dealer, C3 AMEKSKOM); partial-credit 5/8 (C0,C1,C5,C6,C7 = separations all correct, keep-groups fragmented); hard fails 3/8 (C4 GD 0/5, C7 Boeing 1/9 rows-together, C6 Star-core 0/8)",
        "false_merges_into_flagged_clusters_B": 0,
        "adjudicator_rule_firings_B_company": {
            "separate:R2-domain-diff": 4916,
            "human:B1-aggregator": 4523,
            "separate:B1-name-disagree": 79,
            "separate:R2-domain-one-sided": 54,
            "human:R2-name-partial": 13,
            "separate:R3-sibling": 1,
            "human:R2-no-domain": 2,
        },
    },
    "most_concerning_regression": "FIX-05 blocking cap: block_max_size defaults to 20 and the trim is a sort-key slice, so the shipped default config silently drops ~95% of candidate pairs (21,897 vs 452,825) and splits even byte-identical duplicate rows (1.0-edge recall 1.4%; random 10/10 true-dup pairs broken). The wave's own acceptance harness (339 pairs GREEN) cannot see this because it feeds pairs directly and never runs blocking. Second-order: with the cap off, KEEP-MERGED ground truth still fails on brand-domain groups (Boeing 2/9, GD 0/5, LM 4/8, Star-core 0/8, dish.com vs dishnetwork.com) because the new domain/sibling/name-partial laws demote every cross-URL same-brand pair to human/separate while only identical-row 1.0 agreement auto-merges.",
    "eval2_raw": E,
}
json.dump(V, open(S + "verdicts.json", "w"), indent=1, default=str)
print("verdicts.json written", len(json.dumps(V)))
