"""
Configuration loader with Pydantic validation and environment variable resolution.

Loads config.yaml, resolves ${ENV_VAR} placeholders, and validates against Pydantic models.
Origin databases are loaded dynamically via the Gradio UI at runtime and are NOT
part of the config file.

All origin and destination credentials are entered interactively in the UI.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger("merge-engine.utils.config_loader")

# Load .env so ${ENV_VAR} placeholders in config.yaml resolve regardless of
# which module is imported first (client.py also loads it; this just makes
# config_loader independently correct).
try:
    from dotenv import load_dotenv

    # Resolve .env relative to the project root (config_loader.py is at
    # src/utils/config_loader.py), so placeholders resolve regardless of CWD.
    _ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"
    load_dotenv(_ENV_FILE, override=True)
except ImportError:
    # A silent `pass` here once left every ${ENV_VAR} placeholder below
    # unexpanded with zero indication why — see main.py's _init_env for
    # the live incident this was found from.
    logger.warning(
        "python-dotenv is not installed — .env will NOT be loaded. Any "
        "${VAR} placeholder in config.yaml stays unexpanded unless the "
        "real environment variable is already set. Run "
        "`pip install python-dotenv` or `python scripts/bootstrap.py`."
    )


# ---------------------------------------------------------------------------
# Pydantic Models (canonical definitions)
# ---------------------------------------------------------------------------


class DestinationConfig(BaseModel):
    """Configuration for the destination database (PostgreSQL or ClickHouse)."""

    type: str = "postgresql"
    host: str = ""
    port: int = 5432
    user: str = ""
    password: str = ""
    database: str = ""
    schema_name: str = Field(
        default="public",
        alias="schema",
        description="Database schema name",
    )

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        allowed = ("postgresql", "clickhouse")
        if v not in allowed:
            raise ValueError(f"Destination type must be one of {allowed}, got '{v}'")
        return v


class LLMConfig(BaseModel):
    """Configuration for the LLM service."""

    provider: str = "openai"  # "openai" | "azure" | "anthropic"
    model: str
    # Tried in order after ``model`` whenever a call hits a quota/billing
    # error (LLMClient._advance_model) — a same-account retry can't recover
    # from that, so the client moves to the next model instead of failing.
    fallback_models: list[str] = Field(default_factory=list)
    api_key: str
    base_url: str | None = None
    temperature: float = 0.0
    structured_output: bool = True
    # Hybrid-LLM feature gates: heuristics always run; these enable the
    # LLM fallback for borderline entity pairs / unmappable fields.
    entity_resolution_enabled: bool = True
    field_mapping_enabled: bool = True
    # Issue REALUSER#6: these keys existed in config.yaml but were never
    # parsed or forwarded, so workflow LLM calls always ran client defaults
    # (60 s / 2 retries) — fatal on a congested shared inference host where
    # the dependency-analysis prompt legitimately needs minutes.
    timeout: float = 60.0
    max_retries: int = 2
    # Phase A5: the durable second cache layer underneath the always-on
    # in-memory one (src/llm/cache_store.py) -- see that module's docstring.
    persistent_cache_enabled: bool = True
    persistent_cache_ttl_days: int = 30
    persistent_cache_max_rows: int = 50_000

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, v: str) -> str:
        valid = {"openai", "azure", "anthropic"}
        if v not in valid:
            raise ValueError(f"LLM provider must be one of {valid}, got '{v}'")
        return v


class RetryConfig(BaseModel):
    """Retry configuration."""

    max_attempts: int = 3
    backoff: str = "exponential"  # "exponential" | "linear"
    min_backoff_seconds: float = 1.0
    max_backoff_seconds: float = 30.0


class ExtractionConfig(BaseModel):
    """Extraction defaults."""

    default_batch_size: int = 1000


class ScopeConfig(BaseModel):
    """Scope-planning defaults (Phase 4.2's join-graph BFS)."""

    # Longest join-path find_paths will consider from the subject to a
    # dependent table. join_graph.py's own _DEFAULT_MAX_HOPS is the
    # fallback when this config isn't wired through -- kept in sync
    # deliberately (see plan_scope_impl's config-not-supplied path).
    max_hops: int = 6
    # Distinct values sampled per column when verifying a candidate join
    # edge's inclusion dependency (join_graph.py's build_join_graph).
    join_graph_sample_size: int = 500
    # "v2" (the original per-(subject-table, dependent-table) find_paths
    # heuristic) or "v3_discovery" (P-9's policy-capped subgraph traversal,
    # entity_extraction_v3.traverse_subgraph -- reaches every entity within
    # max_hops of the subject in one BFS pass, not just the ones an LLM
    # happened to name). v3_discovery is strictly additive and never
    # raises out to the caller (plan_scope.py's own try/except falls back
    # to the v2 floor on any exception), so it's the default: live-
    # reproduced this session, v2-plus-LLM alone left 11 of 14 Boeing
    # entity families at zero rows (join paths needing 2+ hops -- company
    # financials/industry/investors/relations/... -- that the LLM's answer
    # didn't happen to cover and the one-hop v2 floor doesn't reach).
    engine: str = "v3_discovery"


class MatchingConfig(BaseModel):
    """Entity-resolution blocking/matching tuning knobs (fix-v3 B.1.3)."""

    # pg_trgm GIN-indexed candidate-pair blocking (audit §13 #13). Off by
    # default: it UNIONS with, never replaces, resolve_entities.py's
    # existing Python blocking pass (recall-safe to turn on), but needs
    # pg_trgm available on the destination, so it stays opt-in rather than
    # assumed.
    trigram_blocking_enabled: bool = False
    # Below this many records the existing O(n^2) Python blocking pass is
    # already fast enough — not worth a staging round-trip to the
    # destination for a small entity.
    trigram_blocking_min_records: int = 1000
    # pg_trgm's `%` operator threshold (`set_limit`). 0.6 is conservative —
    # this only *proposes* candidate pairs; scoring is unchanged.
    trigram_similarity_threshold: float = 0.6

    # FIX-05 (2026-12 wave): candidate blocks larger than this are trimmed
    # before pair generation (giant junk blocks were quadratic); the trim is
    # similarity-first — members of exact/near-exact duplicate pairs are
    # never evicted (P2-1 law), and what the cap drops is counted, never
    # silent. OWNER-APPROVED DEFAULT CHANGE (round-2 punch list P2-1): the
    # shipped default is OFF (0) — a real replay showed cap=20 kept only
    # 1.4% of byte-identical duplicate pairs. An operator opts in explicitly.
    block_max_size: int = 0
    # FIX-06: minimum average pairwise linkage a cluster must keep; components
    # held together by weaker links are split. 0.90 is the module's own
    # _MIN_COHESION bar — the key exists so it can actually be tuned/OFFed.
    min_cohesion: float = 0.90
    # FIX-13: floor below which the LLM's "not a match" vote discards a pair.
    # Unset (None) preserves the historical behavior (the pair's band floor).
    llm_veto_floor: float | None = None
    # Decimal places for the evidence components surfaced on a pair record
    # (model=/floor=/llm=). Display-only rounding; lives in config per the
    # p8 law (no new module-level numeric constants in tool modules).
    evidence_decimals: int = 4
    # FIX-01/FIX-07: a registrable domain hosting at least this many DISTINCT
    # normalized names is treated as shared infrastructure (aggregator/dealer
    # hosts), not as identity. Corpus-frequency driven; no name lists.
    aggregator_min_holders: int = 5
    # FIX-03: a degenerate (cannot-reach-the-bands) fit's rule/floor path is
    # capped here — a rule fallback raises pairs out of pure exclusion but
    # never hands out merge certainty. Canonical home of the 0.85 bar (the
    # p8 law: derived from config, not re-typed at the call site).
    degenerate_rule_cap: float = 0.85
    # FIX-15: max parameter movement (match-mass / per-field m) of one extra
    # E/M step beyond the fit's budget that still counts as converged.
    em_convergence_tol: float = 5e-3
    # FIX-10: per-run ceiling on the pair_adjudications records carried in the
    # payload (the COUNTS are always complete; only the itemized list trims).
    max_adjudication_records: int = 500

    # ── Embeddings wave S2: ANN retrieval tier in blocking ──────────────────
    # A pinned embedding model may PROPOSE candidate pairs beside the trigram
    # pass — unioned, deduped, never a replacement, and FS stays the scorer
    # (§2.7 bans embeddings-as-primary-scorer; P22 arm B 0.814 is the receipt).
    # Ships OFF: the recall@budget gate on the golden pairs needs live :8001
    # serving (owner ops; down in this era) and D-53 precedent demands
    # measurement before adoption. Endpoint down while enabled = LOUD skip
    # of this tier, never a degraded-quiet mode.
    ann_blocking_enabled: bool = False
    # Same rationale as the trigram floor: below this size the plain Python
    # blocking pass is already fast enough to not want a model round-trip.
    ann_blocking_min_records: int = 1000
    # Cost cage for the similarity pass: N x dims float32 + row-chunked
    # N x N slabs must stay inside the run's memory discipline (REALUSER
    # RUN_PLAN 10G cage), so beyond this size the tier loudly declines.
    ann_blocking_max_records: int = 50_000
    # Per-record neighbourhood; bounds the union's added pairs at k*N.
    ann_blocking_top_k: int = 10
    # Retrieval cut ONLY (proposes pairs; the laws + FS score decide).
    # This default is a PLACEHOLDER that has never seen the D-53 gate —
    # the live ANN recall gate (tests/eval/test_ann_recall_gate.py) sets
    # the real number; the knob ships OFF so no run consumes it today.
    ann_blocking_similarity: float = 0.80
    # Similarity pass slab width (rows per chunk) — a memory knob, not a
    # precision knob; kept in config per the p8 law (no module numerics).
    ann_blocking_row_chunk: int = 512

    # ── Embeddings wave S3: reranker Tier-1 band adjudicator ─────────────────
    # The reranker is System-1 in front of the LLM (System-2): it may ORDER
    # the review band, and — ONLY behind a gate-measured threshold — auto-
    # merge high-confidence band pairs. It never auto-splits in the shipped
    # default mode, never overrides a decide_pair verdict (law-adverse pairs
    # are untouchable), and its scores round to evidence_decimals before any
    # comparison (served scores drift ±0.0014).
    # "" = off (byte-identical). The owner-endorsed target mode after the
    # c458 gate is auto_merge_only; the thresholds are deliberately UNSET
    # until that gate measures them (dispatch S3 / D-53 law).
    rerank_mode: Literal["", "sort_only", "auto_merge_only", "auto_decide"] = ""
    # ER-service HTTP decision tiers (appcheck 2026-12-31 line audit). Both
    # absent/false = byte-identical to the ratified no-human contract; the
    # deploy overlay enables them only with gate-measured values (D-53).
    er_exact_match_prepass: bool = False
    er_rerank_verify: dict[str, Any] | None = None
    # Wall-time cage: pairs reranked per run (0 = unbounded, for the
    # full-band coverage benchmark only). Default sized so the rerank tier
    # stays far under 10% of the LLM tier's wall time (plan S3.2).
    rerank_max_pairs: int = 2000
    # Calibrate ONLY on raw pre-cap scores against the c458 gate (339 owner
    # pairs); None means "never measured — mode refuses to run", which is
    # the D-53 posture, not a bug to work around.
    rerank_auto_merge: float | None = None
    # auto_decide only: the lower cut. Over-merge is worse than over-split
    # (owner law), so this second threshold is the last thing to ship.
    rerank_auto_split: float | None = None

    # ── Embeddings wave S4: field-mapping shortlist widths (gate payload) ──
    # Shortlists are PROPOSALS ONLY until the p22 bake-off gate is green and
    # the owner ratifies an auto-accept (dispatch S4); these knobs size the
    # ranked lists the bake-off harness reports. map_fields consumes NONE of
    # this today; the rename path is round 4 (FIX-58/F2).
    field_shortlist_top_k: int = 5
    field_shortlist_rerank_n: int = 10


class EmbeddingConfig(BaseModel):
    """Configuration for the embedding endpoint (report §2.22, P22).

    Config + typed access only for now — the retrieve-then-rerank tier that
    reads it is P22's wiring, deliberately not scheduled here (D-53's
    gating lives in the pipeline, not in the loader).
    """

    model: str
    api_key: str = ""
    base_url: str | None = None
    # Same fail-fast rationale as LLMClient's timeout comment: base_url is a
    # private LAN address, silently black-holed from CI.
    timeout: float = 30
    max_retries: int = 2
    # Bound the vector space of stored vectors: a stored vector is only
    # comparable against vectors produced by the same model at the same
    # dimension (changing either means a full re-embed, so bump together).
    dimensions: int = 2560

    @field_validator("dimensions")
    @classmethod
    def validate_dimensions(cls, v: int) -> int:
        if v < 1:
            raise ValueError(f"embedding dimensions must be >= 1, got {v}")
        return v


class RerankerConfig(BaseModel):
    """Configuration for the rerank endpoint (report §2.22, P22).

    The endpoint speaks the Cohere-style ``POST /v1/rerank`` body (vLLM's
    rerank deployment: ``model`` / ``query`` / ``documents`` / ``top_n``),
    verified against the live server 2026-11-23. Scores were initially WRONG
    on short name-vs-name probes (Apple Inc. above an exact company-name
    match, compressed scale) — root cause was a deployment missing Qwen3's
    yes/no-logit scoring + judge template. FIXED server-side 2026-11-25
    (re-verified: name pairs 0.92-0.93 top-1, order-invariant, spread ~0.9;
    docs/inference_rerank_acceptance_2026-11-25.md). Scores are usable as a
    ranking signal now, but any THRESHOLD on them must come from the D-53
    bake-off against ground truth, not from spot probes.
    """

    model: str
    api_key: str = ""
    base_url: str | None = None
    timeout: float = 30
    max_retries: int = 2


class Config(BaseModel):
    """Top-level application configuration."""

    destination: DestinationConfig
    llm: LLMConfig
    retry: RetryConfig = Field(default_factory=RetryConfig)
    extraction: ExtractionConfig = Field(default_factory=ExtractionConfig)
    scope: ScopeConfig = Field(default_factory=ScopeConfig)
    matching: MatchingConfig = Field(default_factory=MatchingConfig)
    # Optional sections: absent config.yaml (older files, test fixtures) must
    # keep loading, and nothing in the current pipeline reads them yet.
    embedding: EmbeddingConfig | None = None
    reranker: RerankerConfig | None = None


# ---------------------------------------------------------------------------
# Unknown-key strictness (FIX-18 / learnings #36)
# ---------------------------------------------------------------------------

# Top-level sections that are deliberately NOT modelled here but are consumed
# raw by their real reader; calling them "unknown" would be a false alarm:
#   splink  -> src/mcp_server/tools/splink_workbench.py (load_raw_config_dict)
_RAW_CONSUMED_SECTIONS = frozenset({"splink"})


def _model_field_names(model: type[BaseModel]) -> set[str]:
    """Names a section may legally use: field names AND validation aliases
    (e.g. ``schema`` for ``schema_name``) — the set Pydantic itself validates
    against, so the warning can never disagree with validation."""
    names: set[str] = set()
    for name, info in model.model_fields.items():
        names.add(name)
        if info.alias:
            names.add(info.alias)
        if info.validation_alias and isinstance(info.validation_alias, str):
            names.add(info.validation_alias)
    return names


def _section_model(annotation: Any) -> type[BaseModel] | None:
    """Unwrap ``Section`` / ``Section | None`` annotations to the model class."""
    candidates = list(getattr(annotation, "__args__", (annotation,)))
    for cand in candidates:
        if isinstance(cand, type) and issubclass(cand, BaseModel):
            return cand
    return None


def _warn_unknown_config_keys(config_data: dict[str, Any]) -> None:
    """Warn, by name, about every config key Pydantic is about to silently
    ignore — the dead-key class REALUSER#6 proved is expensive to find later.
    Warning, not raising: a stale key must cost an operator a log line, never
    a downed app."""
    fields = Config.model_fields
    unknown_sections = [
        key for key in config_data if key not in fields and key not in _RAW_CONSUMED_SECTIONS
    ]
    if unknown_sections:
        logger.warning(
            "config.yaml has unknown top-level section(s): %s — they are "
            "IGNORED (dead keys). Remove them, or model them in "
            "src/utils/config_loader.py.",
            ", ".join(sorted(unknown_sections)),
        )
    for section, value in config_data.items():
        info = fields.get(section)
        if info is None or not isinstance(value, dict):
            continue
        model = _section_model(info.annotation)
        if model is None:
            continue
        known = _model_field_names(model)
        unknown = sorted(k for k in value if k not in known)
        if unknown:
            logger.warning(
                "config.yaml section '%s' has unknown key(s): %s — they are "
                "IGNORED (dead keys). Check the spelling, or remove them.",
                section,
                ", ".join(unknown),
            )


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge *override* into *base*; override values win."""
    result = base.copy()
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result


def _resolve_env_vars(obj: Any) -> Any:
    """Replace ${VAR_NAME} placeholders with environment variable values."""
    pattern = re.compile(r"\$\{(\w+)\}")

    def _replacer(text: str) -> str:
        def _fn(match: re.Match) -> str:
            var_name = match.group(1)
            # Environment variables take final precedence
            env_val = os.environ.get(var_name)
            if env_val is not None:
                return env_val
            # Fall back to placeholder unchanged if not found
            return match.group(0)

        return pattern.sub(_fn, text)

    if isinstance(obj, str):
        return _replacer(obj)
    if isinstance(obj, dict):
        return {k: _resolve_env_vars(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_env_vars(item) for item in obj]
    return obj


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_DEFAULT_CONFIG_PATH = str(Path("config/config.yaml"))

# Part 1.6.A: platform-by-platform overrides live in a gitignored overlay next
# to config.yaml, deep-merged over the committed base. config.yaml stays the
# committed default; a machine's ports/host/base_url/tracing settings go here so
# moving the project to another platform is an edit to one gitignored file, not
# a diff against a tracked one. Written by the Settings page (PUT /api/config/
# platform), never containing secrets (those stay in .env / ${ENV_VAR}).
PLATFORM_OVERRIDES_PATH = Path("config") / "platform_overrides.yaml"

_SECRET_CONFIG_KEYS = ("password", "passwd", "secret", "api_key", "token")


def load_platform_overrides() -> dict[str, Any]:
    """Return the platform overlay dict, or {} if none exists."""
    if not PLATFORM_OVERRIDES_PATH.exists():
        return {}
    with open(PLATFORM_OVERRIDES_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def save_platform_overrides(overrides: dict[str, Any]) -> None:
    """Persist the platform overlay. Secrets are refused, never written."""
    stripped = _strip_config_secrets(overrides)
    PLATFORM_OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(PLATFORM_OVERRIDES_PATH, "w", encoding="utf-8") as fh:
        yaml.safe_dump(stripped, fh, default_flow_style=False, sort_keys=False)


def _strip_config_secrets(value: Any) -> Any:
    """Recursively blank secret-ish values so a config dict is safe to return."""
    if isinstance(value, dict):
        return {
            k: ("" if k.lower() in _SECRET_CONFIG_KEYS and v else _strip_config_secrets(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_strip_config_secrets(v) for v in value]
    return value


def load_raw_config_dict(
    config_path: str | None = None, resolve_env: bool = True
) -> dict[str, Any]:
    """The merged (base + platform overlay) config as a plain dict.

    Unlike :func:`load_config` this does not validate into the Pydantic model —
    it is what the Settings API introspects and returns (secrets stripped by the
    caller). ``resolve_env=False`` keeps ``${VAR}`` placeholders visible so the
    UI can show which values come from the environment.
    """
    config_path = config_path or _DEFAULT_CONFIG_PATH
    with open(config_path, encoding="utf-8") as fh:
        base = yaml.safe_load(fh) or {}
    merged = _deep_merge(base, load_platform_overrides())
    return _resolve_env_vars(merged) if resolve_env else merged


def load_config(
    config_path: str | None = None,
) -> Config:
    """Load, resolve, and validate the application configuration.

    The committed ``config.yaml`` is the base; a gitignored
    ``config/platform_overrides.yaml`` (if present) is deep-merged over it so a
    per-machine setting never requires editing the tracked file. ``${ENV_VAR}``
    placeholders are then resolved.

    Unknown keys are LOUD (FIX-18): Pydantic's default ``extra='ignore'`` used
    to swallow them silently, which is how ``llm.timeout``/``llm.max_retries``
    sat as dead keys for a whole incident while config.yaml documented them as
    live (REALUSER#6, learnings #36). Validation stays lenient — a typo in a
    stale overlay from another machine must not brick the app — but every
    unknown key under a known section, and every unknown top-level section not
    deliberately consumed raw, gets a warning naming it.

    Parameters
    ----------
    config_path : str, optional
        Path to the main YAML config.  Defaults to ``config/config.yaml``.

    Returns
    -------
    Config
        Validated Pydantic configuration model.

    Raises
    ------
    pydantic.ValidationError
        If the configuration fails validation.
    FileNotFoundError
        If the main config file does not exist.
    """
    config_path = config_path or _DEFAULT_CONFIG_PATH

    # Load base config, then deep-merge the gitignored platform overlay over it.
    with open(config_path, encoding="utf-8") as fh:
        config_data = yaml.safe_load(fh) or {}
    config_data = _deep_merge(config_data, load_platform_overrides())

    # Resolve environment variables
    config_data = _resolve_env_vars(config_data)

    _warn_unknown_config_keys(config_data)

    return Config(**config_data)


def build_destination_config(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    schema: str = "public",
) -> DestinationConfig:
    """Build a DestinationConfig from runtime values (e.g., from the UI).

    This is the primary way destination config is created — via user input
    in the Gradio UI, not from the config file.

    Parameters
    ----------
    host : str
        PostgreSQL hostname or IP address.
    port : int
        PostgreSQL port number.
    user : str
        PostgreSQL username.
    password : str
        PostgreSQL password.
    database : str
        Database name.
    schema : str
        Schema name (default: "public").

    Returns
    -------
    DestinationConfig
        Validated destination configuration.
    """
    return DestinationConfig(
        type="postgresql",
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        schema=schema,
    )


def build_origin_config(
    origin_id: str,
    db_type: str,
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    priority: int = 0,
) -> dict[str, Any]:
    """Build an origin config dict from runtime values (e.g., from the UI).

    Origin configs are created dynamically by the user in the Gradio UI.
    They are not stored in config files.

    Parameters
    ----------
    origin_id : str
        Unique identifier for this origin (e.g., "crm", "hr_db").
    db_type : str
        Database type: "postgres" or "mongodb".
    host : str
        Hostname or IP address.
    port : int
        Port number.
    user : str
        Database username.
    password : str
        Database password.
    database : str
        Database name.
    priority : int
        Priority for conflict resolution (higher = preferred source).

    Returns
    -------
    dict
        Origin configuration dictionary.
    """
    return {
        "id": origin_id,
        "type": db_type,
        "connection": {
            "host": host,
            "port": port,
            "user": user,
            "password": password,
            "database": database,
        },
        "priority": priority,
    }
