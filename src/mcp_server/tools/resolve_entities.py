"""
resolve_entities tool implementation.

Given records from multiple sources for a given entity type, clusters
matching ones with a hybrid pipeline:

1. Blocking (cheap): candidate pairs are only generated within blocks
   sharing a normalized first name-token, so comparisons stay far below
   the O(n^2) all-pairs count. Blocks are purged and meta-blocked
   (P2), never truncated; an out-of-memory guard fails loudly.
2. Heuristic scoring (cheap): token-set Jaccard + difflib sequence
   similarity over common fields. Confident pairs (>=0.95 match,
   <=0.70 non-match) are settled here without any LLM call.
3. LLM judgment (borderline only): pairs in the 0.70-0.95 band go to
   the LLM in one batched call per entity type; its confidence replaces
   the heuristic score. On LLM failure the heuristic score is kept —
   the run never blocks on the LLM.

Union-Find connected components then builds the entity clusters.

Called both by MCP server dispatch and directly by orchestrator nodes.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Any

from src.mcp_server.tools import embedding_cache, resolve_cache
from src.mcp_server.tools.entity_adjudication import (
    HEAD_ARTICLES as _HEAD_ARTICLES,
)
from src.mcp_server.tools.entity_adjudication import (
    PROVENANCE_KEY_HINTS,
    decide_pair,
    is_aggregator_domain,
    proven_duplicate,
    proves_incompatible,
    registrable_site,
    weak_name_agreement,
)
from src.mcp_server.tools.entity_adjudication import _comparison_tokens as _ea_name_tokens
from src.mcp_server.tools.entity_adjudication import _name_of as _ea_name_of
from src.mcp_server.tools.fellegi_sunter import (
    LEVEL_DISAGREE,
    LEVEL_EXACT,
    LEVEL_NULL,
    LEVEL_STRONG,
    LEVEL_WEAK,
    build_token_document_frequencies,
    idf_soft_similarity,
)
from src.mcp_server.tools.map_fields import _is_id_family_column
from src.utils.config_loader import MatchingConfig
from src.utils.id_utils import deterministic_uuid
from src.utils.tracing import span

logger = logging.getLogger("merge-engine.tools.resolve_entities")


# Out-of-memory guard for candidate generation (P2) — NOT a quality knob.
# Pairs are excluded only by block purging and meta-blocking, properties
# computed from the block collection. If the surviving blocks could still
# propose more pairs than this, the run fails loudly
# (CandidatePairBudgetExceeded) instead of silently truncating: the old
# 250,000 cap discarded 711,670 pairs of one entity unexamined while the
# run ended `completed`. Sized for memory, not quality: measured ~300 bytes per
# materialised pair (tuple, edge key, weight), so 5M pairs is ~1.5 GB.
_MAX_CANDIDATE_PAIRS = 5_000_000


class CandidatePairBudgetExceeded(RuntimeError):
    """Blocking would materialise more candidate pairs than memory allows."""


# Confidence thresholds (shared by scoring and clustering)
_AUTO_MATCH = 0.95
_AUTO_EXCLUDE = 0.70

# Per-entity strictness (Phase O.2). Only the auto-merge bar moves: raising it
# sends more pairs to human review, which is the recoverable direction.
# "loose" still sits above the borderline band, so nothing merges on evidence
# the system called uncertain.
_STRICTNESS = {
    "loose": 0.90,
    "normal": _AUTO_MATCH,
    "strict": 0.98,
}

# A multi-record cluster must hold together this well on average, or it is
# split. Guards against chain merges: A-B and B-C both score decently, A-C
# not at all, and connected components would silently fuse three entities.
_MIN_COHESION = 0.90

# FIX-04: provenance/metadata columns whose VALUES must never seed a blocking
# key — the hint vocabulary is declarative (config/vocab/entity_name_tokens.yaml,
# loaded and re-exported by entity_adjudication; p6 law: no hand-fitted word
# lists in this file). Absence degrades toward wider blocking, never merging.


# p8 law: numeric bars live in config (MatchingConfig), never re-typed as
# module constants here. Read the canonical default straight off the model.
def _mcfg_default(name: str) -> Any:
    field = MatchingConfig.model_fields[name]
    result: Any = field.default
    return result


# uuid-like or epoch-shaped tokens carry no blocking information either.
_UUIDISH_TOKEN_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|^[0-9a-f]{32}$|^\d{13,}$"
)


# Field-name hints for picking the blocking field (best "name-ish" field)
_NAME_FIELD_HINTS = (
    "name",
    "title",
    "full_name",
    "name_full",
    "company",
    "organization",
    "org",
    "label",
    "surfaceform",
    "email",
)

# Field-name hints for identifier-like fields used as a second blocking pass
# (catches cross-origin pairs whose names differ but share a business ref).
# Deliberately excludes "number": it matches phone fields (tel_number), whose
# first token (country code) lumps entire origins into one giant block.
_REF_FIELD_HINTS = (
    "ref",
    "code",
    "external",
    "uid",
    "guid",
    "registration",
)

# Fields holding only *part* of a person's name. They match the "name" hint by
# substring, but two people sharing a first name are not the same person, so
# they must never drive the deterministic (auto-merge) name path.
_PARTIAL_NAME_FIELDS = frozenset(
    {
        "first_name",
        "last_name",
        "given_name",
        "family_name",
        "surname",
        "middle_name",
        "username",
        "nickname",
    }
)

# Fields that uniquely identify an entity. Two records carrying different
# non-null values here are different entities, however alike their names.
_UNIQUE_IDENTITY_HINTS = ("email", "tax_id", "vat", "ssn")
# D5: the fields whose disagreement means "a different edition/year", the
# HANDOFF's "year/number" shape. Deliberately narrow — a phone or an account
# differing between origins is a contact change, not a second publication
# (P6's attack `test_true_duplicates_with_differing_phone_still_merge`), and
# id-shaped columns differ for every record, so they must never agree OR
# disagree here.
_NUMBER_CONFLICT_FIELD_HINTS = ("year", "number")

# Fields an operator would recognise as a genuine identity key (Phase 3.1,
# merge-engine-remediation-1-to-6 project memory): when both records carry a
# non-null value here and it agrees, that settles identity directly — it is
# not subject to the term-frequency heuristic meant to catch ACCIDENTAL
# agreement, because a declared identity key is not accidental. This is what
# fixes a scoped single-subject merge, where every record's name field
# contains the subject and the frequency-based scorer sees nothing rare left
# to reward: a matching domain or ticker still proves identity even when the
# name field can't discriminate at all.
_DETERMINISTIC_ID_HINTS = (
    "website",
    "domain",
    "url",
    "homepage",
    "ticker",
    "stock_symbol",
    "registration_number",
    "tax_id",
)

# The subset of the above that holds a URL/hostname rather than a bare code —
# these need registrable-domain extraction before comparison, or
# "https://www.boeing.com/careers" and "boeing.com" never agree.
_DOMAIN_FIELD_HINTS = ("website", "domain", "url", "homepage")

# Canonical comparison fields — the projection every record is mapped to
# before comparison (BUG B / C0a). Keys are canonical names; values are
# tuples of hint substrings that map an origin's raw field to this slot.
# C0a: canonical comparison projection (Phase 0, Bug B)
# Maps origin-specific field names to canonical slots for cross-origin comparison
# IMPORTANT: Order matters! More specific patterns must come before less specific ones.
_CANONICAL_FIELD_HINTS: dict[str, tuple[str, ...]] = {
    "domain": ("website", "domain", "url", "homepage"),
    "legal_name": ("legal_name", "legalname", "registered_name"),
    "name": ("name", "title", "full_name", "company", "organization", "label", "entityname"),
    "ticker": ("ticker", "stock_symbol"),
    "phone": ("phone", "telephone", "tel"),
    "email": ("email",),
    "description": ("description", "summary", "about", "bio"),
    "founded": ("founded", "founding", "established", "incorporated"),
    "address": ("address", "street", "location", "city", "country"),
    "employee_count": ("employee", "headcount", "staff", "size"),
    "revenue": ("revenue", "sales", "turnover"),
}

# Fields that look like identity keys but are origin-local surrogates
# (BUG B / C0b). A field ~100% distinct within each origin and ~0% value
# overlap across origins is a surrogate key — it must never be scored as
# ``disagree``, because that actively punishes every true cross-origin match.
_SURROGATE_KEY_HINTS = ("id", "_id", "uuid", "guid", "pk", "rowid", "recordid")

# At most this many review-band pairs are LLM-judged per entity type (those
# nearest the band's middle, the most uncertain, first: P8); the rest keep
# their heuristic score and stay in the review band. A cost budget, not a
# property of the data.
_MAX_LLM_PAIRS = 200

# Concurrent LLM judgment calls (one pair per call: P8).
_LLM_CONCURRENCY = 4

# Below this many candidate pairs, m/u probabilities cannot be estimated
# meaningfully and the priors dominate the score — so the heuristic is used
# instead. Small merges are unaffected by this; large ones get the model.
_MIN_PAIRS_FOR_MODEL = 30

# Most uncertain pairs shown at the matches gate. Enough to review, not so
# many that the payload or the reviewer is overwhelmed.
_MAX_PENDING_CANDIDATES = 50

# An agreeing value held by more than this share of records identifies
# nothing, so it cannot be the sole justification for an auto-merge.
_MAX_DISCRIMINATING_FREQUENCY = 0.05

# A connected component above this size makes `_partition_component`'s O(n^2)
# conflict check and cohesion computation expensive enough to be worth
# knowing about (BUG D.1 profiling). This is a visibility threshold, not a
# behaviour change: components above it are still processed exactly as
# before, just logged so a real run's component-size distribution is
# measurable before any algorithmic change is chosen (see
# docs/verification/CLUSTERING_PROFILE.md and docs/diagnostics/PERFORMANCE_BOTTLENECKS.md —
# "choose no fix before you have a profile").
_LARGE_COMPONENT_THRESHOLD = 200

# Confidence weight a law's AFFIRMATIVE merge verdict carries: 1.0 is not a
# tuned number — it is the top of the confidence scale, the unit that means
# certainty (the same way 100 is the unit of a percentage). A rule-proven
# identity must carry it so meta-blocking's node-mean prune cannot silently
# cut it beside byte-identical siblings; the deciding rule stays on record.
_IDENTITY_WEIGHT = 1.0

# Cost bound for the site co-membership candidate source (P2-4): a site
# hosting more members than this is directory infrastructure whose rows
# already meet in token blocks; below it, a shared registrable site is a
# first-class candidate signal (the laws, not the site, decide the pairs).
# Disclosed to the numeric law (tests/part1/test_p15_acceptance.py).
_SITE_CANDIDATE_MAX_GROUP = 512


def _normalize(value: Any) -> str:
    """Normalize a value for comparison."""
    if value is None:
        return ""
    s = str(value).strip().lower()
    s = s.replace(".", "").replace("-", "").replace(" ", "_")
    return s


def _same_value_ignoring_separators(v1: Any, v2: Any) -> bool:
    """Do two identifier-shaped values name the SAME value despite formatting?

    F1, measured on every gleif_norway truth cross pair: the registration
    number agrees up to separators on all of them ("810 392 312" vs
    "810392312") but under ``_normalize`` only on a fraction — so the same
    number written two ways currently reads as a DISAGREEMENT, which capped
    the great majority of true cross pairs into the review band via
    ``_disagreeing_number``.
    ``_conflicting_codes`` already compares codes with separators removed
    ("PS-LX350H" finds "pslx350h"); this is the same principle, applied at
    value-comparison time.

    Deliberately gated to the ATOMIC half of ``_comparison_level``'s own
    text/atomic split — at least one side carries no letters (ids, phones,
    registration numbers, dates) — so free-text names are untouched
    ("New York" vs "newyork" keeps today's fuzzy path, not exact).
    ponytail: ceiling — a code with letters AND separator formatting
    ("MB-562 vs MB562") is not covered here; PRE-D2's code comparison covers
    that class through the name path. Upgrade path: an identifier-token
    comparison level in the model (already named in _conflicting_codes).
    """
    s1, s2 = str(v1).strip().casefold(), str(v2).strip().casefold()
    if s1 == s2:
        return True
    if any(c.isalpha() for c in s1) and any(c.isalpha() for c in s2):
        return False
    a1 = "".join(_WORD_RE.findall(s1))
    a2 = "".join(_WORD_RE.findall(s2))
    return bool(a1) and a1 == a2


def _thresholds_for(rules: dict[str, Any] | None) -> tuple[float, float]:
    """The (auto_match, auto_exclude) bar for one entity.

    An explicit ``auto_match`` wins over ``strictness``; both are clamped
    above ``_AUTO_EXCLUDE`` so a mistyped rule can never make the auto-merge
    bar fall inside — or below — the band reserved for human review.
    """
    rules = rules or {}
    auto_exclude = float(rules.get("auto_exclude", _AUTO_EXCLUDE))
    strictness = str(rules.get("strictness", "normal")).lower()
    if "auto_match" in rules:
        auto_match = float(rules["auto_match"])
    elif strictness in _STRICTNESS:
        auto_match = _STRICTNESS[strictness]
    else:
        logger.warning(
            "Unknown strictness %r; using 'normal'. Valid: %s",
            strictness,
            sorted(_STRICTNESS),
        )
        auto_match = _AUTO_MATCH
    if auto_match <= auto_exclude:
        logger.warning(
            "auto_match (%.2f) must sit above auto_exclude (%.2f); falling back to the defaults.",
            auto_match,
            auto_exclude,
        )
        return _AUTO_MATCH, _AUTO_EXCLUDE
    return auto_match, auto_exclude


def _domain_corpus_stats(
    records: list[dict[str, Any]],
    name_of: Callable[[dict[str, Any]], str | None],
    entity_type: str = "company",
) -> dict[str, Any] | None:
    """FIX-01/FIX-07/P2-4 corpus frequency hook. Registrable domain -> how
    many DISTINCT NAME HEADS (first normalized token) it hosts, plus a
    family exemption: a domain whose majority of rows open on a head that
    IS the domain's own label is that brand's own real estate (boeing.com
    hosting seven Boeing divisions), not shared infrastructure. The sheet
    proves the discriminator: dealer sites host many heads (directvdealer
    .com, 29 of them), brand domains host one. Demotion (scorer cap, band
    decider, cluster repair) fires on HEADS, never raw name variants — one
    firm's 265 storefront pages are not 265 holders. No allowlist anywhere.
    """
    domain_names: dict[str, set[str]] = {}
    domain_heads: dict[str, set[str]] = {}
    domain_head_rows: dict[str, Counter[str]] = {}
    domain_rows: Counter[str] = Counter()
    for _rec in records:
        _dom, _path = registrable_site(_rec)
        if not _dom:
            continue
        _nm = name_of(_rec)
        if not _nm:
            continue
        _norm = _normalize(_nm)
        domain_names.setdefault(_dom, set()).add(_norm)
        # HEAD = the first token the adjudicator's OWN name law compares on
        # (stopwords and legal-form suffixes already removed — 'The Boeing
        # Company' heads on 'boeing', not on 'the'). Leading ARTICLES are
        # skipped too: 'A Direct Dish Satellite Tv' is a DISH storefront, and
        # counting 'a' as its head would turn the brand's own page into a
        # phantom second holder of its domain.
        _tk = _ea_name_tokens(_nm, entity_type=entity_type)
        _head = next((t for t in _tk if t not in _HEAD_ARTICLES), "")
        if _head:
            domain_heads.setdefault(_dom, set()).add(_head)
            domain_head_rows.setdefault(_dom, Counter())[_head] += 1
            domain_rows[_dom] += 1
    if not domain_names:
        return None
    family = set()
    for _dom, _heads in domain_heads.items():
        if not _heads:
            continue
        _top, _n = domain_head_rows[_dom].most_common(1)[0]
        # the majority head must OWN the label (the same tell the band law
        # uses: the label OPENS with the brand head — dish.com and
        # dishnetwork.com both open with 'dish'), and carry a majority of
        # the domain's rows. 'weknowdish.com' hosting 'Dish ...' rows fails
        # the label test — a reseller front-loads its own words — and is
        # kept un-demoted by its head COUNT, never exempted.
        _label = _dom.split(".")[0]
        if _n * 2 >= domain_rows[_dom] and _label.startswith(_top):
            family.add(_dom)
    return {
        "domain_name_counts": {d: len(s) for d, s in domain_names.items()},
        "domain_head_counts": {d: len(s) for d, s in domain_heads.items()},
        "domain_family_domains": sorted(family),
        "aggregator_min_holders": int(_mcfg_default("aggregator_min_holders")),
    }


def _aggregator_stats(
    records: list[dict[str, Any]], entity_type: str = "company"
) -> dict[str, Any] | None:
    """The band-decider/repair view of the domain law (P2-4): heads + family
    exemption, built with the adjudicator's own name resolver — the demotion
    table must be computed over the labels the laws actually see."""
    return _domain_corpus_stats(records, _ea_name_of, entity_type)


def _resolve_core(
    entity_type: str,
    records: list[dict[str, Any]],
    blocking_keys: list[str] | None,
    matching_rules: dict[str, Any] | None,
    subject: str | None,
    extra_candidate_pairs: list[tuple[str, str]] | None = None,
    relationship_index: dict[str, set[str]] | None = None,
    field_mapping: dict[str, str] | None = None,
    matching_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The CPU-bound heart of resolve_entities_impl: blocking, model fit, and
    scoring — no LLM calls, no clustering. Synchronous and module-level, and
    every argument and return value is plain data (str/list/dict/tuple), so
    it can run either inline or dispatched to a ProcessPoolExecutor worker
    (Part 1.5 B.3) with no other change. ``relationship_index`` (B.5.2) is
    likewise plain data (dict of str -> set[str]) — safe across that same
    process boundary.

    ``subject`` (a plain string) crosses the process boundary rather than
    the closure ``_subject_stripped_normalize`` builds from it — closures
    are not picklable. The closure is rebuilt here, from the same subject,
    with identical behaviour; ``normalise`` never leaves this function.

    Returns a dict rather than a tuple so caller and callee stay in sync by
    name — a tuple position swap is a far easier bug to introduce silently
    than a missing dict key, which fails loudly.
    """
    rules = matching_rules or {}
    blocking_keys = blocking_keys or rules.get("blocking_keys") or None
    auto_match, auto_exclude = _thresholds_for(rules)
    unique_ids = {str(f) for f in (rules.get("unique_id_fields") or []) if f}
    deterministic_fields = _deterministic_id_fields(records, rules.get("deterministic_id_fields"))
    normalise = _subject_stripped_normalize(_subject_tokens(subject))
    # Operator-declared keys only: a hint-named field is judged by the data (P6).
    declared_keys = {str(f) for f in (rules.get("deterministic_id_fields") or []) if f}

    # Part 1.5 B.3: blocking/fit_model/scoring used to be 3 separate async
    # Langfuse spans (C.4); collapsed into this one synchronous function,
    # they can only ever be one span at the call site. Timed here instead,
    # so the phase breakdown is still visible as that span's attributes
    # rather than as separate child-span bars.
    t_blocking_start = time.monotonic()
    blocking_stats: dict[str, int] = {}
    mcfg = matching_config or {}
    block_max = int(mcfg.get("block_max_size", 0) or 0)
    candidate_pairs = _generate_candidate_pairs(
        records,
        blocking_keys,
        stats=blocking_stats,
        extra_pairs=extra_candidate_pairs,
        block_max_size=block_max or None,
    )
    t_fit_start = time.monotonic()

    # F1 (2026-12-02): the run's declared field mapping rides the cache into
    # every projection (see RecordCache); None keeps the English-hint-only
    # projection byte-identical for callers that have no mapping to declare.
    record_cache = RecordCache(field_mapping)
    corpus = _corpus_evidence(
        records, record_cache, [(r1, r2) for _a, _b, r1, r2 in candidate_pairs]
    )
    # FIX-01/FIX-07/P2-4 domain corpus law — the same heads + family-
    # exemption table the repair uses (one builder, no divergence).
    corpus_stats: dict[str, Any] | None = _domain_corpus_stats(records, _ea_name_of)
    if corpus_stats is not None:
        corpus_stats["aggregator_min_holders"] = int(
            mcfg.get("aggregator_min_holders") or _mcfg_default("aggregator_min_holders")
        )
    match_model, fitted_vectors = _fit_match_model(
        records,
        candidate_pairs,
        unique_ids,
        normalise,
        record_cache,
        em_convergence_tol=float(
            mcfg.get("em_convergence_tol") or _mcfg_default("em_convergence_tol")
        ),
    )
    # FIX-15: EM convergence monitor. The fit's 8 iterations are a budget,
    # not proof of convergence: measure one extra E/M step's parameter
    # movement and, if it still churns, say so on the run payload instead of
    # letting a restless fit silently pretend to be a settled one.
    fit_warnings: list[str] = []
    if match_model is not None and getattr(match_model, "em_converged", True) is False:
        fit_warnings.append(
            "EM not converged after 8 iterations (final step still moved model parameters)"
        )
        logger.warning(
            "EM not converged for entity '%s': the fitted match model is still "
            "moving after the 8-iteration budget; scores from it carry that flag.",
            entity_type,
        )
    # F4 (I-10): a fit whose CEILING sits under the run's own auto-exclude
    # bar cannot produce a single band candidate — every pair is excluded by
    # construction, an ER floor of zero (measured in the failing run's own
    # persisted model: a pinned prior plus a single field's real bits still
    # top out far below the bar). Two shapes, split by what the fit still
    # means: a SINGLE-field dead fit has nothing left to weigh for any pair
    # and the FULL weighted rule path scores every below-bar pair (owner fix
    # shape — "fall back to the declared rule/weighted path"; bench-proved
    # the narrow floor rescued only exact strings: not enough for the
    # affiliations truth); a MULTI-field dead fit keeps its RANKING for
    # non-exact pairs (P14's DF-ordering contract rides on it — a measured
    # probe of rescoring all pairs broke two part1 guards), so there the
    # rule path stays a FLOOR over full-agreement pairs only. LOUD either
    # way: warning here, distinct status in the result, listed in the
    # matches-gate payload.
    match_model_status = "fitted" if match_model is not None else "heuristic_only"
    degenerate_fit = match_model is not None and _fit_cannot_reach_bands(match_model, auto_exclude)
    # The I-10 shape names itself: ONE fitted field whose bands are dead has
    # nothing left to weigh for ANY pair (multi-field degenerate fits keep
    # their RANKING over non-exact pairs — the p14 fixture fit is
    # multi-field, and the measured probe of rescoring ALL pairs under it
    # broke two part1 guards, so they keep the narrow floor). ONE more
    # exception: a single field that READS as a name (hint vocabulary, the
    # same match the projection uses) stays on the narrow floor too — the
    # weighted heuristic is IDF-blind and lifts common-token-only names
    # into the review band, which the pinned pre-D1/D5 name contracts
    # (test_c, live_repros xfail ordering) forbid; names stay under the
    # IDF machinery's jurisdiction.
    single_field_fit = (
        match_model is not None
        and bool(match_model.fields)
        and set(match_model.fields) == {next(iter(match_model.fields))}
    )
    name_role_field = (
        match_model is not None
        and bool(match_model.fields)
        and any(
            hint in str(next(iter(match_model.fields))).lower()
            for hint in _CANONICAL_FIELD_HINTS["name"]
        )
    )
    if degenerate_fit and match_model is not None:
        rule_path_replaces_bands = single_field_fit and not name_role_field
        match_model_status = (
            "degenerate_fit_rule_path" if rule_path_replaces_bands else "degenerate_fit_rule_floor"
        )
        logger.warning(
            "Fitted match model is band-degenerate: even EXACT agreement on all "
            "of its %s field(s) scores under this run's auto-exclude bar, so no "
            "pair could ever leave exclusion — %s",
            str(len(match_model.fields)),
            "every below-bar pair is scored by the weighted rule path instead "
            "(the full rule/weighted fallback; the model is kept for ranking "
            "and evidence)."
            if rule_path_replaces_bands
            else "the model's ranking is kept, but fully-agreeing pairs are "
            "scored by the weighted rule path instead.",
        )
    else:
        rule_path_replaces_bands = False
    t_scoring_start = time.monotonic()

    scored_pairs: list[tuple[str, str, float]] = []
    borderline: list[tuple[str, str, dict, dict, float]] = []
    # Phase 7.1: per-pair evidence, keyed by the same canonical (id1, id2)
    # order _build_clusters' edge_weight uses. Only built when a
    # probabilistic model actually fit (match_model is not None) — a
    # heuristic-only pair has no field-weight breakdown to give, only the
    # single confidence number it already carries. Plain dicts only (str/
    # float/None), so this stays picklable across the ProcessPoolExecutor
    # boundary like every other value this function returns.
    pair_evidence: dict[tuple[str, str], dict[str, Any]] = {}
    possibly_related: list[list[str]] = []
    adjudication_counts: Counter[str] = Counter()
    pair_adjudications: dict[str, dict[str, str]] = {}
    # Every pair the law said MERGE, uncapped (pair_adjudications is capped by
    # max_adjudication_records for the REPORT; clustering needs the full set).
    law_merge_pairs: set[tuple[str, str]] = set()
    # S3: pairs the LAW affirmatively declined to merge in-band (human /
    # proposal verdicts). The reranker tier may ORDER these but never
    # promote or demote them — a model score does not outvote an owner-law
    # abstention (Techstars P159 is the receipt).
    law_adverse_pairs: set[tuple[str, str]] = set()
    for pair_idx, (id1, id2, rec1, rec2) in enumerate(candidate_pairs):
        precomputed_vector = fitted_vectors[pair_idx] if fitted_vectors is not None else None
        conf = _score_pair(
            rec1,
            rec2,
            match_model,
            unique_ids,
            deterministic_fields,
            normalise,
            record_cache,
            precomputed_vector,
            relationship_index,
            corpus,
            corpus_stats=corpus_stats,
        )
        if (
            degenerate_fit
            and conf < auto_exclude
            and (
                rule_path_replaces_bands
                or (precomputed_vector is not None and _full_agreement_vector(precomputed_vector))
            )
        ):
            # F4 rule floor/path: the weighted heuristic (the same scorer a
            # failed fit falls to, conflict guards included). Under a
            # single-field degenerate fit the rule path REPLACES the dead
            # bands outright (owner fix shape: "fall back to the declared
            # rule/weighted path"); under a multi-field degenerate fit it
            # is only a floor for full-agreement pairs.
            rule_conf = _score_pair(
                rec1,
                rec2,
                None,
                unique_ids,
                deterministic_fields,
                normalise,
                record_cache,
                precomputed_vector,
                relationship_index,
                corpus,
                corpus_stats=corpus_stats,
            )
            # FIX-03: the rule path may RAISE a below-bar pair out of pure
            # exclusion, but a rule fallback never hands out merge certainty
            # FOR FUZZY PAIRS. Full agreement is different evidence: the
            # pinned F4 contract (owner, pre-wave, green) requires exact
            # duplicates to reach the auto band under the rule path — the
            # fit's degeneracy says nothing about byte-identical records.
            # The cap therefore bounds only non-full-agreement rule scores.
            if not (precomputed_vector is not None and _full_agreement_vector(precomputed_vector)):
                rule_conf = min(
                    rule_conf,
                    float(mcfg.get("degenerate_rule_cap") or _mcfg_default("degenerate_rule_cap")),
                )
            conf = rule_conf if rule_path_replaces_bands else max(conf, rule_conf)
        conf = _three_way(
            conf,
            rec1,
            rec2,
            corpus,
            auto_match,
            auto_exclude,
            record_cache,
            _has_conflicting_identity(
                {k: v for k, v in rec1.items() if not k.startswith("_")},
                {k: v for k, v in rec2.items() if not k.startswith("_")},
                unique_ids,
                declared_only=True,
            )
            or (bool(declared_keys) and _deterministic_conflict(rec1, rec2, declared_keys))
            # PRE-D2: two codes that disagree are no weaker than a declared key;
            # a shared price must not lift the pair back to Match.
            or _conflicting_codes(rec1, rec2, record_cache),
            model=match_model,
        )
        # D5 arm C: AFTER _three_way, so its names-agree bump cannot re-lift
        # an addendum pair over the bar.
        conf = _containment_review_cap(
            conf, rec1, rec2, corpus, auto_match, auto_exclude, record_cache
        )
        if conf < auto_exclude and _shares_identifying_value(rec1, rec2, corpus, record_cache):
            possibly_related.append([id1, id2] if id1 < id2 else [id2, id1])
        # FIX-09..11 (the §C law at the band): a review-band pair consults the
        # deterministic decider BEFORE any LLM/scoring second chance. The
        # guard's default is no-merge: 'separate' leaves the pair auto-excluded
        # with the deciding rule recorded on the run payload; 'merge' is only
        # ever issued on a proven true duplicate (equal scope key + equal
        # payload); 'merge_proposal' stays in the review band exactly like
        # today's high band — the decider NEVER silently auto-merges what the
        # scorer was unsure about; 'human' changes nothing.
        adjudication = None
        if auto_exclude <= conf < auto_match:
            try:
                adjudication = decide_pair(entity_type, rec1, rec2, corpus_stats)
            except Exception as exc:  # the decider must never break scoring
                logger.warning("pair adjudication failed (%s); band kept", exc)
                adjudication = None
        if adjudication is not None:
            # String key: state crosses JSON boundaries (checkpoints, gate
            # payloads); a tuple key would not serialize.
            key = f"{id1}|{id2}" if id1 < id2 else f"{id2}|{id1}"
            adjudication_counts[f"{adjudication.decision}:{adjudication.rule}"] += 1
            if len(pair_adjudications) < int(
                mcfg.get("max_adjudication_records") or _mcfg_default("max_adjudication_records")
            ):
                pair_adjudications[key] = {
                    "decision": adjudication.decision,
                    "rule": adjudication.rule,
                    "rationale": adjudication.rationale,
                }
        if conf < auto_exclude:
            # The law precedes the fit below the band too (P2-5 generalizes
            # it, P2-4 needs it): the fit excluded this pair, but a
            # POSITIVE merge verdict — a structural duplicate (R1-duplicate),
            # an equal source scope key, a brand's own second domain — is
            # certainty the model was not trained to see. It is placed at the
            # auto bar with the rule on the record. Everything else
            # (separate / human / proposal) changes nothing: the exclusion
            # stands on the scorer's authority, unrecorded and unrenumbered.
            try:
                verdict = decide_pair(entity_type, rec1, rec2, corpus_stats)
            except Exception as exc:  # the decider must never break scoring
                logger.warning("sub-band adjudication failed (%s); exclusion kept", exc)
                verdict = None
            if verdict is not None and verdict.decision == "merge":
                key = f"{id1}|{id2}" if id1 < id2 else f"{id2}|{id1}"
                adjudication_counts[f"{verdict.decision}:{verdict.rule}"] += 1
                if len(pair_adjudications) < int(
                    mcfg.get("max_adjudication_records")
                    or _mcfg_default("max_adjudication_records")
                ):
                    pair_adjudications[key] = {
                        "decision": verdict.decision,
                        "rule": verdict.rule,
                        "rationale": verdict.rationale,
                    }
                conf = _IDENTITY_WEIGHT  # identity verdict — see the in-band note
                law_merge_pairs.add((id1, id2) if id1 < id2 else (id2, id1))
        if auto_exclude <= conf < auto_match:
            if adjudication is not None and adjudication.decision == "separate":
                # Auto-excluded: it never reaches the LLM, the pending list,
                # or the gate — and the rule that excluded it is on the record.
                scored_pairs.append((id1, id2, min(conf, math.nextafter(auto_exclude, 0))))
            elif adjudication is not None and adjudication.decision == "merge":
                # The law's affirmative merge is IDENTITY, not a score at
                # the bar: it carries the top weight, so meta-blocking's own
                # node-mean prune (which prunes a bar-exact edge beside
                # byte-identical 1.0 siblings) cannot silently undo it. The
                # deciding rule + rationale ride on the pair's adjudication
                # record; the weight only says what the rule already said.
                scored_pairs.append((id1, id2, _IDENTITY_WEIGHT))
                law_merge_pairs.add((id1, id2) if id1 < id2 else (id2, id1))
            else:
                if adjudication is not None:
                    # An affirmative NON-merge law verdict (human/proposal)
                    # in-band: untouchable by the model tier (S3 law).
                    law_adverse_pairs.add((id1, id2) if id1 < id2 else (id2, id1))
                borderline.append((id1, id2, rec1, rec2, conf))
        else:
            scored_pairs.append((id1, id2, conf))
            # F7 memory (I-18): evidence is built only for pairs at/over the
            # auto-match bar — the joinable edges clustering actually joins.
            # The BASE map keyed EVERY scored pair, so the excluded mass
            # (hundreds of thousands of never-joined, never-shown dicts) is
            # what OOMed the box. Review-band pairs carry no field breakdown
            # in the BASE contract either — the judge writes its own record
            # into the sink — and p6's ordering control now pins the boundary
            # as a subset check (its old non-empty line was satisfied pre-F7
            # only by keying zero-score pairs).
            if match_model is not None and precomputed_vector is not None and conf >= auto_match:
                matched, mismatched = _pair_field_evidence(
                    rec1, rec2, precomputed_vector, match_model, record_cache
                )
                ev_key = (id1, id2) if id1 < id2 else (id2, id1)
                pair_evidence[ev_key] = {
                    "a": id1,
                    "b": id2,
                    "confidence": round(conf, 4),
                    "method": "fellegi_sunter",
                    "matched_fields": matched,
                    "mismatched_fields": mismatched,
                }
                if adjudication is not None:
                    # FIX-13: the score's own components ride the record —
                    # which machinery produced it and which floor held it.
                    pair_evidence[ev_key]["adjudication"] = {
                        "decision": adjudication.decision,
                        "rule": adjudication.rule,
                    }
                if match_model is not None:
                    dec = mcfg.get("evidence_decimals") or _mcfg_default("evidence_decimals")
                    pair_evidence[ev_key]["components"] = {
                        "model": round(conf, dec),
                        "floor": round(auto_match, dec),
                    }
        # No periodic yield here (unlike the pre-B.3 inline loop): this
        # function is either dispatched to a worker process with no event
        # loop to yield to, or (below threshold) run inline where its cost
        # is short enough not to need one. The yield's job — not blocking
        # the parent's event loop for minutes — is done by the process
        # boundary itself whenever the pool path is taken.

    t_end = time.monotonic()
    return {
        "auto_match": auto_match,
        "auto_exclude": auto_exclude,
        "candidate_pair_count": len(candidate_pairs),
        "blocking_stats": blocking_stats,
        "scored_pairs": scored_pairs,
        "borderline": borderline,
        "pair_evidence": pair_evidence,
        "model_fitted": match_model is not None,
        # F4: WHY there is (or is not) a model, so the scoring fallback is
        # machine-visible instead of a log line nobody reads.
        "match_model_status": match_model_status,
        # P21g-3: JSON-safe form of what was actually fitted this run, so the
        # node can persist it as er_model ("the bars the last run used",
        # P21b). Plain data (str/float/dict), picklable across the process
        # pool. None when no model was fit — the online scorer then keeps the
        # previously persisted model rather than this run's heuristic.
        "match_model_params": match_model.to_params() if match_model is not None else None,
        "possibly_related": possibly_related,
        # FIX-09..11: what the §C decider said about the review band, so the
        # exclusion is auditable per rule and per pair (detail capped, the
        # counts never are), and FIX-15's fit honesty flag.
        "pair_adjudications": dict(pair_adjudications),
        "law_merge_pairs": set(law_merge_pairs),
        "law_adverse_pairs": set(law_adverse_pairs),
        "adjudication_counts": dict(adjudication_counts),
        "fit_warnings": fit_warnings,
        "blocking_seconds": t_fit_start - t_blocking_start,
        "fit_model_seconds": t_scoring_start - t_fit_start,
        "scoring_seconds": t_end - t_scoring_start,
    }


# Below this many records, a ProcessPoolExecutor's pickling + IPC overhead
# is not reliably recovered by the CPU time it saves — measured live
# (docs/verification/PROCESS_POOL_PROFILE.md): a 1,503-record entity
# (technology, ~20-25s of blocking+scoring) was worth dispatching once
# there was a second entity to run it alongside; the node caller
# additionally requires >=2 qualifying entities before it creates a pool
# at all (see nodes/resolve_entities.py), so a single large entity in an
# otherwise-small run still gets the zero-overhead inline path.
_PROCESS_POOL_MIN_RECORDS = 500


async def resolve_entities_impl(
    entity_type: str,
    records: list[dict[str, Any]],
    blocking_keys: list[str] | None = None,
    llm_config: dict[str, Any] | None = None,
    known_cluster_ids: dict[str, str] | None = None,
    matching_rules: dict[str, Any] | None = None,
    subject: str | None = None,
    process_pool: Any | None = None,
    connector: Any | None = None,
    matching_config: dict[str, Any] | None = None,
    relationship_index: dict[str, set[str]] | None = None,
    llm_semaphore: asyncio.Semaphore | None = None,
    field_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Cluster matching records for an entity type (hybrid heuristic + LLM).

    Parameters
    ----------
    entity_type : str
        The entity type to resolve, e.g. "person".
    records : list[dict]
        List of records from all origins, each with ``_origin_id`` and
        ``_origin_id_row`` (or equivalent identifiers) fields.
    blocking_keys : list[str], optional
        Field names to block on. When omitted, the best name-ish field is
        auto-detected and pairs are only compared within blocks sharing a
        normalized first token of that field.
    llm_config : dict, optional
        LLM configuration. When present (and
        ``entity_resolution_enabled`` is not False), borderline pairs are
        judged by the LLM; when absent, scoring is heuristic-only.
    subject : str, optional
        The scoped merge's subject name (e.g. "Airbus"), when this run is
        restricted to one organisation. Every record then shares the subject
        token in its name field, which would otherwise make term-frequency
        weighting see nothing rare to reward (Phase 3.2) — see
        ``_subject_stripped_normalize``. ``None`` for an ordinary unscoped
        run, which is unaffected by any of this.
    process_pool : ProcessPoolExecutor, optional
        Part 1.5 B.3. When given, blocking/model-fit/scoring — the CPU-bound
        core, ``_resolve_core`` — runs in a worker process instead of
        blocking this coroutine's event loop, for entities with at least
        ``_PROCESS_POOL_MIN_RECORDS`` records (small entities always run
        inline; dispatch overhead would not be recovered). ``None`` (the
        default) always runs inline — every existing caller is unaffected
        unless it opts in. LLM adjudication and clustering always run here,
        in this process, regardless.
    connector : optional
        B.1.3. A live destination connector exposing
        ``execute_sql(sql, params=None)`` (e.g.
        ``PostgreSQLDestinationConnector``). When given, and
        ``matching_config`` enables it, pg_trgm trigram candidate pairs are
        generated and UNIONED with the existing blocking pass. ``None``
        (the default) skips this entirely — every existing caller is
        unaffected unless it opts in.
    matching_config : dict, optional
        ``{"trigram_blocking_enabled": bool, "trigram_blocking_min_records":
        int, "trigram_similarity_threshold": float}`` — the ``matching.*``
        section of ``config.yaml`` (``MatchingConfig``), passed as a plain
        dict the same way ``llm_config`` already is.
    relationship_index : dict, optional
        B.5.2. ``{company_native_id: {related_native_id, ...}}`` from
        ``build_relationship_index`` — built ONCE per entity-resolution
        call by the caller (from the rows of the junctions P4 found
        between company keys, P7) and threaded down as plain data, never
        rebuilt or cached at module scope. Feeds
        ``_compute_heuristic_confidence``'s bounded relational-agreement
        boost. ``None`` (the default) disables the signal entirely —
        every existing caller is unaffected unless it opts in.
    field_mapping : dict, optional
        F1. The run's own declared mapping
        ``{source field: destination column}`` for this entity (its own
        destination table only), from ``state["field_mappings"]``. The
        comparison projection consults it FIRST, so a mapper-declared
        cross-language alignment (``navn`` -> ``name`` <- ``legal_name``,
        measured dead in gleif_norway: zero cross pairs predicted) actually
        flows
        into scoring instead of dying on the English-only hint vocabulary.
        ``None`` (the default) keeps the static projection byte-identical —
        every existing caller is unaffected unless it opts in.

    Returns
    -------
    dict
        {
            "entity_type": str,
            "clusters": [
                {
                    "cluster_id": str,  # UUID
                    "record_ids": [str],
                    "match_confidence": float,  # min confidence in cluster
                    "required_human_review": bool,
                },
                ...
            ],
            "total_records": int,
            "auto_matched": int,
            "auto_excluded": int,
            "llm_scored": int,
        }
    """
    logger.debug(
        "ENTER resolve_entities_impl: entity_type=%s, records_count=%d", entity_type, len(records)
    )

    if not records:
        logger.debug("No records to resolve, returning empty clusters")
        return {
            "entity_type": entity_type,
            "clusters": [],
            "total_records": 0,
            "auto_matched": 0,
            "auto_excluded": 0,
            "llm_scored": 0,
        }

    # If only one record, it's its own cluster
    if len(records) == 1:
        rid = _record_id(records[0])
        logger.debug("Single record, creating singleton cluster: %s", rid)
        return {
            "entity_type": entity_type,
            "clusters": [
                {
                    "cluster_id": _assign_cluster_id(entity_type, [rid], known_cluster_ids),
                    "record_ids": [rid],
                    "match_confidence": 1.0,
                    "required_human_review": False,
                }
            ],
            "total_records": 1,
            "auto_matched": 1,
            "auto_excluded": 0,
            "llm_scored": 0,
        }

    logger.info(
        "Resolving entity type '%s': %d records",
        entity_type,
        len(records),
    )

    # Per-entity rules (Phase O.2). An unconfigured entity keeps exactly the
    # behaviour it had before: auto-detected blocking, hint-derived unique
    # identifiers, and the standard thresholds.
    rules = matching_rules or {}
    # Phase 7.4: an optional per-entity engine override. Splink replaces only
    # scoring+clustering-input (steps 1-3 below); resolve_cache, the LLM
    # borderline pass and _build_clusters are untouched. A clean, pure
    # insertion — the rest of this function is not rewritten. On any Splink
    # failure (untrainable model, no usable blocking rule, exception)
    # resolve_with_splink returns None and execution falls through to the
    # builtin path below exactly as if no engine were configured.
    engine = rules.get("engine", "builtin")
    if engine == "splink":
        from src.mcp_server.tools.splink_matcher import resolve_with_splink

        # P15: the band fields need Splink's scored pairs, which only reach
        # this side through the clustering call -- captured there.
        splink_pairs: list[tuple[str, str, float]] = []

        async def _capture_and_cluster(
            recs: list[dict[str, Any]], pairs: list[tuple[str, str, float]], **kwargs: Any
        ) -> tuple[list[dict[str, Any]], int, int]:
            splink_pairs.extend(pairs)
            return await _build_clusters(recs, pairs, **kwargs)

        splink_res = await resolve_with_splink(
            entity_type,
            records,
            matching_rules=rules,
            known_cluster_ids=known_cluster_ids,
            build_clusters_fn=_capture_and_cluster,
        )
        if splink_res is not None:
            # Splink scores are posterior probabilities: log-odds scale.
            return {**splink_res, **_band_fields(splink_pairs, *_thresholds_for(rules), True)}
    blocking_keys = blocking_keys or rules.get("blocking_keys") or None
    # auto_match/unique_ids here are for the log line below and the cache
    # key only — _resolve_core (Part 1.5 B.3) re-derives its own copies
    # (plus deterministic_fields/normalise, which nothing up here needs)
    # from the same `rules`, deterministically, whether it runs inline or
    # in a worker process.
    auto_match, _ = _thresholds_for(rules)
    unique_ids = {str(f) for f in (rules.get("unique_id_fields") or []) if f}
    if subject:
        logger.info(
            "Entity '%s': scoped merge for subject %r — term frequencies and "
            "discriminating-agreement checks use the subject-stripped "
            "residual, not the raw value.",
            entity_type,
            subject,
        )
    if rules:
        logger.info(
            "Entity '%s' uses saved matching rules: blocking=%s, "
            "unique_ids=%s, strictness=%s (auto_match=%.2f)",
            entity_type,
            blocking_keys or "auto",
            sorted(unique_ids) or "auto",
            rules.get("strictness", "normal"),
            auto_match,
        )

    # Part 1.5 D.7: a load_data failure used to force blocking, scoring and
    # clustering to redo from zero on the next attempt, even when the input
    # records were byte-identical to a run that already resolved them
    # correctly — this is what made the fix-and-retry loop during
    # development cost ~1-1.5h per attempt. Cache key covers everything
    # that can change the decision (records, rules, subject, blocking_keys,
    # whether LLM adjudication was requested); known_cluster_ids is
    # deliberately excluded — see resolve_cache's module docstring for why
    # that is still safe.
    llm_requested = bool(llm_config) and llm_config.get("entity_resolution_enabled", True)
    # Embeddings wave S1/S2: the cache key must carry the identity of every
    # model whose output can shape this result. A run with a model-backed
    # stage ENABLED keys on that stage's pins (model id + dims) — a result
    # produced under one served model must never replay under another. With
    # the knobs off, pins stay None and behavior is the pre-wave hash shape.
    mcfg = matching_config or {}
    model_pins: dict[str, Any] = {}
    if mcfg.get("ann_blocking_enabled"):
        _emb_sec = mcfg.get("embedding_config") or {}
        model_pins["embedding"] = {
            "model": _emb_sec.get("model"),
            "dimensions": _emb_sec.get("dimensions"),
        }
    if mcfg.get("rerank_mode"):
        _rr_sec = mcfg.get("reranker_config") or {}
        model_pins["reranker"] = {
            "model": _rr_sec.get("model"),
            "mode": mcfg.get("rerank_mode"),
        }
    cache_key = resolve_cache.content_hash(
        entity_type,
        records,
        rules,
        subject,
        blocking_keys,
        llm_requested,
        model_pins=model_pins or None,
    )
    cached = resolve_cache.get(cache_key)
    if cached is not None:
        logger.info(
            "Entity '%s': resolve_cache HIT (%d records) — skipping blocking/"
            "scoring/clustering entirely.",
            entity_type,
            len(records),
        )
        return resolve_cache.apply_known_cluster_ids(cached, entity_type, known_cluster_ids)

    # B.1.3: pg_trgm trigram blocking, UNIONED (never replacing) the
    # existing Python blocking pass below. Off by default; only attempted
    # with a live destination connector and enough records to be worth a
    # staging round-trip. A destination read must never be what stops a
    # merge — caught and logged, same ethos as
    # _inject_subject_destination_rows in the orchestrator node.
    extra_candidate_pairs: list[tuple[str, str]] | None = None
    mcfg = matching_config or {}
    if (
        connector is not None
        and mcfg.get("trigram_blocking_enabled")
        and len(records) >= int(mcfg.get("trigram_blocking_min_records", 1000))
    ):
        name_field = _best_name_field(records[0]) if records else None
        if name_field:
            try:
                extra_candidate_pairs = trigram_candidate_pairs(
                    connector,
                    records,
                    name_field,
                    threshold=float(mcfg.get("trigram_similarity_threshold", 0.6)),
                )
                logger.info(
                    "Entity '%s': pg_trgm trigram blocking proposed %d pair(s), "
                    "unioned with the existing blocking pass.",
                    entity_type,
                    len(extra_candidate_pairs),
                )
            except Exception as exc:
                logger.warning(
                    "Entity '%s': pg_trgm trigram blocking skipped (%s); "
                    "falling back to the existing blocking pass alone.",
                    entity_type,
                    exc,
                )

    # Embeddings wave S2: ANN retrieval tier, unioned BESIDE the trigram pass
    # (same doctrine: proposals only, deduped, never a replacement; FS stays
    # the scorer — §2.7/P22 ban embeddings as the primary score). Ships
    # knob-off; when enabled and serving is down the tier fails LOUD into a
    # skip (typed log), exactly the trigram/LLM failure shape — never a
    # degraded-quiet mode, never a different result than the knob-off run
    # for any pair the tier did not propose.
    if mcfg.get("ann_blocking_enabled"):
        ann_n = len(records)
        min_n = int(
            mcfg.get("ann_blocking_min_records") or _mcfg_default("ann_blocking_min_records")
        )
        max_n = int(
            mcfg.get("ann_blocking_max_records") or _mcfg_default("ann_blocking_max_records")
        )
        if ann_n < min_n:
            logger.info(
                "Entity '%s': ANN blocking idle (%d records < configured floor %d).",
                entity_type,
                ann_n,
                min_n,
            )
        elif ann_n > max_n:
            logger.warning(
                "Entity '%s': ANN blocking SKIPPED — %d records exceeds the configured "
                "cost ceiling (%d); the similarity pass would leave the run's memory cage.",
                entity_type,
                ann_n,
                max_n,
            )
        else:
            embedding_section = mcfg.get("embedding_config") or {}
            try:
                from src.llm.embedding_client import EmbeddingClient

                _ann_client = EmbeddingClient(embedding_section)
                try:
                    _ann_pairs = embedding_candidate_pairs(
                        records,
                        client=_ann_client,
                        top_k=int(
                            mcfg.get("ann_blocking_top_k") or _mcfg_default("ann_blocking_top_k")
                        ),
                        similarity=float(
                            mcfg.get("ann_blocking_similarity")
                            or _mcfg_default("ann_blocking_similarity")
                        ),
                        row_chunk=int(
                            mcfg.get("ann_blocking_row_chunk")
                            or _mcfg_default("ann_blocking_row_chunk")
                        ),
                    )
                finally:
                    _ann_client.close()
                extra_candidate_pairs = (extra_candidate_pairs or []) + _ann_pairs
                logger.info(
                    "Entity '%s': ANN embedding blocking proposed %d pair(s) via model "
                    "%r, unioned with the token/trigram sources (proposals only — FS still scores).",
                    entity_type,
                    len(_ann_pairs),
                    embedding_section.get("model"),
                )
            except Exception as exc:
                logger.warning(
                    "Entity '%s': ANN blocking SKIPPED (%s) — the run proceeds on the "
                    "token/trigram candidates alone; a model outage never silently "
                    "changes WHICH laws run, only which pairs they see.",
                    entity_type,
                    exc,
                )

    # P2-4 (round 2): SITE co-membership is a CANDIDATE source, never a
    # merge. Token blocking + WNP pruning is lossy on exactly the pairs the
    # domain laws adjudicate — the Boeing keep-group probe lost 19 of its 36
    # pairs before scoring, because node-mean pruning favours rare-word
    # blocks over the brand block. Bucket records by registrable site and
    # feed every within-group pair as an extra candidate (unioned, deduped,
    # never a replacement); the LAWS then decide pair by pair, demoted
    # included. Directory-size groups are skipped: their members co-block
    # through tokens anyway and their identity is demoted wholesale.
    _site_groups: dict[str, list[str]] = {}
    for _rec in records:
        _dom, _ = registrable_site(_rec)
        if _dom:
            _site_groups.setdefault(_dom, []).append(_record_id(_rec))
    _site_pairs: list[tuple[str, str]] = []
    for _ids in _site_groups.values():
        _uniq = sorted(set(_ids))
        if len(_uniq) < 2 or len(_uniq) > _SITE_CANDIDATE_MAX_GROUP:
            continue
        for _i, _a in enumerate(_uniq):
            _site_pairs.extend((_a, _b) for _b in _uniq[_i + 1 :])
    if _site_pairs:
        extra_candidate_pairs = (extra_candidate_pairs or []) + _site_pairs
        logger.info(
            "Entity '%s': shared-site candidate source added %d pair(s), "
            "unioned with the blocking/trigram sources.",
            entity_type,
            len(_site_pairs),
        )

    # ── Steps 1+2: Blocking + probabilistic scoring ────────────────────
    # Part 1.5 B.3: this used to be inline here, as 3 separate async spans
    # (blocking / fit_model / scoring) yielding every 1,000 pairs so a
    # multi-minute scoring loop didn't stall the event loop other work
    # shares. Extracted into _resolve_core — synchronous, module-level,
    # picklable in and out — so a large entity's CPU-bound cost can be
    # dispatched to a worker process instead: real parallelism across
    # entity types (this was pure-Python GIL-bound work; asyncio.gather
    # alone, as Part 1.5 B.1 used for map_fields, achieves nothing here).
    # A small entity still runs it inline, in this coroutine, exactly as
    # before (dispatch overhead would not be recovered) — same function
    # either way, so behaviour cannot diverge between the two paths.
    clustering_stats: dict[str, Any] = {}
    dispatched_to_pool = process_pool is not None and len(records) >= _PROCESS_POOL_MIN_RECORDS
    async with span(
        f"resolve.{entity_type}.match",
        records=len(records),
        dispatched=("process_pool" if dispatched_to_pool else "inline"),
    ) as obs:
        if dispatched_to_pool:
            loop = asyncio.get_running_loop()
            core = await loop.run_in_executor(
                process_pool,
                _resolve_core,
                entity_type,
                records,
                blocking_keys,
                rules,
                subject,
                extra_candidate_pairs,
                relationship_index,
                field_mapping,
                mcfg,
            )
        else:
            core = _resolve_core(
                entity_type,
                records,
                blocking_keys,
                rules,
                subject,
                extra_candidate_pairs,
                relationship_index,
                field_mapping,
                matching_config=mcfg,
            )
        obs.update(
            output={
                "blocking_stats": core["blocking_stats"],
                "candidate_pairs": core["candidate_pair_count"],
                "scored": len(core["scored_pairs"]),
                "borderline": len(core["borderline"]),
                "blocking_seconds": core["blocking_seconds"],
                "fit_model_seconds": core["fit_model_seconds"],
                "scoring_seconds": core["scoring_seconds"],
            }
        )
    auto_match, auto_exclude = core["auto_match"], core["auto_exclude"]
    blocking_stats = core["blocking_stats"]
    scored_pairs: list[tuple[str, str, float]] = list(core["scored_pairs"])
    borderline: list[tuple[str, str, dict, dict, float]] = list(core["borderline"])
    # Phase 7.1: per-pair evidence keyed by canonical (id1, id2) order,
    # covering every fellegi_sunter-scored pair so far. The LLM path below
    # adds its own entries (and can overwrite a pair that started borderline
    # once the LLM's judgment replaces the heuristic score) into this same
    # dict before it reaches _build_clusters.
    pair_evidence: dict[tuple[str, str], dict[str, Any]] = dict(core.get("pair_evidence") or {})
    logger.info(
        "Generated %d candidate pairs for entity '%s' (blocked from %d possible); "
        "scored=%d borderline=%d (dispatched=%s)",
        core["candidate_pair_count"],
        entity_type,
        len(records) * (len(records) - 1) // 2,
        len(scored_pairs),
        len(borderline),
        "process_pool" if dispatched_to_pool else "inline",
    )

    # ── Step 2.5: reranker Tier-1 pass in front of the LLM (embeddings
    # wave S3). Off by default (rerank_mode ""); the tier REFUSES to decide
    # without a gate-measured threshold and skips loudly on endpoint
    # failure — the band then keeps its heuristic P8 ordering below.
    rerank_sorted = False
    if borderline and mcfg.get("rerank_mode"):
        rr = await _prefilter_band_with_reranker(
            entity_type,
            borderline,
            mcfg,
            pair_evidence,
            auto_match=auto_match,
            auto_exclude=auto_exclude,
            law_adverse=frozenset(core.get("law_adverse_pairs") or ()),
        )
        if rr is not None:
            borderline, rr_promoted, rr_demoted = rr
            scored_pairs.extend(rr_promoted)
            scored_pairs.extend(rr_demoted)
            rerank_sorted = True

    # ── Step 3: LLM judgment for the borderline band ──────────────────
    llm_scored = 0
    llm_enabled = bool(llm_config) and llm_config.get("entity_resolution_enabled", True)
    if borderline and llm_enabled:
        if len(borderline) > _MAX_LLM_PAIRS:
            if not rerank_sorted:
                # P8: judge the most uncertain pairs -- nearest the middle of the
                # band this run committed -- not the nearly-decided ones next to
                # auto-match; the rest keep their heuristic score (still review).
                # When the rerank tier ran (S3.a) its model-score ordering
                # subsumes this heuristic — the band is NOT re-sorted.
                middle = _band_middle(auto_match, auto_exclude)
                borderline.sort(key=lambda p: (abs(p[4] - middle), p[0], p[1]))
            overflow = borderline[_MAX_LLM_PAIRS:]
            borderline = borderline[:_MAX_LLM_PAIRS]
            logger.warning(
                "%d borderline pairs for entity '%s' exceed the LLM budget "
                "(%d); keeping heuristic scores for the %d pairs farthest "
                "from the band's middle",
                len(borderline) + len(overflow),
                entity_type,
                _MAX_LLM_PAIRS,
                len(overflow),
            )
            scored_pairs.extend((i1, i2, c) for i1, i2, _r1, _r2, c in overflow)
        logger.info(
            "Sending %d borderline pairs for entity '%s' to LLM judgment",
            len(borderline),
            entity_type,
        )
        llm_results = await _judge_pairs_with_llm(
            entity_type,
            borderline,
            llm_config,
            evidence_sink=pair_evidence,
            auto_match=auto_match,
            semaphore=llm_semaphore,
            veto_floor=mcfg.get("llm_veto_floor"),
            evidence_decimals=mcfg.get("evidence_decimals") or _mcfg_default("evidence_decimals"),
        )
        llm_scored = len(llm_results)
        scored_pairs.extend(llm_results)
    else:
        if borderline and not llm_enabled:
            logger.info(
                "LLM entity resolution disabled; keeping heuristic scores for %d borderline pairs",
                len(borderline),
            )
        scored_pairs.extend((i1, i2, c) for i1, i2, _r1, _r2, c in borderline)

    # ── Step 4: Connected Components (Union-Find) ─────────────────────
    # Pairs the LAW recorded a merge verdict for (uncapped, from the scoring
    # pass) — clustering treats these as settled fact, not prunable similarity.
    law_pairs = frozenset(tuple(p) for p in (core.get("law_merge_pairs") or ()))
    async with span(f"resolve.{entity_type}.clustering", scored_pairs=len(scored_pairs)) as obs:
        clusters, auto_matched, auto_excluded = await _build_clusters(
            records,
            scored_pairs,
            entity_type,
            known_cluster_ids,
            auto_match=auto_match,
            auto_exclude=auto_exclude,
            stats=clustering_stats,
            pair_evidence=pair_evidence,
            min_cohesion=float(mcfg.get("min_cohesion", _MIN_COHESION) or 0),
            law_pairs=law_pairs,
        )
        obs.update(
            output={
                "clusters": len(clusters),
                "auto_matched": auto_matched,
                "auto_excluded": auto_excluded,
                **clustering_stats,
            }
        )
    logger.debug(
        "Built %d clusters: matched=%d, excluded=%d", len(clusters), auto_matched, auto_excluded
    )

    logger.debug(
        "EXIT resolve_entities_impl: clusters=%d, matched=%d, excluded=%d, llm=%d",
        len(clusters),
        auto_matched,
        auto_excluded,
        llm_scored,
    )
    result = {
        "entity_type": entity_type,
        "clusters": clusters,
        "total_records": len(records),
        "auto_matched": auto_matched,
        "auto_excluded": auto_excluded,
        "llm_scored": llm_scored,
        # FIX-09..11: the §C decider's verdicts on the review band (per-pair
        # detail capped, counts complete) + FIX-15's fit honesty flag — the
        # run payload carries them so exclusions are auditable per rule.
        "pair_adjudications": core.get("pair_adjudications") or {},
        "adjudication_counts": core.get("adjudication_counts") or {},
        "fit_warnings": core.get("fit_warnings") or [],
        # Pairs the comparison budget could not reach. A human reviewing the
        # final gate must be able to see "N pairs were never compared" rather
        # than have it hidden in a log line.
        "uncompared_pairs": blocking_stats.get("uncompared_pairs", 0),
        "candidate_pairs": blocking_stats.get("candidate_pairs", 0),
        # P2: pairs excluded by a computed property of the block collection
        # (not by a budget) — the measurable cost of meta-blocking. Each is
        # an UPPER BOUND (D9): a pair lost from one block can survive via
        # another, so these are per-shared-block counts, never exact.
        "block_memberships_filtered": blocking_stats.get("block_memberships_filtered", 0),
        "pairs_lost_by_block_filtering_ub": blocking_stats.get(
            "pairs_lost_by_block_filtering_ub", 0
        ),
        "pairs_pruned_by_purging_ub": blocking_stats.get("pairs_pruned_by_purging_ub", 0),
        "pairs_pruned_by_meta_blocking": blocking_stats.get("pairs_pruned_by_meta_blocking", 0),
        "blocks_purged": blocking_stats.get("blocks_purged", 0),
        # Clustering cost profile (BUG D.1) — largest component, how many
        # exceeded the visibility threshold, and total wall time through
        # _partition_component. Feeds docs/verification/CLUSTERING_PROFILE.md.
        "clustering_seconds": clustering_stats.get("clustering_seconds", 0.0),
        "largest_component_size": clustering_stats.get("largest_component_size", 0),
        "large_components": clustering_stats.get("large_components", 0),
        # Pairs that scored in the uncertain band and were therefore NOT
        # merged. Without surfacing these the human never learns they
        # existed: they form no multi-record cluster, so the matches gate
        # would have nothing to show and would silently auto-skip.
        "pending_merge_candidates": _pending_merge_candidates(
            scored_pairs, auto_match, auto_exclude
        ),
        **_band_fields(scored_pairs, auto_match, auto_exclude, core.get("model_fitted", False)),
        # P21g-3: the model params ride to the node in the result (the node,
        # not this tool, owns destination writes — and it is the one that
        # knows whether this is a dry run, which must not persist a model).
        "match_model_params": core.get("match_model_params"),
        "match_model_status": core.get("match_model_status"),
        # P6: Possibly Related -- typed edges, no human, never a merge.
        "possibly_related": _related_edges(core.get("possibly_related", []), clusters),
    }
    # Part 1.5 D.7: cached cluster_id values are meaningless (they were
    # derived from THIS run's known_cluster_ids) — apply_known_cluster_ids
    # re-derives them from scratch on every read, so caching them verbatim
    # here is harmless, not just convenient.
    resolve_cache.put(cache_key, entity_type, result)
    return result


def _related_edges(pairs: list[list[str]], clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Possibly Related edges (report P6 / §3.7) between records left in different clusters."""
    cluster_of = {r: c.get("cluster_id") for c in clusters for r in c.get("record_ids", [])}
    return [
        {"record_ids": [a, b], "type": "possibly_related"}
        for a, b in sorted({(a, b) for a, b in pairs})
        if cluster_of.get(a) != cluster_of.get(b)
    ]


def _pending_merge_candidates(
    scored_pairs: list[tuple[str, str, float]],
    auto_match: float = _AUTO_MATCH,
    auto_exclude: float = _AUTO_EXCLUDE,
) -> list[dict[str, Any]]:
    """Uncertain pairs the system declined to merge, strongest first."""
    undecided = [
        {"record_ids": [id1, id2], "confidence": round(conf, 3)}
        for id1, id2, conf in scored_pairs
        if auto_exclude <= conf < auto_match
    ]
    undecided.sort(key=lambda p: -p["confidence"])
    return undecided[:_MAX_PENDING_CANDIDATES]


def _band_fields(
    scored_pairs: list[tuple[str, str, float]],
    auto_match: float,
    auto_exclude: float,
    log_odds: bool,
) -> dict[str, Any]:
    """What the matches gate needs to let the operator commit the band (P15).

    ``band_summary``: the thresholds in force, the predicted pair count per
    band at those thresholds, and the distribution of EVERY scored pair --
    on the log2-odds scale when the score is a model posterior (log m/u plus
    the prior: RELAIS's plotted mixture), else on the raw score. Bin count by
    Sturges' rule, edges from the data's own range.
    ``retained_pairs``: every pair at or above the exclude bar, unrounded, so
    a decision or a committed threshold is resolved within the run
    (``rebuild_band_clusters``) without re-scoring.

    ponytail: pairs below the exclude bar are not retained, so a committed
    exclude bar LOWER than the run's needs a retry of the stage; the band's
    width is policy until the score is calibrated (report P15 Ceiling).
    Deferred: Possible Match as a persisted, revocable state with its own
    queue (report section 3.7), trigger Part 3.
    """
    # A NaN score carries no evidence: Exclude, never a crash or a lost pair.
    scores = [0 if math.isnan(conf) else conf for _a, _b, conf in scored_pairs]
    values = scores
    if log_odds:
        finite = [math.log2(p / (1 - p)) for p in scores if 0 < p < 1]
        lo, hi = (min(finite), max(finite)) if finite else (0, 0)
        values = [math.log2(p / (1 - p)) if 0 < p < 1 else (hi if p >= 1 else lo) for p in scores]
    counts: list[int] = []
    edges: list[float] = []
    if values:
        bins = math.ceil(math.log2(len(values))) + 1
        lo, hi = min(values), max(values)
        width = (hi - lo) / bins
        counts = [0] * bins
        for v in values:
            counts[min(int((v - lo) / width), bins - 1) if width else 0] += 1
        edges = [round(lo + i * width, 4) for i in range(bins + 1)]
    return {
        "band_summary": {
            "thresholds": {"auto_match": auto_match, "auto_exclude": auto_exclude},
            "predicted_counts": {
                "match": sum(1 for c in scores if c >= auto_match),
                "possible": sum(1 for c in scores if auto_exclude <= c < auto_match),
                "exclude": sum(1 for c in scores if c < auto_exclude),
            },
            "distribution": {
                "scale": "log2 odds (log m/u + prior)" if log_odds else "match score",
                "bin_edges": edges,
                "counts": counts,
            },
        },
        "retained_pairs": [[a, b, c] for a, b, c in scored_pairs if c >= auto_exclude],
    }


def rebuild_band_clusters(
    entity_type: str,
    clusters: list[dict[str, Any]],
    retained_pairs: list[list[Any]],
    accepted: set[frozenset[str]],
    rejected: set[frozenset[str]],
    auto_match: float,
    records_by_id: dict[str, dict[str, Any]],
    min_cohesion: float = _MIN_COHESION,
) -> list[dict[str, Any]]:
    """Re-derive one entity's clusters after the matches gate (P15).

    Edges are the retained scored pairs; a human-accepted band pair counts as
    certain. Edges at or over the (possibly committed) ``auto_match`` bar are
    joined strongest first, and a join is skipped when it would put a
    rejected pair in one cluster, or would join a cluster a human already
    decided (``reviewed_by_human``: kept, split, or formed by an earlier band
    decision) by anything but an accepted pair -- so a "keep apart" removes
    one link, never the Match links around it, and a split in the same
    feedback stays split. Components no human touched go through the same
    conflict repair and cohesion cut as ``_build_clusters``. A cluster whose
    membership is unchanged is returned as it was; a changed one was formed
    by the operator's decision, so it is not flagged for review again.

    ponytail: a changed cluster's id is derived from its new membership, not
    from a previous run's id (``known_cluster_ids`` are not in gate state).
    """
    edge_weight: dict[tuple[str, str], float] = {}
    for a, b, conf in retained_pairs:
        key = (a, b) if a < b else (b, a)
        edge_weight[key] = max(edge_weight.get(key, float(conf)), float(conf))
    for pair in accepted:
        a, b = sorted(pair)
        edge_weight[(a, b)] = 1  # a human-confirmed pair is certain
    for pair in rejected:
        a, b = sorted(pair)
        edge_weight.pop((a, b), None)

    all_ids = sorted({rid for c in clusters for rid in c.get("record_ids", [])})
    parent = {rid: rid for rid in all_ids}
    members_of = {rid: {rid} for rid in all_ids}
    human: set[str] = set()  # roots of components a human decided

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> str:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            members_of[ra] |= members_of.pop(rb)
            if rb in human:
                human.discard(rb)
                human.add(ra)
        return ra

    for c in clusters:
        ids = [r for r in c.get("record_ids", []) if r in parent]
        if c.get("reviewed_by_human") and ids:
            for r in ids[1:]:
                union(ids[0], r)
            human.add(find(ids[0]))
    kept_apart = [tuple(p) for p in rejected if len(p) == 2]
    for (a, b), weight in sorted(edge_weight.items(), key=lambda e: (-e[1], e[0])):
        if weight < auto_match or a not in parent or b not in parent:
            continue
        ra, rb = find(a), find(b)
        if ra == rb:
            if frozenset((a, b)) in accepted:
                # DEFECT r4 (repaired round-2): an accepted pair whose ends were
                # already joined by a stronger tie must still PIN its component
                # human — leaving the root unmarked let the triangle step below
                # split the component and silently undo the human decision.
                human.add(ra)
            continue
        is_accepted = frozenset((a, b)) in accepted
        if (ra in human or rb in human) and not is_accepted:
            continue
        if any(
            (x in members_of[ra] and y in members_of[rb])
            or (y in members_of[ra] and x in members_of[rb])
            for x, y in kept_apart
        ):
            continue
        root = union(a, b)
        if is_accepted:
            human.add(root)

    old = {frozenset(c.get("record_ids", [])): c for c in clusters}
    # P20: components no human touched are split exactly as _build_clusters does.
    confident = {k: w for k, w in edge_weight.items() if w >= auto_match}
    kept_edges = _wnp_prune(confident)
    corpus = _corpus_evidence(list(records_by_id.values()))
    gate_stats = _aggregator_stats(list(records_by_id.values()), entity_type)
    rebuilt: list[dict[str, Any]] = []
    for root in sorted(members_of):
        members = sorted(members_of[root])
        parts = (
            _split_component(
                members,
                kept_edges,
                confident,
                records_by_id,
                corpus,
                min_cohesion=min(min_cohesion, auto_match),
                entity_type=entity_type,
                corpus_stats=gate_stats,
            )[0]
            if len(members) > 1 and root not in human
            else [members]
        )
        for part in parts:
            part_ids = sorted(part)
            kept = old.get(frozenset(part_ids))
            if kept is not None:
                rebuilt.append(kept)
                continue
            cluster: dict[str, Any] = {
                "cluster_id": _assign_cluster_id(entity_type, part_ids, None),
                "record_ids": part_ids,
                "match_confidence": round(_min_internal_confidence(part_ids, edge_weight), 3),
                "required_human_review": False,
            }
            if len(part_ids) > 1:
                cluster["reviewed_by_human"] = True
            rebuilt.append(cluster)
    return rebuilt


# ── Blocking ─────────────────────────────────────────────────────────


# A bare long hex literal (md5/uuid-style surrogate key) — no organization's
# NAME is written like this, but every source's id column is. Squashed
# spool column names (``investorcompanyid``) hide from the snake/camel id
# vocab, so the VALUE's shape finishes the identifier test.
_HEX_ID_RE = re.compile(r"[0-9a-f]{12,}")


def _is_opaque_identifier(value: str) -> bool:
    return bool(_HEX_ID_RE.fullmatch(value.strip().lower()))


def _best_name_field(rec: dict[str, Any]) -> str | None:
    """The record's own best name-ish string field, by hint rank.

    Per-record (not global) because different origins name the same concept
    differently (pg ``company_name`` vs ch ``org_title``) — a single global
    blocking field would drop every record from the other origin into the
    empty-key fallback block and cross-origin pairs would never be compared.
    """
    best: str | None = None
    best_rank = len(_NAME_FIELD_HINTS)
    for k, v in rec.items():
        if k.startswith("_") or not isinstance(v, str) or not v.strip():
            continue
        # An identifier column is never a name column (FIX-20's id-space law,
        # machine-checked vocab): 'investorcompanyid' contains the hint
        # 'company' as a substring, and picking it made every role-row
        # name-blind to blocking — names became hex ids, pairs never met as
        # candidates, and the decider never ran (P2-3's live half).
        # The vocab test sees snake/camel tails; spool columns arrive
        # SQUASHED lowercase, so the value's own shape finishes the test:
        # a name column never holds a bare long hex literal.
        if _is_id_family_column(k) or _is_opaque_identifier(v):
            continue
        kl = k.lower()
        for i, hint in enumerate(_NAME_FIELD_HINTS):
            if hint in kl:
                if i < best_rank:
                    best_rank, best = i, k
                break
    return best


# Letters and digits of any script ("müller", "株式会社" stay whole tokens).
_WORD_RE = re.compile(r"[^\W_]+")

# D6: the separators that split one alphanumeric CODE into pieces when they
# sit INSIDE it ("DP-29F"); PRE-D2's separator family, seen at token level.
# At least one side of the separator must be a letter: "555-1000" is phone
# formatting, not a code spelling — joining digit-digit runs moves the
# fitted model on phone-bearing corpora (the P14 snapshot catches that).
_INTRA_CODE_SEP = re.compile(r"(?<=[a-z])[-_]|[-_](?=[a-z])")


def _token_keys(rec: dict[str, Any], fields: set[str] | None = None) -> set[str]:
    """Token blocking (P5): every alphanumeric token of every data value.

    Schema-agnostic by construction -- attribute names are never read, so a
    new origin with unfamiliar column names blocks exactly like a known one
    ("one block for every token in the attribute values" [JED]). Engine
    provenance fields (``_``-prefixed) are skipped; ``fields``, when given,
    is the operator's explicit ``blocking_keys`` and limits the values used.
    The blocks this produces are deliberately unselective; purging and
    meta-blocking in ``_generate_candidate_pairs`` are what make it usable.
    ponytail: a typo inside every shared token (Smith/Smyth with nothing else
    in common) no longer co-blocks -- the old phonetic key did; token
    blocking trades that for schema independence (report P5).
    """
    keys: set[str] = set()
    for key, value in rec.items():
        if key.startswith("_") or value is None or (fields and key not in fields):
            continue
        # FIX-04: provenance/metadata columns (timestamps, confidence digits,
        # run ids, checksums) block every record written in the same ETL
        # second together — a giant junk block that drowns identity tokens in
        # IDF and wastes comparisons. Their VALUES carry no identity. The
        # key is read through ``str()`` only: token blocking stays blind to
        # attribute-name methods (P5's pinned name-agnostic contract), and a
        # blanked ``_PROVENANCE_KEY_HINTS`` (test 1c) restores old behavior.
        if any(h in str(key).casefold() for h in PROVENANCE_KEY_HINTS):
            continue
        s = str(value).casefold()
        tokens = _WORD_RE.findall(s)
        keys.update(t for t in tokens if not _UUIDISH_TOKEN_RE.match(t))
        # F1 (2026-12-02): a letter-free ATOMIC value also blocks on its
        # separator-stripped form — "816 121 892" and "816121892" are one
        # registration number written two ways, but share no token (measured:
        # 44/5052 + 2/5102 gleif truth cross pairs die exactly there). Same
        # agreement `_same_value_ignoring_separators` applies at comparison
        # time, lifted one stage earlier; the letter-free gate keeps free text
        # out ("New York Corp" must not co-block with "yorknewcorp"), and
        # joined id tokens are rare, so block IDF keeps them selective.
        if len(tokens) > 1 and not any(c.isalpha() for c in s):
            joined = "".join(tokens)
            if not _UUIDISH_TOKEN_RE.match(joined):
                keys.add(joined)
    return keys


def trigram_candidate_pairs(
    connector: Any,
    records: list[dict[str, Any]],
    name_field: str,
    *,
    staging_table: str = "merge_engine_trigram_staging",
    threshold: float = 0.6,
) -> list[tuple[str, str]]:
    """pg_trgm GIN-indexed candidate-pair blocking (audit §13 #13, B.1.3).

    Stages ``(rec_id, name)`` into a session-scoped TEMP table on the
    destination, GIN-indexes it with ``gin_trgm_ops``, and returns pairs
    whose names are similar under pg_trgm's ``%`` operator — an indexed SQL
    alternative to this module's O(n^2) in-Python blocking pass for large
    entities. The caller UNIONS the result with the existing blocking pairs
    (``_generate_candidate_pairs``'s ``extra_pairs``) — never a
    replacement, so recall on non-Postgres origins can't regress.

    ``connector`` is duck-typed: anything exposing
    ``execute_sql(sql, params=None) -> list[tuple]`` (e.g.
    ``PostgreSQLDestinationConnector``) works, so this is unit-testable
    with a fake connector that just records the SQL it was asked to run. A
    TEMP table is connection-scoped by Postgres itself — no manual
    staging-table CREATE/TRUNCATE/DROP lifecycle to get wrong; the session
    owning ``connector`` cleans it up when it ends.
    """
    rows = [(_record_id(r), r.get(name_field)) for r in records]
    rows = [(rid, name) for rid, name in rows if name]
    if len(rows) < 2:
        return []

    connector.execute_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    connector.execute_sql(
        f"CREATE TEMP TABLE IF NOT EXISTS {staging_table} (rec_id text PRIMARY KEY, name text)"
    )
    connector.execute_sql(f"TRUNCATE {staging_table}")
    placeholders = ", ".join(["(%s, %s)"] * len(rows))
    params = tuple(v for pair in rows for v in pair)
    connector.execute_sql(
        f"INSERT INTO {staging_table} (rec_id, name) VALUES {placeholders}", params
    )
    connector.execute_sql(
        f"CREATE INDEX IF NOT EXISTS idx_{staging_table}_name_trgm "
        f"ON {staging_table} USING gin (name gin_trgm_ops)"
    )
    connector.execute_sql("SELECT set_limit(%s)", (threshold,))
    result = connector.execute_sql(
        f"SELECT a.rec_id AS l, b.rec_id AS r FROM {staging_table} a "
        f"JOIN {staging_table} b ON a.name % b.name AND a.rec_id < b.rec_id"
    )
    return [(str(left), str(right)) for left, right in result]


def _ann_embed_text(rec: dict[str, Any]) -> str:
    """Deterministic embed text for one record: the best name-ish field when
    present, else all scalar fields joined in sorted field order. Internal
    (``_origin*``) keys are excluded — provenance is not semantics."""
    name_field = _best_name_field(rec)
    if name_field and rec.get(name_field):
        return str(rec[name_field])
    parts = [
        f"{k}={rec[k]}"
        for k in sorted(rec)
        if not str(k).startswith("_") and isinstance(rec[k], (str, int, float, bool))
    ]
    return " ".join(parts)


def embedding_candidate_pairs(
    records: list[dict[str, Any]],
    *,
    client: Any,
    top_k: int,
    similarity: float,
    row_chunk: int | None = None,
) -> list[tuple[str, str]]:
    """ANN cosine top-k candidate pairs over per-record embedding text (S2).

    Retrieval ONLY: like ``trigram_candidate_pairs``, the caller unions the
    result into ``_generate_candidate_pairs``'s ``extra_pairs`` — never a
    replacement, and FS stays the scorer (§2.7; embeddings-as-primary-scorer
    is banned by the P22 evidence). Each record embeds once through the
    duckdb vector cache (keyed model+dims+text, S1); misses go out in ONE
    batched client call and are stored back.

    ``client`` is injected (duck-typed: ``embed(texts)``, ``model_name``,
    ``dimensions``) so the tier is unit-testable with a deterministic fake
    endpoint — the real one is a private LAN address (fail-fast law).

    Similarity search uses numpy when importable (the perf extra); without it
    the tier raises and the caller LOUDLY skips — a missing perf dependency
    must never be paid for in pure-Python O(n²·d) inside a merge run.
    """
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover — perf extra present in dev
        raise RuntimeError(
            "ann blocking needs the numpy perf extra (install it; pure-Python "
            "cosine over 2560-dim vectors is not an option inside a run)"
        ) from exc

    rows = [(_record_id(r), _ann_embed_text(r)) for r in records]
    rows = [(rid, text) for rid, text in rows if text]
    if len(rows) < 2:
        return []
    model_id = str(getattr(client, "model_name", "") or "")
    dims = int(getattr(client, "dimensions", 0) or 0)
    if not model_id or dims < 1:
        raise RuntimeError("ann blocking: embedding client exposes no model/dims pin")

    unique_texts = list(dict.fromkeys(text for _, text in rows))
    cached = embedding_cache.get_many(unique_texts, model_id, dims)
    misses = [t for t in unique_texts if t not in cached]
    if misses:
        fresh = client.embed(misses)
        if len(fresh) != len(misses):
            raise RuntimeError(
                f"ann blocking: embed returned {len(fresh)} vectors for {len(misses)} texts"
            )
        embedding_cache.put_many(dict(zip(misses, fresh, strict=True)), model_id, dims)
        cached.update(dict(zip(misses, fresh, strict=True)))

    matrix = np.asarray([cached[text] for _, text in rows], dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0  # a zero vector can only ever sit below any sane cut
    matrix = matrix / norms

    pairs: set[tuple[str, str]] = set()
    n = len(rows)
    effective_k = min(int(top_k), n - 1)
    # Row-chunked slabs: never materialise the full N x N matrix (the run's
    # memory cage, not a precision choice). Chunk size is a config knob (p8
    # law: no new module-level numerics in this file).
    chunk = max(1, min(n, int(row_chunk or _mcfg_default("ann_blocking_row_chunk"))))
    for start in range(0, n, chunk):
        slab = matrix[start : start + chunk] @ matrix.T
        for local, gi in enumerate(range(start, min(start + chunk, n))):
            slab[local, gi] = float("-inf")  # self
            if effective_k < 1:
                continue
            top = np.argpartition(-slab[local], effective_k - 1)[:effective_k]
            top = top[slab[local][top] >= float(similarity)]
            for j in top:
                a, b = rows[gi][0], rows[int(j)][0]
                pairs.add((a, b) if a <= b else (b, a))
    return sorted(pairs)


def _generate_candidate_pairs(
    records: list[dict[str, Any]],
    blocking_keys: list[str] | None = None,
    stats: dict[str, int] | None = None,
    extra_pairs: list[tuple[str, str]] | None = None,
    block_max_size: int | None = None,
) -> list[tuple[str, str, dict, dict]]:
    """Generate candidate record pairs: block building, block cleaning, comparison cleaning.

    P2 (TECHNICAL_REPORT_2026-09-26.md): a pair is excluded only because a
    property computed from the block collection says so, never because a
    counter ran out.

    1. **Block building** — token blocking (P5): every token of every data
       value is a key, attribute names never read (``_token_keys``); records with
       no usable key share a fallback block, so missing data never silently
       excludes a record. Blocks with an identical member set (one block
       reached under two keys) are kept once.
    2. **Block filtering** — each record keeps only the blocks whose token IDF
       is at least the mean IDF of its own tokens (geometric mean of sizes;
       chosen over the arithmetic mean by measurement — the arithmetic mean
       let a 10k company corpus exceed the guard); a block links two records
       when either keeps it.
       **Block purging** — largest blocks first, a block is purged while it
       holds more comparisons than every other surviving block together, or its token
       is held by most records (IDF < 1 bit), *and* each of its members still
       sits in another surviving block. Nothing to tune.
       Both work per record, not per pair: a true pair whose ONLY shared
       block is dropped is lost (pinned by a test; counted in the stats).
    3. **Meta-blocking (WNP, ARCS weights, node-centric)** — each candidate
       edge weighs ``sum(1 / comparisons(b))`` over the blocks it shares; an
       edge survives when it reaches the mean weight of at least one
       endpoint's edges. Memory holds one neighbourhood at a time.

    CEP/CNP (the report's other comparison-cleaning options) are not used:
    WNP is one of the listed alternatives and already prunes per record
    against a local mean.

    ponytail: meta-blocking is lossy by design — a recall/cost trade, measured
    here as counts (``block_memberships_filtered`` — memberships, not pairs;
    ``pairs_lost_by_block_filtering_ub`` and ``pairs_pruned_by_purging_ub`` —
    upper bounds, a pair counted once per shared block;
    ``pairs_pruned_by_meta_blocking``); pair completeness needs ground truth
    and is computed by the eval harness, never guessed here (P19). A name in a
    script without spaces (CJK) is one token, so a one-character variant does
    not co-block (upgrade: character n-gram keys). Deferred alternative:
    progressive (pay-as-you-go) resolution, if a run is ever time-boxed
    rather than quality-boxed.

    ``_MAX_CANDIDATE_PAIRS`` is an out-of-memory guard only: when more pairs
    than that survive meta-blocking, the call RAISES
    ``CandidatePairBudgetExceeded`` instead of truncating.

    ``extra_pairs`` (B.1.3): additional ``(record_id, record_id)`` pairs from
    an external source (e.g. ``trigram_candidate_pairs``) — unioned into the
    result after pruning, deduped, never a replacement. A pair naming an id
    not present in ``records`` is silently ignored.

    ``stats``, when given, is filled with this call's blocking outcome. It
    belongs to the caller: these counts used to live in a module-level dict,
    so two concurrent entity resolutions each reported the other's numbers
    (Phase 0 Sec 0.8). ``uncompared_pairs`` stays for the run report: it is 0
    while no cap is active (no pair is dropped by a budget any more), and
    when the FIX-05 block cap is enabled and discards members it carries the
    honest upper bound of discarded pairs (P2-1: truth or gone).
    """
    if stats is None:
        stats = {}
    explicit = {f for f in (blocking_keys or []) if f}

    # 1. Block building — one entry per record id, so a record reached twice
    # (same id) never pairs with itself.
    records_by_id: dict[str, dict[str, Any]] = {}
    raw_blocks: dict[str, set[str]] = {}
    for rec in records:
        rid = _record_id(rec)
        records_by_id.setdefault(rid, rec)
        # No usable key at all — a shared fallback block.
        for key in _token_keys(rec, explicit) or {"__nokey__"}:
            raw_blocks.setdefault(key, set()).add(rid)

    # The same member set under two keys (e.g. ``tok:`` and ``snd:`` both
    # holding every record) is one block: counting it twice inflated both the
    # weights and the old overflow estimate (5.6x on the Phase 0 fixture).
    by_members: dict[frozenset[str], str] = {}
    for key in sorted(raw_blocks):
        member_set = frozenset(raw_blocks[key])
        if len(member_set) >= 2:
            by_members.setdefault(member_set, key)
    blocks = [(key, sorted(member_set)) for member_set, key in by_members.items()]

    # FIX-05 (configurable, ``matching.block_max_size``): a block is a
    # neighbourhood, not a merge list — an oversized one is where the O(n^2)
    # comparison blowup starts. P2-1 law (round 2): the trim is
    # SIMILARITY-FIRST. Two block members whose normalized name AND
    # registrable site agree (exact or presentation-variant duplicates) form a
    # duplicate group; NO member of such a group is ever evicted — the cap
    # eats singleton members first, and a block made only of duplicate groups
    # may stay over cap (recall law beats cost law: over-splitting the
    # engine's own byte-identical duplicates is the failure this exists to
    # prevent; replay clause (f) measured 1.4% recall under the old
    # position-slice trim). What the cap loses is COUNTED, never silently.
    cap_pairs_lost = 0
    if block_max_size and block_max_size >= 2:

        def _dup_sig(rid_: str) -> tuple[str, str]:
            rec_ = records_by_id.get(rid_) or {}
            nm = re.sub(r"[^a-z0-9]+", "", _ea_name_of(rec_).casefold())
            return nm, registrable_site(rec_)[0]

        trimmed_members = 0
        capped_blocks: list[tuple[str, list[str]]] = []
        for key, members in blocks:
            if len(members) > block_max_size:
                sig_groups: dict[tuple[str, str], list[str]] = {}
                for rid_ in members:
                    sig = _dup_sig(rid_)
                    if sig != ("", ""):  # unresolvable signature proves nothing
                        sig_groups.setdefault(sig, []).append(rid_)
                keep = {rid_ for group in sig_groups.values() if len(group) >= 2 for rid_ in group}
                rest = [rid_ for rid_ in members if rid_ not in keep]
                keep.update(rest[: max(block_max_size - len(keep), 0)])
                before = len(members)
                after = len(keep)
                trimmed_members += before - after
                cap_pairs_lost += math.comb(before, 2) - math.comb(after, 2)
                members = sorted(keep)
            capped_blocks.append((key, members))
        blocks = capped_blocks
        if trimmed_members:
            stats["block_members_trimmed"] = trimmed_members
            # honest by construction: C(before,2)-C(after,2) per capped block
            # is an UPPER bound on distinct pairs lost (a pair may survive
            # through another block), same units discipline as the sibling
            # filter counts (D9).
            stats["pairs_pruned_by_block_cap_ub"] = cap_pairs_lost
            logger.info(
                "Blocking: capped oversized blocks at %d members (%d member(s) "
                "trimmed, duplicate groups preserved; <=%d pairs lost, counted "
                "in pairs_pruned_by_block_cap_ub).",
                block_max_size,
                trimmed_members,
                cap_pairs_lost,
            )

    # 2a. Block filtering, local mean: each record keeps only the blocks whose
    # token IDF log2(N/|b|) is at least the mean IDF of its own tokens, i.e.
    # blocks no larger than the GEOMETRIC mean of its block sizes. A record's
    # largest blocks are its least informative tokens ("com", "street"); its
    # smallest carry the identity. The literature's fixed ratio r is replaced
    # by each record's own mean (the WNP idea one stage earlier), so nothing
    # is tuned. The arithmetic mean was measured too lenient: a 10k-record
    # company corpus still exceeded the out-of-memory guard.
    sizes_of: dict[str, list[int]] = {}
    for _key, members in blocks:
        for rid in members:
            sizes_of.setdefault(rid, []).append(len(members))
    # Compared as count * log|b| <= sum(log sizes), never via exp(): a record
    # whose blocks all tie must keep them all, and exp(log(800)) < 800.
    log_sum = {rid: (math.fsum(map(math.log, v)), len(v)) for rid, v in sizes_of.items()}

    def _keeps(rid: str, size: int) -> bool:
        total, count = log_sum[rid]
        return count * math.log(size) <= total

    # A block links two records when EITHER of them keeps it (the union rule
    # WNP also uses): filtering per record alone dropped a typo'd pair whose
    # one side kept the first-name block and the other only its rarer
    # surname block. So a block keeps all its members and remembers its
    # keepers; a non-keeper is linked only to the keepers.
    keepers_of: dict[str, frozenset[str]] = {}
    filtered_out = 0
    filter_pairs_lost_ub = 0  # D9: upper bound, see the stats block below

    # Comparisons inside one block: the unordered pairs of its members.
    def _comparisons(members: list[str] | frozenset[str]) -> int:
        return len(members) * (len(members) - 1) // 2

    for key, members in blocks:
        keepers = frozenset(r for r in members if _keeps(r, len(members)))
        filtered_out += len(members) - len(keepers)
        # pair-count before minus pair-count after — cheap because the sizes
        # are already in hand; no enumeration of the pair space.
        filter_pairs_lost_ub += _comparisons(members) - _comparisons(keepers)
        keepers_of[key] = keepers
    blocks = [(key, members) for key, members in blocks if keepers_of[key]]

    # 2b. Block purging.
    blocks.sort(key=lambda kb: (-_comparisons(kb[1]), kb[0]))
    # Coverage counts only the blocks a record KEEPS: a record merely linked
    # to another block's keepers is not covered by it.
    membership: dict[str, int] = {}
    for key, _members in blocks:
        for rid in keepers_of[key]:
            membership[rid] = membership.get(rid, 0) + 1
    surviving_total = sum(_comparisons(m) for _k, m in blocks)
    purged: set[str] = set()
    purged_comparisons = 0
    population = len(records_by_id)
    for key, members in blocks:
        size = _comparisons(members)
        # Purge when the block holds more comparisons than every other
        # surviving block together, or when its token is held by most records
        # (IDF log2(N/df) < 1 bit: it cannot tell a record from the majority).
        # Blocks arrive largest first, so once neither holds, none will.
        if 2 * size <= surviving_total and 2 * len(members) <= population:
            break
        if all(membership[rid] > 1 for rid in keepers_of[key]):
            purged.add(key)
            purged_comparisons += size
            surviving_total -= size
            for rid in keepers_of[key]:
                membership[rid] -= 1
    kept = sorted(
        ((key, members) for key, members in blocks if key not in purged),
        key=lambda kb: (len(kb[1]), kb[0]),
    )
    if purged:
        logger.info(
            "Blocking: purged %d dominant block(s) (%d comparisons); every member "
            "remains in another block.",
            len(purged),
            purged_comparisons,
        )

    # 3. Meta-blocking: ARCS edge weights, then WNP against each node's mean,
    # node-centric (JedAI style): a record's neighbour weights are built from
    # its own blocks, used and dropped, so memory holds one neighbourhood at a
    # time and only the RETAINED pairs -- never every candidate edge. Pass 1
    # learns each node's mean edge weight, pass 2 emits the edges that reach
    # it at either end. The out-of-memory guard counts retained pairs.
    inverse = [1.0 / _comparisons(members) for _key, members in kept]
    blocks_of: dict[str, list[int]] = {}
    for index, (_key, members) in enumerate(kept):
        for rid in members:
            blocks_of.setdefault(rid, []).append(index)

    keepers_at = [keepers_of[key] for key, _members in kept]

    def _neighbours(node: str) -> dict[str, float]:
        # Blocks are visited in one global order, so an edge's weight is the
        # same float from both ends; "either end keeps the block" is
        # symmetric too.
        weights: dict[str, float] = {}
        for index in blocks_of[node]:
            w = inverse[index]
            keepers = keepers_at[index]
            for other in kept[index][1] if node in keepers else keepers:
                if other != node:
                    weights[other] = weights.get(other, 0.0) + w
        return weights

    # Per node, the distinct weights and their counts: equal weights then sum
    # as one product, so a node whose edges all tie keeps all of them (a
    # running float sum would drift by an ulp and could prune every edge).
    node_total: dict[str, tuple[float, int]] = {}
    for node in blocks_of:
        counts: dict[float, int] = {}
        for w in _neighbours(node).values():
            counts[w] = counts.get(w, 0) + 1
        node_total[node] = (math.fsum(w * c for w, c in counts.items()), sum(counts.values()))

    def _passes(node: str, w: float) -> bool:
        total, degree = node_total[node]
        return w * degree >= total

    seen_pairs: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str, dict, dict]] = []
    # External (e.g. pg_trgm) pairs first: evidence from outside the block
    # collection, never pruned by it.
    for raw_id1, raw_id2 in extra_pairs or ():
        rec1 = records_by_id.get(raw_id1)
        rec2 = records_by_id.get(raw_id2)
        if raw_id1 == raw_id2 or rec1 is None or rec2 is None:
            continue
        edge = _ordered(raw_id1, raw_id2)
        if edge not in seen_pairs:
            seen_pairs.add(edge)
            pairs.append((raw_id1, raw_id2, rec1, rec2))
    meta_pruned = 0
    for node in sorted(blocks_of):
        for other, w in sorted(_neighbours(node).items()):
            if other < node or (node, other) in seen_pairs:
                continue
            if _passes(node, w) or _passes(other, w):
                pairs.append((node, other, records_by_id[node], records_by_id[other]))
                if len(pairs) > _MAX_CANDIDATE_PAIRS:
                    raise CandidatePairBudgetExceeded(
                        f"Blocking retained more than {_MAX_CANDIDATE_PAIRS} distinct "
                        f"candidate pairs over {len(records)} records. Refusing to "
                        "truncate silently; tighten the blocking keys or raise the guard."
                    )
            else:
                meta_pruned += 1

    stats["uncompared_pairs"] = cap_pairs_lost
    stats["candidate_pairs"] = len(pairs)
    stats["blocks_used"] = len(kept)
    stats["blocks_purged"] = len(purged)
    # D9: every "pairs" count below is an UPPER BOUND on distinct pairs lost
    # (a pair lost from one block may survive through another); pair
    # completeness against ground truth is the eval harness's job (P19).
    # Units stated in the name: memberships, not pairs.
    stats["block_memberships_filtered"] = filtered_out
    # sum C(size,2) before minus C(keepers,2) after, per filtered block —
    # the cheap bound on pairs lost to local-mean block filtering (D9): a
    # pair is counted once per shared block, never enumerated.
    stats["pairs_lost_by_block_filtering_ub"] = filter_pairs_lost_ub
    stats["pairs_pruned_by_purging_ub"] = purged_comparisons
    stats["pairs_pruned_by_meta_blocking"] = meta_pruned
    logger.debug(
        "_generate_candidate_pairs: %d pairs (%d pruned by meta-blocking, %d block "
        "comparisons purged) from %d blocks",
        len(pairs),
        meta_pruned,
        purged_comparisons,
        len(kept),
    )
    return pairs


# ── Heuristic scoring ────────────────────────────────────────────────


# Comparing candidate pairs is dominated by difflib — profiling a 1500-record
# merge put 90% of the scoring time (33s of 37s) inside _string_similarity,
# almost all of it in SequenceMatcher. The values being compared repeat
# constantly, though: pairs are candidates precisely *because* they share
# names, tokens and email locals, so the same two strings get compared over
# and over. Memoising these pure functions changes no result and removes most
# of that work. Bounded so a long-lived process cannot grow without limit.
#
# Keys are order-normalised because the comparisons are symmetric — difflib's
# autojunk heuristic, the one thing that would break that, only engages on
# sequences of 200+ characters, and these are names and emails.
_SIMILARITY_CACHE_SIZE = 500_000


def _ordered(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _token_ratio(t1: str, t2: str) -> float:
    """Symmetric, cached character similarity of two tokens (P14)."""
    return 1.0 if t1 == t2 else _seq_ratio(*_ordered(t1, t2))


@lru_cache(maxsize=_SIMILARITY_CACHE_SIZE)
def _seq_ratio(a: str, b: str) -> float:
    """difflib's sequence ratio, computed once per distinct pair."""
    return difflib.SequenceMatcher(None, a, b).ratio()


@lru_cache(maxsize=_SIMILARITY_CACHE_SIZE)
def _tokenize(s: str) -> tuple[str, ...]:
    """Distinct alphanumeric tokens, in order of first appearance.

    D6: a separator INSIDE an alphanumeric run ("DP-29F") is a spelling
    variant of the same code ("DP29F"), not a word boundary — PRE-D2's
    `_conflicting_codes` already compares names with separators removed, so
    the token level had the inconsistent hole: such a code tokenizes to
    fragments that neither the prefix rule nor the typo rule can bridge
    across a length gap. The measured lift (recall and precision up,
    over-merge flat) is in .handoff/D6.bakeoff.md. The strip set is exactly
    PRE-D2's (`_WORD_RE` removal): a DOT is not stripped — an email is two
    evidence tokens, and joining its sides moves the fitted model (the P14
    snapshot test names that failure mode).
    """
    return tuple(dict.fromkeys(re.findall(r"[a-z0-9]+", _INTRA_CODE_SEP.sub("", s))))


@lru_cache(maxsize=_SIMILARITY_CACHE_SIZE)
def _tokens_match(t1: str, t2: str) -> bool:
    """Fuzzy token equality: exact, abbreviation-prefix, or near-typo."""
    if t1 == t2:
        return True
    # Abbreviation prefixes: corp/corporation, inc/incorporated, ...
    if len(t1) >= 3 and len(t2) >= 3 and (t1.startswith(t2) or t2.startswith(t1)):
        return True
    # Part 1.5 D.5: this is the single hottest call in scoring — the O(t1*t2)
    # token loop in _string_similarity_cached drives ~75% of all _seq_ratio
    # calls (126k of 167k on the technology profile). difflib's ratio is
    # exactly 2*M/T with M <= min(len(t1), len(t2)) and T = len(t1)+len(t2),
    # so when that ceiling is already below the 0.85 bar the answer is
    # provably False and difflib cannot change it. Two tokens of very
    # different length (the common case for unrelated words) are rejected
    # here without ever building a matching-block table. Exact, not an
    # approximation: same result, less work.
    if 2 * min(len(t1), len(t2)) < 0.85 * (len(t1) + len(t2)):
        return False
    return _seq_ratio(*_ordered(t1, t2)) >= 0.85


def _string_similarity(s1: str, s2: str) -> float:
    """Fuzzy token-set Jaccard combined with difflib sequence similarity.

    Tokens match fuzzily (abbreviation prefixes, near-typos), and the
    stronger of the two signals wins: token overlap catches word-order /
    extra-word variants, sequence ratio catches spelling variants. Any
    inflation this causes lands pairs in the borderline band — where the
    LLM or a human reviews them — rather than silently auto-matching.
    """
    if s1 == s2:
        return 1.0
    return _string_similarity_cached(*_ordered(s1, s2))


@lru_cache(maxsize=_SIMILARITY_CACHE_SIZE)
def _string_similarity_cached(s1: str, s2: str) -> float:
    # Part 1.5 D.5: profiling after A.1-A.7 (docs/verification/SCORING_PROFILE.md)
    # found difflib's get_matching_blocks() — not the token loop — is now the
    # dominant cost here (~31s of technology's 68s run). Two fixes, both
    # provably exact (zero output change, not an approximation):
    tokens1 = _tokenize(s1)
    tokens2 = _tokenize(s2)
    jaccard = 0.0
    if tokens1 and tokens2:
        matched = 0
        # (1) `unused.remove(u)` was an O(n) linear scan-and-shift per match,
        # on top of the O(t1*t2) double loop. A boolean "used" array makes
        # marking-as-matched O(1); the match order and result are identical.
        used = [False] * len(tokens2)
        for t in tokens1:
            for idx in range(len(tokens2)):
                if used[idx]:
                    continue
                if _tokens_match(*_ordered(t, tokens2[idx])):
                    matched += 1
                    used[idx] = True
                    break
        denom = len(tokens1) + len(tokens2) - matched
        jaccard = matched / denom if denom else 0.0
    # (2) difflib's ratio() is exactly bounded: ratio = 2*M/T where
    # T = len(a)+len(b) and M <= min(len(a), len(b)) (Ratcliff/Obershelp,
    # difflib's own documented property). When the cheap jaccard score
    # already meets that ceiling, seq can mathematically never exceed it, so
    # max(jaccard, seq) == jaccard exactly — skip the expensive
    # get_matching_blocks() call rather than compute a value that cannot
    # change the result.
    total_len = len(s1) + len(s2)
    if total_len and jaccard >= 2 * min(len(s1), len(s2)) / total_len:
        return jaccard
    # A tighter character-multiset ceiling (difflib's own quick_ratio bound)
    # was tried here and MEASURED SLOWER (19.5s -> 20.5s on the technology
    # profile): building the character counts costs more than the
    # get_matching_blocks calls it avoids at these string lengths. Not kept.
    seq = _seq_ratio(s1, s2)
    return max(jaccard, seq)


def _fit_match_model(
    records: list[dict[str, Any]],
    candidate_pairs: list[tuple[str, str, dict, dict]],
    extra_unique_ids: set[str] | None = None,
    normalise: Any = _normalize,
    record_cache: RecordCache | None = None,
    em_convergence_tol: float | None = None,
) -> tuple[Any, Sequence[dict[str, tuple[str, str | None]]] | None]:
    """Estimate the probabilistic match model for this entity type.

    Unsupervised: term frequencies come from all records, m/u probabilities
    from an EM pass over the candidate pairs. Returns ``(None, None)`` if the
    model can't be built, in which case scoring falls back to the heuristic
    alone.

    ``normalise`` is the value-normalisation function used both to build the
    term-frequency table and to render each pair's comparison vector — they
    must be the SAME function or a frequency lookup silently misses (see
    ``_subject_stripped_normalize`` for the scoped-merge case).

    Returns ``(model, vectors)``: Part 1.5 A.2. ``vectors`` is the same
    per-pair comparison vector list, in ``candidate_pairs`` order, that this
    function builds internally to fit the model. Previously it was built
    here, handed to ``estimate_model``, and discarded — then rebuilt
    identically inside the scoring loop's call to ``_score_pair``. The caller
    now reuses it positionally instead of recomputing.
    """
    if len(candidate_pairs) < _MIN_PAIRS_FOR_MODEL:
        # EM has nothing to learn from a handful of pairs: the priors
        # dominate and a genuine match can score near zero. Measured on a
        # single pair, the model returned 0.002 where the heuristic
        # correctly said 0.82. Below this size the heuristic is simply the
        # better estimator.
        logger.debug(
            "Only %d candidate pair(s) — too few to estimate a match model; "
            "using heuristic scoring.",
            len(candidate_pairs),
        )
        return None, None

    try:
        from src.mcp_server.tools.fellegi_sunter import (
            SAMPLE_PAIRS,
            PackedComparisonVectors,
            build_term_frequencies,
            build_token_document_frequencies,
            estimate_model,
            sample_random_pairs,
        )

        # P14: token document frequencies over the canonical projection, the
        # same field names the comparison vectors carry.
        token_df = build_token_document_frequencies(
            [_cached_projection(r, record_cache)[0] for r in records]
        )
        # F7: the matrix is PACKED as it is built (one transient dict per
        # pair at a time) — at 733k candidate pairs the plain list of dicts
        # OOMed the bench box's 10 G cgroup. The packed store iterates and
        # indexes like the list and reproduces every vector byte-identically
        # (tests/unit/test_f7_packed_vectors_fit.py pins bit-for-bit
        # equality of fitted params and scores), so EM and the scoring
        # loop's positional reuse see exactly what they saw before.
        vectors = PackedComparisonVectors(
            _build_comparison_vector(rec1, rec2, normalise, record_cache, token_df)
            for _id1, _id2, rec1, rec2 in candidate_pairs
        )
        # P13: u from random pairs of the UNBLOCKED cross product (the blocked
        # candidates are look-alikes, so EM's u there is far too high). Sorted
        # by record id so the sample does not depend on extraction order; the
        # seed is fixed so two runs over the same records draw the same pairs.
        population = sorted(records, key=_record_id)
        n = len(population)
        sampled = [
            _build_comparison_vector(
                population[i], population[j], normalise, record_cache, token_df
            )
            for i, j in sample_random_pairs(n, SAMPLE_PAIRS, seed=0)
        ]
        model = estimate_model(
            vectors,
            build_term_frequencies(records, normalise),
            unique_id_fields=_unique_id_fields(records) | (extra_unique_ids or set()),
            sampled_vectors=sampled or None,
            population_pairs=n * (n - 1) // 2 if sampled else None,
        )
        model.token_df = token_df
        # FIX-15: convergence monitor. One extra E/M step's parameter
        # movement is the honest measure of whether the 8-iteration budget
        # settled the fit; ~12% extra fit cost, no behavior change — the
        # verdict rides on the model as ``em_converged`` and reaches the run
        # payload as a fit_warning. Only ``m`` and the prior are compared:
        # ``u`` may legitimately differ from the EM value because the sampled
        # -u pass (P13) pins it afterwards.
        try:
            from src.mcp_server.tools.fellegi_sunter import (
                _LEVELS,
                _PRIOR_M,
                _PRIOR_MATCH_RATE,
                _PRIOR_WEIGHT,
            )

            responsibilities = [model.probability(vec) for vec in vectors]
            match_mass = sum(responsibilities)
            non_match_mass = len(responsibilities) - match_mass
            m_counts: dict[str, dict[str, float]] = {}
            for vec, resp in zip(vectors, responsibilities, strict=True):
                for name, (level, _value) in vec.items():
                    if level == LEVEL_NULL:
                        continue
                    row = m_counts.setdefault(
                        name, {lvl: _PRIOR_M[lvl] * _PRIOR_WEIGHT for lvl in _LEVELS}
                    )
                    row[level] += resp
            moved = 0.0
            for name, fmodel in model.fields.items():
                probe_row: dict[str, float] = m_counts.get(name) or {}
                if not probe_row:
                    continue
                total = sum(probe_row.values()) or 1.0
                for lvl in _LEVELS:
                    moved = max(moved, abs(probe_row[lvl] / total - fmodel.m.get(lvl, 0.0)))
            prior_probe = (match_mass + _PRIOR_MATCH_RATE * _PRIOR_WEIGHT) / (
                match_mass + non_match_mass + _PRIOR_WEIGHT
            )
            moved = max(moved, abs(prior_probe - model.match_prior))
            model.em_converged = moved <= float(
                em_convergence_tol or _mcfg_default("em_convergence_tol")
            )  # pyright: ignore[reportAttributeAccessIssue]
        except Exception:
            model.em_converged = True  # pyright: ignore[reportAttributeAccessIssue]  # monitor failure must never fail a fit
        logger.debug(
            "Match model fitted over %d candidate pairs (match_prior=%.3f)",
            len(vectors),
            model.match_prior,
        )
        return model, vectors
    except Exception as exc:
        logger.warning(
            "Could not fit the probabilistic match model (%s); scoring falls "
            "back to the heuristic.",
            exc,
        )
        return None, None


def _fit_cannot_reach_bands(model: Any, auto_exclude: float) -> bool:
    """True when the fitted model can lift no candidate past the exclusion line.

    The ceiling tested is the model's own: a comparison vector with EXACT
    agreement on every field it knows. If even that scores under the run's
    auto-exclude bar, the fit carries no signal — it cannot rank a single
    candidate, only exclude all of them (measured in the failing run's own
    persisted model: a pinned prior plus a single field tops out far below
    the bar, and every candidate pair was excluded, recall floor zero).
    Pure function of the fitted m/u tables and the run's own
    bar; introduces no threshold of its own.
    """
    try:
        best = model.probability({name: (LEVEL_EXACT, None) for name in model.fields})
    except Exception:
        return False  # cannot evaluate the ceiling; keep the model's judgment
    return bool(best < auto_exclude)


def _full_agreement_vector(vector: dict[str, tuple[str, str | None]]) -> bool:
    """True when the pair agrees EXACTLY on every field carrying evidence
    (missing values aside) and agrees exactly on at least one: nothing left
    to weigh, only identity to state. Under a band-degenerate fit these
    pairs go to the rule path (see F4 in _resolve_core); every other vector
    stays with the model's ranking.
    """
    levels = [level for level, _value in vector.values()]
    return (
        bool(levels)
        and all(level in (LEVEL_EXACT, LEVEL_NULL) for level in levels)
        and any(level == LEVEL_EXACT for level in levels)
    )


def _score_pair(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    model: Any,
    extra_unique_ids: set[str] | None = None,
    deterministic_fields: set[str] | None = None,
    normalise: Any = _normalize,
    record_cache: RecordCache | None = None,
    precomputed_vector: dict[str, tuple[str, str | None]] | None = None,
    relationship_index: dict[str, set[str]] | None = None,
    corpus: CorpusEvidence | None = None,
    corpus_stats: dict[str, Any] | None = None,
) -> float:
    """Confidence that two records are the same entity.

    The probabilistic model decides, but the heuristic guards still apply:
    contradicting unique identifiers and partial-name-only evidence can never
    reach the auto-merge threshold, however the model scores them. A shared
    deterministic identity key (website/domain/ticker/...) settles the pair
    directly, ahead of every other signal, unless it conflicts with a
    contradicting unique identifier — and, since FIX-01, a shared DOMAIN only
    settles it when the names at least weakly agree and the corpus does not
    show the host shared by many distinct holders: a dealer network is not an
    organisation's identity (the c458 megaclusters were exactly domain-only
    1.0s riding over disagreeing names).

    ``record_cache`` (Part 1.5 A.1/A.5) memoizes per-record projections.
    ``precomputed_vector`` (Part 1.5 A.2), when given, is this exact pair's
    comparison vector as already built by ``_fit_match_model`` — reused here
    instead of rebuilt, since it is a pure function of ``(rec1, rec2,
    normalise)`` and both call sites use the same ``normalise``.
    ``relationship_index`` (B.5.2) feeds ``_compute_heuristic_confidence``'s
    bounded relational-agreement boost — see there for the guard.
    """
    fields1 = {k: v for k, v in rec1.items() if not k.startswith("_")}
    fields2 = {k: v for k, v in rec2.items() if not k.startswith("_")}
    # P6: with the corpus in hand, exclusivity is measured (and a generic value
    # conflicts with nothing); an operator-declared unique id still counts.
    suppressed = (
        _conflicting_exclusives(rec1, rec2, corpus, record_cache) if corpus is not None else set()
    )
    conflicting = (
        bool(suppressed)
        or _has_conflicting_identity(
            fields1, fields2, extra_unique_ids, declared_only=corpus is not None
        )
        or (
            bool(deterministic_fields) and _deterministic_conflict(rec1, rec2, deterministic_fields)
        )
    )

    det_field, det_value = ("", "")
    if deterministic_fields and not conflicting:
        det_field, det_value = _deterministic_match_field(rec1, rec2, deterministic_fields)
    det_demoted = False
    if det_field:
        # FIX-01: a deterministic site/domain match is identity ONLY with at
        # least weak name agreement, and never on a host the corpus shows is
        # shared by many distinct holders. A ticker/tax-id-style key keeps
        # its full authority unchanged; the demoted domain pair falls
        # through to the ordinary evidence path capped at the review bar.
        if any(h in det_field.lower() for h in _DOMAIN_FIELD_HINTS):
            names_weak = weak_name_agreement(
                _record_name(rec1, record_cache), _record_name(rec2, record_cache)
            )
            host_shared = is_aggregator_domain(_domain_of(det_value), corpus_stats)
            if not (names_weak and not host_shared):
                det_demoted = True
        if not det_demoted:
            return 1.0
    # PRE-D2: a code mismatch is a name-shape rule, weaker than a shared key.
    conflicting = conflicting or _conflicting_codes(rec1, rec2, record_cache)

    heuristic = _compute_heuristic_confidence(
        rec1, rec2, extra_unique_ids, record_cache, relationship_index, corpus, suppressed
    )
    if conflicting:
        # A disagreeing deterministic field (different domain, different
        # ticker, ...) is proof of non-identity even when the names look
        # alike — never let a same-name auto-merge (_cross_name_similarity)
        # override it.
        heuristic = min(heuristic, 0.93)
    elif det_demoted:
        # FIX-01: the domain said identity, the name/host-frequency evidence
        # disagreed — the claim demotes to review-band authority, not to 1.0.
        heuristic = min(heuristic, _FUZZY_NAME_CAP)
    if model is None:
        return heuristic

    try:
        vector = (
            precomputed_vector
            if precomputed_vector is not None
            else _build_comparison_vector(
                rec1, rec2, normalise, record_cache, getattr(model, "token_df", None)
            )
        )
        # P6: a conflicting exclusive suppresses its own rule, never the pair --
        # the rest of the evidence decides, and the pair stays out of Match below.
        probability = model.probability(
            {f: c for f, c in vector.items() if f not in suppressed} if suppressed else vector
        )
    except Exception:
        return heuristic

    if conflicting or det_demoted:
        return min(probability, 0.93)

    # The heuristic already refuses to auto-merge on a shared partial name;
    # keep that ceiling rather than letting the model override it.
    if (
        heuristic <= 0.93
        and probability >= _AUTO_MATCH
        and _only_partial_name_evidence(rec1, rec2, normalise, record_cache)
    ):
        return 0.93

    # An auto-merge needs agreement on something that actually distinguishes
    # this pair from every other pair. Without this, two records agree on a
    # first name and on a field that is identical across the whole table
    # (Pagila stamps every actor row with the same last_update), and the
    # accumulated weight crosses the threshold on evidence that identifies
    # nobody. Observed live: 25 pairs of different actors merged this way.
    if probability >= _AUTO_MATCH and not _has_discriminating_agreement(
        rec1, rec2, model, normalise, record_cache
    ):
        return 0.93

    return round(probability, 4)


def _has_discriminating_agreement(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    model: Any,
    normalise: Any = _normalize,
    record_cache: RecordCache | None = None,
) -> bool:
    """Do these records agree on anything that actually narrows them down?

    A field qualifies when it is not merely part of a name AND the agreed
    value is not shared by a large share of the record set. Term frequency
    is what tells us the latter: a value held by 30% of rows distinguishes
    nothing, however exactly it matches. In a scoped merge, ``normalise``
    strips the subject token first, so a pair agreeing on the residual name
    ("Airbus SE" vs "Airbus SE") still qualifies while a pair agreeing only
    on the bare subject ("Airbus" vs "Airbus Helicopters") correctly does not.
    """
    fields = getattr(model, "fields", {})

    def rarity(field: str, value: str | None) -> float:
        """How common the agreed value is; 0.0 when unknown (treat as rare)."""
        field_model = fields.get(field)
        if field_model is None or value is None:
            return 0.0
        return field_model.term_frequency.get(value, 0.0)

    name_parts: list[float] = []
    vector = _build_comparison_vector(
        rec1, rec2, normalise, record_cache, getattr(model, "token_df", None)
    )
    for field, (level, value) in vector.items():
        if level not in (LEVEL_EXACT, LEVEL_STRONG):
            continue
        if field.lower() in _PARTIAL_NAME_FIELDS:
            name_parts.append(rarity(field, value))
            continue
        if rarity(field, value) <= _MAX_DISCRIMINATING_FREQUENCY:
            return True

    # No single discriminating field — but agreement on EVERY part of a name
    # is a different proposition from agreement on one part. "Rory" alone
    # identifies 4 people; "Rory Ledner" identifies one. Approximate the
    # combination's frequency as the product of its parts'.
    if len(name_parts) >= 2:
        combined = 1.0
        for freq in name_parts:
            combined *= freq
        return combined <= _MAX_DISCRIMINATING_FREQUENCY

    return False


def _only_partial_name_evidence(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    normalise: Any = _normalize,
    record_cache: RecordCache | None = None,
) -> bool:
    """True when the sole agreement between two records is a partial name."""
    vector = _build_comparison_vector(rec1, rec2, normalise, record_cache)
    agreeing = [f for f, (level, _v) in vector.items() if level in (LEVEL_EXACT, LEVEL_STRONG)]
    if not agreeing:
        return False
    return all(f.lower() in _PARTIAL_NAME_FIELDS for f in agreeing)


def _project_to_canonical(
    rec: dict[str, Any],
    field_mapping: dict[str, str] | None = None,
) -> tuple[dict[str, Any], set[str]]:
    """Project a record onto the canonical comparison schema (BUG B / C0a).

    Maps each raw field to a canonical slot using hint substrings, so that
    ``company_name`` and ``org_title`` both land in the ``name`` slot.
    Surrogate keys (_SURROGATE_KEY_HINTS) are excluded entirely — they are
    origin-local and comparing them cross-origin always produces spurious
    disagreements (BUG B / C0b).

    ``field_mapping`` (F1) is the run's own declared mapping
    {source field -> destination column} for this entity, limited to the
    entity's own destination table. The English hint vocabulary cannot cross
    language boundaries (measured: gleif_norway's ``navn`` and ``legal_name``
    carry the SAME name string into disjoint keys, the pair's comparison
    intersection was ~empty, and the run predicted zero cross-source
    pairs). A field the mapper declared is projected onto its destination
    column FIRST — run knowledge over static hints; fields with no declared
    mapping keep the hint projection byte-identically. A mapped column is an
    inferred alignment (like a hint alias), so it joins ``aliased`` and stays
    under ``_FUZZY_NAME_CAP``.

    Returns ``(projected, aliased)`` — ``aliased`` names the canonical keys
    whose value came from a raw field name that actually differed from the
    canonical name (e.g. ``company_name`` -> ``name``). That distinction
    matters to callers applying a fuzzy-match ceiling: a field already
    literally called ``name`` needs no such caution, but an *inferred*
    alignment does.
    """
    projected: dict[str, Any] = {}
    aliased: set[str] = set()
    for key, value in rec.items():
        if key.startswith("_") or value is None:
            continue
        kl = key.lower()
        declared = field_mapping.get(key) if field_mapping else None
        if declared is not None:
            # The run's declared destination column outranks the hint lookup
            # AND the C0b surrogate suspicion: a column named like an id
            # (gleif's real `reg_authority_entity_id`) that the mapper
            # explicitly maps onto a shared business column is an explicit,
            # gate-reviewed statement that it is NOT an origin-local surrogate.
            # C0b protects against a column nobody has judged; a declared
            # mapping is that judgment.
            # F1c: ROLE-ALIGN the declared key. When the destination column's
            # own name resolves through the hint vocabulary (a column called
            # `label`, or a `given_name` slot), the canonical role is the
            # slot — the guards keyed on roles (name caps, partial-name
            # ceilings) keep their target, exactly as the pre-F1 projection
            # placed these columns. A destination name the vocabulary cannot
            # read keeps the declared key: two origins naming the same
            # destination column must still meet in one comparison slot —
            # that IS the F1 intersection fix. (Measured regression this
            # restores: the re-run's must_not and recall drops, both from
            # the fit's field set renaming under the raw destination name.)
            # First-writer-wins chain: role slot, else declared key, else
            # the raw name — never dropped.
            slot = declared
            role = next(
                (
                    canonical
                    for canonical, hints in _CANONICAL_FIELD_HINTS.items()
                    if any(hint in declared.lower() for hint in hints)
                ),
                None,
            )
            if role is not None and role not in projected:
                slot = role
            if slot not in projected:
                projected[slot] = value
                if kl != slot.lower():
                    aliased.add(slot)
            elif key not in projected:
                # A field seen earlier already claimed the slot — carry this
                # one under its own raw name (never dropped), the same rule
                # the hint path below applies.
                projected[key] = value
            continue
        # Skip origin-local surrogate keys (C0b)
        if any(hint in kl for hint in _SURROGATE_KEY_HINTS):
            continue
        matched_canonical = next(
            (
                canonical
                for canonical, hints in _CANONICAL_FIELD_HINTS.items()
                if any(hint in kl for hint in hints)
            ),
            None,
        )
        if matched_canonical is not None and matched_canonical not in projected:
            # First writer wins — if multiple raw fields map to the same
            # canonical slot, prefer the one whose name matches best.
            # (e.g. ``company_name`` over ``org_title`` for ``name``)
            projected[matched_canonical] = value
            if kl != matched_canonical:
                aliased.add(matched_canonical)
        elif key not in projected:
            # No canonical slot matched, OR one did but a field seen earlier
            # already claimed it — e.g. ``first_name`` and ``last_name``
            # both loosely match the ``name`` hint, and the loser must NOT
            # be silently dropped. Carry it under its own raw name instead,
            # so an unaliased exact-key match (the common case: both origins
            # already spell ``last_name`` the same way) still compares.
            projected[key] = value
    return projected, aliased


# Part 1.5 A.1/A.5: per-record memoization for _project_to_canonical (:1125)
# and _best_name_field. Both are pure functions of ONE record, but were being
# recomputed 4-8x per candidate PAIR across _build_comparison_vector,
# _compute_heuristic_confidence and _cross_name_similarity — up to ~350M
# substring comparisons per entity type on a 250k-pair run to recompute
# values that never change (measured: SCORING_PROFILE.md,
# _project_to_canonical alone was 44% of resolve_entities_impl's wall time).
# Keyed on _record_id(rec) (a stable string), never id(rec) — object identity
# would silently break if a record is ever copied. `None` (the default
# everywhere below) preserves the original recompute-every-call behaviour
# for any direct caller — unit tests included — that doesn't build a cache.
# F1 (2026-12-02): the cache is also where the run's declared field mapping
# lives — every scoring path already threads ``record_cache``, and the
# mapping is constant for one entity's resolution, so attaching it here
# reaches the projection without adding a parameter to a dozen pair functions.
# A dict subclass: every existing memo operation (.get / [key]=) is unchanged,
# and a plain dict passed by an older caller still works (no mapping attr).
class RecordCache(dict[str, "tuple[dict[str, Any], set[str], str | None]"]):
    """Memo of per-record (projection, aliased, name-field) + the run's
    declared {source field -> destination column} for this entity (or None,
    which keeps the static English-hint projection exactly as before)."""

    __slots__ = ("field_mapping",)

    def __init__(self, field_mapping: dict[str, str] | None = None) -> None:
        super().__init__()
        self.field_mapping = field_mapping


def _cached_projection(
    rec: dict[str, Any], record_cache: RecordCache | None
) -> tuple[dict[str, Any], set[str], str | None]:
    """(canonical projection, aliased fields, best name field) for ``rec``.

    Looks up ``record_cache`` when given; computes and memoizes on miss.
    The cache's ``field_mapping`` (F1) projects declared fields onto their
    destination columns. Without a mapping the output is byte-identical to
    calling ``_project_to_canonical`` and ``_best_name_field`` directly —
    this only removes redundant recomputation.
    """
    mapping = getattr(record_cache, "field_mapping", None)
    if record_cache is None:
        proj, aliased = _project_to_canonical(rec, mapping)
        return proj, aliased, _best_name_field(rec)
    key = _record_id(rec)
    cached = record_cache.get(key)
    if cached is not None:
        return cached
    proj, aliased = _project_to_canonical(rec, mapping)
    entry = (proj, aliased, _best_name_field(rec))
    record_cache[key] = entry
    return entry


def _is_domain_field(canonical_key: str) -> bool:
    """True when a canonical field holds a URL/domain value (BUG C / C0c)."""
    return canonical_key == "domain"


# Canonical fields whose fuzzy (non-exact) agreement must stay capped at the
# same ceiling _cross_name_similarity uses, so the projection (C0a) cannot
# let a merely-similar name reach full confidence on its own — that ceiling
# is what keeps "Titan Labs Incorporated" vs "Titan Labs Inc" in the review
# band instead of auto-merging on name similarity alone.
_NAME_LIKE_CANONICAL_FIELDS = frozenset({"name", "legal_name"})
_FUZZY_NAME_CAP = 0.93


def _comparison_level(
    v1: Any,
    v2: Any,
    normalise: Any = _normalize,
    field_name: str = "",
    token_df: tuple[dict[str, int], int] | None = None,
) -> tuple[str, str | None]:
    """Classify how two field values agree, for the probabilistic model.

    Returns (level, normalised_value). The value is carried so an exact
    agreement can be weighted by how rare that value actually is — using
    whichever ``normalise`` function fed the term-frequency table, so the
    two line up (see ``_subject_stripped_normalize`` for the scoped case).

    Type-aware (BUG C / C0c): domain-shaped fields compare on registrable
    domain via ``_domain_of``, so ``https://www.boeing.com/careers`` and
    ``boeing.com`` register as LEVEL_EXACT instead of LEVEL_WEAK.

    ``token_df`` (P14, D-14): this field's ``({token: df}, N)``. When given
    and either value is multi-word text, the level is chosen from the
    IDF-weighted soft token similarity instead of plain string similarity, so a shared
    high-df token cannot make two different names look alike.
    Atomic values (no whitespace, or no letters: emails, phones, ids,
    timestamps) keep the plain path. Tokens compare character by character,
    so a misspelling is not mistaken for a different name.
    ponytail: four levels cannot tell "two rare tokens agree" from "five
    common ones agree" (report D-14 ceiling). Deferred: a continuous
    ``sum(-log2(df/N))`` text weight, once this version is measured.
    """
    if _no_evidence(v1) or _no_evidence(v2):
        return LEVEL_NULL, None

    # C0c: type-aware comparison for domain/URL fields
    if _is_domain_field(field_name):
        d1, d2 = _domain_of(v1), _domain_of(v2)
        if not d1 or not d2:
            return LEVEL_NULL, None
        if d1 != d2:
            return LEVEL_DISAGREE, None
        if not _domain_carries_distinct_identities(v1, v2):
            return LEVEL_EXACT, d1
        # Same domain, distinct non-empty paths: the paths carry the
        # identity, so compare the PATHS — the shared domain prefix must not
        # pad the similarity of two different pages.
        v1, v2 = _url_path_of(v1), _url_path_of(v2)

    n1, n2 = normalise(v1), normalise(v2)
    if not n1 or not n2:
        return LEVEL_NULL, None
    if n1 == n2:
        return LEVEL_EXACT, n1
    if _same_value_ignoring_separators(v1, v2):
        # F1: the same identifier written two ways is a FULL agreement, not a
        # fuzzy near-match (measured on 5052/5052 gleif truth cross pairs).
        return LEVEL_EXACT, n1

    s1, s2 = str(v1).strip().lower(), str(v2).strip().lower()
    if len(s1) < 3 or len(s2) < 3:
        return LEVEL_DISAGREE, None

    sim: float | None = None
    # Text = words: both values carry letters and one has several tokens.
    # A spaced phone or a timestamp is still atomic.
    if (
        token_df is not None
        and (" " in s1 or " " in s2)
        and any(c.isalpha() for c in s1)
        and any(c.isalpha() for c in s2)
    ):
        sim = idf_soft_similarity(
            set(_tokenize(s1)), set(_tokenize(s2)), *token_df, token_sim=_token_ratio
        )
    if sim is None:
        sim = _string_similarity(s1, s2)
    if sim >= 0.90:
        return LEVEL_STRONG, None
    if sim >= 0.70:
        return LEVEL_WEAK, None
    return LEVEL_DISAGREE, None


def _build_comparison_vector(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    normalise: Any = _normalize,
    record_cache: RecordCache | None = None,
    token_df: tuple[dict[str, dict[str, int]], dict[str, int]] | None = None,
) -> dict[str, tuple[str, str | None]]:
    """Per-field comparison outcomes for one candidate pair.

    Projects both records onto the canonical schema first (BUG B / C0a),
    so cross-origin pairs with different raw field names still share a
    comparison intersection. Surrogate keys are excluded (C0b). Each
    field's comparison uses type-aware normalisation (C0c).

    ``record_cache`` (Part 1.5 A.1) memoizes the per-record projection so it
    is computed once, not once per pair — see ``_cached_projection``.
    """
    proj1, _, _ = _cached_projection(rec1, record_cache)
    proj2, _, _ = _cached_projection(rec2, record_cache)
    df, totals = token_df if token_df is not None else ({}, {})
    return {
        field: _comparison_level(
            proj1.get(field),
            proj2.get(field),
            normalise,
            field_name=field,
            token_df=(df[field], totals[field]) if field in df else None,
        )
        for field in set(proj1) & set(proj2)
    }


def _pair_field_evidence(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    vector: dict[str, tuple[str, str | None]],
    model: Any,
    record_cache: RecordCache | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split one pair's comparison vector into matched vs mismatched fields.

    The Splink-style waterfall breakdown Phase 7.1 asks for (issue 7): which
    fields carried a match, not one opaque confidence number. Built entirely
    from ``MatchModel.weight`` (fellegi_sunter.py) — the exact bits-of-evidence
    figure the scorer itself already sums into one probability — so this is
    the SAME number decomposed per field, not a second, possibly-diverging
    calculation. ``model.explain()`` computes something similar but only as
    formatted text with no callers anywhere in the codebase; this returns
    structured dicts instead, for the cluster's ``match_evidence`` and
    eventually the review gate/lineage view (Phase 7.3).

    ``LEVEL_NULL`` fields (at least one side missing the field entirely)
    contribute exactly 0 weight and are dropped — they are not evidence
    either way, just absent data, and would only clutter the breakdown.
    """
    proj1, _, _ = _cached_projection(rec1, record_cache)
    proj2, _, _ = _cached_projection(rec2, record_cache)
    matched: list[dict[str, Any]] = []
    mismatched: list[dict[str, Any]] = []
    for field_name, (level, value) in vector.items():
        if level == LEVEL_NULL:
            continue
        field_model = model.fields.get(field_name)
        if field_model is None:
            continue
        weight = field_model.weight(level, value)
        entry = {
            "field": field_name,
            "a": proj1.get(field_name),
            "b": proj2.get(field_name),
            "level": level,
            "weight": round(weight, 3),
        }
        (matched if weight > 0 else mismatched).append(entry)
    matched.sort(key=lambda e: -e["weight"])
    mismatched.sort(key=lambda e: e["weight"])
    return matched, mismatched


def _unique_id_fields(records: list[dict[str, Any]]) -> set[str]:
    """Fields that uniquely identify an entity (email, tax_id, ...)."""
    found: set[str] = set()
    for rec in records[:50]:
        for key in rec:
            if key.startswith("_"):
                continue
            kl = key.lower()
            if any(hint in kl for hint in _UNIQUE_IDENTITY_HINTS):
                found.add(key)
    return found


def _domain_of(value: Any) -> str:
    """Registrable domain from a URL/website value.

    ``https://www.boeing.com/careers`` and ``boeing.com`` must compare equal,
    or a website field can never serve as a deterministic identity key across
    two origins that stored it differently (a bare domain vs a full URL).
    """
    s = str(value).strip().lower()
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s)
    s = s.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0]
    if s.startswith("www."):
        s = s[4:]
    return s


def _url_path_of(value: Any) -> str:
    """The path part of a URL-shaped value, without leading/trailing slashes
    (``''`` when the value is a bare domain or root): the ``careers`` in
    ``https://www.boeing.com/careers``.
    """
    s = str(value).strip().lower()
    if "://" in s:
        s = s.split("://", 1)[1]
    s = s.split("?", 1)[0].split("#", 1)[0]
    _host, sep, tail = s.partition("/")
    return tail.strip("/") if sep else ""


def _domain_carries_distinct_identities(v1: Any, v2: Any) -> bool:
    """True when two values share a registrable domain yet each carries a
    non-empty path, and the paths differ: the domain is shared infrastructure
    and the PATH is where the identity lives (profile URLs on social
    platforms are the archetype — every profile shares the platform domain).

    A bare/root domain on either side is deliberately NOT a conflict: the
    pinned contract says ``https://www.boeing.com/careers`` and ``boeing.com``
    are one website. Byte-identical values never reach a conflict either —
    the plain equality path scores them EXACT first.
    """
    p1, p2 = _url_path_of(v1), _url_path_of(v2)
    return bool(p1 and p2 and p1 != p2)


def _no_evidence(value: Any) -> bool:
    """Missing is missing: ``None``, and the empty/whitespace-only strings
    feeds use as "no value". Blank-vs-blank agreement is not an identity
    agreement — the same rule the pinned contract applies to ``None``
    ("not evidence either way"), applied to its empty-string spelling.
    """
    return value is None or (isinstance(value, str) and not value.strip())


def _deterministic_id_fields(
    records: list[dict[str, Any]], extra: list[str] | None = None
) -> set[str]:
    """Fields that settle identity directly when they agree (Phase 3.1).

    ``extra`` names operator-declared fields from the entity's saved
    ``matching_rules`` (``deterministic_id_fields``) — a business ref no
    generic hint would recognise, matched exactly rather than by substring.
    """
    found: set[str] = {str(f) for f in (extra or []) if f}
    for rec in records[:50]:
        for key in rec:
            if key.startswith("_"):
                continue
            kl = key.lower()
            if any(hint in kl for hint in _DETERMINISTIC_ID_HINTS):
                found.add(key)
    return found


def _deterministic_values(
    rec1: dict[str, Any], rec2: dict[str, Any], fields: set[str]
) -> list[tuple[str, str]]:
    """Normalised (v1, v2) pairs for every deterministic field both sides carry.

    Website/domain/url/homepage-shaped fields compare on registrable domain;
    everything else (ticker, tax id, registration number) compares on the
    normalised raw value.
    """
    fields1 = {k: v for k, v in rec1.items() if not k.startswith("_")}
    fields2 = {k: v for k, v in rec2.items() if not k.startswith("_")}
    out: list[tuple[str, str]] = []
    for f in fields:
        v1, v2 = fields1.get(f), fields2.get(f)
        if _no_evidence(v1) or _no_evidence(v2):
            continue
        if any(h in f.lower() for h in _DOMAIN_FIELD_HINTS):
            if _domain_carries_distinct_identities(v1, v2) or _bare_path_identity_divergence(
                rec1, rec2, v1, v2
            ):
                # Same domain, distinct non-empty paths: as a deterministic
                # key this field settles nothing (neither match nor conflict)
                # — the paths identify different pages of one host.
                # FIX-12 (§R4 owner ruling): a non-empty path vs a bare host
                # ALSO settles nothing once the names disagree — the path is
                # then carrying the identity (boeing.com/features/... is not
                # "The Boeing Company" on bare boeing.com).
                continue
            n1, n2 = _domain_of(v1), _domain_of(v2)
        else:
            n1, n2 = _normalize(v1), _normalize(v2)
        if n1 and n2:
            out.append((n1, n2))
    return out


def _bare_path_identity_divergence(
    rec1: dict[str, Any], rec2: dict[str, Any], v1: Any, v2: Any
) -> bool:
    """FIX-12 URL-path identity: same registrable domain, one side a real
    path, the other bare — and the names DISAGREE (no shared identity token).
    Then the domain settles nothing: the path is where the identity lives."""
    d1, d2 = _domain_of(v1), _domain_of(v2)
    if not (d1 and d1 == d2):
        return False
    p1, p2 = _url_path_of(v1), _url_path_of(v2)
    if bool(p1) == bool(p2):
        return False  # both bare, or both-pathed (the latter is the existing rule)
    return not weak_name_agreement(_record_name(rec1, None), _record_name(rec2, None))


def _deterministic_match_field(
    rec1: dict[str, Any], rec2: dict[str, Any], fields: set[str]
) -> tuple[str, str]:
    """Which deterministic field settles the match (and its value), or ("", "").

    FIX-01 needs the FIELD, not just the boolean: a domain-only match gets
    the name/host-frequency guard; a ticker/tax-id match keeps full
    authority.
    """
    fields1 = {k: v for k, v in rec1.items() if not k.startswith("_")}
    fields2 = {k: v for k, v in rec2.items() if not k.startswith("_")}
    for f in sorted(fields):
        v1, v2 = fields1.get(f), fields2.get(f)
        if _no_evidence(v1) or _no_evidence(v2):
            continue
        if any(h in f.lower() for h in _DOMAIN_FIELD_HINTS):
            if _domain_carries_distinct_identities(v1, v2) or _bare_path_identity_divergence(
                rec1, rec2, v1, v2
            ):
                continue
            n1, n2 = _domain_of(v1), _domain_of(v2)
        else:
            n1, n2 = _normalize(v1), _normalize(v2)
        if n1 and n1 == n2:
            return f, str(v1)
    return "", ""


def _deterministic_match(rec1: dict[str, Any], rec2: dict[str, Any], fields: set[str]) -> bool:
    """True when both records agree on at least one deterministic id field."""
    return any(n1 == n2 for n1, n2 in _deterministic_values(rec1, rec2, fields))


def _deterministic_conflict(rec1: dict[str, Any], rec2: dict[str, Any], fields: set[str]) -> bool:
    """True when both records carry a deterministic field and it disagrees.

    The reciprocal of ``_deterministic_match``: a declared identity key that
    settles a match when it agrees settles a NON-match just as firmly when it
    disagrees — two different domains means two different organisations,
    however similar their names look.
    """
    return any(n1 != n2 for n1, n2 in _deterministic_values(rec1, rec2, fields))


def _subject_tokens(subject: str | None) -> frozenset[str]:
    """Normalised word tokens of a scoped merge's subject name.

    Empty for an unscoped run, so every scoped-mode code path below is a
    strict no-op when there is no subject — general dedup precision must be
    unaffected by any of this.
    """
    if not subject:
        return frozenset()
    return frozenset(re.findall(r"[a-z0-9]+", subject.lower()))


def _subject_stripped_normalize(subject_tokens: frozenset[str]):
    """A ``_normalize``-compatible function with subject tokens removed.

    In a scoped ("everything about Nova") merge, every record's name field
    contains the subject token, so its term frequency is ~1.0 and it can
    never be treated as discriminating evidence — which is exactly what
    collapsed matching in a scoped run (Airbus 20 -> 20 clusters, 0 merged).
    Stripping the subject before frequency counting lets the RESIDUAL tokens
    ("SE", "SAS", "Helicopters", ...) carry the discriminating weight instead.
    Falls back to the un-stripped value when nothing would remain, so a value
    that is purely the subject name doesn't collapse to an empty key.
    """
    if not subject_tokens:
        return _normalize

    def normalise(value: Any) -> str:
        n = _normalize(value)
        if not n:
            return n
        parts = [p for p in n.split("_") if p not in subject_tokens]
        stripped = "_".join(parts)
        return stripped or n

    return normalise


class RelationshipIndex(dict[str, set[str]]):
    """``id -> related ids``, plus the referenced key column(s) a record's own id
    is read from (P7: the column the junction's FKs point at, found by structure)."""

    key_columns: frozenset[str] = frozenset()


def build_relationship_index(
    relation_records: list[dict[str, Any]] | None,
    columns: tuple[str, str],
    key_column: str | None = None,
) -> RelationshipIndex:
    """RELATER-style relational-matching signal, adopted natively rather
    than from RELATER's own unmaintained code (ADR 0018), B.5.1.

    Maps an entity's own origin-native id -> the set of other ids of the
    same kind it is related to, from the rows of a junction whose two FK
    ``columns`` reference the same key (P7: the junction is found by P4's
    structure test, never by a table or column name). Symmetric: a relation
    asserted from A's side also indexes B as related to A, since a candidate
    pair can be checked in either order. Built once per entity-resolution
    call and threaded down as a parameter (like ``matching_rules``) — never
    module state (``scripts/lint_arch.py``'s no-module-mutable-state rule).
    ``key_column``: the referenced key both FKs point at; a record's id is read
    from that column only (without it no record finds itself in the index).
    """
    left, right = columns
    index = RelationshipIndex()
    if key_column:
        index.key_columns = frozenset({key_column.lower()})
    for row in relation_records or []:
        a = row.get(left)
        b = row.get(right)
        if a is None or b is None:
            continue
        a_key = str(a).strip().lower()
        b_key = str(b).strip().lower()
        if not a_key or not b_key:
            continue
        index.setdefault(a_key, set()).add(b_key)
        index.setdefault(b_key, set()).add(a_key)
    return index


def _company_native_id(rec: dict[str, Any], relationship_index: dict[str, set[str]]) -> set[str]:
    """The record's own ids in the index: its values in the index's referenced key
    column(s), normalized the way ``build_relationship_index`` normalizes its keys.
    A plain index that names no key column finds no record (never a guess from
    whatever value happens to equal an indexed id)."""
    columns: frozenset[str] = getattr(relationship_index, "key_columns", frozenset())
    ids: set[str] = set()
    for key, value in rec.items():
        if value is None or key.lower() not in columns:
            continue
        text = str(value).strip().lower()
        if text in relationship_index:
            ids.add(text)
    return ids


def _shared_neighbors_beyond_common_parent(
    relationship_index: dict[str, set[str]],
    rec1: dict[str, Any],
    rec2: dict[str, Any],
) -> set[str]:
    """The pair's shared asserted-relationship neighbors — guarded
    against the audit's own §00a2 Airbus-blob failure mode (B.5.2).

    Two subsidiaries of the same parent share exactly ONE neighbor (that
    parent) purely because of where they sit in an org chart — that is
    evidence they are SIBLINGS, not evidence they are the SAME entity,
    and boosting on it is exactly what reproduced the Airbus "Defence and
    Space" blob. Requires >= 2 distinct shared neighbors — never just the
    one common parent — before this counts as relational agreement.
    """
    ids1 = _company_native_id(rec1, relationship_index)
    ids2 = _company_native_id(rec2, relationship_index)
    if not ids1 or not ids2:
        return set()
    n1 = set().union(*(relationship_index[i] for i in ids1))
    n2 = set().union(*(relationship_index[i] for i in ids2))
    shared = (n1 & n2) - ids1 - ids2
    if len(shared) < 2:
        return set()
    return shared


def _relational_agreement(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    relationship_index: dict[str, set[str]],
) -> float:
    """Bounded additive confidence boost from shared asserted
    relationships (RELATER-style, B.5.2) — never sole justification for
    an auto-merge (see ``_compute_heuristic_confidence``'s weighted sum,
    the same discipline ``_has_discriminating_agreement`` already uses:
    a boost alone can never reach ``_AUTO_MATCH`` on its own)."""
    shared = _shared_neighbors_beyond_common_parent(relationship_index, rec1, rec2)
    if not shared:
        return 0.0
    return min(0.15 * len(shared), 0.3)


def _compute_heuristic_confidence(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    extra_unique_ids: set[str] | None = None,
    record_cache: RecordCache | None = None,
    relationship_index: dict[str, set[str]] | None = None,
    corpus: CorpusEvidence | None = None,
    suppressed: set[str] | None = None,
) -> float:
    """Compute a match confidence based on field comparison.

    Projects both records onto the canonical schema first (BUG B / C0a),
    so cross-origin pairs with different raw field names still share a
    comparison intersection. Surrogate keys are excluded (C0b). Domain
    fields compare on registrable domain (C0c).

    ``record_cache`` (Part 1.5 A.1) memoizes the per-record projection —
    see ``_cached_projection``.

    ``relationship_index`` (B.5.2, RELATER-style), when given, adds
    ``_relational_agreement``'s bounded additive boost — shared asserted
    relationships to the same third parties, guarded against the
    common-parent trap (``_shared_neighbors_beyond_common_parent``).
    Applied AFTER the identity-conflict cap below, so it can never
    override a contradicting unique identifier.

    Returns confidence between 0.0 and 1.0.
    """
    proj1, aliased1, _ = _cached_projection(rec1, record_cache)
    proj2, aliased2, _ = _cached_projection(rec2, record_cache)
    aliased = aliased1 | aliased2

    common_fields = set(proj1.keys()) & set(proj2.keys())

    score = 0.0
    total = 0

    for field in common_fields:
        v1 = proj1[field]
        v2 = proj2[field]

        if _no_evidence(v1) or _no_evidence(v2):
            continue
        # P6: a suppressed (conflicting exclusive) field and a generic value
        # carry no evidence either way.
        if suppressed and field in suppressed:
            continue
        if corpus is not None and (corpus.generic(field, v1) or corpus.generic(field, v2)):
            continue

        total += 1

        # C0c: type-aware comparison for domain/URL fields
        if _is_domain_field(field):
            d1, d2 = _domain_of(v1), _domain_of(v2)
            if d1 and d2:
                if d1 != d2:
                    continue  # different domains = disagree (adds no score)
                if not _domain_carries_distinct_identities(v1, v2):
                    score += 1
                    continue
                # Shared domain, distinct non-empty paths: the paths carry
                # the identity — compare the paths, not the shared-domain
                # prefix, then fall through to the plain text comparison.
                v1, v2 = _url_path_of(v1), _url_path_of(v2)

        # An *inferred* cross-origin name alignment (e.g. `company_name` and
        # `org_title` both mapped to the `name` slot) is a judgment call,
        # not a verified schema fact — cap it at the same ceiling
        # _cross_name_similarity uses. A field already literally named
        # `name`/`legal_name` on both sides needs no such caution.
        name_needs_cap = field in _NAME_LIKE_CANONICAL_FIELDS and field in aliased

        n1, n2 = _normalize(v1), _normalize(v2)
        if n1 == n2 or _same_value_ignoring_separators(v1, v2):
            score += _FUZZY_NAME_CAP if name_needs_cap else 1.0
        elif isinstance(v1, str) and isinstance(v2, str):
            s1 = str(v1).strip().lower()
            s2 = str(v2).strip().lower()
            if len(s1) > 2 and len(s2) > 2:
                sim = (
                    _text_similarity(
                        s1, s2, corpus.token_df.get(field), corpus.token_n.get(field, 0)
                    )
                    if corpus is not None
                    else _string_similarity(s1, s2)
                )
                if sim > 0.5:
                    if name_needs_cap:
                        sim = min(sim, _FUZZY_NAME_CAP)
                    score += sim

    field_score = score / total if total > 0 else 0.0
    confidence = max(field_score, _cross_name_similarity(rec1, rec2, record_cache, corpus))

    if relationship_index:
        confidence = min(1.0, confidence + _relational_agreement(rec1, rec2, relationship_index))

    # Use original records (not projections) for identity conflict check,
    # since _has_conflicting_identity needs the raw fields.
    fields1 = {k: v for k, v in rec1.items() if not k.startswith("_")}
    fields2 = {k: v for k, v in rec2.items() if not k.startswith("_")}
    if suppressed or _has_conflicting_identity(
        fields1, fields2, extra_unique_ids, declared_only=corpus is not None
    ):
        # Never auto-merge over a contradicting unique id — route it to review.
        return min(confidence, 0.93)
    return confidence


# ── P6: what the record set says about its own values ─────────────────


@dataclass(frozen=True)
class CorpusEvidence:
    """Value sharing measured over one entity's whole record set (report P6, §3.5).

    Built once per run, before any pair is scored, so every label is a
    property of the corpus and record order cannot change it (the report's
    "re-evaluates all prior records").

    ``cut``: the most records one entity contributes when each origin holds
    it once (never fewer than the two records of a pair). A value held by
    more records than that is *generic* when its holders' names also form
    more than ``cut`` groups -- it belongs to several entities ("labels that
    SSN as generic"), so it is neither a conflict nor evidence. Grouping by
    name keeps a within-origin triplicate (one entity, name variants) from
    making its own email generic.
    ``exclusive``: fields measured as exclusive identifiers (class 4), see
    ``_exclusive_fields``. ``token_df``: P14's per-field token document
    frequencies; ``name_token_df`` the same over each record's best name.
    """

    cut: int
    generic_values: dict[str, frozenset[str]]
    exclusive: frozenset[str]  # candidates; see exclusive_against
    agree: dict[str, int]
    disagree: dict[str, int]
    token_df: dict[str, dict[str, int]]
    token_n: dict[str, int]
    name_token_df: dict[str, int]
    name_n: int

    def generic(self, field: str, value: Any) -> bool:
        return _identity_value(field, value) in self.generic_values.get(field, frozenset())

    def exclusive_against(self, field: str, this_pair_disagrees: bool) -> bool:
        """Is ``field`` exclusive (class 4) when judging one pair? Within-entity
        cardinality 1 means no OTHER evident duplicate disagrees on it, so the
        judged pair's own disagreement is left out; a hint-named field with no
        observation at all keeps its hint."""
        if field not in self.exclusive:
            return False
        agree = self.agree.get(field, 0)
        disagree = self.disagree.get(field, 0) - this_pair_disagrees
        if agree + disagree <= 0:
            return any(hint in field.lower() for hint in _UNIQUE_IDENTITY_HINTS)
        return disagree <= 0

    def names(self, n1: str | None, n2: str | None, among: int = 0) -> str:
        """How two names relate: ``same`` (exact or strong, P14's IDF levels),
        ``partial`` (they share a token held by no more than ``cut`` names --
        or, when grouping one value's ``among`` holders, by no more than
        them), else ``different``. A missing name is ``different``."""
        if not n1 or not n2:
            return "different"
        level, _ = _comparison_level(n1, n2, _normalize, "name", (self.name_token_df, self.name_n))
        if level in (LEVEL_EXACT, LEVEL_STRONG):
            return "same"
        shared = set(_tokenize(n1.lower())) & set(_tokenize(n2.lower()))
        if any(self.name_token_df.get(t, 0) <= max(self.cut, among) for t in shared):
            return "partial"
        return "different"


def _identity_value(field: str, value: Any) -> str:
    """The value as identity sees it: a registrable domain for a domain field (a bare
    domain and a full URL are one website), else the normalised value."""
    return (_domain_of(value) or "") if _is_domain_field(field) else _normalize(value)


def _id_core(field: str, value: Any) -> str:
    """The identifier itself: ``_identity_value`` without whitespace and hyphens, so
    "GB 100000", "GB-100000" and "GB100000" are one value (formatting, not identity)."""
    norm = _identity_value(field, value)
    return norm if _is_domain_field(field) else re.sub(r"[\s-]+", "", norm)


def _one_edit_apart(a: str, b: str) -> bool:
    """One insertion, deletion or substitution turns ``a`` into ``b``: a keying slip,
    not a second identifier."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) >= len(b)) :] == b[i + (len(b) >= len(a)) :]


def _identity_view(rec: dict[str, Any], record_cache: RecordCache | None) -> dict[str, Any]:
    """The canonical projection plus any raw field the identity hints name that the
    projection dropped as a surrogate key (``tax_id`` contains ``id``): the fields
    exclusivity and conflicts are measured on."""
    proj, _, _ = _cached_projection(rec, record_cache)
    extra = {
        k: v
        for k, v in rec.items()
        if v is not None
        and k not in proj
        and not k.startswith("_")
        and any(hint in k.lower() for hint in _UNIQUE_IDENTITY_HINTS)
    }
    return {**proj, **extra} if extra else proj


def _record_name(rec: dict[str, Any], record_cache: RecordCache | None) -> str | None:
    _, _, field = _cached_projection(rec, record_cache)
    return str(rec[field]) if field and rec.get(field) is not None else None


def _is_name_field(field: str) -> bool:
    return field in _NAME_LIKE_CANONICAL_FIELDS or field.lower() in _PARTIAL_NAME_FIELDS


def _corpus_evidence(
    records: list[dict[str, Any]],
    record_cache: RecordCache | None = None,
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] | None = None,
) -> CorpusEvidence:
    """Measure the record set once (see ``CorpusEvidence``). ``pairs`` are the
    run's compared pairs: the evident duplicates among them are where a
    field's within-entity cardinality is observed (``_exclusive_fields``)."""
    projections = [_cached_projection(r, record_cache) for r in records]
    views = [_identity_view(r, record_cache) for r in records]
    names = [_record_name(r, record_cache) for r in records]
    holders: dict[str, dict[str, list[int]]] = {}
    text: set[str] = set()  # fields with a value that is not one identifier-shaped token
    for i, view in enumerate(views):
        for field, value in view.items():
            norm = _identity_value(field, value)
            if norm:
                holders.setdefault(field, {}).setdefault(norm, []).append(i)
                raw = str(value).strip()
                if any(ch.isspace() for ch in raw) or _is_quantity_or_date(raw):
                    text.add(field)
    origins = {r.get("_origin_id") for r in records}
    cut = max(len(origins), 2)
    token_df, token_n = build_token_document_frequencies([p for p, _a, _n in projections])
    name_df, name_n = build_token_document_frequencies([{"name": n} for n in names if n])
    probe = CorpusEvidence(
        cut,
        {},
        frozenset(),
        {},
        {},
        token_df,
        token_n,
        name_df.get("name", {}),
        name_n.get("name", 0),
    )

    def several_entities(idx: list[int]) -> bool:
        """More than ``cut`` name groups among the holders; stops as soon as it knows."""
        groups: list[str | None] = []
        for i in idx:
            if names[i] is None or all(
                probe.names(names[i], g, len(idx)) == "different" for g in groups
            ):
                groups.append(names[i])
                if len(groups) > cut:
                    return True
        return False

    generic_values = {
        field: frozenset(
            v for v, idx in by_value.items() if len(idx) > cut and several_entities(idx)
        )
        for field, by_value in holders.items()
    }
    evidence = CorpusEvidence(
        cut,
        generic_values,
        frozenset(),
        {},
        {},
        token_df,
        token_n,
        probe.name_token_df,
        probe.name_n,
    )
    exclusive, agree, disagree = _exclusive_fields(
        holders, text, evidence, pairs or [], record_cache
    )
    return CorpusEvidence(
        cut,
        generic_values,
        exclusive,
        agree,
        disagree,
        token_df,
        token_n,
        probe.name_token_df,
        probe.name_n,
    )


def _is_quantity_or_date(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        pass
    try:
        date.fromisoformat(value.split("T")[0])
        return True
    except ValueError:
        return False


def _exclusive_fields(
    holders: dict[str, dict[str, list[int]]],
    text: set[str],
    corpus: CorpusEvidence,
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    record_cache: RecordCache | None,
) -> tuple[frozenset[str], dict[str, int], dict[str, int]]:
    """Fields that behave as exclusive identifiers (report §3.5 class 4), measured.

    Class 4 is "near-unique across the corpus AND within-entity cardinality
    1". A field qualifies when (a) it is not a name or a name part; (b) most
    of its records hold a non-generic value; (c) its values are one
    whitespace-free token and not a quantity or a date (text and attributes
    vary between origins for one entity), or the identity hints name it;
    (d) it is not one of a set of repeated columns (``phone1``/``phone2``:
    one origin already holds several values, the report's class-2 test); and
    (e) within-entity cardinality 1, observed on the run's evident duplicates
    -- pairs whose names agree and that share another non-generic value.
    Returns the candidates of (a)-(d) and the agree/disagree counts of (e);
    ``CorpusEvidence.exclusive_against`` applies (e) per judged pair.

    ponytail: Ceiling -- with few evident duplicates (a small or a
    single-origin corpus) (e) has little to go on, so an identifier may be
    missed (no conflict raised: the pre-P6 behaviour) and a class-2 field
    that happens to agree on every observed duplicate is taken for class 4.
    The report's full classifier (D-26: entropy, length distribution, FD
    membership, child-table cardinality) is the upgrade; deferred to the
    corpus (Part 3), where values are classified once per origin.
    """
    stems = Counter(re.sub(r"\d+$", "", f) for f in holders)
    candidates = set()
    for field, by_value in holders.items():
        if _is_name_field(field) or stems[re.sub(r"\d+$", "", field)] > 1:
            continue
        generic = corpus.generic_values.get(field, frozenset())
        total = sum(len(idx) for idx in by_value.values())
        held = sum(len(idx) for v, idx in by_value.items() if v not in generic)
        named = any(hint in field.lower() for hint in _UNIQUE_IDENTITY_HINTS)
        if 2 * held > total and (field not in text or named):
            candidates.add(field)
    agree: Counter[str] = Counter()
    disagree: Counter[str] = Counter()
    for rec1, rec2 in pairs:
        v1, v2 = _identity_view(rec1, record_cache), _identity_view(rec2, record_cache)
        same, differ = set(), set()
        for f in set(v1) & set(v2):
            if _is_name_field(f):
                continue
            n1, n2 = _id_core(f, v1[f]), _id_core(f, v2[f])
            if n1 and n1 == n2 and not corpus.generic(f, v1[f]):
                same.add(f)
            elif n1 and n2 and not _one_edit_apart(n1, n2):
                differ.add(f)  # a one-edit slip is neither agreement nor a second value
        if (
            not same
            or corpus.names(_record_name(rec1, record_cache), _record_name(rec2, record_cache))
            != "same"
        ):
            continue
        for f in candidates & (same | differ):
            if same - {f}:
                agree[f] += f in same
                disagree[f] += f in differ
    return frozenset(candidates), dict(agree), dict(disagree)


def _conflicting_exclusives(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    corpus: CorpusEvidence,
    record_cache: RecordCache | None = None,
) -> set[str]:
    """Exclusive fields on which the two records hold different, non-generic values.

    A conflict suppresses the matching rule, never the pair (report P6): the
    caller scores the pair without these fields and keeps it out of Match.
    A generic value conflicts with nothing -- it never identified anyone.
    """
    v1 = _identity_view(rec1, record_cache)
    v2 = _identity_view(rec2, record_cache)
    common = set(v1) & set(v2)
    differ = {
        f
        for f in corpus.exclusive & common
        if _id_core(f, v1[f]) != _id_core(f, v2[f])
        and not corpus.generic(f, v1[f])
        and not corpus.generic(f, v2[f])
    }
    if not differ:
        return set()
    # Was this pair itself one of the evident duplicates _exclusive_fields counted?
    shared = {
        f
        for f in common
        if not _is_name_field(f)
        and _id_core(f, v1[f])
        and _id_core(f, v1[f]) == _id_core(f, v2[f])
        and not corpus.generic(f, v1[f])
    }
    observed = (
        bool(shared)
        and corpus.names(_record_name(rec1, record_cache), _record_name(rec2, record_cache))
        == "same"
    )
    return {
        f
        for f in differ
        if corpus.exclusive_against(
            f,
            observed
            and bool(shared - {f})
            and not _one_edit_apart(_id_core(f, v1[f]), _id_core(f, v2[f])),
        )
    }


def _text_similarity(s1: str, s2: str, df: dict[str, int] | None, n: int) -> float:
    """``_string_similarity``, IDF-weighted for multi-word text (P14's comparator,
    used by the heuristic too, so a shared common token such as a legal form
    cannot make two different names look alike on either path)."""
    if (
        df
        and (" " in s1 or " " in s2)
        and any(c.isalpha() for c in s1)
        and any(c.isalpha() for c in s2)
    ):
        t1, t2 = set(_tokenize(s1)), set(_tokenize(s2))
        # The two names under comparison are not evidence that a token is
        # common: count each token once for the pair, so a two-record corpus
        # weighs its tokens evenly instead of zeroing the one they share.
        pair_df = {t: max(df.get(t, 1) - (t in t1) - (t in t2) + 1, 1) for t in t1 | t2}
        sim = idf_soft_similarity(t1, t2, pair_df, n, token_sim=_token_ratio)
        if sim is not None:
            return sim
    return _string_similarity(s1, s2)


def _shares_identifying_value(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    corpus: CorpusEvidence,
    record_cache: RecordCache | None = None,
) -> bool:
    """Do two records hold the same non-generic value on a field other than a name?

    The Possibly Related test (report P6, §3.7): a pair the score excludes
    that still shares an address, a phone, ... held by no other entity is
    related, not unrelated -- a typed edge, no human. No direction is
    claimed (the report's honest limit: direction needs a declared edge).
    """
    proj1, _, _ = _cached_projection(rec1, record_cache)
    proj2, _, _ = _cached_projection(rec2, record_cache)
    for f in set(proj1) & set(proj2):
        if f in _NAME_LIKE_CANONICAL_FIELDS or f.lower() in _PARTIAL_NAME_FIELDS:
            continue
        n1 = _identity_value(f, proj1[f])
        if n1 and n1 == _identity_value(f, proj2[f]) and not corpus.generic(f, proj1[f]):
            return True
    return False


def _three_way(
    conf: float,
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    corpus: CorpusEvidence,
    auto_match: float,
    auto_exclude: float,
    record_cache: RecordCache | None = None,
    declared_conflict: bool = False,
    model: Any = None,
) -> float:
    """The report's three outcomes as rules over measured evidence (P6, [S] p. 4).

    The rules fire only on an *anchor* -- the pair holds the same non-generic
    value on a field other than a name (an email, an address, a phone ...
    that no other entity holds) -- and only when the names are not disjoint:

    - names agree, no conflicting exclusive          -> Match ("same email");
    - a conflicting exclusive, or names that share
      only a non-generic token                       -> at least Possible
      Match, the review band ("same address, different tax IDs": the rule is
      suppressed, the pair is not);
    - disjoint names                                 -> the score stands; if
      it excludes the pair it becomes a Possibly Related edge, no human.

    An operator-declared unique id or deterministic key that disagrees
    (``declared_conflict``) is the operator's rule and always wins: the
    score, already capped by ``_score_pair``, stands. Without an anchor the
    score alone decides. The bars are the run's own.
    """
    if declared_conflict or not _shares_identifying_value(rec1, rec2, corpus, record_cache):
        return conf
    relation = corpus.names(_record_name(rec1, record_cache), _record_name(rec2, record_cache))
    if relation == "different":
        return conf
    if _conflicting_exclusives(rec1, rec2, corpus, record_cache):
        return min(max(conf, auto_exclude), _FUZZY_NAME_CAP)
    if relation == "same":
        # FIX-02 (c458 mechanism 2): a rule promotion may LIFT a below-bar
        # pair into the review band but may never cross the auto-merge bar —
        # an anchor rule that fires on measured evidence still outranks the
        # fitted model's own uncertainty, and the domain-conflict cap that
        # _score_pair applied must not be silently re-lifted here.
        dom_rel = _domain_relationship(rec1, rec2)
        if dom_rel == "diff":
            # A DISAGREEING registrable domain is proof of non-identity:
            # nothing in the three-way rules may promote across it. This is
            # the c458 mechanism-2 leak (promotion re-lifting a domain-conflict
            # cap); with same-domain support or a fitted model behind the
            # promotion the P6 contract below still applies unchanged.
            return conf
        if dom_rel == "same" or model is not None:
            # C458 evidence-present case: the promotion is legitimate but its
            # CEILING is the review bar when only the domain agrees and no
            # fitted model backs it — measured rule vs. fitted uncertainty is
            # exactly what P6's Match outcome was calibrated against, so
            # with a model behind it the promotion may reach Match as always.
            if model is None:
                return max(conf, _FUZZY_NAME_CAP)
            return max(conf, auto_match)
        # P6 (pre-D2 pin): same names + an anchor promote to Match. The wave
        # briefly capped this at the review band and the owner-pinned
        # pre_d2 contracts (true duplicates reaching auto; variants not parked
        # under the bar) failed — the c458 leak was domain DISAGREEMENT, which
        # is guarded above; absent domain evidence the pinned contract stands.
        return max(conf, auto_match)
    return max(conf, auto_exclude)


def _domain_relationship(rec1: dict[str, Any], rec2: dict[str, Any]) -> str:
    """Registrable-domain relation of a pair: ``same`` / ``diff`` / ``none``.

    Uses the §R2 registrable-org-domain law (www-stripped, path-stripped,
    ccTLD-aware) — the same one the decider applies, so scorer and decider
    can never disagree about what "same website" means.
    """
    dom_a, _ = registrable_site(rec1)
    dom_b, _ = registrable_site(rec2)
    if not dom_a or not dom_b:
        return "none"
    return "same" if dom_a == dom_b else "diff"


def _disagreeing_number(
    rec1: dict[str, Any], rec2: dict[str, Any], record_cache: RecordCache | None = None
) -> bool:
    """Both records carry a year/number-shaped field and the values differ.

    This is the D5 addendum evidence: "Addendum to X" published the year
    after X agrees on everything except that number. Only
    ``_NUMBER_CONFLICT_FIELD_HINTS`` fields count — an addendum's year
    differs from its original's by one digit (the acceptance fixture's pair
    is one apart), so the measured bake-off form is plain inequality there,
    unlike the P6 identity fields where a one-edit slip is no conflict.
    """
    v1, v2 = _identity_view(rec1, record_cache), _identity_view(rec2, record_cache)
    for field in set(v1) & set(v2):
        if not any(h in field.lower() for h in _NUMBER_CONFLICT_FIELD_HINTS):
            continue
        a, b = _normalize(v1[field]), _normalize(v2[field])
        if a and b and a != b and not _same_value_ignoring_separators(v1[field], v2[field]):
            return True
    return False


def _band_middle(auto_match: float, auto_exclude: float) -> float:
    """The middle of this run's review band — P8 sorts the band by distance
    to it; a policy cap parks a pair there ("not confident", nothing new).
    Mean over the bar pair, no literal of its own."""
    bars = (auto_match, auto_exclude)
    return sum(bars) / len(bars)


def _containment_review_cap(
    conf: float,
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    corpus: CorpusEvidence,
    auto_match: float,
    auto_exclude: float,
    record_cache: RecordCache | None = None,
) -> float:
    """D5 (bake-off arm C, measured in .handoff/D5.bakeoff.md): a name that
    merely *contains* the other cannot carry a pair over the bar on the
    shared part alone — it is capped into the review band when a number
    disagrees.

    "Addendum to X" vs X: the token sets stand in containment (or differ
    only by tokens the corpus has seen once or twice — an errata prefix on
    a pair of records, nothing a shared publication title looks like), and
    the year disagrees. The score itself stays honest (the min direction,
    the r1 fix); this is a policy move, the same shape as the
    ``_conflicting_codes`` cap: the pair goes to a human, it is not
    excluded. The band midpoint is where ``_three_way`` parks "not
    confident", so no new bar is introduced.

    ponytail: ceiling -- an addendum carrying the SAME year as its original
    is not caught (no number disagrees), and containment with no numeric
    field at all keeps its score. Upgrade path: D12 calibration against
    labels. The rarity test reuses the corpus's own per-entity ceiling.
    """
    if conf < auto_match:
        return conf
    n1, n2 = _record_name(rec1, record_cache), _record_name(rec2, record_cache)
    if not n1 or not n2:
        return conf
    t1, t2 = set(_tokenize(n1.lower())), set(_tokenize(n2.lower()))
    if not t1 or not t2:
        return conf
    # EQUAL token sets count as containment too — the measured arm capped
    # them: an identical title with a disagreeing year is still not enough
    # evidence for a silent merge (case-variant titles make t1 == t2 here).
    contained = t1 <= t2 or t2 <= t1
    if not contained:
        extra = t1 ^ t2
        # seen by at most one entity: the rarity bound ``cut`` is what
        # CorpusEvidence already calls a per-entity contribution ceiling
        # (two origins -> 2 records; an errata prefix on exactly two
        # records, nothing a shared title looks like).
        contained = bool(extra) and all(
            corpus.name_token_df.get(t, corpus.name_n) <= corpus.cut for t in extra
        )
    if not contained or not _disagreeing_number(rec1, rec2, record_cache):
        return conf
    return _band_middle(auto_match, auto_exclude)


def _has_conflicting_identity(
    fields1: dict[str, Any],
    fields2: dict[str, Any],
    extra_unique_ids: set[str] | None = None,
    declared_only: bool = False,
) -> bool:
    """True when both records carry a unique identifier and they disagree.

    ``extra_unique_ids`` names columns the operator declared unique for this
    entity (Phase O.2) — a customer_no or member_id that no generic hint
    would recognise, but which settles identity just as firmly as an email.
    """
    declared = extra_unique_ids or set()
    for key1, val1 in fields1.items():
        kl = key1.lower()
        if key1 not in declared and (
            declared_only or not any(hint in kl for hint in _UNIQUE_IDENTITY_HINTS)
        ):
            continue
        val2 = fields2.get(key1)
        if _no_evidence(val1) or _no_evidence(val2):
            continue
        if _normalize(val1) != _normalize(val2) and not _same_value_ignoring_separators(val1, val2):
            return True
    return False


def _code_tokens(value: Any) -> frozenset[str]:
    """Tokens mixing letters and digits -- the shape of a model or part code."""
    return frozenset(
        t
        for t in _WORD_RE.findall(str(value).lower())
        if any(c.isdigit() for c in t) and any(c.isalpha() for c in t)
    )


def _conflicting_codes(
    rec1: dict[str, Any], rec2: dict[str, Any], record_cache: RecordCache | None = None
) -> bool:
    """PRE-D2: both names carry codes and the two code sets are disjoint.

    The reading is ALL-codes-disjoint (owner decision, memo §D-A opt1, after
    the measured option arms): conflict fires only when EACH side fails to
    see ALL of its own codes in the other's name — the strictest reading of
    PRE-D2's own sentence. The earlier ANY-code test let one shared FAMILY
    token mask a differing MODEL code: such a pair escaped the conflict cap
    and could score at the top band — the over-merge direction the mission
    scores worst. Measured arm in `.handoff/STAGE4.i5-options.json`:
    over-merge falls by roughly a third on the consumer-goods suite at a
    recall cost under a tenth of a point; the publication-style suites are
    bit-identical and the marketplace suite immaterial.

    "Widget - XAB" vs "Widget - XAC" are two products; the rest of the name
    and the description agree, so nothing else in the vector can tell them
    apart. Codes are compared against the other name with separators removed,
    so a hyphenated code still finds its joined spelling. A name with no code
    conflicts with nothing, and a true duplicate — every code of each side
    appearing in the other — never conflicts either.
    ponytail: ceiling -- a variant whose code sits only in another field, or
    a code written differently on each side, is not caught / is sent to
    review. Upgrade path: an identifier-token comparison level in the model.
    """
    _, _, f1 = _cached_projection(rec1, record_cache)
    _, _, f2 = _cached_projection(rec2, record_cache)
    if f1 is None or f2 is None or not rec1.get(f1) or not rec2.get(f2):
        return False
    n1, n2 = str(rec1[f1]), str(rec2[f2])
    c1, c2 = _code_tokens(n1), _code_tokens(n2)
    if not c1 or not c2:
        return False
    q1, q2 = ("".join(_WORD_RE.findall(n.lower())) for n in (n1, n2))
    return not all(c in q2 for c in c1) and not all(c in q1 for c in c2)


def _cross_name_similarity(
    rec1: dict[str, Any],
    rec2: dict[str, Any],
    record_cache: RecordCache | None = None,
    corpus: CorpusEvidence | None = None,
) -> float:
    """Similarity of the records' best name fields, across field names.

    Origins name the same concept differently (``company_name`` vs
    ``org_title``), so common-field comparison alone can never match their
    records. An exact normalized name match scores just above _AUTO_MATCH
    (deterministic cross-origin merge); fuzzy name-only evidence is capped
    below it so it lands in the LLM/human review band instead.

    ``record_cache`` (Part 1.5 A.5) memoizes ``_best_name_field`` alongside
    the canonical projection — see ``_cached_projection``.
    """
    _, _, f1 = _cached_projection(rec1, record_cache)
    _, _, f2 = _cached_projection(rec2, record_cache)
    if not f1 or not f2:
        return 0.0
    s1 = str(rec1[f1]).strip().lower()
    s2 = str(rec2[f2]).strip().lower()
    if len(s1) < 3 or len(s2) < 3:
        return 0.0
    partial = f1.lower() in _PARTIAL_NAME_FIELDS or f2.lower() in _PARTIAL_NAME_FIELDS
    if s1 == s2:
        # A shared first name is evidence, not proof — keep it in the review band.
        return 0.93 if partial else 0.96
    sim = (
        _text_similarity(s1, s2, corpus.name_token_df, corpus.name_n)
        if corpus is not None
        else _string_similarity(s1, s2)
    )
    return min(sim, 0.93) if sim > 0.5 else 0.0


# ── LLM judgment for borderline pairs ────────────────────────────────


def _format_pairs_block(
    borderline: list[tuple[str, str, dict, dict, float]],
) -> str:
    """Format the pair(s) (non-null public fields only) for the prompt."""
    lines: list[str] = []
    for _id1, _id2, rec1, rec2, _conf in borderline:
        f1 = {k: v for k, v in rec1.items() if not k.startswith("_") and v is not None}
        f2 = {k: v for k, v in rec2.items() if not k.startswith("_") and v is not None}
        lines.append(f"Record A: {json.dumps(f1, ensure_ascii=False, default=str)}")
        lines.append(f"Record B: {json.dumps(f2, ensure_ascii=False, default=str)}")
    return "\n".join(lines)


def _probability(result: Any) -> float | None:
    """The reply's ``probability`` when it is one: a finite number in [0, 1]
    (not a bool). Anything else is malformed and judges nothing."""
    p = result.get("probability") if isinstance(result, dict) else None
    if isinstance(p, bool) or not isinstance(p, (int, float)):
        return None
    return float(p) if 0 <= p <= 1 else None  # NaN fails both comparisons


async def _prefilter_band_with_reranker(
    entity_type: str,
    borderline: list[tuple[str, str, dict, dict, float]],
    mcfg: dict[str, Any],
    evidence_sink: dict[tuple[str, str], dict[str, Any]],
    *,
    auto_match: float,
    auto_exclude: float,
    law_adverse: frozenset[tuple[str, str]],
) -> (
    tuple[
        list[tuple[str, str, dict, dict, float]],
        list[tuple[str, str, float]],
        list[tuple[str, str, float]],
    ]
    | None
):
    """Rerank Tier-1 pass over the review band (embeddings wave S3).

    System-1 in front of System-2: scores EVERY band pair (capped by
    ``rerank_max_pairs``) with the pinned rerank model, rounds each score
    to ``evidence_decimals`` BEFORE any comparison (served scores drift
    ±0.0014 — comparison on raw floats is nondeterminism by the ±0.0014
    door), then applies the configured mode:

    * ``sort_only``      — reorder the band by rerank score so the bounded
      LLM budget is spent where the cheap model has an opinion; no merges.
    * ``auto_merge_only`` — additionally promote pairs at/over
      ``rerank_auto_merge`` to the auto-match bar (never demotes).
    * ``auto_decide``    — additionally demote pairs at/under
      ``rerank_auto_split`` to the auto-exclude side.

    Laws hold: pairs carrying an affirmative NON-merge decide_pair verdict
    (``law_adverse``) are ordered like everyone else but never promoted or
    demoted — a model score cannot outvote an owner-law abstention.
    Thresholds are config, and the modes that need them REFUSE to run while
    they are unset (D-53: no threshold without the gate). Any endpoint
    failure returns ``None`` = tier skipped loudly, band keeps its
    heuristic P8 ordering — the existing LLM-failure shape, never a silent
    fallback, never an auto-exclude on model outage.

    Returns ``(remaining_borderline, promoted, demoted)``; promoted/demoted
    entries are ``(id1, id2, score)`` ready for ``scored_pairs``.
    """
    from typing import get_args

    from src.utils.config_loader import MatchingConfig

    mode = str(mcfg.get("rerank_mode") or "")
    # the valid modes are exactly the Literal declared on the config field —
    # no second copy of the enumeration in code (p6 word-list law).
    valid_modes = {str(a) for a in get_args(MatchingConfig.model_fields["rerank_mode"].annotation)}
    if not mode or mode not in valid_modes:  # "" = off; unknown value = off loudly? no: config
        return None  # Literal on the field rejects unknown values at load time
    merge_th_raw = mcfg.get("rerank_auto_merge")
    split_th_raw = mcfg.get("rerank_auto_split")
    deciding = mode in ("auto_merge_only", "auto_decide")
    merge_th: float | None = None if merge_th_raw is None else float(merge_th_raw)
    split_th: float | None = None if split_th_raw is None else float(split_th_raw)
    if deciding and merge_th is None:
        logger.warning(
            "Entity '%s': rerank mode '%s' REFUSED — rerank_auto_merge is unset. "
            "Thresholds come only from the c458 gate measurement (D-53 law); "
            "the band keeps its heuristic ordering.",
            entity_type,
            mode,
        )
        return None
    if mode == "auto_decide" and split_th is None:
        logger.warning(
            "Entity '%s': rerank mode 'auto_decide' needs rerank_auto_split too; "
            "falling back to auto-merge-side decisions only.",
            entity_type,
        )
        mode = "auto_merge_only"
    rr_cfg = mcfg.get("reranker_config") or {}
    dec = int(mcfg.get("evidence_decimals") or _mcfg_default("evidence_decimals"))
    max_pairs = int(mcfg.get("rerank_max_pairs") or _mcfg_default("rerank_max_pairs"))
    work = borderline[:max_pairs] if max_pairs else list(borderline)
    try:
        from src.llm.embedding_client import RerankerClient

        client = RerankerClient(rr_cfg)
    except Exception as exc:
        logger.warning(
            "Entity '%s': rerank tier SKIPPED (client unusable: %s) — band keeps "
            "heuristic ordering.",
            entity_type,
            exc,
        )
        return None

    async def _score(pair: tuple[str, str, dict, dict, float]) -> float | None:
        _id1, _id2, rec1, rec2, _conf = pair
        try:
            ranked = await asyncio.to_thread(
                client.rerank, _ann_embed_text(rec1), [_ann_embed_text(rec2)]
            )
        except Exception as exc:
            logger.warning("rerank call failed (%s) — pair keeps heuristic order", exc)
            return None
        if not ranked:
            return None
        return round(float(ranked[0][1]), dec)

    try:
        scores = await asyncio.gather(*(_score(p) for p in work))
    finally:
        client.close()
    if scores and all(s is None for s in scores):
        logger.warning(
            "Entity '%s': rerank tier SKIPPED — every pair failed (endpoint down?); "
            "band keeps heuristic ordering, nothing was auto-excluded.",
            entity_type,
        )
        return None

    score_of: dict[tuple[str, str], float | None] = {}
    promoted: list[tuple[str, str, float]] = []
    demoted: list[tuple[str, str, float]] = []
    promoted_count = demoted_count = 0
    for pair, score in zip(work, scores, strict=True):
        id1, id2 = pair[0], pair[1]
        edge = (id1, id2) if id1 <= id2 else (id2, id1)
        score_of[edge] = score
        if score is None or edge in law_adverse:
            continue  # unsorted-to-the-back / law-untouchable — never promoted
        if deciding and merge_th is not None and score >= merge_th:
            promoted.append((id1, id2, float(auto_match)))
            promoted_count += 1
            ev_key = edge
            evidence_sink[ev_key] = {
                "a": id1,
                "b": id2,
                "confidence": float(auto_match),
                "method": "rerank",
                "rerank": {
                    "model": str(rr_cfg.get("model") or ""),
                    "score": score,
                    "threshold": merge_th,
                    "law_adverse_checked": True,
                },
            }
        elif mode == "auto_decide" and split_th is not None and score <= split_th:
            floored = min(score, math.nextafter(auto_exclude, 0))
            demoted.append((id1, id2, floored))
            demoted_count += 1
            evidence_sink[edge] = {
                "a": id1,
                "b": id2,
                "confidence": floored,
                "method": "rerank",
                "rerank": {
                    "model": str(rr_cfg.get("model") or ""),
                    "score": score,
                    "threshold": split_th,
                    "law_adverse_checked": True,
                },
            }

    promoted_edges = {((i1, i2) if i1 <= i2 else (i2, i1)) for i1, i2, _s in promoted} | {
        ((i1, i2) if i1 <= i2 else (i2, i1)) for i1, i2, _s in demoted
    }
    remaining = [
        p
        for p in borderline
        if ((p[0], p[1]) if p[0] <= p[1] else (p[1], p[0])) not in promoted_edges
    ]

    def _order(p: tuple[str, str, dict, dict, float]) -> tuple[float, str, str]:
        edge = (p[0], p[1]) if p[0] <= p[1] else (p[1], p[0])
        s = score_of.get(edge)
        # scored pairs first (high rerank score = the LLM budget goes where a
        # human/LLM can confirm or flip the cheap model's call), unscored
        # sort last (inf sentinel — no module-scope literal, F2 law), with a
        # deterministic tiebreak by ids.
        if s is None:
            return (float("inf"), p[0], p[1])
        return (-s, p[0], p[1])

    remaining.sort(key=_order)
    logger.info(
        "Entity '%s': rerank tier (%s, model %r) scored %d/%d band pairs — "
        "promoted=%d demoted=%d (law-adverse pairs untouched).",
        entity_type,
        mode,
        rr_cfg.get("model"),
        len([s for s in scores if s is not None]),
        len(work),
        promoted_count,
        demoted_count,
    )
    return remaining, promoted, demoted


async def _judge_pairs_with_llm(
    entity_type: str,
    borderline: list[tuple[str, str, dict, dict, float]],
    llm_config: dict[str, Any],
    evidence_sink: dict[tuple[str, str], dict[str, Any]] | None = None,
    auto_match: float = _AUTO_MATCH,
    evidence_decimals: int | None = None,
    semaphore: asyncio.Semaphore | None = None,
    veto_floor: float | None = None,
) -> list[tuple[str, str, float]]:
    """Judge review-band pairs with the LLM, ONE pair per call (report P8).

    Each call returns ``{"probability": p, "reason": ...}``. A decisive answer --
    ``p`` or ``1 - p`` at least the run's ``auto_match`` -- becomes the pair's
    score, so the band decides (merge or apart); an unsure one leaves the
    heuristic score, so the pair stays in human review rather than being
    dropped because an honest "about 0.5" sits under the exclude bar. A pair per call means one malformed reply, a timeout or an
    out-of-range number damages that pair only: it keeps its heuristic score.
    Calls run concurrently, at most ``_LLM_CONCURRENCY`` in flight -- across the
    whole run when the caller passes its ``semaphore`` (D13: entities resolve
    concurrently, and the endpoint is the ceiling, not one entity). Returns one
    ``(id1, id2, score)`` per input pair, in input order.

    ``evidence_sink`` (Phase 7.1), when given, is filled in place with one
    entry per pair the LLM actually judged -- ``{"method": "llm", "reason":
    ..., "llm_probability": p}``. A pair the LLM did not judge gets no entry.

    ponytail: ``p`` is the model's stated probability, not a calibrated one --
    calibration is the open item of report P13 / section 2.17 (a labelled
    sample scored against the stated p); until then the band reads it as is.
    """
    from src.llm import PROMPT_TEMPLATES, LLMClient
    from src.utils.retry_hints import apply_retry_hint

    hint = str((llm_config or {}).get("retry_hint") or "").strip()
    prompts = PROMPT_TEMPLATES.get("entity_resolution", {})
    system_prompt = prompts.get("system", "")
    human_template = prompts.get("human", "")
    if not system_prompt or not human_template:
        logger.warning("entity_resolution prompts missing; keeping heuristic scores")
        return [(i1, i2, c) for i1, i2, _r1, _r2, c in borderline]

    client = LLMClient(llm_config)
    if semaphore is None:
        semaphore = asyncio.Semaphore(_LLM_CONCURRENCY)

    async def judge(
        pair: tuple[str, str, dict, dict, float],
    ) -> tuple[str, str, float, bool]:
        id1, id2, _r1, _r2, heuristic = pair
        try:
            user_prompt = human_template.replace("{entity_type}", entity_type).replace(
                "{pairs_block}", _format_pairs_block([pair])
            )
            # Set when a reviewer sent the matches gate back for rework.
            user_prompt = apply_retry_hint(
                user_prompt,
                {"retry_hints": {"resolve_entities": hint}},
                "resolve_entities",
            )
            async with semaphore:
                result = await client.call_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                )
        except Exception as exc:
            logger.warning("LLM judgment failed for %s vs %s (%s); heuristic kept", id1, id2, exc)
            return id1, id2, heuristic, False
        p = _probability(result)
        if p is None:
            logger.warning(
                "LLM reply for %s vs %s carries no probability in [0, 1]; heuristic kept",
                id1,
                id2,
            )
            return id1, id2, heuristic, False
        reason = str(result.get("reason") or "")
        # FIX-13: the discard floor is an explicit, configurable bar
        # p8 law: display rounding comes from config (matching.evidence_decimals).
        _dec = (
            evidence_decimals
            if evidence_decimals is not None
            else _mcfg_default("evidence_decimals")
        )
        # (``matching.llm_veto_floor``). Unset = the run's auto_match, exactly
        # the historical behavior — the operator can now state the bar the
        # pair record already quoted instead of inheriting a magic number.
        floor = veto_floor if veto_floor is not None and veto_floor > 0 else auto_match
        score = p if max(p, 1 - p) >= floor else heuristic
        logger.debug("LLM judgment %s vs %s: p=%s -> %s (%s)", id1, id2, p, score, reason)
        if evidence_sink is not None:
            key = (id1, id2) if id1 < id2 else (id2, id1)
            evidence_sink[key] = {
                "a": id1,
                "b": id2,
                "confidence": score,
                "method": "llm",
                "matched_fields": [],
                "mismatched_fields": [],
                "reason": reason,
                "llm_probability": p,
                # FIX-13: the components the score is made of — the model/
                # heuristic score the LLM was asked to override, the floor the
                # override had to clear, and the LLM's own number.
                "components": {
                    "model": round(heuristic, _dec),
                    "floor": round(floor, _dec),
                    "llm": round(p, _dec),
                },
            }
        return id1, id2, score, True

    outputs = await asyncio.gather(*(judge(pair) for pair in borderline))
    results = [(i1, i2, score) for i1, i2, score, _ok in outputs]
    judged = sum(ok for *_rest, ok in outputs)

    logger.info(
        "LLM judged %d/%d borderline pairs for entity '%s'",
        judged,
        len(borderline),
        entity_type,
    )
    return results


# ── Clustering ───────────────────────────────────────────────────────


def _assign_cluster_id(
    entity_type: str,
    member_ids: list[str],
    known_cluster_ids: dict[str, str] | None,
) -> str:
    """The id this cluster should carry in the destination.

    Reuses the id a member was given on a previous run when there is one, so
    the destination row is updated rather than duplicated. Only when no
    member has been seen before is a fresh id derived from the membership.

    Why this matters: under incremental extraction a later run sees only a
    subset of the records, so membership — and therefore any id derived
    purely from membership — legitimately changes between runs.
    """
    if known_cluster_ids:
        seen = [known_cluster_ids[rid] for rid in member_ids if rid in known_cluster_ids]
        if seen:
            # Deterministic tie-break when a cluster now spans records that
            # previously belonged to different entities: the smallest id
            # wins, so both runs agree regardless of iteration order.
            return min(seen)
    return deterministic_uuid(entity_type, *member_ids)


async def _build_clusters(
    records: list[dict[str, Any]],
    scored_pairs: list[tuple[str, str, float]],
    entity_type: str = "",
    known_cluster_ids: dict[str, str] | None = None,
    auto_match: float = _AUTO_MATCH,
    auto_exclude: float = _AUTO_EXCLUDE,
    stats: dict[str, Any] | None = None,
    pair_evidence: dict[tuple[str, str], dict[str, Any]] | None = None,
    one_to_one: bool = False,
    min_cohesion: float = _MIN_COHESION,
    law_pairs: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[list[dict[str, Any]], int, int]:
    """Build entity clusters from scored pairs (report P20).

    Connected components alone over-merges badly, so:

    1. **Only confident edges.** A pair below ``auto_match`` -- evidence the
       system flagged as "not sure" -- is never joined here (it goes to review).
       Measured cost when it was: 26 of 400 distinct people destroyed.
    2. **Weighted node pruning** (meta-blocking's own rule, as in P5): an edge
       survives when it is at least the mean weight at one of its ends. No
       hand-set confidence cut; a weak bridge goes here. Then **components**,
       and per component:
       a. **conflict repair** -- two records whose exclusive identifiers
          disagree cannot share a cluster (P6);
       b. **triangle support** (``_triangle_parts``) -- where a part has
          corroborated edges (a shared neighbour), an uncorroborated edge is a
          bridge, however strong; a part with no triangle (a chain) stays whole.
    3. ``one_to_one`` (opt-in, the caller knows the destination needs it):
       a part spanning two sources is reduced to its maximum-weight 1:1
       assignment.

    Async (BUG D.3): this loop is pure CPU-bound Python with no natural await
    point, same as the scoring loop above it — a component-dense entity type
    (v1 measured 'technology' at 1,503 records taking 9-11 minutes) froze the
    event loop for the whole run. Yields every ``_CLUSTER_YIELD_INTERVAL``
    components, same rationale and cadence style as the scoring loop's yield.

    Returns (clusters, auto_matched_count, auto_excluded_count). ``stats``,
    when given, is filled with this call's clustering profile
    (``clustering_seconds``, ``largest_component_size``, ``large_components``,
    ``component_count``) — caller-owned for the same concurrency reason as
    ``_generate_candidate_pairs``' ``stats``.

    ``pair_evidence`` (Phase 7.1), when given, is the per-pair breakdown
    ``_resolve_core``/``_judge_pairs_with_llm`` built while scoring — every
    multi-member cluster gets a ``match_evidence: {"pairs": [...]}`` key
    covering its own internal edges (looked up from ``edge_weight``'s keys,
    the same internal-edge enumeration ``_min_internal_confidence`` and
    ``_average_linkage`` already use), instead of collapsing straight to
    ``min()`` as ``match_confidence`` with everything else thrown away.
    """
    if stats is None:
        stats = {}
    all_record_ids = {_record_id(r) for r in records}
    records_by_id = {_record_id(r): r for r in records}
    # P6: the conflict repair measures exclusivity the way scoring did.
    corpus = _corpus_evidence(
        records,
        pairs=[
            (records_by_id[a], records_by_id[b])
            for a, b, _c in scored_pairs
            if a in records_by_id and b in records_by_id
        ],
    )
    # The repair's merge verdicts need the same aggregator demotion the
    # scorer and the band decider see (built from this run's own records).
    repair_stats = _aggregator_stats(records, entity_type)
    auto_matched_count = 0
    auto_excluded_count = 0
    borderline_count = 0

    # Edge weights (a pair naming a record not in ``records`` is ignored).
    edge_weight: dict[tuple[str, str], float] = {}
    for id1, id2, conf in scored_pairs:
        if id1 not in records_by_id or id2 not in records_by_id or id1 == id2:
            continue
        key = (id1, id2) if id1 < id2 else (id2, id1)
        edge_weight[key] = max(edge_weight.get(key, 0.0), conf)
    confident = {k: w for k, w in edge_weight.items() if w >= auto_match}
    kept = _wnp_prune(confident)

    for _id1, _id2, conf in scored_pairs:
        if conf >= auto_match:
            auto_matched_count += 1
        elif conf < auto_exclude:
            auto_excluded_count += 1
        else:
            # Borderline: the system is NOT confident. Merging here is what
            # silently destroyed records; leave them separate and let the
            # review gate decide. Under-merging is recoverable, over-merging
            # is not.
            borderline_count += 1

    component_map = {
        component[0]: component for component in _components(sorted(all_record_ids), kept)
    }

    if borderline_count:
        logger.info(
            "%d borderline pair(s) for entity '%s' left unmerged pending "
            "review (they are surfaced at the matches gate).",
            borderline_count,
            entity_type,
        )

    clusters: list[dict[str, Any]] = []
    repaired = 0
    cut = 0
    large_components = 0
    largest_component_size = 0
    clustering_started = time.monotonic()
    for component_idx, rids in enumerate(component_map.values()):
        members = sorted(set(rids))
        largest_component_size = max(largest_component_size, len(members))
        if len(members) > _LARGE_COMPONENT_THRESHOLD:
            large_components += 1
            logger.info(
                "Clustering: component of %d members for entity '%s' exceeds "
                "the %d-member visibility threshold — _partition_component's "
                "conflict check and cohesion computation are O(n^2)/O(n^3) "
                "in component size.",
                len(members),
                entity_type,
                _LARGE_COMPONENT_THRESHOLD,
            )
        if len(members) > 1:
            parts, was_repaired = _split_component(
                members,
                kept,
                confident,
                records_by_id,
                corpus,
                min_cohesion=min(min_cohesion, auto_match),
                entity_type=entity_type,
                corpus_stats=repair_stats,
                certain=law_pairs,
            )
            repaired += was_repaired
            if one_to_one:
                parts = [
                    one
                    for part in parts
                    for one in _one_to_one_parts(part, confident, records_by_id)
                ]
            cut += not was_repaired and len(parts) > 1
        else:
            parts = [members]

        # Same rationale as the scoring loop's yield above: this loop is
        # pure CPU-bound Python with no natural await point, and a dense
        # entity type can spend minutes here uninterrupted (BUG D.3).
        if component_idx % 50 == 49:
            await asyncio.sleep(0)

        for part in parts:
            part_ids = sorted(part)
            min_conf = _min_internal_confidence(part_ids, edge_weight)
            cluster: dict[str, Any] = {
                # Stable across runs: a previously-assigned id is reused, and
                # only a genuinely new entity derives one from its members.
                # The id is the destination primary key, so instability here
                # means duplicate rows.
                "cluster_id": _assign_cluster_id(entity_type, part_ids, known_cluster_ids),
                "record_ids": part_ids,
                "match_confidence": round(min_conf, 3),
                "required_human_review": len(part_ids) > 1 and min_conf < 0.85,
            }
            if pair_evidence and len(part_ids) > 1:
                pairs = _evidence_for_members(part_ids, edge_weight, pair_evidence)
                if pairs:
                    cluster["match_evidence"] = {"pairs": pairs}
            clusters.append(cluster)

    if repaired or cut:
        logger.info(
            "Cluster repair for entity '%s': %d component(s) split on "
            "conflicting identifiers, %d split on structure.",
            entity_type,
            repaired,
            cut,
        )

    # Reporting honesty: ``auto_matched_count`` was derived from the scored
    # edges BEFORE repair, so a pair the repair cut apart (conflicting ids,
    # §C proven-distinct, cohesion) was still counted as "matched" while no
    # cluster carried it — the operator would see certainty the result does
    # not have. The count must describe what the clusters actually assert;
    # the separated pairs remain visible through the pending/band path.
    place: dict[str, int] = {}
    for _ci, _c in enumerate(clusters):
        for _rid in _c.get("record_ids", []):
            place[_rid] = _ci
    surviving = sum(1 for (a, b), _w in confident.items() if a in place and place[a] == place[b])
    cut_confident = auto_matched_count - surviving
    if cut_confident:
        stats["confident_pairs_separated_by_repair"] = cut_confident
    auto_matched_count = surviving

    clustering_seconds = time.monotonic() - clustering_started
    stats["clustering_seconds"] = round(clustering_seconds, 3)
    stats["largest_component_size"] = largest_component_size
    stats["large_components"] = large_components
    stats["component_count"] = len(component_map)
    if large_components:
        logger.info(
            "Clustering profile for entity '%s': %d component(s), largest=%d "
            "member(s), %d over the %d-member threshold, %.2fs total "
            "(D.1 — see docs/verification/CLUSTERING_PROFILE.md).",
            entity_type,
            len(component_map),
            largest_component_size,
            large_components,
            _LARGE_COMPONENT_THRESHOLD,
            clustering_seconds,
        )

    return clusters, auto_matched_count, auto_excluded_count


def _split_component(
    members: list[str],
    kept: dict[tuple[str, str], float],
    support: dict[tuple[str, str], float],
    records_by_id: dict[str, dict[str, Any]],
    corpus: CorpusEvidence,
    min_cohesion: float = 0,
    entity_type: str = "",
    corpus_stats: dict[str, Any] | None = None,
    certain: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[list[list[str]], bool]:
    """One component's clusters (shared with the matches-gate rebuild so the
    two cannot drift): triangle support over the ``kept`` edges, a triangle
    being looked for among the ``support`` edges (all confident edges) --
    pruning a true clique's weaker edges must not make its members look like
    bridges -- then conflict repair (P6) inside each part, so one conflict
    between two bridged entities does not dissolve both. Returns (parts, repaired).

    ``min_cohesion`` (FIX-06): the live clustering path used to hardcode 0 —
    the cohesion guard was dead exactly where it was needed (the c458
    megacluster components link at ~0.1 average and sailed through). The
    caller now threads the configured bar (default ``_MIN_COHESION``, capped
    by the run's own auto-match bar so a pair the bar admits is never cut
    again — the P15 rule the rebuild path already honored).

    ``entity_type`` (FIX-12): when given, the §C decider joins conflict
    repair — a pair the law PROVES distinct (scope mismatch, sibling suffix,
    disagreeing names on a shared host) cannot share a cluster.
    """
    parts: list[list[str]] = []
    repaired = False
    for component in _components(members, kept):
        for part in _triangle_parts(component, kept, support, certain):
            split, was_repaired, _ = _partition_component(
                part,
                kept,
                records_by_id,
                min_cohesion=min_cohesion,
                corpus=corpus,
                entity_type=entity_type,
                corpus_stats=corpus_stats,
            )
            repaired = repaired or bool(was_repaired)
            parts += split if was_repaired else [part]
    return parts, repaired


def _wnp_prune(edges: dict[tuple[str, str], float]) -> dict[tuple[str, str], float]:
    """Weighted node pruning (meta-blocking, node-centric; the rule P5 blocks
    with): keep an edge that is at least the mean weight of the edges at one
    of its two ends. The threshold is each node's own neighbourhood, never a
    hand-set confidence. ponytail: lossy by design -- a true edge under the
    mean at BOTH ends is dropped (report P20 Ceiling: recall for precision)."""
    total: dict[str, float] = {}
    degree: dict[str, int] = {}
    for pair, w in edges.items():
        for node in pair:
            total[node] = total.get(node, 0) + w
            degree[node] = degree.get(node, 0) + 1

    def at_least_mean(w: float, node: str) -> bool:
        mean = total[node] / degree[node]
        return w >= mean or math.isclose(w, mean)

    return {(a, b): w for (a, b), w in edges.items() if at_least_mean(w, a) or at_least_mean(w, b)}


def _components(members: list[str], edges: Iterable[tuple[str, str]]) -> list[list[str]]:
    """Connected components of ``members`` over the edges between them, each
    sorted, in order of their smallest member."""
    root = {m: m for m in members}

    def find(x: str) -> str:
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for a, b in edges:
        if a in root and b in root:
            ra, rb = find(a), find(b)
            if ra != rb:
                root[max(ra, rb)] = min(ra, rb)
    groups: dict[str, list[str]] = {}
    for m in sorted(members):
        groups.setdefault(find(m), []).append(m)
    return list(groups.values())


def _triangle_parts(
    members: list[str],
    edges: dict[tuple[str, str], float],
    support: dict[tuple[str, str], float],
    certain: frozenset[tuple[str, str]] = frozenset(),
) -> list[list[str]]:
    """Where a part has corroborated edges (their ends share a neighbour among
    the ``support`` edges inside the part), an uncorroborated edge is a bridge
    between two groups -- dropped however strong it is. A part without any
    triangle (a chain, a tree) has nothing to compare against and stays whole.

    ``certain`` (round-2): pairs the LAW recorded a merge verdict for are
    self-corroborating — the corroboration this step wants is the fact the
    verdict already established (dropping one as an 'uncorroborated pendant'
    silently undid a recorded merge in the round-2 replay). A FIT score at
    the top of the scale is NOT here: the p20 attack pins that a perfect
    score with no witness still splits.

    ponytail: a true member attached to a clique by one scored edge (a
    pendant) is split off -- recoverable, and the average-linkage cut it
    replaces split it too. Upgrade: support counted over 2-hop paths."""
    inside = set(members)
    internal = [k for k in edges if k[0] in inside and k[1] in inside]
    neighbours: dict[str, set[str]] = {m: set() for m in members}
    for a, b in support:
        if a in inside and b in inside:
            neighbours[a].add(b)
            neighbours[b].add(a)
    supported = {
        (a, b): 0 for a, b in internal if (a, b) in certain or neighbours[a] & neighbours[b]
    }
    if not supported or len(supported) == len(internal):
        return [members]
    return _components(members, supported)


def _one_to_one_parts(
    members: list[str],
    edges: dict[tuple[str, str], float],
    records_by_id: dict[str, dict[str, Any]],
) -> list[list[str]]:
    """Maximum-weight 1:1 assignment inside a part spanning two sources (an LP,
    solved exactly by ``scipy.optimize.linear_sum_assignment``); unmatched
    members become singletons. A part with one source per member, or with more
    than two sources, is returned as is.

    ponytail: more than two sources is not reduced (logged); scipy comes with
    the optional extras -- without it the part is left unreduced (logged)."""
    source = {m: str(records_by_id[m].get("_origin_id")) for m in members}
    sides = sorted(set(source.values()))
    if len(sides) != 2 or len(sides) == len(members):
        if len(sides) > 2:
            logger.warning("1:1 reduction skipped: %d sources in one cluster", len(sides))
        return [members]
    try:
        # scipy ships no py.typed marker (C5 reason for the ignore below).
        from scipy.optimize import linear_sum_assignment  # type: ignore[import-untyped]
    except ImportError:
        logger.warning("1:1 reduction skipped: scipy is not installed")
        return [members]
    left = [m for m in members if source[m] == sides[0]]
    right = [m for m in members if source[m] == sides[1]]
    col = {m: j for j, m in enumerate(right)}
    weight: list[list[float]] = [[0] * len(right) for _ in left]
    for i, a in enumerate(left):
        for b in right:
            weight[i][col[b]] = edges.get((a, b) if a < b else (b, a), 0)
    rows, cols = linear_sum_assignment(weight, maximize=True)
    pairs = {(left[i], right[j]): 1 for i, j in zip(rows, cols, strict=True) if weight[i][j] > 0}
    return _components(members, pairs)


def _min_internal_confidence(
    members: list[str], edge_weight: dict[tuple[str, str], float]
) -> float:
    """Weakest edge inside a cluster, or 1.0 for a singleton."""
    if len(members) < 2:
        return 1.0
    weights = [
        edge_weight[(a, b) if a < b else (b, a)]
        for i, a in enumerate(members)
        for b in members[i + 1 :]
        if ((a, b) if a < b else (b, a)) in edge_weight
    ]
    return min(weights) if weights else 1.0


def _evidence_for_members(
    members: list[str],
    edge_weight: dict[tuple[str, str], float],
    pair_evidence: dict[tuple[str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    """Every internal edge of a finished cluster with recorded evidence.

    Same pairwise enumeration as ``_average_linkage``/``_min_internal_confidence``
    (an edge exists here only when ``edge_weight`` has it — i.e. the pair was
    actually scored, not merely co-members via a chain). A pair scored but with
    no ``pair_evidence`` entry (heuristic-only, no probabilistic model fit) is
    silently skipped rather than padded with an empty placeholder — nothing
    false to show beats a confident-looking blank.
    """
    result: list[dict[str, Any]] = []
    for i, a in enumerate(members):
        for b in members[i + 1 :]:
            key = (a, b) if a < b else (b, a)
            if key in edge_weight and key in pair_evidence:
                result.append(pair_evidence[key])
    return result


def _identity_classes(
    members: list[str],
    records_by_id: dict[str, dict[str, Any]],
    entity_type: str,
    corpus_stats: dict[str, Any] | None = None,
    must_links: list[tuple[str, str]] | None = None,
) -> list[list[str]]:
    """Union-find over the law's POSITIVE merge verdicts (P2-5 granularity,
    P2-4 family): members that are the same fact row (structural duplicate)
    or that the §C law affirmatively merges (equal scope key, brand-owned
    second domain, division at company granularity) are one record — the
    conflict repair may separate classes, never members of one class.
    Everything else separates exactly as the historical full-dissolve repair
    did. Quadratic in the component (repair already is); above the module's
    own ``_LARGE_COMPONENT_THRESHOLD`` (the size repair can already afford)
    the DECIDED part of the verdict union is skipped and
    the repair keeps its historical full-dissolve shape. A merge verdict
    is adopted only when it is AFFIRMATIVE (``merge``): proposals, humans
    and separations add no link.

    ``must_links`` (P2-4c) are edges the scoring layer already holds at
    identity weight — recorded law verdicts and full-agreement duplicates.
    They cost nothing to re-derive, so the size cap never excuses cutting
    them: a big component dissolves down to its identity classes, not to
    loose singles.
    """
    root = {m: m for m in members}

    def find(x: str) -> str:
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    def union(x: str, y: str) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            root[rx] = ry

    in_members = root.keys().__contains__
    for a, b in must_links or ():
        if a == b or not (in_members(a) and in_members(b)):
            continue
        # Identity weight is not law proof: a degenerate fit can pin two
        # SCOPED rows that differ ONLY outside the payload (different
        # company scope) at 1.0 full-agreement. Before re-linking what the
        # conflict repair just dissolved, ask the law: a pair it PROVES
        # incompatible (R1-scope mismatch, sibling suffix) is not a class.
        # proven_duplicate answers the common byte-duplicate case without
        # paying a decide_pair call per edge.
        rec_a = records_by_id.get(a, {})
        rec_b = records_by_id.get(b, {})
        if proven_duplicate(entity_type, rec_a, rec_b):
            union(a, b)
            continue
        try:
            if entity_type and proves_incompatible(
                decide_pair(entity_type, rec_a, rec_b, corpus_stats)
            ):
                continue
        except Exception as exc:  # the decider must never break repair
            logger.debug("repair must-link law check failed (%s); kept", exc)
        union(a, b)

    decide_family = len(members) <= _LARGE_COMPONENT_THRESHOLD
    for i, a in enumerate(members):
        rec_a = records_by_id.get(a, {})
        for b in members[i + 1 :]:
            rec_b = records_by_id.get(b, {})
            if proven_duplicate(entity_type, rec_a, rec_b):
                union(a, b)
            elif decide_family:
                try:
                    verdict = decide_pair(entity_type, rec_a, rec_b, corpus_stats)
                except Exception as exc:  # the decider must never break repair
                    logger.debug("repair merge-check failed (%s); no link", exc)
                    verdict = None
                if verdict is not None and verdict.decision == "merge":
                    union(a, b)
    groups: dict[str, list[str]] = {}
    for m in members:
        groups.setdefault(find(m), []).append(m)
    return [sorted(g) for g in groups.values()]


def _partition_component(
    members: list[str],
    edge_weight: dict[tuple[str, str], float],
    records_by_id: dict[str, dict[str, Any]],
    min_cohesion: float = _MIN_COHESION,
    corpus: CorpusEvidence | None = None,
    entity_type: str = "",
    corpus_stats: dict[str, Any] | None = None,
) -> tuple[list[list[str]], int, int]:
    """Split one connected component into defensible clusters.

    ``corpus`` (P6): when given, a conflict is one on a measured exclusive
    field with non-generic values (``_conflicting_exclusives``), the same
    test scoring used; without it, the identity hints decide (P15's gate
    rebuild sees only the band's records, too few to measure sharing).

    ``min_cohesion`` is ``_MIN_COHESION`` unless the match bar sits below it
    (P15: an operator-committed bar): a pair the bar itself admits must not be
    cut again by a stricter cohesion bar.

    Returns (partitions, repaired_flag, cut_flag).
    """
    # ── Repair: conflicting unique identifiers can't share a cluster ──
    # BUG D.2: `{k: v for k, v in rec.items() if not k.startswith("_")}` used
    # to be rebuilt for every (a, b) pair inside the O(n^2) loop below — for
    # member `a`, that is once per every other member in the component
    # instead of once total. Hoisted to a single pass over `members` first;
    # semantics are unchanged, this is a pure constant-factor win.
    fields_by_id = {
        m: {k: v for k, v in records_by_id.get(m, {}).items() if not k.startswith("_")}
        for m in members
    }
    conflict = False
    for i, a in enumerate(members):
        for b in members[i + 1 :]:
            if (
                _conflicting_exclusives(records_by_id.get(a, {}), records_by_id.get(b, {}), corpus)
                if corpus is not None
                else _has_conflicting_identity(fields_by_id[a], fields_by_id[b])
            ):
                conflict = True
                break
            # FIX-12 (§C at the cluster): the decider PROVES members distinct
            # (company-scoped facts of two companies; sibling suffixes like
            # Boeing vs Boeing Mesa Fire Department; a scope-id mismatch). A
            # proven-INCOMPATIBLE pair cannot share a cluster — the same
            # full-split repair the exclusive conflicts use. B1 rules stay
            # out of the cut set: "similarity alone is not identity" refuses
            # proposals, it does not dissolve anchored clusters (P20 c).
            if entity_type:
                try:
                    if proves_incompatible(
                        decide_pair(entity_type, records_by_id.get(a, {}), records_by_id.get(b, {}))
                    ):
                        conflict = True
                        break
                except Exception as exc:  # the decider must never break cluster repair
                    logger.debug("pair adjudication in cluster repair failed (%s); kept", exc)
        if conflict:
            break

    if conflict:
        # The component provably mixes distinct entities. Rather than guess
        # the correct partition, separate every member — leaving duplicates
        # is recoverable, and the matches gate can re-merge deliberately.
        # P2-5 (round 2) refines the granularity: members that are the SAME
        # fact row under the structural duplicate law (same scope, identical
        # R1 payload) are identity, not similarity — dissolving them is not
        # "leaving duplicates to be recovered", it IS the over-split the
        # replay measured (relation: zero merges, identity rows apart). The
        # separation therefore happens at structural-duplicate-class
        # granularity. proven_duplicate is False for every company/person
        # pair (identity is never assumed there), so every other entity type
        # keeps the historical full-dissolve byte-for-byte.
        # Scored identity edges (P2-4/4c): pairs the scorer holds at the
        # top of the scale are the law's own verdicts (or full-agreement
        # duplicates) — they link classes no matter the component size, and
        # cost nothing to re-derive: the weight is already on the edge.
        classes = _identity_classes(
            members,
            records_by_id,
            entity_type,
            corpus_stats,
            must_links=[k for k, w in edge_weight.items() if w >= _IDENTITY_WEIGHT],
        )
        return classes, 1, 0

    # ── Cohesion cut: break weak chains ──────────────────────────────
    if min_cohesion <= 0 or _average_linkage(members, edge_weight) >= min_cohesion:
        return [members], 0, 0

    return _split_weakest_link(members, edge_weight, min_cohesion), 0, 1


def _average_linkage(members: list[str], edge_weight: dict[tuple[str, str], float]) -> float:
    """Mean similarity over all member pairs, missing edges counting as 0.

    A chain A-B-C has no A-C edge, so its average is dragged down — which is
    exactly the signal that it is a chain rather than a genuine group.
    """
    if len(members) < 2:
        return 1.0
    total = 0.0
    count = 0
    for i, a in enumerate(members):
        for b in members[i + 1 :]:
            total += edge_weight.get((a, b) if a < b else (b, a), 0.0)
            count += 1
    return total / count if count else 0.0


def _split_weakest_link(
    members: list[str],
    edge_weight: dict[tuple[str, str], float],
    min_cohesion: float = _MIN_COHESION,
) -> list[list[str]]:
    """Drop the weakest edges and re-derive components, recursing as needed."""
    edges = sorted(
        (
            (edge_weight.get((a, b) if a < b else (b, a), 0.0), a, b)
            for i, a in enumerate(members)
            for b in members[i + 1 :]
            if ((a, b) if a < b else (b, a)) in edge_weight
        ),
        reverse=True,
    )
    if not edges:
        return [[m] for m in members]

    # Keep only the strongest edges, then see what components remain.
    strongest = edges[0][0]
    keep = [e for e in edges if e[0] >= strongest - 1e-9]

    parent = {m: m for m in members}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _w, a, b in keep:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    groups: dict[str, list[str]] = {}
    for m in members:
        groups.setdefault(find(m), []).append(m)

    parts = list(groups.values())
    if len(parts) == 1:
        # Every edge was equally strong yet cohesion is still too low —
        # a fully-connected-but-weak group. Separate them.
        return [[m] for m in members]

    result: list[list[str]] = []
    for part in parts:
        if len(part) > 1 and _average_linkage(part, edge_weight) < min_cohesion:
            result.extend(_split_weakest_link(part, edge_weight, min_cohesion))
        else:
            result.append(part)
    return result


def _record_id(rec: dict[str, Any]) -> str:
    """Extract a unique record identifier from a record dict."""
    origin = rec.get("_origin_id", rec.get("origin_id", "unknown"))
    table = rec.get("_origin_table", rec.get("table", "unknown"))
    row_id = rec.get("_origin_id_row", rec.get("id", str(id(rec))))
    return f"{origin}:{table}:{row_id}"
