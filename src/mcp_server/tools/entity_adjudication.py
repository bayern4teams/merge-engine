"""Deterministic pair decider — the owner-adjudicated §C law, as code.

The megacluster wave (wf_c45822d1) lost because *similarity* was allowed to
speak before *scope* and *org identity*: identical labels on facts of two
different companies, edit-distance-1 brand typos on unrelated domains, and
sibling entities sharing a URL root all rode scorer confidence into one
cluster. The adjudication sheet
(``.handoff/REALUSER_adjudication_wf_c45822d1.md`` section C) reduces the
entire lesson to four rules, re-derived from first principles here:

R1 scope gate     company-scoped fact rows carry their company id; a scope
                  mismatch separates BEFORE any similarity, and a payload
                  that cannot prove itself never merges.
R2 org-domain law   name equality is decided on the normalized name (case,
                  punctuation, '&', honorifics, credentials, middle
                  initials, legal-form suffixes removed; token-equal or
                  edit-distance<=2 is "equal"), and the merge PROOF is the
                  registrable org domain of the website — never a raw URL,
                  never the raw host. Different org domains separate; no
                  website on either side is undecided (human), never a
                  silent merge.
R3 sibling guard    same prefix with a divergent suffix is a family, not a
                  duplicate: roman numerals, country/city qualifiers, and
                  org-unit tokens name *other* entities (separate); a pure
                  suffix addition is an alias family (brand-extension words
                  like 'Ventures' stay human — never auto-merge).
B1 name-first guard domain identity NEVER carries when the normalized names
                  disagree. There is no aggregator allowlist anywhere: a
                  shared host is only shared infrastructure once the URL
                  path or the corpus frequency says so, and path evidence
                  alone decides the rest.

Owner law: every rule defaults to separate/human, never to merge; a "merge"
here is only ever issued where positive identity is proven (equal scope key
+ equal payload, or equal scope id), and every same-domain case is at most a
proposal. ``corpus_stats`` (when supplied) arms the holder-frequency hook —
a domain shared by many distinct normalized names is not an identity proof;
``corpus_stats=None`` (the default) keeps every rule byte-identical to the
rules above.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.mcp_server.tools.metadata_classification import detect_column

DECISIONS = frozenset({"merge", "merge_proposal", "separate", "human"})


def _squash_join(tokens: Sequence[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", "".join(str(t) for t in tokens).casefold())


def _canonical_tail(tokens: Sequence[str]) -> tuple[str, ...]:
    """Fold a name tail for the R3 sibling-vs-alias comparison: vocabulary
    abbreviations map onto their expansion and every legal form folds to one
    placeholder, so 'Services Limited' vs the short-form rendering of the same
    words is a PRESENTATION variant, not sibling evidence. Numbered branches
    and org-unit words survive the fold and stay genuine sibling evidence."""
    return tuple(_CANON_LEGAL_FORM if t in _LEGAL_FORMS else _CANON_TOKEN.get(t, t) for t in tokens)


def _tails_are_separator_variants(sa: Sequence[str], sb: Sequence[str]) -> bool:
    """'23WXNE' vs '23WX NE' (or 'XC275DG' vs 'XC275-DG'): the SAME identifier
    re-rendered with different separators — the split-duplicate class from the
    pre-D2 contract. A genuine sibling suffix still differs after squashing,
    so the R3 guard keeps its teeth."""

    return bool(sa) and bool(sb) and _squash_join(sa) == _squash_join(sb)


# Proven-separate law: free-text payload fields (summary/description) count as
# an identity CONFLICT only when their normalized token sets are majority
# disjoint (Jaccard overlap below this). Differently-FORMATTED copies of the
# same payload are review-band noise, never proof of non-identity. The decider
# is deterministic and its bars are pinned by the 339-pair replay acceptance;
# it carries no runtime knob by design.
_FACT_CONFLICT_MIN_OVERLAP = 0.5

# Company-scoped fact types (the ledger's E-list). These rows carry their
# company id on the record, so scope decides before similarity.
SCOPED_TYPES = frozenset(
    {
        "company_location",
        "company_technographic",
        "company_contact",
        "company_employee_category",
        "company_financial",
        "company_investment_round",
        "company_experience",
        "relation_ship_type",
    }
)

# R1 scope key: the company/parent/scope id the fact hangs off. Structural
# id vocabulary only — never source-column specifics beyond the sheet's own
# law vocabulary (the origin's own subject id / related-entity id / relation type / person name
# are the §C law's own words).
_SCOPE_KEY_RE = re.compile(r"(?:company|parent|scope)[_-]?id|id[_-]?(?:company|scope)|^scope$")

# Name normalization (R2/R3): honorifics, post-nominal credentials, and
# legal-form suffixes are presentation, not identity.
# ---------------------------------------------------------------------------
# Name-law vocabulary (FIX-02/09 §C R2-R3): honorific/credential/legal-form
# folds, sibling org-unit guards, brand-extension family guard. These GENERAL
# tokens are DECLARATIVE DATA in config/vocab/entity_name_tokens.yaml — the p6
# law forbids corpus suffix vocabulary inside src code, and the owner law wants
# the engine general, not corpus-tuned. An absent file yields empty vocabularies
# with a loud warning: empty sets only make the decider MORE conservative
# (fewer folds -> more separation), never unsafe.
# ---------------------------------------------------------------------------

logger = logging.getLogger("merge-engine.entity_adjudication")


def _vocab_path() -> Path:
    env = os.environ.get("MERGE_ENGINE_ENTITY_VOCAB")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / "config" / "vocab" / "entity_name_tokens.yaml"


def _load_vocab() -> dict[str, frozenset[str]]:
    path = _vocab_path()
    try:
        import yaml  # type: ignore[import-untyped]  # C5: reason=PyYAML ships no type stubs; approved=owner (fix-wave 2026-12), 2026-12-20; review=2027-12-20

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        logger.warning(
            "entity name-law vocab %s is missing; the decider runs with EMPTY "
            "name-law vocabularies (stricter separation, no folding)",
            path,
        )
        return {}
    except Exception as exc:  # a broken vocab must degrade toward separation
        logger.warning("entity name-law vocab %s failed to load (%s); running empty", path, exc)
        return {}
    return {str(k): frozenset(str(t).casefold() for t in (v or [])) for k, v in raw.items()}


def _load_abbreviations() -> dict[str, str]:
    """The mapping sections of the vocab (expansion -> short form) keep their
    shape; list sections are frozensets. A missing/broken file degrades to an
    empty map — that means no abbreviation folding, i.e. stricter separation."""
    path = _vocab_path()
    try:
        import yaml  # mypy attributes the missing-stubs error to the FIRST import in this module; a second ignore here would be dead

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        abbr = raw.get("abbreviations") or {}
        return {str(k).casefold(): str(v).casefold() for k, v in abbr.items()}
    except Exception:
        return {}


_VOCAB = _load_vocab()

_HONORIFICS = _VOCAB.get("honorifics", frozenset())
_CREDENTIALS = _VOCAB.get("credentials", frozenset())
_LEGAL_FORMS = _VOCAB.get("legal_forms", frozenset())
_ABBREVIATIONS = _load_abbreviations()
# Entity types whose records are pure label rows (dedupe on label equality).
# A pipeline-contract concept, therefore declarative — never a corpus word
# embedded in code (plan-2.4 family law).
_LABEL_TYPES = _VOCAB.get("entity_type_labels", frozenset())
# token -> canonical form: an expansion is its own canonical, a short form
# folds onto its expansion ("svcs" -> "services").
_CANON_TOKEN = {short: full for full, short in _ABBREVIATIONS.items()}
_CANON_TOKEN.update({full: full for full in _ABBREVIATIONS})
_CANON_LEGAL_FORM = "\u00a7legal"  # all legal forms fold to one placeholder
_STOPWORDS = _VOCAB.get("stopwords", frozenset())
_ROMAN_NUMERALS = _VOCAB.get("roman_numerals", frozenset())
# An added suffix naming an org unit means a *branch*, not an alias of the
# parent: '... Fire Department' on the parent's own domain is not the parent.
_ORG_UNIT_TOKENS = _VOCAB.get("org_unit_tokens", frozenset())
# Without one of these the parent + suffix is a distinct venture, so a
# brand-extension alone may not fold two marks into one identity.
_BRAND_EXTENSIONS = _VOCAB.get("brand_extensions", frozenset())
# Leading articles (head_articles in the vocab): skipped when extracting a
# domain's corpus NAME HEAD — grammar is not a brand.
HEAD_ARTICLES = _VOCAB.get("head_articles", frozenset())
# FIX-04: provenance/metadata column-name hints — values in these columns are
# loader bookkeeping, never identity evidence. Consumed by
# resolve_entities._token_keys (blocking), declared here with the rest of the
# name/field vocabulary so src/ carries no hand-fitted word lists (p6 law).
PROVENANCE_KEY_HINTS = _VOCAB.get("provenance_key_hints", frozenset())
_MULTI_LABEL_TLDS = frozenset(
    {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "govt", "res"}
)
_WWW_RE = re.compile(r"^www\d*\.")
_NONWORD_RE = re.compile(r"[^a-z0-9 ]+")
_WS_RE = re.compile(r"\s+")
# ── label-column resolution (round-2 P2-3) ───────────────────────────────
# The old _NAME_KEYS tuple was name-blind on origins that keep the entity's
# name in a differently-labelled column (live investor rows carry it in
# `surfaceform`), and the silence cascaded into B1-unnamed separations. The
# law now reads a declarative, ranked hint list (config/vocab), matches on
# SQUASHED keys (home_page -> homepage, website_url -> site), and refuses any
# column the repo's own ETL-metadata classifier rejects. Absent vocab falls
# back to the historical tuple behaviour, never to "no names".
_NAME_HINT_FALLBACK = ("personname", "fullname", "legalname", "name", "label", "title")
_SITE_HINT_FALLBACK = ("website", "homepage", "domain", "url", "site")
_KEY_SQUASH_RE = re.compile(r"[^a-z0-9]+")


def _load_key_hints(section: str, fallback: tuple[str, ...]) -> tuple[str, ...]:
    """Ordered hint list from the shared vocab file; [] entries dropped,
    missing section falls back LOUDLY (the fallback is the pre-P2-3 law, so
    a missing section degrades exactly, never silently to namelessness)."""
    section_value = _VOCAB_LISTS.get(section) or ()
    if not section_value:
        logger.warning(
            "vocab section %r missing/empty; falling back to the historical hint tuple",
            section,
        )
        return fallback
    return tuple(str(h).casefold() for h in section_value if str(h).strip())


def _load_vocab_lists() -> dict[str, list[str]]:
    """Ordered list sections of the vocab (rank matters for hint lists);
    degrades to {} exactly like _load_vocab, which then routes every hint
    section through its loud fallback."""
    path = _vocab_path()
    try:
        import yaml  # mypy attributes the missing-stubs error to the FIRST import in this module; a second ignore here would be dead

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return {str(k): [str(t) for t in (v or [])] for k, v in raw.items() if isinstance(v, list)}


_VOCAB_LISTS = _load_vocab_lists()
# Leading-token category words (see generic_trade_terms in the vocab):
# names headed by one carry no brand signal for the cross-domain laws.
_GENERIC_TRADE_TERMS = frozenset(
    _load_key_hints("generic_trade_terms", ("satellite", "cable", "television", "telecom"))
)
_NAME_FIELD_RANK = _load_key_hints("name_field_hints", _NAME_HINT_FALLBACK)
_SITE_FIELD_RANK = _load_key_hints("site_field_hints", _SITE_HINT_FALLBACK)


@dataclass(frozen=True)
class Decision:
    """The decider's answer: what to do, which rule said it, and why."""

    decision: str  # merge | merge_proposal | separate | human
    rule: str  # e.g. 'R1-scope', 'R2-domain-diff', 'R3-sibling', 'B1-path'
    rationale: str = ""

    def __post_init__(self) -> None:
        if self.decision not in DECISIONS:
            raise ValueError(f"unknown decision kind: {self.decision!r}")


# ── normalization helpers ────────────────────────────────────────────────


def _words(text: str) -> list[str]:
    s = str(text or "").casefold().replace("&", " and ")
    s = s.replace("/", " ").replace("-", " ")
    return _WS_RE.split(_NONWORD_RE.sub(" ", s).strip())


def _strip_person(tokens: list[str]) -> list[str]:
    """Honorifics, credentials, and bare middle initials are presentation."""
    out = [t for t in tokens if t not in _HONORIFICS]
    out = [t for t in out if t not in _CREDENTIALS]
    if len(out) > 2:
        out = [t for t in out if len(t) > 1 or t == out[-1] or t == out[0]]
        # keep single-letter *first* names (J. R. Smith style kept by position)
        out = [t for i, t in enumerate(out) if len(t) > 1 or i in (0, len(out) - 1) or t == out[-1]]
    return out


def _comparison_tokens(raw: str, *, entity_type: str) -> list[str]:
    """The tokens identity is compared on: person presentation and legal-form
    suffixes removed, stopwords folded."""
    tokens = _strip_person(_words(raw)) if entity_type == "person" else _words(raw)
    if entity_type != "person":
        stripped = [t for t in tokens if t not in _LEGAL_FORMS and t not in _STOPWORDS]
        tokens = stripped or tokens
    else:
        tokens = [t for t in tokens if t not in _STOPWORDS] or tokens
    return tokens


# Typo tolerance for the name-equality law: how many single-character edits
# still count as "the same word". A name-law bar, therefore declared next to
# the name-law vocabularies it belongs to, not buried in a signature default.
_TYPO_MAX_EDIT_DISTANCE = 2


def _edit_distance(a: str, b: str, within: int | None = None) -> int:
    max_d = _TYPO_MAX_EDIT_DISTANCE if within is None else within
    if abs(len(a) - len(b)) > max_d:
        return max_d + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > max_d:
            return max_d + 1
        prev = cur
    return prev[-1]


def _tokens_equal(ta: list[str], tb: list[str]) -> bool:
    """R2 name equality: token-equal, or edit-distance<=2 across equal token
    counts (typo twins).

    R3 precedence carve-out: a differing token that is itself a roman
    numeral or org-unit word is NOT a typo — numbered siblings
    (Concord Technologies I vs V) are one edit apart yet different
    entities, so the sibling guard outranks the typo tolerance.
    """
    if ta == tb:
        return True
    if len(ta) != len(tb):
        return False
    for x, y in zip(ta, tb, strict=True):
        if x != y and (
            x in _ROMAN_NUMERALS
            or y in _ROMAN_NUMERALS
            or x in _ORG_UNIT_TOKENS
            or y in _ORG_UNIT_TOKENS
        ):
            return False
    return _edit_distance("".join(ta), "".join(tb)) <= 2


def _registrable_domain(value: str) -> tuple[str, str]:
    """(registrable org domain, url path) — the website's identity half.

    ``https://www.staraviation.com/about`` and ``staraviation.com`` collapse
    to one registrable domain; the path is kept because the R4 ruling says a
    non-empty path carries identity when names disagree.
    """
    s = str(value or "").strip().casefold()
    if not s:
        return "", ""
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s)
    s = s.split("?", 1)[0].split("#", 1)[0]
    host, _, path = s.partition("/")
    host = _WWW_RE.sub("", host.strip(".")).split("@")[-1].split(":")[0]
    if not host or "." not in host:
        return "", path.strip("/")
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in _MULTI_LABEL_TLDS and len(parts[-1]) == 2:
        host = ".".join(parts[-3:])
    else:
        host = ".".join(parts[-2:])
    return host, path.strip("/")


def _best_hinted_field(rec: dict[str, Any], rank: tuple[str, ...]) -> str:
    """The record's value under the best-ranked hinted column. Keys are
    SQUASHED (casefold, separators gone) so home_page/website_url resolve;
    engine-provenance (``_``-prefixed) and ETL-metadata columns are never
    candidates whatever their name says (metadata_classification owns that);
    whole-word key equality outranks a substring hit, hint rank outranks
    both, key order breaks ties. '' when nothing carries a value."""
    best: tuple[int, int, str, str] | None = None
    for raw_key, val in rec.items():
        key = str(raw_key)
        if key.startswith("_") or not isinstance(val, str) or not val.strip():
            continue
        if detect_column(key):
            continue
        squashed = _KEY_SQUASH_RE.sub("", key.casefold())
        if not squashed:
            continue
        hit = next((i for i, h in enumerate(rank) if squashed == h), None)
        if hit is None:
            hit = next((len(rank) + i for i, h in enumerate(rank) if h in squashed), None)
        if hit is None:
            continue
        cand = (hit, 0 if squashed in rank else 1, key.casefold(), val.strip())
        if best is None or cand < best:
            best = cand
    return best[3] if best else ""


def _name_of(rec: dict[str, Any]) -> str:
    return _best_hinted_field(rec, _NAME_FIELD_RANK)


def _site_of(rec: dict[str, Any]) -> tuple[str, str]:
    value = _best_hinted_field(rec, _SITE_FIELD_RANK)
    return _registrable_domain(value) if value else ("", "")


def _same_site(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Site-URL identity for the twin law: the same address after scheme,
    www and trailing-slash normalization. Deliberately NOT registrable-domain
    equality — that erases the subdomains which separate firms living on one
    generic host."""
    sa = _best_hinted_field(a, _SITE_FIELD_RANK)
    sb = _best_hinted_field(b, _SITE_FIELD_RANK)
    if not sa or not sb:
        return False

    def _n(s: str) -> str:
        s = str(s).casefold().strip()
        s = re.sub(r"^https?://", "", s)
        s = re.sub(r"^www\.", "", s)
        return s.rstrip("/")

    return bool(_n(sa)) and _n(sa) == _n(sb)


def _lower_keys(rec: dict[str, Any]) -> dict[str, Any]:
    return {str(k).casefold(): v for k, v in rec.items()}


# ── R1 machinery ─────────────────────────────────────────────────────────


def _scope_value(rec: dict[str, Any]) -> str:
    low = _lower_keys(rec)
    for key, val in low.items():
        if "related" in key or "relation" in key:
            continue
        if _SCOPE_KEY_RE.search(key) and str(val or "").strip():
            return str(val).strip()
    return ""


def _first_by_keys(rec: dict[str, Any], hints: tuple[str, ...]) -> str:
    low = _lower_keys(rec)
    for key in sorted(low):
        if any(h in key for h in hints):
            val = low[key]
            if val is not None and str(val).strip():
                return str(val).strip()
    name = _name_of(rec)
    return name.strip()


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _payload_status(
    rec_a: dict[str, Any], rec_b: dict[str, Any], entity_type: str
) -> tuple[str, str]:
    """('equal'|'differ'|'unproven', detail) for the scoped payload.

    'unproven' means the record does not carry the fact columns at all —
    absence of evidence, never evidence of sameness (the owner law: an
    empty payload never merges).
    """
    if entity_type == "company_contact":
        va, vb = (
            _first_by_keys(rec_a, ("contact", "phone")),
            _first_by_keys(rec_b, ("contact", "phone")),
        )
        if va and vb:
            da, db = _digits(va), _digits(vb)
            if len(da) >= 7 and len(db) >= 7:
                return ("equal", va) if da == db else ("differ", f"{va} vs {vb}")
        return ("equal", va) if va and va == vb else ("unproven", "")
    if entity_type == "company_location":
        va, vb = _first_by_keys(rec_a, ("address",)), _first_by_keys(rec_b, ("address",))
        if not (va and vb):
            return "unproven", ""

        def _norm(s: str) -> str:
            return re.sub(r"\s+", " ", s).casefold().strip(" .,")

        return ("equal", va) if _norm(va) == _norm(vb) else ("differ", "addresses differ")
    if entity_type == "company_technographic":
        va, vb = _first_by_keys(rec_a, ("technology",)), _first_by_keys(rec_b, ("technology",))
        if not (va and vb):
            return "unproven", ""
        return ("equal", va) if va.casefold() == vb.casefold() else ("differ", va)
    if entity_type == "company_employee_category":
        va, vb = (
            _first_by_keys(rec_a, ("category", "employee")),
            _first_by_keys(rec_b, ("category", "employee")),
        )
        if not (va and vb):
            return "unproven", ""
        return ("equal", va) if va.casefold() == vb.casefold() else ("differ", va)
    if entity_type in ("company_financial", "company_investment_round"):
        hints = (
            ("year", "amount", "currency")
            if entity_type == "company_financial"
            else ("date", "amount", "round")
        )
        low_a, low_b = _lower_keys(rec_a), _lower_keys(rec_b)

        def pick(low: dict[str, Any], hints: tuple[str, ...]) -> tuple[str, ...]:
            out = []
            for h in hints:
                for key in sorted(low):
                    if h in key:
                        out.append(str(low[key] or "").strip().casefold())
                        break
                else:
                    out.append("")
            return tuple(out)

        fa, fb = pick(low_a, hints), pick(low_b, hints)
        if not any(fa) or not any(fb):
            return "unproven", ""
        return ("equal", str(fa)) if fa == fb else ("differ", f"{fa} vs {fb}")
    if entity_type == "company_experience":
        pa = _first_by_keys(rec_a, ("person",))
        pb = _first_by_keys(rec_b, ("person",))
        ra = _first_by_keys(rec_a, ("role", "position", "title", "occupation"))
        rb = _first_by_keys(rec_b, ("role", "position", "title", "occupation"))
        if not (ra and rb):
            return "unproven", ""
        if ra.casefold() != rb.casefold():
            return "differ", f"role {ra!r} vs {rb!r}"
        if pa and pb and pa.casefold() != pb.casefold():
            return "differ", "person differs"
        return "equal", ra
    if entity_type == "relation_ship_type":
        # R4: relation edges cluster on the EDGE KEY (own id, related id,
        # relationtype). Surfaceform is a canonicalization attribute and is
        # never consulted as evidence.
        low_a, low_b = _lower_keys(rec_a), _lower_keys(rec_b)

        def edge_key(low: dict[str, Any]) -> tuple[str, str, str]:
            own = _scope_value(low)
            related = ""
            rtype = ""
            for key in sorted(low):
                val = str(low[key] or "").strip()
                if not val:
                    continue
                if "related" in key:
                    related = related or val
                elif "relation" in key and "type" in key:
                    rtype = rtype or val
            return own, related, rtype

        ea, eb = edge_key(low_a), edge_key(low_b)
        if not (ea[1] and ea[2] and eb[1] and eb[2]):
            return "unproven", ""
        return ("equal", str(ea)) if ea == eb else ("differ", f"edge key {ea} vs {eb}")
    return "unproven", ""


def proven_duplicate(entity_type: str, a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Structural duplicate law for scoped fact rows (round-2 P2-5): same
    scope key AND an identical R1 payload is IDENTITY, not similarity. The
    scorer may rank such a pair below the review band when the fitted model
    is degenerate (small record sets), but the law does not take its orders
    from the fit — 'R1-scope mismatch decides before similarity' cuts both
    ways: identity does too. Only ever True for SCOPED_TYPES whose payload
    comparison is exact; company/person entities stay on the scored path
    (equal names are not structural identity — R2-fact-conflict law)."""
    if entity_type not in SCOPED_TYPES:
        return False
    scope_a, scope_b = _scope_value(a), _scope_value(b)
    if not (scope_a and scope_a == scope_b):
        return False
    status, _ = _payload_status(a, b, entity_type)
    return status == "equal"


def _decide_scoped(entity_type: str, a: dict[str, Any], b: dict[str, Any]) -> Decision:
    scope_a, scope_b = _scope_value(a), _scope_value(b)
    status, detail = _payload_status(a, b, entity_type)
    if scope_a and scope_b:
        if scope_a != scope_b:
            return Decision(
                "separate",
                "R1-scope",
                f"{entity_type} facts of two different companies ({scope_a} vs {scope_b}); "
                "scope mismatch decides before similarity",
            )
        if status == "equal":
            return Decision(
                "merge", "R1-duplicate", f"same scope {scope_a}, identical payload ({detail})"
            )
        if status == "differ":
            return Decision(
                "separate", "R1-payload", f"same scope {scope_a}, different payload ({detail})"
            )
        return Decision(
            "separate",
            "R1-unproven",
            f"same scope {scope_a} but the payload is not carried on the pair — an unproven "
            "fact row is never a true duplicate",
        )
    # Scope id missing on at least one side: the fact row cannot be placed
    # under one company. §C/§R4: a matching surface form without a scope key
    # is a label echo, never an identity proof (P90/P236 class) — separate.
    if status == "differ":
        return Decision("separate", "R1-payload", f"payload mismatch ({detail})")
    if status == "equal":
        return Decision(
            "separate",
            "R1-scope-unproven",
            "payloads match but the scope key is absent — the same label can hang off "
            "different companies; identity is unproven, and unproven is not merge",
        )
    return Decision("separate", "R1-unproven", "no scope key and no comparable payload")


# ── R2 / R3 / B1 machinery ───────────────────────────────────────────────


def _is_aggregator(domain: str, corpus_stats: dict[str, Any] | None) -> bool:
    """Holder-frequency hook (shared with the FIX-01 scorer cap): a domain
    hosting many DISTINCT NAME HEADS is shared infrastructure (dealer
    sites, aggregator directories), not one organization's identity.

    P2-4 (round 2): the count is of HEADS (first tokens), not raw name
    variants — one authorized-retailer operation scraped into 265
    storefront pages is ONE holder (the sheet keeps them: C1), while a
    dealer hub wearing 29 different firm names is 29 (the sheet splits
    them). A family domain whose rows majority opens on the head that IS
    its own label ('dish' on dish.com) is the brand's own real estate and
    is never demoted, whatever it hosts.

    Default-off: with no corpus stats supplied the rule stays silent and the
    registrable-domain law applies as written. No hardcoded aggregator lists
    anywhere — this is the only way a domain gets demoted.
    """
    if not corpus_stats or not domain:
        return False
    head_counts = corpus_stats.get("domain_head_counts") or {}
    heads = head_counts.get(domain)
    floor = corpus_stats.get("aggregator_min_holders", 5)
    if domain in set(corpus_stats.get("domain_family_domains") or ()):
        return False
    return isinstance(heads, (int, float)) and heads >= floor


def _prefix_alias(ta: list[str], tb: list[str]) -> tuple[list[str], list[str], list[str]] | None:
    """(common prefix, suffix_a, suffix_b) when one name extends the other
    with PURE suffix addition; None when the tails diverge."""
    lcp = 0
    for x, y in zip(ta, tb, strict=False):
        if x != y:
            break
        lcp += 1
    sa, sb = ta[lcp:], tb[lcp:]
    if sa and sb:
        return None
    if lcp == 0:
        return None
    return ta[:lcp], sa, sb


def _conflicting_facts(a: dict[str, Any], b: dict[str, Any]) -> str:
    """A payload CONFLICT proves non-identity only when the texts describe
    genuinely different things. The first version failed any two
    differently-formatted sources apart (word-list inequality = 'different'
    for the same product written twice) and silently removed true duplicates
    from the review band — the pre-D2 contract's family category caught it.
    Proven-separate law: majority-disjoint token sets conflict; heavy overlap
    is formatting noise, stays unproven (human), never separate.
    """
    low_a, low_b = _lower_keys(a), _lower_keys(b)
    for key in ("summary", "description"):
        va, vb = str(low_a.get(key) or "").strip(), str(low_b.get(key) or "").strip()
        if not (va and vb):
            continue
        ta = set(_NONWORD_RE.sub(" ", va.casefold()).split())
        tb = set(_NONWORD_RE.sub(" ", vb.casefold()).split())
        union = ta | tb
        if not union:
            continue
        if len(ta & tb) / len(union) < _FACT_CONFLICT_MIN_OVERLAP:
            return key
    return ""


def _domain_owned_by(domain: str, tokens: Sequence[str]) -> bool:
    """True when the domain's leading label OPENS with the brand token —
    structural evidence of ownership rather than description. Hyphens,
    underscores and dots are word separators; everything else is stripped to
    alphanumerics. 'starsatellite' is owned by 'star'; 'weknowdish' is not
    owned by 'dish' — it front-loads other words, the reseller tell."""
    label = re.split(r"[._-]", domain.strip().lower())[0]
    label = "".join(ch for ch in label if ch.isalnum())
    brand = "".join(ch for ch in tokens[0] if ch.isalnum()) if tokens else ""
    return bool(brand) and len(brand) >= 3 and label.startswith(brand)


def _domain_carries_name(domain: str, tokens: Sequence[str]) -> bool:
    """True when the domain's leading label IS the brand (sld == brand token,
    'dish' @dish.com) or spells the FULL squashed name exactly
    ('generaldynamics' @generaldynamics.com). Deliberately NOT containment:
    two firms of one trade each suffix the same generic name into their own
    host ('satelliteservices' + 'ofdaytona' / + 'llc') — both domains merely
    CONTAINING the name is the keep-separate class (the pinned Daytona
    shape), while a bare-brand or name-exact host is the owner's primary."""
    if not tokens:
        return False
    label = re.split(r"[._-]", domain.strip().lower())[0]
    label = "".join(ch for ch in label if ch.isalnum())
    brand = "".join(ch for ch in tokens[0] if ch.isalnum())
    squashed = "".join("".join(ch for ch in t if ch.isalnum()) for t in tokens)
    return label == brand or (len(squashed) >= 4 and label == squashed)


def decide_pair(
    entity_type: str,
    a: dict[str, Any],
    b: dict[str, Any],
    corpus_stats: dict[str, Any] | None = None,
) -> Decision:
    """Adjudicate one candidate pair under the §C law.

    ``entity_type`` is the ER entity (``company``, ``person``,
    ``company_investor``, or one of the ``SCOPED_TYPES`` fact rows).
    ``corpus_stats`` optionally arms the holder-frequency hook
    (``{"domain_name_counts": {domain: n_distinct_names}}``); the default
    ``None`` preserves the rules exactly.
    """
    a = a or {}
    b = b or {}
    if entity_type in SCOPED_TYPES:
        return _decide_scoped(entity_type, a, b)

    raw_a, raw_b = _name_of(a), _name_of(b)
    if not raw_a and not raw_b:
        # NEITHER side carries a name: the decider has zero identity material
        # and no right to speak — this is absence of proof, not proof of
        # distinct (owner law: proven-distinct is evidence, unproven is only
        # 'do not merge'). The scorer's field evidence owns such pairs (the
        # I-10 single-field affiliation shape lives entirely here).
        return Decision(
            "human",
            "B1-unnamed",
            "no name on either side — the decider is silent, the field evidence decides",
        )
    if not raw_a or not raw_b:
        return Decision(
            "separate", "B1-unnamed", "a pair with no name on one side carries no identity evidence"
        )

    ta = _comparison_tokens(raw_a, entity_type=entity_type)
    tb = _comparison_tokens(raw_b, entity_type=entity_type)
    dom_a, path_a = _site_of(a)
    dom_b, path_b = _site_of(b)
    scope_a, scope_b = _scope_value(a), _scope_value(b)

    # Presentation-equality WITHOUT the typo tolerance _tokens_equal carries:
    # the cross-domain laws below merge on identity of name, and a typo twin
    # is a near-name, not the same name (the dish.com x weknowdish.com
    # AUTO-KEEP-SEPARATE class is exactly equal-typo names on rival domains).
    strict_equal = bool(ta) and bool(tb) and (ta == tb or _squash_join(ta) == _squash_join(tb))

    # R3 person law: given-name mismatch on a shared surname separates even
    # when the surname is rare (Eren Ozmen vs Fatih Ozmen).
    if (
        entity_type == "person"
        and len(ta) >= 2
        and len(tb) >= 2
        and ta[-1] == tb[-1]
        and ta[0] != tb[0]
    ):
        return Decision(
            "separate",
            "R3-person-given-name",
            f"shared surname {ta[-1]!r} with different given names ({ta[0]!r} vs {tb[0]!r}) — family members, not duplicates",
        )

    # R2: different registrable org domains separate — always, whatever the
    # names do, except an explicit equal scope id (same row in the source).
    if dom_a and dom_b and dom_a != dom_b and not (scope_a and scope_a == scope_b):
        # R2-brand-domains (P2-4): a brand owner keeps rows on MORE THAN ONE
        # registrable domain of its own (Star Satellite on two of its hosts;
        # the sheet's brand cores span dish.com + dishnetwork.com). The law
        # admits that class ONLY when the name is strictly equal, the name
        # carries at least two tokens (a bare single-word brand is far too
        # generic to bind across domains), neither domain is an aggregator,
        # BOTH domains are owned by the brand (their leading label opens
        # with the brand token — 'starhomeservices' and 'starsatellite' do,
        # 'weknowdish' does NOT: the retailer domain front-loads its own
        # words, which is the structural tell of a reseller, not an owner),
        # and at least one domain spells the full name. Brand-owner vs
        # retailer (the sheet's worst over-merge) cannot pass this test.
        if (
            entity_type == "company"
            and strict_equal
            and len(ta) >= 2
            and ta[0] not in _GENERIC_TRADE_TERMS
            and not _is_aggregator(dom_a, corpus_stats)
            and not _is_aggregator(dom_b, corpus_stats)
            and _domain_owned_by(dom_a, ta)
            and _domain_owned_by(dom_b, ta)
            and (_domain_carries_name(dom_a, ta) or _domain_carries_name(dom_b, ta))
        ):
            return Decision(
                "merge",
                "R2-brand-domains",
                f"strictly-equal name {ta!r} owned on both domains ({dom_a} and {dom_b} "
                "both open with the brand token, one spells the full name) — the brand's "
                "own second host, not a retailer",
            )
        # R2-brand-twin-domains (P2-4d, sheet C0/C6): the SAME presentation
        # of one multi-token company name carried on two domains that BOTH
        # open with the name's own brand token. The sheet's brand cores span
        # exactly this shape (dish.com + dishnetwork.com; starhomeservices
        # .com + starsatellite.net). Every rival class fails it: a reseller
        # front-loads its own words ('weknowdish' opens with 'we'), a dealer
        # page sits on a demoted aggregator, and a look-alike needs two firms
        # to share the full name AND brand-owned hosts. No typo tolerance,
        # no name-in-domain spelling needed — the name equality does the work
        # the owner's eye does.
        if (
            entity_type == "company"
            and strict_equal
            and len(ta) >= 2
            and ta[0] not in _GENERIC_TRADE_TERMS
            and not _is_aggregator(dom_a, corpus_stats)
            and not _is_aggregator(dom_b, corpus_stats)
            and _domain_owned_by(dom_a, ta)
            and _domain_owned_by(dom_b, ta)
        ):
            return Decision(
                "merge",
                "R2-brand-twin-domains",
                f"identical company name {ta!r} on the brand's own domains ({dom_a} and "
                f"{dom_b} both open with the brand token) — one firm, two hosts",
            )
        return Decision(
            "separate",
            "R2-domain-diff",
            f"typo/equal name on different org domains ({dom_a} vs {dom_b}) — brand vs retailer pattern",
        )

    if scope_a and scope_a == scope_b:
        return Decision(
            "merge", "R2-scope-equal", f"identical scope id {scope_a} — same record in the source"
        )

    # Presentation-invariant name equality: '23WXNE' vs '23WX NE' (one
    # identifier, different separators) is the SPLIT duplicate class — token
    # lists differ, the squashed identifier does not. Same rule as the R3
    # tail check, applied to the whole name.
    equal_names = _tokens_equal(ta, tb) or (
        bool(ta) and bool(tb) and _squash_join(ta) == _squash_join(tb)
    )

    if dom_a and dom_b and dom_a == dom_b:
        if (
            entity_type == "company"
            and raw_a
            and raw_b
            and _NONWORD_RE.sub("", raw_a.casefold()) == _NONWORD_RE.sub("", raw_b.casefold())
            and _same_site(a, b)
        ):
            # R2-domain-twin (P2-4, tightened by the Widget fixture): the
            # PRESENTATION-identical name on the SAME normalized site is one
            # fact scraped twice — clause (f)'s byte-duplicate class. Same
            # REGISTRABLE domain is not enough: generic hosts (example.com,
            # shared gov/university infrastructure) front many firms whose
            # registrable domain is identical and whose names can be too. §B1 demotes host proof only ACROSS
            # names; identical facts are duplicates, not strangers sharing
            # an address, so this merges even on a demoted shared host
            # (dealer #29 bare vs bare is one storefront, never two firms).
            # Name VARIANTS (Ltd vs Limited, typo twins) are not twins —
            # they keep the proposal/demoted paths below.
            return Decision(
                "merge",
                "R2-domain-twin",
                f"name-identical rows on {dom_a} — the same record scraped twice",
            )
        if _is_aggregator(dom_a, corpus_stats):
            holders = (corpus_stats or {}).get("domain_head_counts", {}).get(dom_a)
            return Decision(
                "human",
                "B1-aggregator",
                f"{dom_a} hosts {holders} distinct name heads — "
                "shared infrastructure, domain identity demoted",
            )
        if equal_names:
            return Decision(
                "merge_proposal",
                "R2-same-domain",
                f"name-equal on one registrable domain {dom_a}; proposal, never silent auto-merge",
            )
        alias = _prefix_alias(ta, tb)
        if alias is not None:
            _common, sa, sb = alias
            added = sa or sb
            added_canon = [t for t in _canonical_tail(added) if t != _CANON_LEGAL_FORM]
            if added_canon and set(added_canon) & _ROMAN_NUMERALS:
                return Decision(
                    "separate",
                    "R3-sibling",
                    f"suffix {added!r} names a numbered sibling on shared domain {dom_a} — a branch, not an alias",
                )
            if added_canon and set(added_canon) & _ORG_UNIT_TOKENS and entity_type == "company":
                # R3-family-unit (P2-4): the sheet keeps a parent's divisions
                # and facilities AT COMPANY GRANULARITY — 'Boeing' together
                # with its Defense/Commercial/fire-service rows, all rows on
                # the one registrable domain. A roman/numbered branch still
                # separates above; a PERSON's org-unit tail keeps the old
                # sibling separation (only companies have divisions).
                return Decision(
                    "merge",
                    "R3-family-unit",
                    f"org-unit suffix {added!r} on shared domain {dom_a} — a division of the "
                    "same firm at company granularity, per the keep-groups",
                )
            if added_canon and set(added_canon) & _ORG_UNIT_TOKENS:
                return Decision(
                    "separate",
                    "R3-sibling",
                    f"suffix {added!r} names an org unit on shared domain {dom_a} — a branch, not an alias",
                )
            if added_canon and set(added_canon) & _BRAND_EXTENSIONS:
                if (
                    entity_type == "company"
                    and len(added_canon) >= 2
                    and not _is_aggregator(dom_a, corpus_stats)
                ):
                    # R2-domain-family (P2-4): a MULTI-TOKEN suffix addition
                    # on the firm's own (non-aggregator) registrable domain
                    # names a division, not a brand extension: the keep
                    # groups put 'Boeing' with 'Boeing Satellite Systems'
                    # and 'BOEING INTEGRATED DEFENSE SY' at company
                    # granularity (sheet C7). The human ruling stands where
                    # the domain is demoted infrastructure or the addition
                    # is a single token (bare qualifier — no division tells).
                    return Decision(
                        "merge",
                        "R2-domain-family",
                        f"division suffix {added!r} on firm-owned domain {dom_a} — "
                        "same company at company granularity",
                    )
                return Decision(
                    "human",
                    "R3-brand-extension",
                    f"pure addition {added!r} — brand vs fund is not decidable",
                )
            if (
                entity_type == "company"
                and len(added_canon) >= 2
                and not _is_aggregator(dom_a, corpus_stats)
            ):
                # R2-domain-family (P2-4): same law for suffixes the org-unit
                # vocab has never seen — a division name is not exhaustible
                # by vocabulary; the domain tell is what decides.
                return Decision(
                    "merge",
                    "R2-domain-family",
                    f"division suffix {added!r} on firm-owned domain {dom_a} — "
                    "same company at company granularity",
                )
            return Decision(
                "merge_proposal", "R2-alias-suffix", f"alias family on {dom_a} (adds {added!r})"
            )
        # Names disagree on a shared host: §B1 — a shared host carries NO
        # identity across names (dealer29 bare/bare separates; boeing_mesa
        # separates on path divergence). The URL paths ride on the verdict as
        # the mechanism label the §R4 ruling asks for.
        # R3-family-shared-head (P2-4): the §B1 demotion exists because
        # SHARED HOSTS HOST MANY FIRMS (the directory/dealer class). When the
        # domain is not an aggregator and both names open with the SAME brand
        # token ('Boeing Commercial Airplane' beside 'Boeing Satellite
        # Systems' on boeing.com), the sheet keeps them together at company
        # granularity — sibling divisions of one firm, not two firms. An
        # aggregator domain never gets this benefit of the doubt.
        if (
            entity_type == "company"
            and ta
            and tb
            and ta[0] == tb[0]
            and len(ta[0]) >= 3
            and (set(ta) & _ROMAN_NUMERALS) == (set(tb) & _ROMAN_NUMERALS)
            and not _is_aggregator(dom_a, corpus_stats)
        ):
            return Decision(
                "merge",
                "R3-family-shared-head",
                f"names opening with the same brand token {ta[0]!r} on non-aggregator "
                f"domain {dom_a} — sibling divisions of one firm at company granularity",
            )
        return Decision(
            "separate",
            "B1-name-disagree",
            f"names disagree on shared domain {dom_a} (paths {path_a!r} vs {path_b!r}) "
            "— a shared host carries no identity across names",
        )

    if bool(dom_a) != bool(dom_b):
        # R2-name-in-domain (P2-4): the sheet's General Dynamics keep-group
        # is 'General Dynamics' rows on the official host plus case-only
        # variants whose website field is EMPTY. Proof asymmetry separates
        # UNLESS the present domain literally spells the strict-equal name:
        # a page of its own named firm is the firm's own record, not another
        # firm's coincidence ('generaldynamics.com' carries 'General
        # Dynamics'; an unrelated 'Apple' with no site is NOT admitted
        # against 'applepiecafe.com', which does not carry the name).
        dom = dom_a or dom_b
        if (
            entity_type == "company"
            and strict_equal
            and len(ta) >= 2
            and not _is_aggregator(dom, corpus_stats)
            and _domain_carries_name(dom, ta)
        ):
            return Decision(
                "merge",
                "R2-name-in-domain",
                f"strictly-equal name {ta!r} with one empty website, the other domain "
                "spelling that name — the firm's own row missing its own URL",
            )
        return Decision(
            "separate",
            "R2-domain-one-sided",
            "one side carries an org domain, the other none — proof asymmetry, default no-merge",
        )

    # Neither side carries a website: no org proof exists for anyone.
    if entity_type == "person":
        if equal_names:
            return Decision(
                "merge_proposal", "R2-person-name", "person names equal after presentation strip"
            )
        alias = _prefix_alias(ta, tb)
        if alias is not None:
            _common, sa, sb = alias
            added = sa or sb
            if added and set(added) & _BRAND_EXTENSIONS:
                return Decision("human", "R3-brand-extension", f"pure addition {added!r}")
            return Decision("merge_proposal", "R2-alias-suffix", f"alias family (adds {added!r})")
        return Decision("separate", "B1-name-disagree", "person names disagree with no org proof")

    if entity_type in _LABEL_TYPES:
        # The label-dedupe law applies to the entity types the pipeline
        # declares LABEL tables (config/vocab `entity_type_labels`); absence
        # of the section only loses dedupe proposals, never merges.
        if equal_names:
            return Decision("merge_proposal", "R2-label-dedupe", "labels equal — vocabulary dedupe")
        return Decision("separate", "R2-label-dedupe", "labels differ")

    if equal_names:
        conflict = _conflicting_facts(a, b)
        if conflict:
            return Decision(
                "separate",
                "R2-fact-conflict",
                f"identical label with non-matching {conflict} payload — firms trading under one label",
            )
        return Decision(
            "human", "R2-no-domain", "names equal but no website evidence either side — undecided"
        )

    alias = _prefix_alias(ta, tb)
    if alias is not None:
        _common, sa, sb = alias
        added = sa or sb
        added_canon = [t for t in _canonical_tail(added) if t != _CANON_LEGAL_FORM]
        if added_canon and (
            set(added_canon) & _ROMAN_NUMERALS or set(added_canon) & _ORG_UNIT_TOKENS
        ):
            return Decision(
                "separate", "R3-sibling", f"suffix {added!r} names a sibling/org unit, not an alias"
            )
        if added_canon and set(added_canon) & _BRAND_EXTENSIONS:
            return Decision(
                "human",
                "R3-brand-extension",
                f"pure addition {added!r} — brand vs fund is not decidable",
            )
        if len(alias[0]) >= 2 or len(added) <= 1:
            return Decision(
                "merge_proposal",
                "R2-alias-suffix",
                f"colloquial/legal alias family (adds {added!r})",
            )

    # Divergent tails after a shared prefix: a family of DIFFERENT entities
    # (the Directorate class, city/state qualifier twins) — separate.
    lcp = 0
    for x, y in zip(ta, tb, strict=False):
        if x != y:
            break
        lcp += 1
    if lcp >= 2:
        tail_a, tail_b = _canonical_tail(ta[lcp:]), _canonical_tail(tb[lcp:])
        if tail_a == tail_b:
            # The tails are the SAME words in two spellings (abbreviation /
            # legal-form renderings) — presentation, not identity evidence.
            # With no org proof either side this is undecided, never separate.
            return Decision(
                "human",
                "R2-name-partial",
                "tails agree after abbreviation/legal-form folding — spelling variant, no proof",
            )
        if not _tails_are_separator_variants(ta[lcp:], tb[lcp:]) and not _tokens_equal(
            ta[lcp:], tb[lcp:]
        ):
            # _tokens_equal carries the pinned typo tolerance: same word with
            # an edit-distance <=2 spelling (Molecular/Molekular — the I-10
            # fuzzy-recall class) is NOT family evidence, while numerals and
            # org-unit words are explicitly not typos there, so numbered
            # siblings still separate.
            return Decision(
                "separate",
                "R3-sibling",
                f"shared prefix of {lcp} tokens with divergent suffixes {ta[lcp:]!r} vs {tb[lcp:]!r}",
            )

    # No website either side and no positive conflict signal. §R2: absence of
    # org proof decides NOTHING — a plausible abbreviation alias ("Acme
    # International Corp" ~ "Acme Intl Corporation") is undecided, not
    # disproven: human, so the band/LLM machinery still gets its honest look.
    # But divergent tails carrying ORG-UNIT words or several extra tokens are
    # the Directorate family (P4): different bureaus of one apparatus, not a
    # shorter spelling of the same body — those separate.
    shared = set(ta) & set(tb)
    only_a = set(ta) - shared
    only_b = set(tb) - shared
    if shared and len(only_a) <= 1 and len(only_b) <= 1:
        # An ORG-UNIT qualifier on exactly one tail ("Acme" vs "Acme
        # Division") is a branch — separate. But two tails that are the SAME
        # word in two spellings ("Labs" vs "Laboratories", "Intl" vs
        # "International") are an abbreviation, not a qualifier.
        org_veto = bool(only_a & _ORG_UNIT_TOKENS or only_b & _ORG_UNIT_TOKENS)
        abbrev = False
        if len(only_a) == 1 and len(only_b) == 1:
            wa, wb = next(iter(only_a)), next(iter(only_b))
            # same word, two spellings: shared stem of >=3 chars ("labs" /
            # "laboratories", "intl" / "international")
            abbrev = min(len(wa), len(wb)) >= 3 and wa[:3] == wb[:3]
        if not org_veto or abbrev:
            return Decision(
                "human",
                "R2-name-partial",
                "names partially align but no website/scope evidence exists either side — undecided",
            )
    return Decision(
        "separate",
        "B1-name-disagree",
        "no normalized-name, alias, scope, or domain identity — similarity alone is not identity",
    )


# ── public helpers consumed by the scorer / clustering side ──────────────

# Rules that POSITIVELY prove two records are different entities. Cluster
# repair cuts only on these (absence of proof — 'unproven' — never cuts a
# cluster; it only refuses a merge). The distinction is the owner law:
# proven-distinct is evidence, unproven is merely "do not merge".
PROVEN_SEPARATE_RULES = frozenset(
    {
        "R1-scope",
        "R1-payload",
        "R2-domain-diff",
        "R2-domain-one-sided",
        "R2-fact-conflict",
        "R3-sibling",
        "R3-person-given-name",
        "B1-name-disagree",
        "B1-path",
        "B1-unnamed",
    }
)


def proves_distinct(decision: Decision) -> bool:
    """True when the decision is positive proof of NON-identity.

    Used by cluster repair (FIX-12): a cluster may stand on unproven pairs,
    but it cannot survive a pair the §C law proves distinct."""
    return (
        decision.decision == "separate" and decision.rule.split(":", 1)[0] in PROVEN_SEPARATE_RULES
    )


def registrable_site(rec: dict[str, Any]) -> tuple[str, str]:
    """(registrable org domain, url path) of a record's website, or ("", "")."""
    return _site_of(rec or {})


def name_of(rec: dict[str, Any]) -> str:
    """The record's identity name under the decider's key law."""
    return _name_of(rec or {})


def is_aggregator_domain(domain: str, corpus_stats: dict[str, Any] | None) -> bool:
    """Holder-frequency demotion (FIX-01/FIX-07 shared hook): True when the
    supplied corpus stats show ``domain`` hosting at least
    ``aggregator_min_holders`` distinct normalized names. Default-off when no
    stats are supplied; no allowlist is ever consulted."""
    return _is_aggregator(domain, corpus_stats)


def weak_name_agreement(
    name_a: str | None, name_b: str | None, entity_type: str = "company"
) -> bool:
    """The FIX-01 precondition for trusting a domain: the names must at least
    weakly agree — normalized-equal, typo-equal, or sharing one exact
    (non-stopword, non-legal-form) identity token. Two unrelated trading
    names that merely host the same dealer site agree on nothing here, so a
    shared domain without this is never deterministic identity."""
    raw_a, raw_b = str(name_a or ""), str(name_b or "")
    if not raw_a.strip() or not raw_b.strip():
        return False
    ta = _comparison_tokens(raw_a, entity_type=entity_type)
    tb = _comparison_tokens(raw_b, entity_type=entity_type)
    if _tokens_equal(ta, tb):
        return True
    return bool(set(ta) & set(tb))


# Narrower class for CLUSTER repair: rules that prove two records cannot be
# one entity even when other machinery anchored them together (a shared
# deterministic id, a strong scorer edge). B1 rules ("similarity alone is not
# identity") refuse a merge *proposal*; they are not proof that an already
# anchored pair is two entities, and name coherence has always been a flag,
# not a cut (P20 decision c) — so they never dissolve a cluster.
CLUSTER_CUT_RULES = PROVEN_SEPARATE_RULES - {"B1-name-disagree", "B1-path", "B1-unnamed"}


def proves_incompatible(decision: Decision) -> bool:
    """True when the decision proves two records cannot share one cluster."""
    return decision.decision == "separate" and decision.rule.split(":", 1)[0] in CLUSTER_CUT_RULES
