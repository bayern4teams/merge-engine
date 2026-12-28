# Pair & Cluster Adjudication Sheet — wf_c45822d1

Generated 2026-12-19 17:15 from `.tmp/hermes_probe_c45822d1_final.json` (payload cbde627d24dc1e1c). 26 low-confidence clusters · 339 pending pairs (strongest 339 of 70,542 review-band pairs). Ids shown as `#N` = `origin_1:diffbot.<entity>:#N`. Auto stage before this band: 243,594 auto-matched / 3,363,697 auto-excluded / 1,141 LLM-scored.

**Verdicts** — clusters: KEEP-MERGED / SPLIT / SPLIT-ALL. Pairs: AUTO-KEEP-SEPARATE / AUTO-MERGE-CANDIDATE (bulk-confirm list B.0) / NEEDS-HUMAN.

---

## A. Cluster adjudications (26)


All 26 clusters share one mechanical failure: *name/domain-text* clustering without website-path or companyid split keys. **Summary: KEEP-MERGED 3 · SPLIT 7 · SPLIT-ALL 16.**


### A.0 Skeleton→payload mapping

| skeleton | payload | size | entity | signature |
|---|---|---|---|---|
| skC0 | C0 | 326 | company | DISH dish.com megacluster |
| skC1 | C1 | 265 | company | We Know Dish retailer cluster |
| skC2 | C2 | 29 | company | directvdealer.com dealers |
| skC3 | C6 | 29 | company | Star Satellite mixed |
| skC4 | C19 | 23 | relation_ship_type | Airbus relation edges |
| skC5 | C3 | 18 | company | Russian satellite cos |
| skC6 | C5 | 16 | company | Lockheed/ATK mix |
| skC7 | C20 | 10 | relation_ship_type | Concord/Braintree shells |
| skC8 | C7 | 9 | company | Boeing divisions |
| skC9 | C11 | 7 | company_contact | Rocket Lab contacts |
| skC10 | C23 | 7 | company_location | Italy locations |
| skC11 | C13 | 6 | company_contact | GlobalSat contacts |
| skC12 | C4 | 5 | company | General Dynamics |
| skC13 | C8 | 5 | company_contact | Thales contacts |
| skC14 | C10 | 5 | company_contact | Terma contacts |
| skC15 | C12 | 3 | company_contact | SNC contacts |
| skC16 | C14 | 5 | company_contact | Hunter contacts |
| skC17 | C16 | 4 | company_contact | Mu-Del contacts |
| skC18 | C22 | 4 | relation_ship_type | Maxar edges |
| skC19 | C24 | 4 | company_location | San Antonio locations |
| skC20 | C9 | 3 | company_contact | EBAD contacts |
| skC21 | C15 | 3 | company_contact | Moog contacts |
| skC22 | C17 | 3 | company_contact | IAI contacts |
| skC23 | C18 | 5 | company_contact | Astronautics contacts |
| skC24 | C21 | 3 | relation_ship_type | GDELS edges |
| skC25 | C25 | 3 | company_location | Las Vegas locations |

### Cluster C0 · `708fa8ae80fa…` · company · size=326 · conf=0.0
- **profile:**18 distinct names; 3 distinct websites — top: 'DISH Satellite TV'×220, 'Dish Satellite TV'×47, 'Dish Network'×20, 'A Direct Dish Satellite Tv'×11
- **verdict: SPLIT**
- **detail:** KEEP the DISH-brand core (326 ids: DISH/Dish Satellite TV, Dish Network, (A )Direct Dish Satellite TV(elevision) on dish.com / dishnetwork.com — full member list below minus the evicted 8). EVICT 8 dealer/foreign-domain members, each its own sub-entity: #953 — Satellite Depot (record says 'retailer', Crystal River FL), #1794 — Satellites Unlimited (dealer, Greenwood MS), #1831 — DISHNET - Satellite TV (dealer, Nuevo CA), #2264 — Direct Sat Tv (dealer store page), #2551 — Satellite Dish TV Promotions (dealer, Greeley CO), #2895 — DISH by Satellite TVs (dealer, Martinez CA), #2936 — HDTV Satellite Service (record says 'retailer', NYC), #3301 — Dish Satellite TV on satellite-locations.com (dealer, Manasquan NJ — not a DISH domain).
- **evidence:** Evicted members name independent retailers with own cities/descriptions ('HDTV Satellite Service is a retailer…', '#3301 on satellite-locations.com, not a DISH domain'); core members carry DISH brand on official domains. conf=0.0 megacluster fused every DISH-branded store page including authorized retailers — cf. C1.
- **member ids (326):** #1003, #1014, #1043, #1044, #1046, #1052, #1063, #1065, #1066, #1082, #1091, #1093, #110, #1107, #1116, #1119, #1130, #114, #1143, #1146, #116, #1161, #117, #1198, #1200, #1205, #1254, #126, #1286, #1294, #1312, #1314, #133, #1357, #1392, #1394, #1406, #1407, #1421, #1426, #1447, #1466, #147, #1470, #1474, #1476, #1506, #1514, #1528, #1530, #1540, #1555, #1561, #1580, #159, #1592, #1596, #160, #1615, #1624, #1641, #1662, #1670, #1672, #1698, #17, #1704, #1706, #171, #1714, #1723, #1726, #1737, #1739, #1742, #1766, #1791, #1794, #1802, #1816, #1824, #1830, #1831, #1850, #1861, #1877, #1895, #1903, #1918, #1928, #194, #1960, #1965, #198, #1984, #2007, #2019, #2055, #2057, #2068, #2078, #209, #2090, #2092, #210, #2117, #2127, #2128, #214, #2169, #2196, #2200, #2201, #2204, #2205, #2218, #2222, #2237, #2248, #225, #2264, #2265, #2283, #2291, #2299, #2311, #2315, #2319, #2320, #2322, #2342, #2344, #2366, #2367, #2400, #2427, #2451, #2453, #2455, #2496, #2514, #2516, #2517, #2524, #2533, #2546, #2548, #2551, #2570, #2572, #2574, #258, #2586, #2590, #2613, #2694, #2703, #2728, #2729, #2741, #2754, #2771, #2780, #2785, #2794, #28, #2805, #2813, #2818, #2822, #2851, #2863, #2872, #2875, #2881, #2895, #2922, #2935, #2936, #2958, #2970, #2972, #2980, #2994, #2996, #3007, #3011, #3015, #3020, #3031, #3037, #3050, #3057, #3066, #307, #3075, #3079, #3092, #3137, #3144, #3164, #3170, #318, #3181, #3184, #319, #3193, #3198, #3204, #3208, #3218, #3271, #3288, #3301, #3304, #3318, #3339, #3348, #3349, #3356, #3371, #3380, #3383, #3384, #3402, #3405, #3426, #3444, #3474, #3481, #3496, #3520, #3528, #3529, #3548, #3556, #3565, #3566, #3568, #3569, #3586, #3589, #359, #3591, #3607, #3618, #3623, #3630, #3639, #365, #3656, #366, #3665, #3669, #3689, #3705, #3710, #3720, #3728, #3743, #3759, #376, #3768, #3796, #380, #3833, #3847, #3860, #3862, #3869, #3877, #3886, #390, #3910, #3912, #3920, #3921, #3930, #395, #5, #509, #512, #521, #527, #543, #556, #562, #567, #572, #577, #58, #581, #590, #603, #605, #62, #620, #627, #665, #676, #695, #699, #701, #718, #719, #729, #752, #755, #804, #809, #824, #834, #850, #866, #867, #87, #890, #898, #912, #920, #922, #947, #953, #962, #965, #99

### Cluster C1 · `c1a801fdc0e3…` · company · size=265 · conf=0.0
- **profile:**11 distinct names; 1 distinct websites — top: 'Dish Network'×229, 'Dish Satellite TV - Dish Authorized Retailer'×25, 'Dish Network Authorized Retailer Dish Satellite TV'×3, 'Dish Satellite TV - Dish Authroized Retailer'×1
- **verdict: KEEP-MERGED**
- **detail:** All 265 = storefront pages of ONE authorized-retailer operation on weknowdish.com (11 name variants: 'Dish Network' ×229, 'Dish Satellite TV - Dish Authorized Retailer' ±typos, typo twins 'Saatellite/Stellite/Satellite TVq/Dsih'); the 6 empty-website members carry the same storefront titles → same scrape source.
- **evidence:** Single website weknowdish.com ×259 + 6 name-matched empties; identical boilerplate description. CAUTION: this company is NOT DISH Corp — never merge C1 into C0 (drives 34 pending pairs, B.1).
- **member ids (265):** #1017, #1018, #1037, #1039, #1053, #1094, #1112, #1122, #1135, #1138, #1203, #1241, #1262, #1274, #1300, #1316, #1351, #1376, #1387, #1389, #139, #1409, #1420, #1423, #1479, #148, #1505, #1512, #1521, #1524, #1525, #1529, #1556, #1557, #1562, #1583, #1590, #1603, #1610, #1613, #1623, #1627, #1634, #1635, #1637, #1638, #1640, #1651, #1656, #1666, #1675, #1677, #168, #1694, #1705, #172, #1731, #1744, #1746, #175, #1772, #1776, #1778, #1779, #1781, #1786, #1808, #1813, #184, #1888, #1913, #192, #1920, #1927, #1936, #1939, #1946, #195, #1953, #1956, #1957, #196, #1973, #1977, #1989, #201, #2022, #2024, #2085, #2102, #2144, #2146, #2153, #2158, #2162, #2184, #2206, #2212, #2227, #2233, #2238, #2247, #2249, #2250, #2279, #2287, #2292, #2302, #2303, #2321, #2378, #2405, #241, #2412, #2418, #2445, #2449, #2467, #2468, #2471, #2476, #248, #2485, #2488, #2493, #2495, #2505, #2513, #2538, #2544, #255, #2556, #2561, #2582, #2595, #2600, #2607, #2630, #2655, #2669, #2677, #268, #2698, #2760, #2765, #2779, #278, #2800, #2803, #2806, #2826, #2830, #2834, #2850, #2909, #291, #2954, #2964, #297, #2983, #3002, #3014, #3047, #305, #3055, #3074, #3081, #3086, #3089, #3094, #3105, #3127, #313, #3146, #3149, #3206, #321, #3210, #3211, #3214, #3221, #3227, #3228, #3230, #3250, #3257, #3307, #3316, #3342, #3358, #3365, #3412, #3507, #3512, #3519, #3531, #3533, #3535, #3561, #3564, #3597, #3621, #3650, #3673, #3682, #3686, #3725, #3727, #3732, #3764, #3771, #3810, #3825, #3832, #3840, #3865, #3891, #39, #3908, #3924, #3926, #3929, #421, #422, #437, #446, #448, #508, #516, #540, #545, #560, #580, #582, #6, #601, #648, #653, #668, #669, #672, #686, #691, #692, #704, #727, #737, #741, #742, #744, #774, #775, #784, #793, #799, #821, #849, #857, #880, #89, #902, #903, #93, #98, #990

### Cluster C2 · `e07d2a584734…` · company · size=29 · conf=0.0
- **profile:**29 distinct names; 17 distinct websites — top: 'Personal Touch Satellites'×1, 'Arkansas Satellite'×1, 'Capital Satellites TV'×1, 'GDS Satellite'×1
- **verdict: SPLIT-ALL**
- **detail:** 29 records = 26 distinct DIRECTV-dealer businesses. Only defensible sub-group: {#1589, #828} (Scotty's SatellIte / Scotty's Satellite Service — same URL path directvdealer.com/ohio/portsmouth/north-kentucky-satellite; possibly also #2979 'North Kentucky Satellite' on bare domain — owner check). Remaining 26 members are singletons.
- **evidence:** Fused strangers sharing only the aggregator domain directvdealer.com; the website PATH is the identity key (capital-satellites-tv, gdssatellite, dave-the-satellite-guy, kami-express-services, jj-residential-satellite, skyvista, satellite-usa-inc, cablesatelliteservices, rafassatellite, gutreuter, ultravue, elite-satellite-services, rockbridgetelecom, national-sat-tv, matus — 15 path-identified dealers). 13 members on the bare domain keep all-distinct names → zero merge evidence.
- **member ids (29):** #1158, #1184, #1319, #1579, #1589, #1785, #2010, #2061, #212, #2351, #2502, #2696, #2764, #2896, #2937, #2979, #3189, #3253, #3315, #3523, #3526, #3579, #3753, #3917, #3940, #457, #619, #828, #840

### Cluster C3 · `fae7b98a7f27…` · company · size=18 · conf=0.02
- **profile:**18 distinct names; 4 distinct websites — top: ''L-GRUPP''×1, 'FEDERALNOE GOSUDARSTVENNOE UNITARNOE PREDPRIJaTIE 'KOSMIChESKAJa SVJaZ''×1, ''STARBLAYZER''×1, ''AMEKSKOM''×1
- **verdict: SPLIT-ALL**
- **detail:** 18 records → 17 sub-entities: only {#2069, #3046} group ('STARBLAYZER-VOSTOK' short form vs full legal form of the same LLC). All 16 others singletons: 'L-GRUPP' #1194, RSCC #1404, 'STARBLAYZER' #1671 (≠ Vostok), 'AMEKSKOM' #1713, 'NIIR-SVJaZ' #1820, 'EVTELSAT NETVORKS' #1943, ET& Saša A. Vilfan #256, 'AYPISET' #2671, 'SATIS-TL-94' AO #2959, 'STELLA KOMMYuNIKEYShN' #3067, TELEKOM END SATELLIT SOLYuShINS #3493, 'SATSTRIM' #3539, 'VAP GRUPP' #3838, 'DZhI TI EN TI' #445, 'ELTEKSAT' #664, 'KASAT' #843.
- **evidence:** 18 all-distinct names, 4 unrelated domains (rscc.ru, cpark.ru, satis-tl.com, eltek.info), all distinct companyids. 5 pending pairs (P9–P12, P44) re-ask merges inside this very cluster → MOOT after split (section D).
- **member ids (18):** #1194, #1404, #1671, #1713, #1820, #1943, #2069, #256, #2671, #2959, #3046, #3067, #3493, #3539, #3838, #445, #664, #843

### Cluster C4 · `855b3f434774…` · company · size=5 · conf=0.006
- **profile:**2 distinct names; 1 distinct websites — top: 'General Dynamics'×3, 'GENERAL DYNAMICS'×2
- **verdict: KEEP-MERGED**
- **detail:** All 5 = General Dynamics ('General Dynamics' ×3 on generaldynamics.com; 'GENERAL DYNAMICS' ×2 website-empty, case-only variants).
- **evidence:** Name-normalized equality + official domain on 3/5; per-scrape companyids differ but are not entity evidence.
- **member ids (5):** #1216, #188, #2106, #2667, #3711

### Cluster C5 · `ffaf07651a85…` · company · size=16 · conf=0.0
- **profile:**13 distinct names; 4 distinct websites — top: 'Lockheed Martin'×4, 'Atk Operations'×1, 'Digite'×1, 'Richard Dunkovich'×1
- **verdict: SPLIT**
- **detail:** KEEP sub-entity LOCKHEED MARTIN (8, official domain incl. divisions): #2865, #324, #3248, #3567, #3150, #3242, #3893, #860. EVICT sub-entity ALLIANT TECHSYSTEMS/ATK (3, atk.com): #1219, #260, #3610 (Allianttechsystemsinc. = Alliant Techsystems; Tactical Systems Div = ATK division). EVICT singletons: #1372 Richard Dunkovich, #2812 Connie Scanlon, #2941 Niedospial Rachel (personal names misfiled as companies), #1982 Nexus Bulletin Board System, #1355 Digite (unrelated name on an LM URL — scrape artifact; needs human if kept).
- **evidence:** Clean domain partition (lockheedmartin.com ×10 incl. paths / atk.com ×3 / empty ×3+Digite). ATK records were pulled in by Lockheed↔ATK acquisition history, not identity — distinct atk.com proves distinct entity.
- **member ids (16):** #1219, #1355, #1372, #1982, #260, #2812, #2865, #2941, #3150, #324, #3242, #3248, #3567, #3610, #3893, #860

### Cluster C6 · `f3372e8a394f…` · company · size=29 · conf=0.0
- **profile:**21 distinct names; 3 distinct websites — top: 'Star Satellite'×8, 'C & G Satellite'×2, 'Empire Satellite'×1, 'A Direct Dish Satellite Tv'×1
- **verdict: SPLIT**
- **detail:** KEEP sub-entity 'Star Satellite' (8): #1676, #2635, #2717, #3317, #3330, #3750, #3863, #711 (name-exact; own domains starhomeservices.com, starsatellite.net). KEEP sub-entity 'C & G Satellite' (2): #1578, #2207. EVICT 19 singletons (each own business): #1229 Empire Satellite, #1424 A Direct Dish Satellite Tv & #2095 DISH Satellite TV (DISH-brand → belong to C0 family), #2438 DIRECTV, #2023 Grant's Satellite Service, #2683 Central Iowa Satellite, #3039 Team Satellite Of Colorado, #3201 ARC Satellite Systems, #3357 Alaska Cellular & Satellite, #3471 Digital Satellite Systems, #3489 Satellite Depot, #3550 Cable TV Satellite Systems & Service, #3616 Hometown Satellite, #3680 Svoboda Satellite, #3795 Satellite Electronics, #3879 Satellite Systems Of Nevada, #3939 West Michigan Satellite Direct, #626 Satellite Center, #819 Midwest Satellite & Sound.
- **evidence:** 21 differently-named dealers fused solely by the shared directv.com dealer-directory domain. Star Satellite's own domains corroborate its keep-group.
- **member ids (29):** #1229, #1424, #1578, #1676, #2023, #2095, #2207, #2438, #2635, #2683, #2717, #3039, #3201, #3317, #3330, #3357, #3471, #3489, #3550, #3616, #3680, #3750, #3795, #3863, #3879, #3939, #626, #711, #819

### Cluster C7 · `f29fadf2a823…` · company · size=9 · conf=0.0
- **profile:**7 distinct names; 5 distinct websites — top: 'Boeing'×3, 'Boeing Mesa Fire Department'×1, 'Boeing North American Services'×1, 'BOEING INTEGRATED DEFENSE SY'×1
- **verdict: KEEP-MERGED**
- **detail:** All 9 = The Boeing Company + its divisions/facility (Boeing ×3, Boeing Satellite Systems, Defense Space & Security, Integrated Defense Sy, Commercial Airplane, North American Services, Mesa Fire Dept) — boeing.com throughout.
- **evidence:** Every website is boeing.com (root or subpage). Division-granularity alternative (documented): evict #134, #1886, #2376, #2766, #753, #871 as separate divisions; at company granularity all 9 are Boeing.
- **member ids (9):** #134, #1383, #1886, #2376, #2766, #2820, #3793, #753, #871

### Cluster C8 · `9735e8510819…` · company_contact · size=5 · conf=0.418
- **profile:**5 distinct names; 0 distinct websites — top: 'prensa@thalesgroup.com'×1, 'info.no@thalesgroup.com'×1, 'support.internet@thalesgroup.com'×1, 'ir@thalesgroup.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 5 mailboxes distinct → each its own contact record: {#1559} 'prensa@thalesgroup.com'; {#2256} 'info.no@thalesgroup.com'; {#3830} 'support.internet@thalesgroup.com'; {#4034} 'ir@thalesgroup.com'; {#518} 'supplychain@thalesgroup.com.au'
- **evidence:** ONE companyid EWapPjUJGN… across all 5 records — the cluster grouped every inbox of Thales; 5 distinct mailboxes; domains: thalesgroup.com, thalesgroup.com.au. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (5):** #1559, #2256, #3830, #4034, #518

### Cluster C9 · `e662dffcf7b9…` · company_contact · size=3 · conf=0.418
- **profile:**3 distinct names; 0 distinct websites — top: 'eyabriat@ebad.com'×1, 'jmstewart@ebad.com'×1, 'mdbeaman@ebad.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 3 mailboxes distinct → each its own contact record: {#1157} 'eyabriat@ebad.com'; {#3385} 'jmstewart@ebad.com'; {#434} 'mdbeaman@ebad.com'
- **evidence:** ONE companyid EzTZUSOeGM… across all 3 records — the cluster grouped every inbox of EBAD; 3 distinct mailboxes; domains: ebad.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (3):** #1157, #3385, #434

### Cluster C10 · `0f7f19f5e831…` · company_contact · size=5 · conf=0.418
- **profile:**4 distinct names; 0 distinct websites — top: 'webmaster@terma.com'×2, 'terma.dk@terma.com'×1, 'terma.hq@terma.com'×1, 'rmp@terma.com'×1
- **verdict: SPLIT**
- **detail:** MERGE exact duplicates only: {#13, #5004} = 'webmaster@terma.com'. EVICT the other 3 as distinct contacts: #461, #5243, #65.
- **evidence:** ONE companyid EHQ9OBNmLO… across all 5 records — the cluster grouped every inbox of Terma; 4 distinct mailboxes; domains: terma.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (5):** #13, #461, #5004, #5243, #65

### Cluster C11 · `7ac8f15439b7…` · company_contact · size=7 · conf=0.418
- **profile:**7 distinct names; 0 distinct websites — top: 'enquiries@rocketlabusa.com'×1, 'investors@rocketlabusa.com'×1, 'inquiries@rocketlabusa.com'×1, 'components@rocketlabusa.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 7 mailboxes distinct → each its own contact record: {#1300} 'enquiries@rocketlabusa.com'; {#23} 'investors@rocketlabusa.com'; {#2335} 'inquiries@rocketlabusa.com'; {#3857} 'components@rocketlabusa.com'; {#3968} 'media@rocketlabusa.com'; {#4178} 'privacy@rocketlabusa.com'; {#5200} 'spacesystems@rocketlabusa.com'
- **evidence:** ONE companyid EvsaZHt7lP… across all 7 records — the cluster grouped every inbox of Rocket Lab USA; 7 distinct mailboxes; domains: rocketlabusa.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (7):** #1300, #23, #2335, #3857, #3968, #4178, #5200

### Cluster C12 · `58f90ce5a0ed…` · company_contact · size=3 · conf=0.418
- **profile:**3 distinct names; 0 distinct websites — top: 'CommunicationsFromSNC@sncorp.com'×1, 'media.ssg@sncorp.com'×1, 'comms@sncorp.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 3 mailboxes distinct → each its own contact record: {#1616} 'communicationsfromsnc@sncorp.com'; {#2903} 'media.ssg@sncorp.com'; {#4073} 'comms@sncorp.com'
- **evidence:** ONE companyid EzC6wxmfZO… across all 3 records — the cluster grouped every inbox of SNC; 3 distinct mailboxes; domains: sncorp.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (3):** #1616, #2903, #4073

### Cluster C13 · `d4f0c788cfa6…` · company_contact · size=6 · conf=0.418
- **profile:**6 distinct names; 0 distinct websites — top: 'info@globalsat.us'×1, 'info@globalsat.com.bo'×1, 'contact@globalsat.com'×1, 'info@globalsat.com.co'×1
- **verdict: SPLIT-ALL**
- **detail:** All 6 mailboxes distinct → each its own contact record: {#1654} 'info@globalsat.us'; {#1944} 'info@globalsat.com.bo'; {#2429} 'contact@globalsat.com'; {#2731} 'info@globalsat.com.co'; {#3823} 'info@globalsat.com'; {#3942} 'info@globalsatgroup.com'
- **evidence:** ONE companyid EMmJjkBbsN… across all 6 records — the cluster grouped every inbox of GlobalSat; 6 distinct mailboxes; domains: globalsat.com, globalsat.com.bo, globalsat.com.co, globalsat.us, globalsatgroup.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (6):** #1654, #1944, #2429, #2731, #3823, #3942

### Cluster C14 · `d16c286b1f1c…` · company_contact · size=5 · conf=0.418
- **profile:**4 distinct names; 0 distinct websites — top: 'info@huntercomm.net'×2, 'mike.dougherty@huntercomm.net'×1, 'julian.dunn@huntercomm.net'×1, 'brent.perrott@huntercomm.net'×1
- **verdict: SPLIT**
- **detail:** MERGE exact duplicates only: {#1673, #388} = 'info@huntercomm.net'. EVICT the other 3 as distinct contacts: #3041, #3935, #4782.
- **evidence:** ONE companyid EKyIs7ecNM… across all 5 records — the cluster grouped every inbox of Hunter Communications; 4 distinct mailboxes; domains: huntercomm.net. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (5):** #1673, #3041, #388, #3935, #4782

### Cluster C15 · `8b7035427956…` · company_contact · size=3 · conf=0.418
- **profile:**3 distinct names; 0 distinct websites — top: 'space@moog.com'×1, 'KBostaph@moog.com'×1, 'kgibas@moog.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 3 mailboxes distinct → each its own contact record: {#1901} 'space@moog.com'; {#3902} 'kbostaph@moog.com'; {#686} 'kgibas@moog.com'
- **evidence:** ONE companyid E5HPL90xjM… across all 3 records — the cluster grouped every inbox of Moog; 3 distinct mailboxes; domains: moog.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (3):** #1901, #3902, #686

### Cluster C16 · `a014e596f672…` · company_contact · size=4 · conf=0.418
- **profile:**3 distinct names; 0 distinct websites — top: 'sales@mu-del.com'×2, 'TSamojedny@mu-del.com'×1, 'careers@mu-del.com'×1
- **verdict: SPLIT**
- **detail:** MERGE exact duplicates only: {#4131, #4546} = 'sales@mu-del.com'. EVICT the other 2 as distinct contacts: #2366, #905.
- **evidence:** ONE companyid EPta3Tw3cP… across all 4 records — the cluster grouped every inbox of Mu-Del; 3 distinct mailboxes; domains: mu-del.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (4):** #2366, #4131, #4546, #905

### Cluster C17 · `9c8c512a4903…` · company_contact · size=3 · conf=0.398
- **profile:**3 distinct names; 0 distinct websites — top: 'info@iaiusa.com'×1, 'info@iaidc.com'×1, 'iaihr@iaiusa.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 3 mailboxes distinct → each its own contact record: {#4425} 'info@iaiusa.com'; {#5006} 'info@iaidc.com'; {#768} 'iaihr@iaiusa.com'
- **evidence:** ONE companyid EFeAWbBvVO… across all 3 records — the cluster grouped every inbox of IAI (iaiusa/iaidc); 3 distinct mailboxes; domains: iaidc.com, iaiusa.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (3):** #4425, #5006, #768

### Cluster C18 · `87677ab39e85…` · company_contact · size=5 · conf=0.418
- **profile:**5 distinct names; 0 distinct websites — top: 'recruitment@astronautics.com'×1, 'm.loomis@astronautics.com'×1, 'customerservice@astronautics.com'×1, 'jobs@astronautics.com'×1
- **verdict: SPLIT-ALL**
- **detail:** All 5 mailboxes distinct → each its own contact record: {#4539} 'recruitment@astronautics.com'; {#4653} 'm.loomis@astronautics.com'; {#5094} 'customerservice@astronautics.com'; {#5096} 'jobs@astronautics.com'; {#5171} 'busdev@astronautics.com'
- **evidence:** ONE companyid E2VdnZZRdM… across all 5 records — the cluster grouped every inbox of Astronautics; 5 distinct mailboxes; domains: astronautics.com. Merging distinct mailboxes destroys distinct facts; exact-duplicate strings are the only legitimate merges.
- **member ids (5):** #4539, #4653, #5094, #5096, #5171

### Cluster C19 · `f444c3ccfe30…` · relation_ship_type · size=23 · conf=0.608
- **profile:**3 distinct names; 0 distinct websites — top: 'Airbus Defence and Space'×15, 'Airbus Defence & Space'×7, 'Airbus Space'×1
- **verdict: SPLIT-ALL**
- **detail:** 23 relation edges with pairwise-distinct (companyid, relatedcompanyid, relationtype) keys → 23 different facts (#1591 Boeing 'competitor', #2958 Thales 'competitor', #3761/#3787 'subsidiarie'/'supplier', etc.). Merging collapses relationships between *different* company pairs. The 3 surfaceform spellings ('Airbus Defence and Space' ×15 / 'Airbus Defence & Space' ×7 / 'Airbus Space' ×1) are a canonicalization task for the fixer, not a merge reason.
- **evidence:** Edge-key uniqueness 23/23; cluster grouped purely on related-company name text.
- **member ids (23):** #1056, #1168, #1591, #1677, #1736, #1866, #1918, #1959, #244, #2958, #2965, #3049, #3761, #3787, #3898, #4067, #4305, #4392, #5051, #5595, #5602, #5973, #723

### Cluster C20 · `b8566289eea5…` · relation_ship_type · size=10 · conf=0.726
- **profile:**9 distinct names; 0 distinct websites — top: 'Concord V Maritime Corp'×2, 'Concord I Maritime Corp'×1, 'Concord IV Maritime Corp'×1, 'Braintree III Maritime Corp'×1
- **verdict: SPLIT**
- **detail:** MERGE the exact duplicate edge pair {#1991, #2035} ('Concord V Maritime Corp'; same subject ESuZZlDc…, same object 044dd1aa…, 'subsidiarie'). EVICT 8 separate vessel-SPV subsidiaries: #2020 Concord I, #2379 Concord II, #2291 Concord III, #2092 Concord IV, #2245 Braintree I, #2161 Braintree III, #2501 Braintree V, #2376 Quincy Maritime Corp III.
- **evidence:** Concord/Braintree/Quincy Maritime Corp = per-vessel SPVs of one parent (identical subject companyid, distinct relatedcompanyid per ship). Roman-numeral siblings ('Braintree I' vs 'Braintree V') are separate legal entities.
- **member ids (10):** #1991, #2020, #2035, #2092, #2161, #2245, #2291, #2376, #2379, #2501

### Cluster C21 · `e096bb2233a3…` · relation_ship_type · size=3 · conf=0.726
- **profile:**3 distinct names; 0 distinct websites — top: 'GD European Land Systems Steyr GmbH'×1, 'General Dynamics European Land Systems SL'×1, 'General Dynamics European Land Systems Deutschland GmbH'×1
- **verdict: SPLIT-ALL**
- **detail:** 3 distinct national subsidiaries: #2174 'GD European Land Systems Steyr GmbH' (AT), #2365 'General Dynamics European Land Systems SL' (ES), #2391 'General Dynamics European Land Systems Deutschland GmbH' (DE).
- **evidence:** Distinct relatedcompanyids, three countries — the country-suffix sibling trap; name similarity is the only 'evidence'.
- **member ids (3):** #2174, #2365, #2391

### Cluster C22 · `4fda8ffc1a3e…` · relation_ship_type · size=4 · conf=0.726
- **profile:**4 distinct names; 0 distinct websites — top: 'Maxar License Inc'×1, 'Maxar Technologies Holdings Inc'×1, 'Maxar Mission Solutions Holdings Inc'×1, 'SolAero Holdings Inc'×1
- **verdict: SPLIT-ALL**
- **detail:** 4 distinct entities/edges: #4617 Maxar License Inc, #4644 Maxar Technologies Holdings Inc, #4651 Maxar Mission Solutions Holdings Inc (three distinct Maxar subsidiaries, subject EjuPItQR…) + #5638 SolAero Holdings Inc under a DIFFERENT subject companyid (EvsaZHt7… = Rocket Lab) — not even same-parent.
- **evidence:** 4 distinct relatedcompanyids; 'Maxar' prefix attraction plus one foreign member pulled in by surfaceform similarity.
- **member ids (4):** #4617, #4644, #4651, #5638

### Cluster C23 · `08e99a596273…` · company_location · size=7 · conf=0.541
- **profile:**7 distinct names; 0 distinct websites — top: 'Via Selice Provinciale 42,E Imola, 40026 Italy'×1, 'via della resistenza 44, Pedara, Sicilia, Italy, Sicilia 95030'×1, 'VIA CADUTI DI REGGIO EMILIA 19-21 40033 CASALECCHIO DI RENO (BO) Italy'×1, 'Via Roma, 42, Pedara, 95030, Sicilia, ITA'×1
- **verdict: SPLIT-ALL**
- **detail:** Every member belongs to a *different company*: 7 distinct companyids across 7 records → zero merges; each location stays with its own company.
- **evidence:** company_location identity = (companyid, address); the cluster keyed on city/country text instead: 7 different towns (Imola, Pedara, Casalecchio di Reno, Lauzacco, Carini, Montespertoli) — 'Pedara' appears twice but for two DIFFERENT companyids (two companies co-located, not one location).
- **member ids (7):** #1432, #1451, #1728, #2326, #2997, #3016, #332

### Cluster C24 · `19a7d93464a7…` · company_location · size=4 · conf=0.468
- **profile:**4 distinct names; 0 distinct websites — top: '10610 Tiger Horse Cv, San Antonio, TX 78254'×1, '8523 Blanco Rd, San Antonio, TX 78216'×1, 'E Loop 1604 S, San Antonio, TX 78263'×1, '1150 N Loop 1604 W, San Antonio, TX 78248'×1
- **verdict: SPLIT-ALL**
- **detail:** Every member belongs to a *different company*: 4 distinct companyids across 4 records → zero merges; each location stays with its own company.
- **evidence:** company_location identity = (companyid, address); the cluster keyed on city/country text instead: 4 different streets (10610 Tiger Horse Cv / 8523 Blanco Rd / E Loop 1604 S / 1150 N Loop 1604 W).
- **member ids (4):** #1621, #2405, #569, #926

### Cluster C25 · `2d8048aded4d…` · company_location · size=3 · conf=0.717
- **profile:**3 distinct names; 0 distinct websites — top: '4974 E Sahara Ave Ste 5, Las Vegas, NV 89104'×1, '1909 S Eastern Ave, Las Vegas, NV 89104'×1, '4660 S EASTERN AVE STE 110 LAS VEGAS NV 89119 United States'×1
- **verdict: SPLIT-ALL**
- **detail:** Every member belongs to a *different company*: 3 distinct companyids across 3 records → zero merges; each location stays with its own company.
- **evidence:** company_location identity = (companyid, address); the cluster keyed on city/country text instead: 3 different streets (4974 E Sahara Ave / 1909 S Eastern Ave / 4660 S Eastern Ave).
- **member ids (3):** #194, #2418, #2813

---

## B. Pending-pair adjudications (339)


### B.0 Counts per entity

| entity | pairs | AUTO-KEEP-SEPARATE | AUTO-MERGE-CANDIDATE | NEEDS-HUMAN |
|---|---|---|---|---|
| company | 50 | 49 | 0 | 1 |
| company_employee_category | 50 | 50 | 0 | 0 |
| relation_ship_type | 50 | 50 | 0 | 0 |
| company_technographic | 50 | 50 | 0 | 0 |
| company_location | 50 | 50 | 0 | 0 |
| company_contact | 32 | 32 | 0 | 0 |
| company_investor | 26 | 0 | 4 | 22 |
| company_experience | 10 | 10 | 0 | 0 |
| company_industry | 9 | 0 | 9 | 0 |
| company_financial | 6 | 6 | 0 | 0 |
| person | 4 | 2 | 2 | 0 |
| company_investment_round | 2 | 2 | 0 | 0 |
| **TOTAL** | **339** | **301** | **15** | **23** |

Key mechanic behind 301 separates: the scorer compared *label text* while every sub-company record is scoped by `companyid` — all 202 pairs of the four company-scoped label entities (employee_category, relation, technographic, location) + investment_round have **different companyids**, which alone proves they are facts of different companies regardless of identical names.


### B.0a AUTO-MERGE-CANDIDATE — bulk-confirm list (15 pairs, one screen)

| pair | entity | A | B | conf | proof |
|---|---|---|---|---|---|
| P148 | company_industry | #103 Repair and maintenance of fabricated metal p | #250 Repair and maintenance of fabricated metal p | 0.723 | Identical industry label 'Repair and maintenance of fabricated metal products' under two classificationids ⇒ duplicate taxonomy entry (both isprimary) |
| P149 | company_industry | #106 Removal services | #338 Removal services | 0.723 | Identical industry label 'Removal services' under two classificationids ⇒ duplicate taxonomy entry (both isprimary) |
| P150 | company_industry | #107 Activities of other membership organisations | #129 Activities of other membership organisations | 0.723 | Identical industry label 'Activities of other membership organisations n |
| P151 | company_industry | #120 Logistics service activities | #15 Logistics service activities | 0.723 | Identical industry label 'Logistics service activities' under two classificationids ⇒ duplicate taxonomy entry (both isprimary) |
| P152 | company_industry | #126 Other financial service activities, except i | #31 Other financial service activities, except i | 0.723 | Identical industry label 'Other financial service activities, except insurance and pension funding n |
| P153 | company_industry | #213 Manufacture of other parts and accessories f | #22 Manufacture of other parts and accessories f | 0.723 | Identical industry label 'Manufacture of other parts and accessories for motor vehicles' under two classificationids ⇒ duplicate taxonomy entry (both  |
| P154 | company_industry | #230 Manufacture of metal structures and parts of | #38 Manufacture of metal structures and parts of | 0.723 | Identical industry label 'Manufacture of metal structures and parts of structures' under two classificationids ⇒ duplicate taxonomy entry (both isprim |
| P155 | company_industry | #266 Manufacture of engines and turbines, except  | #40 Manufacture of engines and turbines, except  | 0.723 | Identical industry label 'Manufacture of engines and turbines, except aircraft, vehicle and cycle engines' under two classificationids ⇒ duplicate tax |
| P156 | company_industry | #303 Manufacture of textiles | #309 Manufacture of textiles | 0.723 | Identical industry label 'Manufacture of textiles' under two classificationids ⇒ duplicate taxonomy entry (both isprimary) |
| P175 | company_investor | #1225 JP Morgan | #306 JP Morgan Chase | 0.726 | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co) |
| P176 | company_investor | #1225 JP Morgan | #410 JP Morgan Chase | 0.726 | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co) |
| P183 | company_investor | #3 JP Morgan | #306 JP Morgan Chase | 0.726 | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co) |
| P184 | company_investor | #3 JP Morgan | #779 JP Morgan Chase | 0.726 | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co) |
| P335 | person | #1032 Mr. David J. Strobel | #387 David Strobel | 0.700 | Match after stripping honorific/credentials/middle-initial: 'Mr |
| P337 | person | #346 Mr. Mike Greenley M.sc. Pmp | #834 Mike Greenley | 0.700 | Match after stripping honorific/credentials/middle-initial: 'Mr |

(4 JP-Morgan rows = 1 decision ×4 duplicate pairs; 9 industry rows = 9 separate taxonomy dupes; 2 person rows = 2 people.)


### B.0b NEEDS-HUMAN list (23 pairs = only 2 real decisions)

| pair | A | B | conf | why |
|---|---|---|---|---|
| P13 | #2564 Main Street Cable And Satellite | #951 Main Street Cable & Satellite | 0.932 | Names identical after normalization (And↔&) but NO website on either side and different HQ towns in Clare County MI (Clare vs Weidman, ~10 mi apart): one shop scraped twi |
| P159 | #1050 Techstars | #1070 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P160 | #1050 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P161 | #1066 Techstars | #1070 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P162 | #1066 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P163 | #1070 Techstars Ventures | #1087 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P164 | #1070 Techstars Ventures | #1171 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P165 | #1070 Techstars Ventures | #1185 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P166 | #1070 Techstars Ventures | #139 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P167 | #1070 Techstars Ventures | #145 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P168 | #1070 Techstars Ventures | #465 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P169 | #1070 Techstars Ventures | #625 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P170 | #1070 Techstars Ventures | #702 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P171 | #1070 Techstars Ventures | #889 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P172 | #1087 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P173 | #1171 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P174 | #1185 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P177 | #139 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P178 | #145 Techstars | #179 Techstars Ventures | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P179 | #179 Techstars Ventures | #465 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P180 | #179 Techstars Ventures | #625 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P181 | #179 Techstars Ventures | #702 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |
| P182 | #179 Techstars Ventures | #889 Techstars | 0.726 | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides O |

### B.1–B.12 Every pair, one by one (P-idx = index in pending_merge_candidates, 0-based)


#### B.1 company (50)

| P | conf | A (id · name · website) | B (id · name · website) | verdict | evidence |

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P0 | 0.946 | #1024 Directorate of Defense Territory of the Di · — | #1371 Directorate of Defense Component Deploymen · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P1 | 0.946 | #1024 Directorate of Defense Territory of the Di · — | #2437 Directorate of Defense Resources of the Di · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P2 | 0.946 | #1024 Directorate of Defense Territory of the Di · — | #2871 Directorate of Defense Technology and Indu · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P3 | 0.946 | #1371 Directorate of Defense Component Deploymen · — | #2437 Directorate of Defense Resources of the Di · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P4 | 0.946 | #1371 Directorate of Defense Component Deploymen · — | #2634 Directorate of State Defense of the Direct · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P5 | 0.946 | #1371 Directorate of Defense Component Deploymen · — | #2871 Directorate of Defense Technology and Indu · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P6 | 0.946 | #1371 Directorate of Defense Component Deploymen · — | #551 Directorate of Defense Strategy Policy of  · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P7 | 0.946 | #2437 Directorate of Defense Resources of the Di · — | #551 Directorate of Defense Strategy Policy of  · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P8 | 0.946 | #2871 Directorate of Defense Technology and Indu · — | #551 Directorate of Defense Strategy Policy of  · — | AUTO-KEEP-SEPARATE | Sibling government directorates under the same MoD parent string, differing in the office token (Territory / Component Deployment / Resources / Technology-and-Industry / Strategy-Policy / State-Defense). Suffix token-mismatch ⇒ distinct offices. |
| P9 | 0.938 | #1671 'STARBLAYZER' · cpark.ru | #1713 'AMEKSKOM' · — | AUTO-KEEP-SEPARATE | Completely different company names (shared only the C5-style post-Soviet naming scrape); distinct companyids/domains. Both members already sit inside fused cluster C3 → pair is MOOT once C3's SPLIT-ALL is applied (D). |
| P10 | 0.938 | #1671 'STARBLAYZER' · cpark.ru | #1820 'NIIR-SVJaZ' · — | AUTO-KEEP-SEPARATE | Completely different company names (shared only the C5-style post-Soviet naming scrape); distinct companyids/domains. Both members already sit inside fused cluster C3 → pair is MOOT once C3's SPLIT-ALL is applied (D). |
| P11 | 0.935 | #3493 Limited Liability Companies 'TELEKOM END S · — | #843 Limited Liability Companies 'KASAT' · — | AUTO-KEEP-SEPARATE | Completely different company names (shared only the C5-style post-Soviet naming scrape); distinct companyids/domains. Both members already sit inside fused cluster C3 → pair is MOOT once C3's SPLIT-ALL is applied (D). |
| P12 | 0.934 | #3838 'VAP GRUPP' · — | #664 'ELTEKSAT' · eltek.info | AUTO-KEEP-SEPARATE | Completely different company names (shared only the C5-style post-Soviet naming scrape); distinct companyids/domains. Both members already sit inside fused cluster C3 → pair is MOOT once C3's SPLIT-ALL is applied (D). |
| P13 | 0.932 | #2564 Main Street Cable And Satellite · — | #951 Main Street Cable & Satellite · — | NEEDS-HUMAN | Names identical after normalization (And↔&) but NO website on either side and different HQ towns in Clare County MI (Clare vs Weidman, ~10 mi apart): one shop scraped twice, or two outlets. No deterministic proof either way. |
| P14 | 0.930 | #0 Satellite Services · satelliteservicesofdaytona.com | #2270 Satellite Services · satelliteservicesllc.com | AUTO-KEEP-SEPARATE | Generic identical name 'Satellite Services', websites prove different firms: satelliteservicesofdaytona.com (Chelan WA, f.1982) vs satelliteservicesllc.com (Brookfield WI, f.1996). Contradicting website evidence ⇒ separate. |
| P15 | 0.930 | #1043 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P16 | 0.930 | #1044 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P17 | 0.930 | #1063 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P18 | 0.930 | #1063 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P19 | 0.930 | #1065 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P20 | 0.930 | #1082 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P21 | 0.930 | #1082 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P22 | 0.930 | #1093 Dish Satellite TV · dishnetwork.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dishnetwork.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P23 | 0.930 | #1107 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P24 | 0.930 | #1116 Dish Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P25 | 0.930 | #1116 Dish Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P26 | 0.930 | #1119 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P27 | 0.930 | #114 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P28 | 0.930 | #1146 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P29 | 0.930 | #116 Dish Satellite TV · dishnetwork.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dishnetwork.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P30 | 0.930 | #1161 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P31 | 0.930 | #1200 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P32 | 0.930 | #1205 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P33 | 0.930 | #1254 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P34 | 0.930 | #1286 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P35 | 0.930 | #1286 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P36 | 0.930 | #1294 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P37 | 0.930 | #1294 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P38 | 0.930 | #1312 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P39 | 0.930 | #1314 Dish Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P40 | 0.930 | #1314 Dish Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P41 | 0.930 | #1357 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P42 | 0.930 | #1394 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P43 | 0.930 | #1394 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P44 | 0.930 | #1404 FEDERALNOE GOSUDARSTVENNOE UNITARNOE PREDP · rscc.ru | #2959 'SATIS-TL-94' AKTsIONERNOE OBSchESTVO · satis-tl.com | AUTO-KEEP-SEPARATE | Completely different company names (shared only the C5-style post-Soviet naming scrape); distinct companyids/domains. Both members already sit inside fused cluster C3 → pair is MOOT once C3's SPLIT-ALL is applied (D). |
| P45 | 0.930 | #1406 DISH Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P46 | 0.930 | #1406 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P47 | 0.930 | #1447 DISH Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P48 | 0.930 | #1466 Dish Satellite TV · dish.com | #2779 Dish Saatellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |
| P49 | 0.930 | #1466 Dish Satellite TV · dish.com | #774 Dish Stellite TV · weknowdish.com | AUTO-KEEP-SEPARATE | Typo twin (Saatellite/Stellite vs Satellite) ⇒ names near-identical, but websites name TWO DIFFERENT FIRMS: DISH Corp domain (dish.com) vs authorized retailer weknowdish.com. Brand owner ≠ authorized retailer ⇒ separate. Members live in clusters C0/C1 which are (partly) split — pair stays live, see D. |

#### B.2 company_employee_category

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P82 | 0.931 | #1926 Support and Customer Service | #4846 Support and Customer Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EyIlNl79… ≠ EkeecpeL…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P83 | 0.930 | #362 Backend Developer | #3642 Backend Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ESuZZlDc… ≠ ENjVWGG3…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P84 | 0.930 | #1020 Food Preparation and Service | #5123 Food Preparation and Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EFjTxKJJ… ≠ ELErMz7I…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P85 | 0.930 | #1077 Design and Graphic Arts | #2453 Design and Graphic Arts | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EA30v68G… ≠ EQVnpeJu…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P86 | 0.930 | #114 Industrial Production and Distribution (go | #4565 Industrial Production and Distribution (go | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EFOIr_TS… ≠ EGUeo8LX…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P87 | 0.930 | #114 Industrial Production and Distribution (go | #809 Industrial Production and Distribution (go | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EFOIr_TS… ≠ EvXA_NpD…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P88 | 0.930 | #1142 Installation, Maintenance, and Repair | #2084 Installation, Maintenance, and Repair | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EpkRk9WN… ≠ ENjVWGG3…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P89 | 0.930 | #1252 Teaching and Academics | #1858 Teaching and Academics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EhAeIXk9… ≠ EThcxP4e…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P90 | 0.930 | #1265 Backend Developer | #4621 Backend Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EXRo_Xwe… ≠ ET3-o4fO…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P91 | 0.930 | #1350 News, Entertainment, Sports and Performing | #483 News, Entertainment, Sports and Performing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E1x9WzGd… ≠ EsWaT9Ye…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P92 | 0.930 | #1383 Politics | #4338 Politics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (Eain5KWJ… ≠ Et0bQ4aO…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P93 | 0.930 | #1844 Research and Science | #2472 Research and Science | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (Evl54LSM… ≠ EQVnpeJu…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P94 | 0.930 | #1879 Construction, Electricity, Plumbing | #2392 Construction, Electricity, Plumbing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EQVnpeJu… ≠ EnzCnor8…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P95 | 0.930 | #1898 Travel Agencies and Tourism | #596 Travel Agencies and Tourism | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E2VdnZZR… ≠ E4xCxnuI…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P96 | 0.930 | #1932 Administrative, Planning, Purchasing | #2992 Administrative, Planning, Purchasing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EjJdhzsJ… ≠ EnzCnor8…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P97 | 0.930 | #2152 Construction, Electricity, Plumbing | #4990 Construction, Electricity, Plumbing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EsIMoTEa… ≠ EHDDtNve…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P98 | 0.930 | #2225 Design and Graphic Arts | #3606 Design and Graphic Arts | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EBanS_Zo… ≠ E2VdnZZR…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P99 | 0.930 | #2591 Food Preparation and Service | #5071 Food Preparation and Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EGnEndtz… ≠ EyIlNl79…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P100 | 0.930 | #2825 DevOps Developer | #4726 DevOps Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E9YhUPIL… ≠ ELErMz7I…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P101 | 0.930 | #2901 Legal and Regulatory Compliance | #691 Legal and Regulatory Compliance | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EyIlNl79… ≠ E1x9WzGd…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P102 | 0.930 | #2908 Artificial Intelligence | #433 Artificial Intelligence | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ExgfQtcC… ≠ EiUILgW8…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P103 | 0.930 | #2965 Marketing, Communication and Public Relati | #3552 Marketing, Communication and Public Relati | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E2VdnZZR… ≠ ESuZZlDc…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P104 | 0.930 | #3281 Architecture, Cartography & Urban planning | #783 Architecture, Cartography & Urban planning | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E5HPL90x… ≠ EgCZj4S8…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P105 | 0.930 | #3287 Data Science | #4070 Data Science | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EBanS_Zo… ≠ EXRo_Xwe…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P106 | 0.930 | #3479 Local Services and Animal Care | #828 Local Services and Animal Care | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (Ec_P38BE… ≠ Eb2B5k5C…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P107 | 0.930 | #4311 Backend Developer | #4590 Backend Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EYLWe2-n… ≠ EUi5KMLn…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P108 | 0.930 | #4565 Industrial Production and Distribution (go | #809 Industrial Production and Distribution (go | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EGUeo8LX… ≠ EvXA_NpD…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P109 | 0.930 | #4645 Data Science | #4730 Data Science | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E2Ibjnuk… ≠ Er02NMq4…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P110 | 0.927 | #2289 Legal and Regulatory Compliance | #2493 Legal and Regulatory Compliance | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EHQ9OBNm… ≠ Eu58UZwH…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P111 | 0.926 | #1169 Food Preparation and Service | #4940 Food Preparation and Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ENaOd_Ws… ≠ Ec_P38BE…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P112 | 0.921 | #169 Research and Science | #3787 Research and Science | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (En0CNlV4… ≠ Eyzi4692…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P113 | 0.920 | #1902 Transportation and Material Moving | #2416 Transportation and Material Moving | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EdN0hIZJ… ≠ EUi5KMLn…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P114 | 0.919 | #1341 Support and Customer Service | #4795 Support and Customer Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EcR6qg_W… ≠ EjtzThZM…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P115 | 0.919 | #2496 Fullstack Developer or Architect | #4224 Fullstack Developer or Architect | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EHpnOIag… ≠ EtREmPS9…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P116 | 0.919 | #270 News, Entertainment, Sports and Performing | #5044 News, Entertainment, Sports and Performing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ECQm4kZu… ≠ EFNaRbyV…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P117 | 0.918 | #1194 Cybersecurity | #2171 Cybersecurity | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E8SWTOHn… ≠ EY54nLYY…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P118 | 0.917 | #1857 Politics | #5002 Politics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ExB3L2KX… ≠ EUnzRbjs…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P119 | 0.916 | #3179 Food Preparation and Service | #3700 Food Preparation and Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EBanS_Zo… ≠ EA30v68G…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P120 | 0.915 | #1995 Teaching and Academics | #2349 Teaching and Academics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EYYCcREq… ≠ E7fHey9v…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P121 | 0.915 | #1995 Teaching and Academics | #2883 Teaching and Academics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EYYCcREq… ≠ EvsaZHt7…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P122 | 0.915 | #2349 Teaching and Academics | #2883 Teaching and Academics | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E7fHey9v… ≠ EvsaZHt7…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P123 | 0.915 | #1078 Administrative, Planning, Purchasing | #843 Administrative, Planning, Purchasing | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E6uBhKw_… ≠ E0gasT5L…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P124 | 0.911 | #1010 Healthcare and Medicine | #5038 Healthcare and Medicine | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ESuZZlDc… ≠ ExDdY97R…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P125 | 0.911 | #1228 Backend Developer | #4587 Backend Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EHTmUo5L… ≠ ELxzQb27…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P126 | 0.911 | #2379 Backend Developer | #4271 Backend Developer | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (ESgBcffN… ≠ Er4GW1pC…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P127 | 0.911 | #2726 Food Preparation and Service | #4919 Food Preparation and Service | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EYYCcREq… ≠ EQ1lnbsl…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P128 | 0.910 | #1240 Fullstack Developer or Architect | #4336 Fullstack Developer or Architect | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (E0kMGayy… ≠ EW9qlzWt…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P129 | 0.910 | #1491 Data Science | #684 Data Science | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EsWaT9Ye… ≠ EkB26QJC…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P130 | 0.909 | #2465 Cybersecurity | #571 Cybersecurity | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (Em0Q0D4f… ≠ ESgBcffN…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |
| P131 | 0.909 | #290 Cybersecurity | #4383 Cybersecurity | AUTO-KEEP-SEPARATE | Identical category label, DIFFERENT companyid (EYYCcREq… ≠ EGUeo8LX…): employee-category facts of two different companies — merging mis-attributes one firm's workforce. |

#### B.3 relation_ship_type

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P185 | 0.930 | #10 Thales Alenia Space | #1030 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EJAdZPzu…→e4e4bf17…, supplier) — different companies' relationships. |
| P186 | 0.930 | #10 Thales Alenia Space | #1061 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EJAdZPzu…→9da4c3c5…, partnership) — different companies' relationships. |
| P187 | 0.930 | #10 Thales Alenia Space | #1108 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EKGr2NS5…→9b1f22f1…, partnership) — different companies' relationships. |
| P188 | 0.930 | #10 Thales Alenia Space | #172 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (E3X7BmOw…→e2d1cb2d…, customer) — different companies' relationships. |
| P189 | 0.930 | #10 Thales Alenia Space | #1922 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (ER0c-kCK…→ea6f1ec2…, partnership) — different companies' relationships. |
| P190 | 0.930 | #10 Thales Alenia Space | #1932 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (ERrRIAA-…→d8a3f491…, customer) — different companies' relationships. |
| P191 | 0.930 | #10 Thales Alenia Space | #2845 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EWapPjUJ…→917916d1…, subsidiarie) — different companies' relationships. |
| P192 | 0.930 | #10 Thales Alenia Space | #3100 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EXRo_Xwe…→66734e23…, partnership) — different companies' relationships. |
| P193 | 0.930 | #10 Thales Alenia Space | #4126 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EgN5VQOg…→5e5344e3…, partnership) — different companies' relationships. |
| P194 | 0.930 | #10 Thales Alenia Space | #4133 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EgXrtROa…→19acd436…, partnership) — different companies' relationships. |
| P195 | 0.930 | #10 Thales Alenia Space | #4166 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EgdlBRCm…→11478e25…, competitor) — different companies' relationships. |
| P196 | 0.930 | #10 Thales Alenia Space | #4373 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (Ei7Rdy8j…→81d15495…, competitor) — different companies' relationships. |
| P197 | 0.930 | #10 Thales Alenia Space | #4408 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (Ei7Rdy8j…→e3c52988…, partnership) — different companies' relationships. |
| P198 | 0.930 | #10 Thales Alenia Space | #5230 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EsWaT9Ye…→20ec7aed…, partnership) — different companies' relationships. |
| P199 | 0.930 | #10 Thales Alenia Space | #5550 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (Evl54LSM…→80099ae4…, partnership) — different companies' relationships. |
| P200 | 0.930 | #10 Thales Alenia Space | #5586 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (Evl54LSM…→eb5b9f86…, competitor) — different companies' relationships. |
| P201 | 0.930 | #10 Thales Alenia Space | #5935 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EyIlNl79…→ae2a1906…, customer) — different companies' relationships. |
| P202 | 0.930 | #10 Thales Alenia Space | #5944 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EyIlNl79…→c63e3109…, partnership) — different companies' relationships. |
| P203 | 0.930 | #10 Thales Alenia Space | #815 Thales Alenia Space | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E-XvvmiP…→0e4ab926…, partnership) vs (EGvzUjkY…→6bef4e2e…, partnership) — different companies' relationships. |
| P204 | 0.930 | #100 Intracom | #6015 Intracom | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (E1x9WzGd…→4a154473…, subsidiarie) vs (Eyzi4692…→3946e8a7…, partnership) — different companies' relationships. |
| P205 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #2586 NASA Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (ET_23WSq…→7436c3f3…, partnership) — different companies' relationships. |
| P206 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #42 NASA Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (E0USFahH…→ccb8b5b4…, partnership) — different companies' relationships. |
| P207 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #494 NASA Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (EA30v68G…→1df409c7…, partnership) — different companies' relationships. |
| P208 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #5558 Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (Evl54LSM…→93129ca3…, partnership) — different companies' relationships. |
| P209 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #5584 Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (Evl54LSM…→e3cb57d3…, customer) — different companies' relationships. |
| P210 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #6075 NASA Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (Eyzi4692…→96643ef0…, partnership) — different companies' relationships. |
| P211 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #947 NASA Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (EITRXA7R…→e1319596…, customer) — different companies' relationships. |
| P212 | 0.930 | #1000 NASA Jet Propulsion Laboratory | #950 Jet Propulsion Laboratory | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→9a0fbc62…, partnership) vs (EITRXA7R…→7c8162ac…, partnership) — different companies' relationships. |
| P213 | 0.930 | #1002 Blue Origin | #1343 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EMAakygG…→9faef86b…, partnership) — different companies' relationships. |
| P214 | 0.930 | #1002 Blue Origin | #1478 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EMAakygG…→45282ef0…, competitor) — different companies' relationships. |
| P215 | 0.930 | #1002 Blue Origin | #2632 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EWYEirJm…→ac68cf15…, partnership) — different companies' relationships. |
| P216 | 0.930 | #1002 Blue Origin | #4222 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EgnZE8uZ…→be06b798…, partnership) — different companies' relationships. |
| P217 | 0.930 | #1002 Blue Origin | #4242 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EgnZE8uZ…→ed49a9c0…, competitor) — different companies' relationships. |
| P218 | 0.930 | #1002 Blue Origin | #4726 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EjzqrsUk…→94bc1ce0…, partnership) — different companies' relationships. |
| P219 | 0.930 | #1002 Blue Origin | #5392 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (Eu58UZwH…→1413bf72…, partnership) — different companies' relationships. |
| P220 | 0.930 | #1002 Blue Origin | #5650 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EvsaZHt7…→5e8fbd67…, competitor) — different companies' relationships. |
| P221 | 0.930 | #1002 Blue Origin | #5736 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EvsaZHt7…→f483aa85…, partnership) — different companies' relationships. |
| P222 | 0.930 | #1002 Blue Origin | #5872 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EyIlNl79…→4bf4c2dd…, partnership) — different companies' relationships. |
| P223 | 0.930 | #1002 Blue Origin | #5915 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EyIlNl79…→92d23a0c…, supplier) — different companies' relationships. |
| P224 | 0.930 | #1002 Blue Origin | #606 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EBanS_Zo…→20d70b00…, partnership) — different companies' relationships. |
| P225 | 0.930 | #1002 Blue Origin | #6106 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (Eyzi4692…→de2bac5e…, partnership) — different companies' relationships. |
| P226 | 0.930 | #1002 Blue Origin | #6159 Blue Origin | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→80bacb3f…, partnership) vs (EzC6wxmf…→c0867b47…, partnership) — different companies' relationships. |
| P227 | 0.930 | #1006 NASA | #1175 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (ELErMz7I…→5c9be758…, customer) — different companies' relationships. |
| P228 | 0.930 | #1006 NASA | #141 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (E2Ibjnuk…→bbab74fe…, partnership) — different companies' relationships. |
| P229 | 0.930 | #1006 NASA | #1416 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (EMAakygG…→6093ea23…, partnership) — different companies' relationships. |
| P230 | 0.930 | #1006 NASA | #1531 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (EMAakygG…→2a92335b…, supplier) — different companies' relationships. |
| P231 | 0.930 | #1006 NASA | #1681 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (ENaOd_Ws…→c033af40…, partnership) — different companies' relationships. |
| P232 | 0.930 | #1006 NASA | #1715 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (ENaOd_Ws…→71d0bda3…, customer) — different companies' relationships. |
| P233 | 0.930 | #1006 NASA | #1791 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (ENjVWGG3…→ad8f31ae…, partnership) — different companies' relationships. |
| P234 | 0.930 | #1006 NASA | #1871 NASA | AUTO-KEEP-SEPARATE | Same surfaceform, DISTINCT edge keys: (EJ0PLQ_9…→51bb07b7…, partnership) vs (EPT35zqT…→28376df0…, partnership) — different companies' relationships. |

#### B.4 company_technographic

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P235 | 0.947 | #10040 gsap | #10482 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E9VKhevQ…): two firms using one technology. |
| P236 | 0.947 | #10040 gsap | #11019 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EdSxheS-…): two firms using one technology. |
| P237 | 0.947 | #10040 gsap | #11242 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EBhxgXzf…): two firms using one technology. |
| P238 | 0.947 | #10040 gsap | #12252 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EyqW-Ieg…): two firms using one technology. |
| P239 | 0.947 | #10040 gsap | #12339 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ ECfDe6wN…): two firms using one technology. |
| P240 | 0.947 | #10040 gsap | #12408 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EKfFnikF…): two firms using one technology. |
| P241 | 0.947 | #10040 gsap | #12512 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E6MjIsGh…): two firms using one technology. |
| P242 | 0.947 | #10040 gsap | #12557 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EpkRk9WN…): two firms using one technology. |
| P243 | 0.947 | #10040 gsap | #13838 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E5UcHEk_…): two firms using one technology. |
| P244 | 0.947 | #10040 gsap | #13981 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E738r6WD…): two firms using one technology. |
| P245 | 0.947 | #10040 gsap | #14148 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EXpaC_nl…): two firms using one technology. |
| P246 | 0.947 | #10040 gsap | #14455 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Ez9_YosF…): two firms using one technology. |
| P247 | 0.947 | #10040 gsap | #153 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EbOC0jIm…): two firms using one technology. |
| P248 | 0.947 | #10040 gsap | #15340 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Ei-eFRQP…): two firms using one technology. |
| P249 | 0.947 | #10040 gsap | #155 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ ExB3L2KX…): two firms using one technology. |
| P250 | 0.947 | #10040 gsap | #16641 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EqxogVTG…): two firms using one technology. |
| P251 | 0.947 | #10040 gsap | #17670 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EsszzUYK…): two firms using one technology. |
| P252 | 0.947 | #10040 gsap | #17770 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E6tkXnmZ…): two firms using one technology. |
| P253 | 0.947 | #10040 gsap | #18178 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EBanS_Zo…): two firms using one technology. |
| P254 | 0.947 | #10040 gsap | #18273 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EmQgcjHt…): two firms using one technology. |
| P255 | 0.947 | #10040 gsap | #18337 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ ExMwDqpP…): two firms using one technology. |
| P256 | 0.947 | #10040 gsap | #18570 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E0gasT5L…): two firms using one technology. |
| P257 | 0.947 | #10040 gsap | #18878 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EBHe31nQ…): two firms using one technology. |
| P258 | 0.947 | #10040 gsap | #19877 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Egk-MNco…): two firms using one technology. |
| P259 | 0.947 | #10040 gsap | #19992 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E2twErCM…): two firms using one technology. |
| P260 | 0.947 | #10040 gsap | #2184 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EzC6wxmf…): two firms using one technology. |
| P261 | 0.947 | #10040 gsap | #2448 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EEksY_Cn…): two firms using one technology. |
| P262 | 0.947 | #10040 gsap | #2570 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EWUL1rFH…): two firms using one technology. |
| P263 | 0.947 | #10040 gsap | #2871 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EIdCf3Nz…): two firms using one technology. |
| P264 | 0.947 | #10040 gsap | #3186 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EPK5Lyj4…): two firms using one technology. |
| P265 | 0.947 | #10040 gsap | #3897 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EyIlNl79…): two firms using one technology. |
| P266 | 0.947 | #10040 gsap | #4154 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E8SWTOHn…): two firms using one technology. |
| P267 | 0.947 | #10040 gsap | #4264 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ ECYjMPmF…): two firms using one technology. |
| P268 | 0.947 | #10040 gsap | #4392 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ ENjVWGG3…): two firms using one technology. |
| P269 | 0.947 | #10040 gsap | #5298 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EgP6EjaY…): two firms using one technology. |
| P270 | 0.947 | #10040 gsap | #5491 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EB81QNIB…): two firms using one technology. |
| P271 | 0.947 | #10040 gsap | #5568 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Er1hrU_y…): two firms using one technology. |
| P272 | 0.947 | #10040 gsap | #6489 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EmLrauxJ…): two firms using one technology. |
| P273 | 0.947 | #10040 gsap | #6627 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Er6nUic5…): two firms using one technology. |
| P274 | 0.947 | #10040 gsap | #6924 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EFrHwG3Z…): two firms using one technology. |
| P275 | 0.947 | #10040 gsap | #6950 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EFT0h5Eg…): two firms using one technology. |
| P276 | 0.947 | #10040 gsap | #7547 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ E17cdTqq…): two firms using one technology. |
| P277 | 0.947 | #10040 gsap | #7549 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EKGr2NS5…): two firms using one technology. |
| P278 | 0.947 | #10040 gsap | #8714 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ Eb1K9Z-_…): two firms using one technology. |
| P279 | 0.947 | #10040 gsap | #9447 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EwCjApIw…): two firms using one technology. |
| P280 | 0.947 | #10040 gsap | #9637 gsap | AUTO-KEEP-SEPARATE | Same technology 'gsap', different companyid (EZCcYroQ… ≠ EpfsU6KI…): two firms using one technology. |
| P281 | 0.947 | #10042 AngularJS | #10447 AngularJS | AUTO-KEEP-SEPARATE | Same technology 'AngularJS', different companyid (EyIlNl79… ≠ ECQm4kZu…): two firms using one technology. |
| P282 | 0.947 | #10042 AngularJS | #10732 AngularJS | AUTO-KEEP-SEPARATE | Same technology 'AngularJS', different companyid (EyIlNl79… ≠ El_ncwnZ…): two firms using one technology. |
| P283 | 0.947 | #10042 AngularJS | #12796 AngularJS | AUTO-KEEP-SEPARATE | Same technology 'AngularJS', different companyid (EyIlNl79… ≠ EA30v68G…): two firms using one technology. |
| P284 | 0.947 | #10042 AngularJS | #13161 AngularJS | AUTO-KEEP-SEPARATE | Same technology 'AngularJS', different companyid (EyIlNl79… ≠ Er02NMq4…): two firms using one technology. |

#### B.5 company_location

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P285 | 0.950 | #1804 504 E Polk St, Coalinga, CA 93210 | #2570 235 N 5th St, Coalinga, CA 93210 | AUTO-KEEP-SEPARATE | Different companyid (EpysbLSV… ≠ EbMqT_-0…) and different address ('504 E Polk St, Coalinga, CA 93' vs '235 N 5th St, Coalinga, CA 932'). |
| P286 | 0.949 | #1256 3 Rue De Nangein, Arcon, Doubs Department, | #2509 LOT AU BOIS ZAC 25770 FRANOIS France | AUTO-KEEP-SEPARATE | Different companyid (EnjYID6_… ≠ EmTVFWAI…) and different address ('3 Rue De Nangein, Arcon, Doubs' vs 'LOT AU BOIS'). |
| P287 | 0.947 | #1009 917 1435 Prince of Wales DR, Ottawa, Ontar | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (ENeIm1d6… ≠ EkeecpeL…) and different address ('917 1435 Prince of Wales DR, O' vs '155 Sheldon Drive, Cambridge, '). |
| P288 | 0.947 | #1055 27206 Twp Rd 564, Sturgeon County, Alberta | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (EKyIs7ec… ≠ EkeecpeL…) and different address ('27206 Twp Rd 564, Sturgeon Cou' vs '155 Sheldon Drive, Cambridge, '). |
| P289 | 0.947 | #1883 110 Boul Montcalm N Candiac QC J5R 3L9 Can | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (EAQJFMKx… ≠ EkeecpeL…) and different address ('110 Boul Montcalm N' vs '155 Sheldon Drive, Cambridge, '). |
| P290 | 0.947 | #2175 603 " March Rd" "Suite 100", Ottawa, Ontar | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (E_4LQiCV… ≠ EkeecpeL…) and different address ('603 " March Rd" "Suite 100", O' vs '155 Sheldon Drive, Cambridge, '). |
| P291 | 0.947 | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | #446 78 George St K1N 5W1 Ottawa Ontario - Cana | AUTO-KEEP-SEPARATE | Different companyid (EkeecpeL… ≠ EvvN7BKZ…) and different address ('155 Sheldon Drive, Cambridge, ' vs '78 George St K1N 5W1 Ottawa On'). |
| P292 | 0.947 | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | #966 9445 Airport Road Brampton, ON L6S 4J3 Can | AUTO-KEEP-SEPARATE | Different companyid (EkeecpeL… ≠ EoFbBhua…) and different address ('155 Sheldon Drive, Cambridge, ' vs '9445 Airport Road Brampton, ON'). |
| P293 | 0.947 | #1768 Ottawa, K1S 3T8, Ontario, CAN | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (E1dFIVYa… ≠ EkeecpeL…) and different address ('Ottawa, K1S 3T8, Ontario, CAN' vs '155 Sheldon Drive, Cambridge, '). |
| P294 | 0.946 | #3020 10225 Yonge ST, Richmond Hill, Ontario, Ca | #3228 155 Sheldon Drive, Cambridge, N1R 7H6, Ont | AUTO-KEEP-SEPARATE | Different companyid (EWfM6T9v… ≠ EkeecpeL…) and different address ('10225 Yonge ST, Richmond Hill,' vs '155 Sheldon Drive, Cambridge, '). |
| P295 | 0.943 | #2418 1909 S Eastern Ave, Las Vegas, NV 89104 | #3192 Las Vegas Criminal Lawyer, Las Vegas, Neva | AUTO-KEEP-SEPARATE | Different companyid (EaOUJsFr… ≠ EqogN-E8…) and different address ('1909 S Eastern Ave, Las Vegas,' vs 'Las Vegas Criminal Lawyer, Las'). |
| P296 | 0.943 | #108 2920 S Vallejo St, Englewood, 80110, Color | #2877 100 INVERNESS TERRACE EAST, ENGLEWOOD, 801 | AUTO-KEEP-SEPARATE | Different companyid (EtNNYRco… ≠ ETHtLKDi…) and different address ('2920 S Vallejo St, Englewood, ' vs '100 INVERNESS TERRACE EAST, EN'). |
| P297 | 0.943 | #2418 1909 S Eastern Ave, Las Vegas, NV 89104 | #308 4676 Wynn Road, 2nd Floor Las Vegas, Nevad | AUTO-KEEP-SEPARATE | Different companyid (EaOUJsFr… ≠ EMcykpX6…) and different address ('1909 S Eastern Ave, Las Vegas,' vs '4676 Wynn Road, 2nd Floor Las '). |
| P298 | 0.940 | #3016 VIA PINI DOMINICI 18 90044 CARINI (PA) Ita | #698 BORGO BRAIDACROCE 61 10087 VALPERGA (TO) I | AUTO-KEEP-SEPARATE | Different companyid (EY-wI-F-… ≠ EqPOPuH6…) and different address ('VIA PINI DOMINICI 18' vs 'BORGO BRAIDACROCE 61'). |
| P299 | 0.936 | #1196 2424 N Federal HWY Suite 116, Boca Raton,  | #54 121 SW 5th Ave, Boynton Beach, FL 33435 | AUTO-KEEP-SEPARATE | Different companyid (EMmJjkBb… ≠ EFkDrtWI…) and different address ('2424 N Federal HWY Suite 116, ' vs '121 SW 5th Ave, Boynton Beach,'). |
| P300 | 0.936 | #166 1016 E Main St, Santa Paula, CA 93060 | #2990 2369 Ventura Blvd, Camarillo, CA 93010 | AUTO-KEEP-SEPARATE | Different companyid (EtqyVpKP… ≠ EtGlkdWx…) and different address ('1016 E Main St, Santa Paula, C' vs '2369 Ventura Blvd, Camarillo, '). |
| P301 | 0.936 | #1713 3651 FAU BLVD STE 400, Boca Raton, 33431,  | #54 121 SW 5th Ave, Boynton Beach, FL 33435 | AUTO-KEEP-SEPARATE | Different companyid (EkxY3mjs… ≠ EFkDrtWI…) and different address ('3651 FAU BLVD STE 400, Boca Ra' vs '121 SW 5th Ave, Boynton Beach,'). |
| P302 | 0.936 | #2306 7618 Sonesta Shores Dr Lake Worth FL 33463 | #54 121 SW 5th Ave, Boynton Beach, FL 33435 | AUTO-KEEP-SEPARATE | Different companyid (EZPmMz7Q… ≠ EFkDrtWI…) and different address ('7618 Sonesta Shores Dr' vs '121 SW 5th Ave, Boynton Beach,'). |
| P303 | 0.936 | #2620 100 E 5th St, Oxnard, CA 93030 | #2990 2369 Ventura Blvd, Camarillo, CA 93010 | AUTO-KEEP-SEPARATE | Different companyid (EezfILGZ… ≠ EtGlkdWx…) and different address ('100 E 5th St, Oxnard, CA 93030' vs '2369 Ventura Blvd, Camarillo, '). |
| P304 | 0.936 | #2712 5275 Mission Oaks Blvd, Camarillo, CA 9301 | #2990 2369 Ventura Blvd, Camarillo, CA 93010 | AUTO-KEEP-SEPARATE | Different companyid (EPK3lxvx… ≠ EtGlkdWx…) and different address ('5275 Mission Oaks Blvd, Camari' vs '2369 Ventura Blvd, Camarillo, '). |
| P305 | 0.934 | #1342 Brisbane, Queensland, Australia | #1855 49 Winbourne Rd, Brookvale, 2100, New Sout | AUTO-KEEP-SEPARATE | Different companyid (Em0Q0D4f… ≠ EVcw-sZC…) and different address ('Brisbane, Queensland, Australi' vs '49 Winbourne Rd, Brookvale, 21'). |
| P306 | 0.934 | #1342 Brisbane, Queensland, Australia | #275 162 Chesterville Rd Cheltenham, Victoria 3 | AUTO-KEEP-SEPARATE | Different companyid (Em0Q0D4f… ≠ EiMUBcYp…) and different address ('Brisbane, Queensland, Australi' vs '162 Chesterville Rd Cheltenham'). |
| P307 | 0.934 | #1855 49 Winbourne Rd, Brookvale, 2100, New Sout | #3067 Perth, Western Australia, AUS | AUTO-KEEP-SEPARATE | Different companyid (EVcw-sZC… ≠ EPy3EMTw…) and different address ('49 Winbourne Rd, Brookvale, 21' vs 'Perth, Western Australia, AUS'). |
| P308 | 0.934 | #1855 49 Winbourne Rd, Brookvale, 2100, New Sout | #3319 Brisbane | AUTO-KEEP-SEPARATE | Different companyid (EVcw-sZC… ≠ ETe2UVYu…) and different address ('49 Winbourne Rd, Brookvale, 21' vs 'Brisbane'). |
| P309 | 0.934 | #2618 Sydney | #275 162 Chesterville Rd Cheltenham, Victoria 3 | AUTO-KEEP-SEPARATE | Different companyid (E1rNSqxj… ≠ EiMUBcYp…) and different address ('Sydney' vs '162 Chesterville Rd Cheltenham'). |
| P310 | 0.934 | #275 162 Chesterville Rd Cheltenham, Victoria 3 | #3319 Brisbane | AUTO-KEEP-SEPARATE | Different companyid (EiMUBcYp… ≠ ETe2UVYu…) and different address ('162 Chesterville Rd Cheltenham' vs 'Brisbane'). |
| P311 | 0.934 | #275 162 Chesterville Rd Cheltenham, Victoria 3 | #595 Darlington Point, New South Wales, AUS | AUTO-KEEP-SEPARATE | Different companyid (EiMUBcYp… ≠ EvE7bpJK…) and different address ('162 Chesterville Rd Cheltenham' vs 'Darlington Point, New South Wa'). |
| P312 | 0.933 | #162 6501 Elder Creek Rd Apt 75, Sacramento, CA | #3157 3105 Fite Cir #104, Sacramento, CA 95827 | AUTO-KEEP-SEPARATE | Different companyid (Eotxy1aq… ≠ ENrNyuqL…) and different address ('6501 Elder Creek Rd Apt 75, Sa' vs '3105 Fite Cir #104, Sacramento'). |
| P313 | 0.933 | #1342 Brisbane, Queensland, Australia | #2931 830 Whitehorse Road, Box Hill, Victoria, A | AUTO-KEEP-SEPARATE | Different companyid (Em0Q0D4f… ≠ EuolZ_jq…) and different address ('Brisbane, Queensland, Australi' vs '830 Whitehorse Road, Box Hill,'). |
| P314 | 0.933 | #2618 Sydney | #2931 830 Whitehorse Road, Box Hill, Victoria, A | AUTO-KEEP-SEPARATE | Different companyid (E1rNSqxj… ≠ EuolZ_jq…) and different address ('Sydney' vs '830 Whitehorse Road, Box Hill,'). |
| P315 | 0.933 | #2931 830 Whitehorse Road, Box Hill, Victoria, A | #3319 Brisbane | AUTO-KEEP-SEPARATE | Different companyid (EuolZ_jq… ≠ ETe2UVYu…) and different address ('830 Whitehorse Road, Box Hill,' vs 'Brisbane'). |
| P316 | 0.933 | #2931 830 Whitehorse Road, Box Hill, Victoria, A | #595 Darlington Point, New South Wales, AUS | AUTO-KEEP-SEPARATE | Different companyid (EuolZ_jq… ≠ EvE7bpJK…) and different address ('830 Whitehorse Road, Box Hill,' vs 'Darlington Point, New South Wa'). |
| P317 | 0.931 | #1862 San Carlos, California | #981 1107 San Carlos Ave, San Carlos, CA 94070 | AUTO-KEEP-SEPARATE | Different companyid (EvfcdmU1… ≠ EgdKgYVh…) and different address ('San Carlos, California' vs '1107 San Carlos Ave, San Carlo'). |
| P318 | 0.930 | #1909 3825 Fabian Way, Palo Alto, California | #963 2373 University Ave, East Palo Alto, CA 94 | AUTO-KEEP-SEPARATE | Different companyid (EGC3AQCE… ≠ EKgMohAx…) and different address ('3825 Fabian Way, Palo Alto, Ca' vs '2373 University Ave, East Palo'). |
| P319 | 0.930 | #0 5 Eonju-ro 136-gil MCS Building Basement 1 | #2260 21 Yuseong-daero 1628 beon-gil Yuseong-gu, | AUTO-KEEP-SEPARATE | Different companyid (EJLIW_fL… ≠ Er1hrU_y…) and different address ('5 Eonju-ro 136-gil MCS Buildin' vs '21 Yuseong-daero 1628 beon-gil'). |
| P320 | 0.930 | #0 5 Eonju-ro 136-gil MCS Building Basement 1 | #304 632 Gukhoe-daero, Yeongdeungpo-gu 14th, 15 | AUTO-KEEP-SEPARATE | Different companyid (EJLIW_fL… ≠ EBhxgXzf…) and different address ('5 Eonju-ro 136-gil MCS Buildin' vs '632 Gukhoe-daero, Yeongdeungpo'). |
| P321 | 0.930 | #0 5 Eonju-ro 136-gil MCS Building Basement 1 | #313 98 Gasan digital 2-ro Geumcheon-gu Seoul 0 | AUTO-KEEP-SEPARATE | Different companyid (EJLIW_fL… ≠ EkbWo7ne…) and different address ('5 Eonju-ro 136-gil MCS Buildin' vs '98 Gasan digital 2-ro'). |
| P322 | 0.930 | #1 932 Brill St, Philadelphia, PA 19124 | #2404 701 South St, Philadelphia, PA 19147 | AUTO-KEEP-SEPARATE | Different companyid (E2wwPty4… ≠ EmLtEQ3s…) and different address ('932 Brill St, Philadelphia, PA' vs '701 South St, Philadelphia, PA'). |
| P323 | 0.930 | #1 932 Brill St, Philadelphia, PA 19124 | #3025 701 S 50th St, Philadelphia, PA 19143 | AUTO-KEEP-SEPARATE | Different companyid (E2wwPty4… ≠ En7WAO2a…) and different address ('932 Brill St, Philadelphia, PA' vs '701 S 50th St, Philadelphia, P'). |
| P324 | 0.930 | #10 6401 Weldon Spring Rd, Weldon Spring, MO 6 | #2129 5990 S Highway 94, Weldon Spring, MO 63304 | AUTO-KEEP-SEPARATE | Different companyid (Eet7Aba4… ≠ E0w9cKVO…) and different address ('6401 Weldon Spring Rd, Weldon ' vs '5990 S Highway 94, Weldon Spri'). |
| P325 | 0.930 | #100 168 Calle Los Mirtos San Juan, PR 00927 Un | #3464 Ave. Gilberto Concepcion de Gracia Bloq. 3 | AUTO-KEEP-SEPARATE | Different companyid (EJd0YoRm… ≠ EWmHeu3g…) and different address ('168 Calle Los Mirtos' vs 'Ave. Gilberto Concepcion de Gr'). |
| P326 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1040 PO Box 516 Saint Louis, MO 63166 United St | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ EayiVtq3…) and different address ('13 E Lockwood Ave, Saint Louis' vs 'PO Box 516'). |
| P327 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1304 9505 Sunny Creek Ln, Saint Louis, MO 63127 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ ExBlFcED…) and different address ('13 E Lockwood Ave, Saint Louis' vs '9505 Sunny Creek Ln, Saint Lou'). |
| P328 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1375 853 Victoria Pl, Saint Louis, MO 63122 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ E6xUaH2C…) and different address ('13 E Lockwood Ave, Saint Louis' vs '853 Victoria Pl, Saint Louis, '). |
| P329 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1697 7230 Southwest Ave, Saint Louis, MO 63143 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ ESg3s67s…) and different address ('13 E Lockwood Ave, Saint Louis' vs '7230 Southwest Ave, Saint Loui'). |
| P330 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1800 4115 Shrewsbury Ave, Saint Louis, MO 63119 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ ESyWDhdT…) and different address ('13 E Lockwood Ave, Saint Louis' vs '4115 Shrewsbury Ave, Saint Lou'). |
| P331 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1809 10911 Olive Blvd, Saint Louis, MO 63141 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ EuG6N72X…) and different address ('13 E Lockwood Ave, Saint Louis' vs '10911 Olive Blvd, Saint Louis,'). |
| P332 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #1854 9645 Clayton Rd, Saint Louis, MO 63124 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ ElBFQLlC…) and different address ('13 E Lockwood Ave, Saint Louis' vs '9645 Clayton Rd, Saint Louis, '). |
| P333 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #2052 1202 Market St, Saint Louis, MO 63103 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ E0Vwj3lt…) and different address ('13 E Lockwood Ave, Saint Louis' vs '1202 Market St, Saint Louis, M'). |
| P334 | 0.930 | #1001 13 E Lockwood Ave, Saint Louis, MO 63119 | #2091 9820 Corregidor Dr, Saint Louis, MO 63134 | AUTO-KEEP-SEPARATE | Different companyid (Eo3DaC5u… ≠ EgMLB3l-…) and different address ('13 E Lockwood Ave, Saint Louis' vs '9820 Corregidor Dr, Saint Loui'). |

#### B.6 company_contact

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P50 | 0.932 | #1098 +48-48225001900 | #453 +48-22-5001930 | AUTO-KEEP-SEPARATE | Same company EupoMnj0…, DIFFERENT numbers '+48-48225001900' vs '+48-22-5001930' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P51 | 0.932 | #1347 717-272-7300 | #2172 717-272-2064 | AUTO-KEEP-SEPARATE | Same company EJAzAvt0…, DIFFERENT numbers '717-272-7300' vs '717-272-2064' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P52 | 0.932 | #1367 86-10-6837-8212 | #4173 +86-10-6837-9103 | AUTO-KEEP-SEPARATE | Same company EqbDmiRV…, DIFFERENT numbers '86-10-6837-8212' vs '+86-10-6837-9103' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P53 | 0.932 | #1516 256-382-4013 | #3175 2563821336 | AUTO-KEEP-SEPARATE | Same company EfYi5fBy…, DIFFERENT numbers '256-382-4013' vs '2563821336' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P54 | 0.932 | #156 1-517-680-0125 | #3342 -517-680-0116 | AUTO-KEEP-SEPARATE | Same company E2twErCM…, DIFFERENT numbers '1-517-680-0125' vs '-517-680-0116' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P55 | 0.932 | #1700 +1-509---994---8577 | #4680 509-994-5-8577 | AUTO-KEEP-SEPARATE | Same company EaqRPT21…, DIFFERENT numbers '+1-509---994---8577' vs '509-994-5-8577' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P56 | 0.932 | #1711 +54-9-223-6964647 | #3832 +54-9-223-4800978 | AUTO-KEEP-SEPARATE | Same company EZALles0…, DIFFERENT numbers '+54-9-223-6964647' vs '+54-9-223-4800978' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P57 | 0.932 | #2129 3905865621 | #4416 395-865-621 | AUTO-KEEP-SEPARATE | Same company EUXBgX9m…, DIFFERENT numbers '3905865621' vs '395-865-621' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P58 | 0.932 | #2181 19497537864 | #3397 17147537864 | AUTO-KEEP-SEPARATE | Same company EP9Dy7Ww…, DIFFERENT numbers '19497537864' vs '17147537864' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P59 | 0.932 | #2190 16508524000 | #3277 1-650-852-6800 | AUTO-KEEP-SEPARATE | Same company Evl54LSM…, DIFFERENT numbers '16508524000' vs '1-650-852-6800' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P60 | 0.932 | #2485 715-223-2906 | #2946 715-223-0602 | AUTO-KEEP-SEPARATE | Same company EALX8OUJ…, DIFFERENT numbers '715-223-2906' vs '715-223-0602' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P61 | 0.932 | #249 +1-450-444-8797 | #4699 +1-450-444-8000 | AUTO-KEEP-SEPARATE | Same company EAQJFMKx…, DIFFERENT numbers '+1-450-444-8797' vs '+1-450-444-8000' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P62 | 0.932 | #2613 361-551-0686 | #2816 -361-551-0685 | AUTO-KEEP-SEPARATE | Same company EOjekPdd…, DIFFERENT numbers '361-551-0686' vs '-361-551-0685' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P63 | 0.932 | #2697 607-865-6914 | #606 6078657901 | AUTO-KEEP-SEPARATE | Same company EtGtThd0…, DIFFERENT numbers '607-865-6914' vs '6078657901' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P64 | 0.932 | #2726 718-318-0878 | #455 718-323-0878 | AUTO-KEEP-SEPARATE | Same company EDPH2_xt…, DIFFERENT numbers '718-318-0878' vs '718-323-0878' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P65 | 0.932 | #2906 48146151564 | #3952 48146151691 | AUTO-KEEP-SEPARATE | Same company Ey6t3yks…, DIFFERENT numbers '48146151564' vs '48146151691' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P66 | 0.932 | #3046 +33-2-31-23-18-90 | #3201 02-31-23-14-90 | AUTO-KEEP-SEPARATE | Same company ECYqFWSh…, DIFFERENT numbers '+33-2-31-23-18-90' vs '02-31-23-14-90' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P67 | 0.932 | #3215 6087840880 | #947 608-784-0890 | AUTO-KEEP-SEPARATE | Same company E1c1nw9E…, DIFFERENT numbers '6087840880' vs '608-784-0890' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P68 | 0.932 | #3527 559-498-9419 | #4936 5594959419 | AUTO-KEEP-SEPARATE | Same company ExgeH3BA…, DIFFERENT numbers '559-498-9419' vs '5594959419' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P69 | 0.932 | #379 13036844561 | #765 13036844000 | AUTO-KEEP-SEPARATE | Same company EjuPItQR…, DIFFERENT numbers '13036844561' vs '13036844000' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P70 | 0.932 | #3803 +40-268-548002 | #4764 40268548001 | AUTO-KEEP-SEPARATE | Same company EZBKbRnm…, DIFFERENT numbers '+40-268-548002' vs '40268548001' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P71 | 0.932 | #3831 +33-4-72-37-83-01 | #4159 +33-4-72-37-89-81 | AUTO-KEEP-SEPARATE | Same company Eu71QEEE…, DIFFERENT numbers '+33-4-72-37-83-01' vs '+33-4-72-37-89-81' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P72 | 0.932 | #3870 04-50-89-20-04 | #4720 +33-4-50-89-02-60 | AUTO-KEEP-SEPARATE | Same company E961menV…, DIFFERENT numbers '04-50-89-20-04' vs '+33-4-50-89-02-60' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P73 | 0.932 | #4046 4435395330 | #4254 14435395008 | AUTO-KEEP-SEPARATE | Same company ENjVWGG3…, DIFFERENT numbers '4435395330' vs '14435395008' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P74 | 0.932 | #4304 703-373-8000 | #5164 703-416-8000 | AUTO-KEEP-SEPARATE | Same company EqkiewDr…, DIFFERENT numbers '703-373-8000' vs '703-416-8000' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P75 | 0.932 | #4743 -330-722-2828 | #5150 866-722-2828 | AUTO-KEEP-SEPARATE | Same company Efw8tqHU…, DIFFERENT numbers '-330-722-2828' vs '866-722-2828' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P76 | 0.895 | #1799 302106679000 | #2590 302106674000 | AUTO-KEEP-SEPARATE | Same company E1x9WzGd…, DIFFERENT numbers '302106679000' vs '302106674000' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P77 | 0.895 | #2425 17034426650 | #3572 7034426651 | AUTO-KEEP-SEPARATE | Same company EFjTxKJJ…, DIFFERENT numbers '17034426650' vs '7034426651' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P78 | 0.895 | #2884 +33-2-35-86-37-43 | #524 +33-2-35-86-37-54 | AUTO-KEEP-SEPARATE | Same company ECCOEvIf…, DIFFERENT numbers '+33-2-35-86-37-43' vs '+33-2-35-86-37-54' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P79 | 0.895 | #3359 12564892988 | #486 2564898988 | AUTO-KEEP-SEPARATE | Same company EbOInavz…, DIFFERENT numbers '12564892988' vs '2564898988' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P80 | 0.895 | #4291 573-468-7580 | #5135 573-468-6580 | AUTO-KEEP-SEPARATE | Same company Est42her…, DIFFERENT numbers '573-468-7580' vs '573-468-6580' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |
| P81 | 0.895 | #603 +34-934-22-10-09 | #865 +34-934-221-090 | AUTO-KEEP-SEPARATE | Same company EBJsSv7h…, DIFFERENT numbers '+34-934-22-10-09' vs '+34-934-221-090' (digit-normalized ≠) — two distinct contact numbers of one company; merging loses one. |

#### B.7 company_investor

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P159 | 0.726 | #1050 Techstars | #1070 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P160 | 0.726 | #1050 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P161 | 0.726 | #1066 Techstars | #1070 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P162 | 0.726 | #1066 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P163 | 0.726 | #1070 Techstars Ventures | #1087 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P164 | 0.726 | #1070 Techstars Ventures | #1171 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P165 | 0.726 | #1070 Techstars Ventures | #1185 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P166 | 0.726 | #1070 Techstars Ventures | #139 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P167 | 0.726 | #1070 Techstars Ventures | #145 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P168 | 0.726 | #1070 Techstars Ventures | #465 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P169 | 0.726 | #1070 Techstars Ventures | #625 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P170 | 0.726 | #1070 Techstars Ventures | #702 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P171 | 0.726 | #1070 Techstars Ventures | #889 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P172 | 0.726 | #1087 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P173 | 0.726 | #1171 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P174 | 0.726 | #1185 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P175 | 0.726 | #1225 JP Morgan | #306 JP Morgan Chase | AUTO-MERGE-CANDIDATE | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co). Stable investorcompanyid pair ⇒ ONE decision covering these 4 duplicate pairs. |
| P176 | 0.726 | #1225 JP Morgan | #410 JP Morgan Chase | AUTO-MERGE-CANDIDATE | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co). Stable investorcompanyid pair ⇒ ONE decision covering these 4 duplicate pairs. |
| P177 | 0.726 | #139 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P178 | 0.726 | #145 Techstars | #179 Techstars Ventures | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P179 | 0.726 | #179 Techstars Ventures | #465 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P180 | 0.726 | #179 Techstars Ventures | #625 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P181 | 0.726 | #179 Techstars Ventures | #702 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P182 | 0.726 | #179 Techstars Ventures | #889 Techstars | NEEDS-HUMAN | 'Techstars' (accelerator/holdings) vs 'Techstars Ventures' (fund arm): brand-related, plausibly distinct legal entities. Same investorcompanyid pair ×22 ⇒ owner decides ONCE for all 22. |
| P183 | 0.726 | #3 JP Morgan | #306 JP Morgan Chase | AUTO-MERGE-CANDIDATE | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co). Stable investorcompanyid pair ⇒ ONE decision covering these 4 duplicate pairs. |
| P184 | 0.726 | #3 JP Morgan | #779 JP Morgan Chase | AUTO-MERGE-CANDIDATE | 'JP Morgan' is the colloquial form of 'JP Morgan Chase' (JPMorgan Chase & Co). Stable investorcompanyid pair ⇒ ONE decision covering these 4 duplicate pairs. |

#### B.8 company_experience

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P132 | 0.912 | #1027 Founder | #1028 CEO | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Jim Jensen' but different personid and DIFFERENT role ('Founder' vs 'CEO'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P133 | 0.912 | #1140 CEO | #1141 Founder | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Baiju Bhatt' but different personid and DIFFERENT role ('CEO' vs 'Founder'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P134 | 0.912 | #276 CEO | #277 BoardMember | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Mike A Horton' but different personid and DIFFERENT role ('CEO' vs 'BoardMember'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P135 | 0.912 | #497 CEO | #499 Founder | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Tom Mueller' but different personid and DIFFERENT role ('CEO' vs 'Founder'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P136 | 0.912 | #511 BoardMember | #512 CEO | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Dylan Taylor' but different personid and DIFFERENT role ('BoardMember' vs 'CEO'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P137 | 0.912 | #560 Founder | #563 BoardMember | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Kam Ghaffarian' but different personid and DIFFERENT role ('Founder' vs 'BoardMember'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P138 | 0.912 | #577 BoardMember | #578 CEO | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Greg Wyler' but different personid and DIFFERENT role ('BoardMember' vs 'CEO'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P139 | 0.912 | #577 BoardMember | #579 Founder | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Greg Wyler' but different personid and DIFFERENT role ('BoardMember' vs 'Founder'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P140 | 0.912 | #578 CEO | #579 Founder | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Greg Wyler' but different personid and DIFFERENT role ('CEO' vs 'Founder'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |
| P141 | 0.912 | #825 Founder | #826 CEO | AUTO-KEEP-SEPARATE | Same company + SAME PERSON NAME 'Joshua Western' but different personid and DIFFERENT role ('Founder' vs 'CEO'): roles are distinct facts ⇒ keep both rows. SIDE-FLAG: the duplicate personid for one person belongs to the person-dedup pass, not this pair. |

#### B.9 company_industry

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P148 | 0.723 | #103 Repair and maintenance of fabricated metal | #250 Repair and maintenance of fabricated metal | AUTO-MERGE-CANDIDATE | Identical industry label 'Repair and maintenance of fabricated metal products' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P149 | 0.723 | #106 Removal services | #338 Removal services | AUTO-MERGE-CANDIDATE | Identical industry label 'Removal services' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P150 | 0.723 | #107 Activities of other membership organisatio | #129 Activities of other membership organisatio | AUTO-MERGE-CANDIDATE | Identical industry label 'Activities of other membership organisations n.e.c.' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P151 | 0.723 | #120 Logistics service activities | #15 Logistics service activities | AUTO-MERGE-CANDIDATE | Identical industry label 'Logistics service activities' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P152 | 0.723 | #126 Other financial service activities, except | #31 Other financial service activities, except | AUTO-MERGE-CANDIDATE | Identical industry label 'Other financial service activities, except insurance and pension funding n.e.c.' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P153 | 0.723 | #213 Manufacture of other parts and accessories | #22 Manufacture of other parts and accessories | AUTO-MERGE-CANDIDATE | Identical industry label 'Manufacture of other parts and accessories for motor vehicles' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P154 | 0.723 | #230 Manufacture of metal structures and parts  | #38 Manufacture of metal structures and parts  | AUTO-MERGE-CANDIDATE | Identical industry label 'Manufacture of metal structures and parts of structures' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P155 | 0.723 | #266 Manufacture of engines and turbines, excep | #40 Manufacture of engines and turbines, excep | AUTO-MERGE-CANDIDATE | Identical industry label 'Manufacture of engines and turbines, except aircraft, vehicle and cycle engines' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |
| P156 | 0.723 | #303 Manufacture of textiles | #309 Manufacture of textiles | AUTO-MERGE-CANDIDATE | Identical industry label 'Manufacture of textiles' under two classificationids ⇒ duplicate taxonomy entry (both isprimary). 9× same pattern — bulk-confirm. |

#### B.10 company_financial

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P142 | 0.825 | #104  | #159  | AUTO-KEEP-SEPARATE | Same company EkbWo7ne…, different fiscal facts: FY2021 40201720460 vs FY2024 58631773780 (KRW) — separate yearly facts. |
| P143 | 0.825 | #138  | #25  | AUTO-KEEP-SEPARATE | Same company EJAdZPzu…, different fiscal facts: FY2020 2825136012820 vs FY2021 2562283675150 (KRW) — separate yearly facts. |
| P144 | 0.825 | #150  | #24  | AUTO-KEEP-SEPARATE | Same company EkbWo7ne…, different fiscal facts: FY2022 53604126080 vs FY2025 47812373050 (KRW) — separate yearly facts. |
| P145 | 0.825 | #159  | #48  | AUTO-KEEP-SEPARATE | Same company EkbWo7ne…, different fiscal facts: FY2024 58631773780 vs FY2023 49434135090 (KRW) — separate yearly facts. |
| P146 | 0.825 | #171  | #81  | AUTO-KEEP-SEPARATE | Same company EJAdZPzu…, different fiscal facts: FY2022 2786888282700 vs FY2023 3819344382440 (KRW) — separate yearly facts. |
| P147 | 0.825 | #25  | #81  | AUTO-KEEP-SEPARATE | Same company EJAdZPzu…, different fiscal facts: FY2021 2562283675150 vs FY2023 3819344382440 (KRW) — separate yearly facts. |

#### B.11 person

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P335 | 0.700 | #1032 Mr. David J. Strobel | #387 David Strobel | AUTO-MERGE-CANDIDATE | Match after stripping honorific/credentials/middle-initial: 'Mr. David J. Strobel' = 'David Strobel'; identical professional summary ('Chairman at Space Micro' / 'Chairman at Space Micro'). Roles differ — merge person records, keep both experience rows. |
| P336 | 0.700 | #19 Svend Aage Jørgensen | #470 Orla Jørgensen | AUTO-KEEP-SEPARATE | Same surname, DIFFERENT given names ('Svend Aage Jørgensen' vs 'Orla Jørgensen') — two people (Ozmen = co-CEOs; Jørgensen = two Terma founders). Shared employer/summary is not identity. |
| P337 | 0.700 | #346 Mr. Mike Greenley M.sc. Pmp | #834 Mike Greenley | AUTO-MERGE-CANDIDATE | Match after stripping honorific/credentials/middle-initial: 'Mr. Mike Greenley M.sc. Pmp' = 'Mike Greenley'; identical professional summary ('Aerospace executive' / 'Aerospace executive'). Roles differ — merge person records, keep both experience rows. |
| P338 | 0.700 | #616 Eren Ozmen | #757 Fatih Ozmen | AUTO-KEEP-SEPARATE | Same surname, DIFFERENT given names ('Eren Ozmen' vs 'Fatih Ozmen') — two people (Ozmen = co-CEOs; Jørgensen = two Terma founders). Shared employer/summary is not identity. |

#### B.12 company_investment_round

| P | conf | A (id · name) | B (id · name) | verdict | evidence |
|---|---|---|---|---|---|
| P157 | 0.930 | #195  | #97  | AUTO-KEEP-SEPARATE | Different companyid (EUnzRbjs… ≠ EPy3EMTw…): funding rounds belong to their company; (amount,date) differ too. |
| P158 | 0.930 | #26  | #344  | AUTO-KEEP-SEPARATE | Different companyid (E6tkXnmZ… ≠ ERrRIAA-…): funding rounds belong to their company; (amount,date) differ too. |

---

## C. Automation proposal — deterministic rules that decide ≥80% of the band today

Measured against this 339-pair sample: R1 auto-decides 250 pairs, R2 +50, R3 +16 → **316/339 = 93.2% machine-decided**, residual NEEDS-HUMAN = 23 (Main Street ×1 + the single Techstars decision ×22).


### R1 — scope-key gate for company-scoped record types (kills 250/339 = 74%)
```python
SCOPED = {
    company_location,
    company_technographic,
    company_contact,
    company_employee_category,
    company_financial,
    company_investment_round,
    company_experience,
    relation_ship_type,
}


def r1(a, b):
    if etype in SCOPED:
        if a.companyid != b.companyid:
            return EXCLUDE  # fact of a different company
        else:  # same scope → payload identity decides:
            if etype == company_contact and digits(a.contactstring) != digits(b.contactstring):
                return EXCLUDE
            if etype == company_location and norm(a.addressfull) != norm(b.addressfull):
                return EXCLUDE
            if etype == company_financial and (a.year, a.amount, a.currency) != (
                b.year,
                b.amount,
                b.currency,
            ):
                return EXCLUDE
            if etype == company_experience and (a.personname, a.role) != (b.personname, b.role):
                return EXCLUDE
            if etype == relation_ship_type and (a.relatedcompanyid, a.relationtype) != (
                b.relatedcompanyid,
                b.relationtype,
            ):
                return EXCLUDE
            return MERGE  # identical (scope-key, payload) ⇒ true duplicate
```
Never run name/vector similarity before the scope gate: label equality across companyids is *expected* (thousands of firms share one category/tech/city) and produced every false candidate in these four entities (202/202 pairs had different companyids). For company_technographic require (companyid, technologyname); for person-scope (experience): merge the *person* records in the person pass instead — never fuse two role rows.

### R2 — name-normalized equality + hard org proof (company/person/investor/industry; +50 pairs)
```python
def r2(a, b):
    na, nb = norm(strip(a.name)), norm(strip(b.name))  # case, &, punctuation, honorifics (Mr./Dr.),
    # credentials (M.Sc. PMP), middle initials, typos: token-equal & edit-distance<=2
    if na == nb or typo_equal(na, nb):
        wa, wb = org_domain(a.website), org_domain(b.website)  # registrable domain, NOT raw URL
        if a.companyid and a.companyid == b.companyid:
            return MERGE
        if wa and wa == wb:
            return MERGE_PROPOSAL  # near-identical name + same website
        if wa and wb and wa != wb:
            return EXCLUDE  # brand owner vs authorized retailer (DISH×34), same generic name different firms (×1)
        if etype == company_industry and norm(a.name) == norm(b.name):
            return MERGE_PROPOSAL  # taxonomy dedupe by label
        # no website on either side → NEEDS_HUMAN (Main Street pair)
```
Coverage: 34 DISH-vs-retailer auto-separates, 1 Satellite Services, 9 industry merges, 2 person merges, 4 JP-Morgan auto-alias merges.

### R3 — sibling/qualifier guard (auto-separate before the scorer ever speaks; +16 pairs, and 5 whole clusters)
```python
def r3(a, b):
    ta, tb = norm(a.name).split(), norm(b.name).split()
    if longest_common_prefix(ta,tb) >= 2 and suffix(ta) != suffix(tb):
        if suffix tokens differ in: roman numeral (I II III IV V), country/city qualifier (Steyr, Deutschland, SL),
           org-unit token (Territory | Component Deployment | Resources | Technology-and-Industry …),
           person given-name (first token differs)            -> return EXCLUDE
    if norm(a.name).startswith(norm(b.name)) and len(tokens(a))!=len(tokens(b)):
        return NEEDS_HUMAN   # 'Techstars' vs 'Techstars Ventures': brand-extension vs alias is NOT decidable
```
Covers: 9 Directorate pairs, 5 Russian name pairs, 2 person pairs (Ozmen, Jørgensen), and (on the cluster side) Concord/Braintree ×8, GDELS ×3, Maxar ×4, STARBLAYZER≠Vostok. Note the deliberate asymmetry: token-count mismatch ⇒ auto-separate, but *pure suffix-addition* ⇒ NEEDS-HUMAN (this is exactly where JP-Morgan=merge and Techstars≠auto-merge — the two can't be separated by a deterministic rule, so only that family stays human).

### R4 — clustering-side fix (stops the 26 clusters re-forming next run)
- Website evidence at **registrable-domain level only inside one company**; for aggregator domains (directvdealer.com, directv.com store locators, dish.com dealer pages) the identity key is the **URL path**, never the domain.
- Cluster sub-company types strictly **within companyid** (contacts/locations of two companies can never share a cluster).
- Edge types (relation_ship_type) cluster on **edge key** (companyid, relatedcompanyid, relationtype); surfaceform is a canonicalization attribute (Airbus ×3 spellings), never a merge key.
- Roman-numeral/country-qualifier names block transitive cluster joins (R3 as split predicate).


---

## D. Cluster ⇄ pair mechanics (38 dual ids)

- unique ids in the 26 low-conf clusters: **800** (all unique: 800)
- unique ids in the 339 pending pairs: **448**
- ids in BOTH (pair asks to merge an already-merged member with an outsider): **38** ✓ matches skeleton
- pending pairs with ≥1 member inside a cluster: **42** ✓ matches skeleton

### D.1 The 38 dual ids

`#1043`, `#1044`, `#1063`, `#1065`, `#1082`, `#1093`, `#1107`, `#1116`, `#1119`, `#114`, `#1146`, `#116`, `#1161`, `#1200`, `#1205`, `#1254`, `#1286`, `#1294`, `#1312`, `#1314`, `#1357`, `#1394`, `#1404`, `#1406`, `#1447`, `#1466`, `#1671`, `#1713`, `#1820`, `#2418`, `#2779`, `#2959`, `#3016`, `#3493`, `#3838`, `#664`, `#774`, `#843`


### D.2 The 42 touched pairs → what happens after cluster splits

Rule: a pair becomes **MOOT** only when its cluster member is *evicted* (its cluster is SPLIT-ALL, or the member is on a SPLIT's evict list) **and** the pair's own verdict was AUTO-KEEP-SEPARATE — the split already enforces the separation, so the pair needs no second click. Pairs whose member stays in a **kept** group (C0 DISH-core, C1 WKD) remain **LIVE**: after the splits they are still honest DISH↔retailer pairs, each decided by its own AUTO-KEEP-SEPARATE verdict in B.1.


| pair | entity | members in clusters | status | note |
|---|---|---|---|---|
| P9 | company | #1671∈C3, #1713∈C3 | **MOOT** | member #1671 evicted by C3 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P10 | company | #1671∈C3, #1820∈C3 | **MOOT** | member #1671 evicted by C3 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P11 | company | #3493∈C3, #843∈C3 | **MOOT** | member #3493 evicted by C3 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P12 | company | #3838∈C3, #664∈C3 | **MOOT** | member #3838 evicted by C3 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P44 | company | #1404∈C3, #2959∈C3 | **MOOT** | member #1404 evicted by C3 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P295 | company_location | #2418∈C25 | **MOOT** | member #2418 evicted by C25 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P297 | company_location | #2418∈C25 | **MOOT** | member #2418 evicted by C25 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P298 | company_location | #3016∈C23 | **MOOT** | member #3016 evicted by C23 (SPLIT-ALL); verdict was AUTO-KEEP-SEPARATE → resolved by the split itself |
| P15 | company | #1043∈C0, #2779∈C1 | LIVE | members kept in their (kept) groups; own verdict AUTO-KEEP-SEPARATE applies |
| P16 | company | #1044∈C0, #2779∈C1 | LIVE | members kept in their (kept) groups; own verdict AUTO-KEEP-SEPARATE applies |
| P17 | company | #1063∈C0, #2779∈C1 | LIVE | members kept in their (kept) groups; own verdict AUTO-KEEP-SEPARATE applies |
| P48 | company | #1466∈C0, #2779∈C1 | LIVE | members kept in their (kept) groups; own verdict AUTO-KEEP-SEPARATE applies |
| P49 | company | #1466∈C0, #774∈C1 | LIVE | members kept in their (kept) groups; own verdict AUTO-KEEP-SEPARATE applies |
| … (+29 more identical DISH rows) | company | C0-core ↔ C1 | LIVE | same pattern |

**MOOT after splits: 8** (P9, P10, P11, P12, P44 — both sides inside C3 'SPLIT-ALL'; P295, P297, P298 — Las Vegas/Italy location members evicted by C25/C23 'SPLIT-ALL'). **LIVE: 34** (all 34 DISH↔WeKnowDish pairs: their members are on the KEPT side of C0/C1, so the pairs remain meaningful and are each individually AUTO-KEEP-SEPARATE — never bulk-merge them, that would fuse DISH Corp with its retailer).

Also note the **inverse trap**: after C0/C1 split, do NOT re-issue the 34 DISH↔WKD pairs as merge candidates 'within' the new sub-entities — the two sub-entities are different companies; and after C3 SPLIT-ALL, {#2069,#3046} is the only legitimate pair that survives as a merge proposal.
