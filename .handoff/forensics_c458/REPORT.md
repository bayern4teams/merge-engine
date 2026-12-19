# Forensic replay report — run wf_c45822d1 (v8_diffbot_2)
All numbers are outputs of the real repo functions (in-process replay with
MatchModel.from_params(cached params) + resolve_entities internals), READ-ONLY,
against logs/spool/wf_c45822d1.duckdb rows and _resolve_cache rowids 15250 (company)
/ 15243 (company_contact). Scripts: scratch/c458/{final,chain,boeing36,contact,keptpath}.py

## Display semantics (verified, resolve_entities.py :1226/:3685/_min_internal_confidence)
- Pending-pair "confidence" = the pair score itself, banded [auto_exclude 0.70, auto_match 0.95).
  Payload minimums: company 0.93, company_contact 0.895/0.932, person 0.70, industry 0.723.
- Cluster "conf" = min INTERNAL EDGE over ALL scored pairs in the cluster
  (min_internal_confidence over edge_weight) — INCLUDES below-band/excluded pairs.
  It is NOT avg-linkage and NOT the merge-edge average.
  Boeing 9: 30 internal pairs 1.0, 6 pairs 0.0 (excluded, both-URL-path conflicts) -> displays 0.00.
  the18 (fae7b98a): 69 edges >=0.95, excluded internal pair at 0.02 -> displays 0.02.
  contact 9735e851: 7 merge edges min 0.9757, excluded internal pair 0.418 -> displays 0.418 ("5@0.42").
  DISH 326: min 0.95 evidence but excluded internal pairs exist -> 0.00.

## Case 1 DISH (C0=708fa8ae 326 recs, C1=c1a801fd 265 recs)
(a) different websites DISH Satellite TV(dish.com) vs Dish Satellite TV(dishnetwork.com):
    model bits: name exact +5.08, fullname exact +3.68, description exact +2.95,
    domain disagree -1.946, descriptors disagree -3.916, types disagree -3.163
    -> model_raw 0.1028, domain conflict caps at 0.93, BUT three_way(name relation=same
    + anchor shared-identifying-value=True) promotes to exactly 0.95 -> AUTO-MERGED.
(b) same website (#1003/#1143): det_match(website domain)=True -> conf=1.0, model irrelevant (0.0).
(c) typo "Dish Saatellite TV" (weknowdish.com) vs DISH Satellite TV (dish.com):
    name strong +3.873, fullname strong +3.888, description exact +2.95 -> model 0.999;
    domain disagree conflict caps to 0.93; three_way anchor=False -> stays 0.93 -> PENDING (payload 0.93).
(d) C0 x C1 promoted edge (dish.com vs weknowdish.com, same name): model 0.4679 ->
    three_way same-name+anchor -> 0.95. 2,439 such confident cross-cluster edges existed.
(e) Chain dish.com -> dishnetwork.com -> dishnetwork.com -> weknowdish.com:
    hop weights 0.95 (3-way promoted), 1.0 (same-domain det), 0.95 (3-way promoted).
    Pre-WNP C0+C1 in ONE component; WNP (keep edge >= mean weight at >=1 endpoint)
    dropped ALL 2,439 direct C0xC1 edges (0.95 < mean at both hub ends: means 0.9844/0.9978 etc)
    and the 0.95 chain hops too; post-WNP kept graph has NO C0->C1 path
    (components: 532 | 327 | 269 | 39 | 32 | 31 | 19 | 16...).
    So C0 (dish.com+dishnetwork.com) and C1 (weknowdish.com) stayed SEPARATE clusters;
    the 0.95 promoted edges merged different-domain records only INSIDE each hub.
    Owner's "treated same" = (a): exact same name string + anchor promotion overrode the domain disagree.

## Case 2 Boeing f29fadf2 (9 recs)
36 internal pairs replayed: 30 pairs det_match(website domain boeing.com)=1.0
  (names all 'different', model ~0.0 — det match bypasses everything).
  Mesa Fire Dept (#134, website boeing.com/features/2014/12/bca-fire-dep...) joins via det edges
  to bare boeing.com members (#1383/#1886/#2766/#2820 -> 1.0).
6 pairs FINAL=0.0: both sides carry different boeing.com PATHS
  (#134 vs #2376,#3793,#753; #2376 vs #3793,#753; #3793 vs #753) -> domain conflict ->
  min(model 0.0, 0.93)=0.0 -> auto-EXCLUDED, but cluster already connected by the 30 auto edges
  (union-find over WNP-kept graph; WNP kept them: w=1.0 >= mean at both ends).
  Split stage: min_cohesion default 0.0 -> cohesion check dead -> no split.
  Displayed conf = min internal scored edge = 0.0. "avg-linkage 0.00" is this min-edge display.

## Case 3 the 29s
e07d2a58 (29 recs, directvdealer.com): ALL 251 internal edges = det_match(domain exact) = 1.0.
  Pair 'Personal Touch Satellites' vs 'Arkansas Satellite' (both directvdealer.com):
  domain exact (det field) -> 1.0 while model itself = 0.0; matched domain +5.218;
  mismatched founded -4.892, alldescriptions -4.211, description -4.145, types -3.163,
  fullname -3.040, name -3.033 (all drowned by the deterministic domain rule).
f3372e8a (29 recs): pair 'Star Satellite'(no site) vs 'Star Satellite'(starhomeservices.com):
  fullname exact +8.757, name exact +5.08, types exact +2.066 -> model 0.1853;
  three_way same-name + anchor -> 0.95. 162/162 edges >=0.95 (min 0.95).
Website-domain exact (det) or same-name+anchor are what pushed past 0.95 — not descriptions.

## Case 4 phones/contacts
company_contact FS fit is band-DEGENERATE (prior 3.14e-4; even full agreement < 0.70) ->
rule/heuristic path floors the bands (status degenerate_fit_rule_floor).
Pending band pairs (payload conf 0.932 / 0.895): SAME companyid, SAME contacttype OFFICE,
SAME created_at, DIFFERENT phone; heuristic 0.9325/0.895 < 0.95 -> band, not merged, not excluded.
Debug log (lines 2214613+): the LLM actually said p=0.15-0.25 "likely separate contact
records" — the retained/displayed score is the pre-LLM heuristic, not the LLM's opinion
(the LLM veto only applies at p>=0.95). Displayed 0.9325 with "phones differ" = heuristic score kept.
Cluster 9735e851 (5 recs, "conf=0.42"): merge edges 0.9757-0.9776 are heuristic-floor scores
(e.g. prensa@thalesgroup.com vs info.no@thalesgroup.com: same companyid+type+created_at);
model replay for that edge = 0.00048. Displayed 0.418 = min internal scored pair (an excluded one).
The owner is mixing pair confidence ([0.70,0.95] pending display) with cluster min-edge display.

## Case 5 the 18 (fae7b98a) — AMEKSKOM / AYPISET etc (18 Russian satellite-telecom records)
Merge edges (69 >=0.95) driven by shared directory boilerplate, e.g. 'L-GRUPP' vs 'AMEKSKOM':
  alldescriptions exact +7.448, descriptors exact +7.247, summary weak +3.106,
  founded strong +1.822, types exact +1.003 vs name disagree -3.033, description weak -2.062,
  fullname weak -1.877 -> model 0.9962. Same for 'L-GRUPP' vs 'STARBLAYZER-VOSTOK' -> 0.9931.
10 edges via LLM judge (p 0.95-0.99, e.g. shared-site anchors).
WNP: 69 internal confident edges, 44 kept (each node keeps >=1 edge above its own mean);
triangle/min_cohesion split disabled (0.0) -> cluster survived.
Displayed conf 0.02 = min internal scored pair: excluded pair #1671-#664 model 0.0196->0.02
(and LLM-excluded KOSMICHESKAJA SVJAZ pairs at 0.02/0.05 inside the component's edge set).
