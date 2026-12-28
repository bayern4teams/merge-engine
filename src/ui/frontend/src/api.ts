// Thin fetch wrappers around the FastAPI backend. All calls are relative
// ("/api/...") so the same code works served same-origin from FastAPI or
// via the Vite dev proxy.

export interface DiscoverResult {
  connected: boolean;
  error: string | null;
  databases: string[];
  schemas: string[];
  tables: string[];
  table_columns: Record<string, Array<{ name: string; type: string; nullable: boolean }>>;
  table_row_counts: Record<string, number>;
}

export interface OriginConfig {
  id: string;
  type: string;
  connection: {
    host: string;
    port: number;
    user: string;
    password: string;
    database: string;
  };
  priority: number;
}

export interface DestinationConfig {
  type: string;
  host: string;
  port: number;
  user: string;
  password: string;
  database: string;
  schema?: string;
}

export interface RecentItem {
  type: string;
  connection: Record<string, any>;
  label: string;
  priority?: number;
}

export interface MappingRow {
  entity_type: string;
  source_field: string;
  action: string;
  dest_column: string;
  confidence: number;
  origin_id?: string;
  table?: string;
  is_coalesced?: boolean;
  reason?: string;
  // Phase 6.2: the destination table this field actually lands on. Usually
  // the entity's own table, but map_fields_impl's widened family search
  // can target a sibling table instead (e.g. Company.totalInvestment ->
  // finance.amount) -- surfaced here so a cross-table mapping is visible,
  // not indistinguishable from a same-table one.
  dest_table?: string;
}

export interface ColumnDependency {
  child_origin: string;
  child_table: string;
  child_column: string;
  parent_origin: string;
  parent_table: string;
  parent_column: string;
  rationale?: string;
}

export interface InterruptData {
  node: string;
  title: string;
  data: Record<string, any>;
  // Content hash of `data`, set by WorkflowManager._build_interrupt_data.
  // Changes only when the gate's actual content does, unlike `data` itself
  // (a fresh object on every poll's JSON round-trip) — see MappingBody's
  // sync effect for why that distinction matters.
  payload_version?: string;
}

export interface WorkflowStatus {
  status: string;
  interrupt_data?: InterruptData | null;
  current_interrupt_node?: string | null;
  skipped_gates?: Record<string, string>;
  summary?: Record<string, any>;
  // Set by the manager when the run failed / completed-with-skips
  // (workflow_manager.get_workflow_status); a failed run's reason text.
  error?: string;
  warning?: string;
}

async function post<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json();
}

async function get<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(res.statusText);
  return res.json();
}

async function put<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json();
}

export function testConnection(body: {
  conn_type: string;
  host: string;
  port: number;
  user: string;
  password: string;
  database: string;
  schema_name?: string;
}): Promise<DiscoverResult> {
  return post("/api/connections/test", body);
}

export function getRecent(): Promise<{
  recent_origins: RecentItem[];
  recent_destinations: RecentItem[];
}> {
  return get("/api/connections/recent");
}

export function addRecent(
  kind: "origin" | "destination",
  item: Record<string, any>
): Promise<{ kind: string; items: RecentItem[] }> {
  return post("/api/connections/recent", { kind, item });
}

export interface ProfileSummary {
  name: string;
  description: string;
  user_request: string;
  entities: string[];
  pins: string[];
  updated_at: string;
}

// Part 1.6.A: run-by-run overrides submitted from the Pipeline screen's
// Advanced panel. Every field is optional -- omitting one leaves the
// file-loaded (or platform-overridden) default untouched for this run.
export interface RunConfig {
  model?: string;
  fallback_models?: string[];
  temperature?: number;
  entity_resolution_enabled?: boolean;
  field_mapping_enabled?: boolean;
  batch_size?: number;
  /** Gate names (a subset of REVIEW_GATES) to resume through automatically
   * instead of pausing for human review. Empty/omitted pauses at every gate,
   * same as before this existed. */
  auto_approve_gates?: string[];
}

// The gate names REVIEW_GATES actually contains (graph.py), kept in sync by
// hand -- "handle_error" is deliberately excluded, its resume semantics
// aren't a plain approve.
export const REVIEW_GATES = [
  "human_review_deps",
  "human_review_scope",
  "human_review_matches",
  "human_review_mappings",
  "human_final_approval",
] as const;

export const GATE_LABELS: Record<string, string> = {
  human_review_deps: "Dependency review",
  human_review_scope: "Scope confirmation",
  human_review_matches: "Entity match review",
  human_review_mappings: "Field mapping review",
  human_final_approval: "Final approval",
};

// FIX-57 (ruling O-4): the scope-mode wire contract, shared with REST
// (WorkflowStart.merge_target) and MCP (start_merge's inputSchema IS the
// same pydantic model). The UI payload below IS this type — no per-surface
// spelling, no drift.
export interface MergeTargetTableRef {
  origin_id: string;
  table: string;
}

export interface MergeTarget {
  mode: "named" | "full" | "tables";
  company_name?: string;
  tables?: MergeTargetTableRef[];
}

export function startWorkflow(body: {
  request: string;
  /** Explicit scope contract (FIX-57). When present the backend honors it
   * in code; the LLM cannot widen or re-guess the scope. */
  merge_target?: MergeTarget;
  /** Legacy subject-first spelling (Phase 3.3), kept for old callers: the
   * backend rejects sending BOTH subject and merge_target (typed 422). */
  subject?: string;
  origins: OriginConfig[];
  destination: DestinationConfig;
  /** Replay a saved profile's pinned decisions instead of re-deriving them. */
  profile_name?: string;
  /** Write this run's decisions back to a profile of this name when it ends. */
  save_as_profile?: string;
  /** Ignore tracked watermarks and re-extract every table in full. */
  full_remerge?: boolean;
  /** Per-field survivorship override for this run (e.g. {_default: [...]}). */
  conflict_policy?: Record<string, any>;
  /** Per-entity matching override for this run, keyed by entity type with
   * an optional "_default" entry (target_entities isn't known yet). */
  matching_rules?: Record<string, any>;
  /** Advanced-panel run-by-run overrides. */
  run_config?: RunConfig;
}): Promise<{ thread_id: string; profile_name?: string }> {
  return post("/api/workflow/start", body);
}

// ── Config (Part 1.6.A Settings page) ──────────────────────────────────────

export interface EnvDetail {
  status: "set" | "overridden" | "not_set";
  source: "env" | "session_override" | "not_set";
  masked_value: string;
  is_set: boolean;
}

export interface EffectiveConfig {
  effective: Record<string, any>;
  platform_overrides: Record<string, any>;
  sources: Record<string, Record<string, "override" | "env" | "file">>;
  env_present: Record<string, boolean>;
  env_details?: Record<string, EnvDetail>;
}

export function getConfig(): Promise<EffectiveConfig> {
  return get("/api/config");
}

export function updatePlatformConfig(
  body: Record<string, any>
): Promise<{ platform_overrides: Record<string, any> }> {
  return put("/api/config/platform", body);
}

export function updateEnvOverrides(
  overrides: Record<string, string>
): Promise<{ env_details: Record<string, EnvDetail>; env_present: Record<string, boolean> }> {
  return post("/api/config/env", { overrides });
}

export function resetEnvOverrides(): Promise<{
  env_details: Record<string, EnvDetail>;
  env_present: Record<string, boolean>;
}> {
  return post("/api/config/env/reset", {});
}

// ── Investigation tools (Part 1.6.B) ────────────────────────────────────────
// All four are read-only. None can mutate a run or write to any database.

export interface MatchInspection {
  found: boolean;
  entity_types: string[];
  resolution_stats: Record<string, any>;
  requested_entity_type: string | null;
  clusters: Array<Record<string, any>>;
}

export function getMatches(threadId: string, entityType?: string): Promise<MatchInspection> {
  const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : "";
  return get(`/api/workflow/${threadId}/matches${q}`);
}

export interface RunTimeline {
  found: boolean;
  timings: Record<string, number>;
  entities: Record<string, any>;
  generated_at: string | null;
  cost: { run: Record<string, any>; cache: Record<string, any> };
}

export function getTimeline(threadId: string): Promise<RunTimeline> {
  return get(`/api/workflow/${threadId}/timeline`);
}

export interface SampleResult {
  connected: boolean;
  error: string | null;
  columns: string[];
  rows: Array<Record<string, any>>;
}

export function sampleRows(body: {
  conn_type: string;
  host: string;
  port: number;
  user?: string;
  password?: string;
  database?: string;
  table: string;
  schema_name?: string;
  limit?: number;
}): Promise<SampleResult> {
  return post("/api/explore/sample", body);
}

export interface LineageRow {
  run_id: string;
  entity_type: string;
  cluster_id: string;
  record_a: string;
  record_b: string;
  confidence: number | null;
  method: string | null;
  evidence: Record<string, any> | null;
  decided_by: string | null;
  human_override: string | null;
  created_at: string;
}

export interface LineageResult {
  connected: boolean;
  error: string | null;
  rows: LineageRow[];
}

export function getLineage(body: {
  host: string;
  port: number;
  user?: string;
  password?: string;
  database?: string;
  schema_name?: string;
  search: string;
  entity_type?: string;
  limit?: number;
}): Promise<LineageResult> {
  return post("/api/investigate/lineage", body);
}

export interface GoldenDiff {
  subject: string;
  totals: { golden_rows: number; app_rows: number; matched_rows: number; overall_parity_pct: number };
  families: {
    golden_family_count: number;
    app_family_count: number;
    golden_families: string[];
    app_families: string[];
    missing_families: string[];
  };
  tables: Array<{ table: string; golden_rows: number; app_rows: number; matched: number; parity_pct: number }>;
}

export function getGoldenDiff(subject: string): Promise<GoldenDiff> {
  return get(`/api/runs/diff/golden/${encodeURIComponent(subject)}`);
}

export function listProfiles(): Promise<{ profiles: ProfileSummary[] }> {
  return get("/api/profiles");
}

export async function deleteProfile(name: string): Promise<void> {
  const resp = await fetch(`/api/profiles/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
  if (!resp.ok) throw new Error(await resp.text());
}

export function getStatus(threadId: string): Promise<WorkflowStatus> {
  return get(`/api/workflow/${threadId}/status`);
}

// One answer at the matches gate (P15); undecided pairs are simply not sent.
export interface PairDecision {
  entity_type: string;
  record_ids: Array<string | number>;
  action: "merge" | "keep_separate";
}

// FIX-35 (matches-gate SPLIT control): the shape apply_cluster_decisions
// (src/orchestrator/utils/cluster_edits.py) consumes, carried as
// `cluster_decisions` on the approve feedback. "split" with `groups`
// partitions the cluster exactly as given (a member in no group becomes its
// own cluster); "split" without groups breaks it into one cluster per record.
// "keep" records the review as an explicit confirmation.
export interface ClusterDecision {
  cluster_id: string;
  entity_type: string;
  action: "keep" | "split";
  groups?: Array<Array<string | number>>;
}

// FIX-33 (issue #11): the exact phrase the final-approval gate shows and the
// backend accepts to override a would_fail=True load. Keep in sync with
// _PRELOAD_OVERRIDE_ACK in src/api/main.py.
export const PRELOAD_OVERRIDE_ACK = "I ACKNOWLEDGE THE RISK AND LOAD ANYWAY";

export interface FeedbackOptions {
  mappingEdits?: MappingRow[];
  columnDependencies?: ColumnDependency[];
  scopePlan?: Record<string, any>;
  thresholds?: Record<string, number>;
  pairDecisions?: PairDecision[];
  clusterDecisions?: ClusterDecision[];
  thresholdOverrideAck?: string;
}

export function sendFeedback(
  threadId: string,
  decision: "approve" | "reject",
  opts: FeedbackOptions = {}
): Promise<WorkflowStatus> {
  return post(`/api/workflow/${threadId}/feedback`, {
    decision,
    mapping_edits: opts.mappingEdits ?? null,
    column_dependencies: opts.columnDependencies ?? null,
    scope_plan: opts.scopePlan ?? null,
    thresholds: opts.thresholds ?? null,
    pair_decisions: opts.pairDecisions ?? null,
    cluster_decisions: opts.clusterDecisions ?? null,
    threshold_override_ack: opts.thresholdOverrideAck ?? null,
  });
}

export function abortWorkflow(threadId: string): Promise<{ ok: boolean }> {
  return post(`/api/workflow/${threadId}/abort`, {});
}

// FIX-32 (issue #10): the mount-time re-attach poll. The UI reload used to
// always land on the Setup wizard even though a run was paused at a gate —
// this endpoint tells the app which workflow to re-open; App.tsx calls it on
// mount and hands the id to PipelineScreen, whose normal 2s status poll then
// re-renders the gate card with the live payload.
export interface ActiveWorkflow {
  thread_id: string;
  status: string;
  current_interrupt_node?: string | null;
}

export function getActive(): Promise<{ active: ActiveWorkflow[] }> {
  return get("/api/workflow/active");
}

// ── Part B P-8: metadata graph view ─────────────────────────────────────

export type GraphNodeType = "source" | "database" | "schema" | "table" | "column" | "canonical_field";
export type GraphEdgeType = "contains" | "relationship" | "field_mapping";

export interface GraphNode {
  id: string;
  type: GraphNodeType;
  label: string;
  data: Record<string, any>;
}

export interface GraphEdge {
  source: string;
  target: string;
  edge_type: GraphEdgeType;
  relationship_type: string | null;
  confidence: number | null;
  coverage: number | null;
  origin: string | null;
  review_status: string | null;
  evidence: Record<string, any> | null;
}

export interface MetadataGraphResult {
  connected: boolean;
  error: string | null;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export function getMetadataGraph(body: {
  host: string;
  port: number;
  user?: string;
  password?: string;
  database?: string;
  schema_name?: string;
  run_id?: string;
  min_confidence?: number;
  node_types?: string[];
  source_ids?: string[];
  focus_node_id?: string;
  max_depth?: number;
}): Promise<MetadataGraphResult> {
  return post("/api/metadata-graph", body);
}

// ── B.4 Splink workbench ────────────────────────────────────────────────────
// Thin wrappers over /api/splink/* -- every call takes inline records (the
// workbench tunes on profiled/sampled data, never a spool reference) and,
// past `recommend`, a model_name + version identifying a saved model file
// (S-N): predict/explain/cluster/evaluate all build a fresh linker from that
// saved payload rather than retraining.

export interface SplinkStatus {
  available: boolean;
  version: string | null;
  reason?: string;
  required_major?: number;
  refuse_on_major_mismatch?: boolean;
}

export function splinkStatus(): Promise<SplinkStatus> {
  return get("/api/splink/status");
}

export function splinkRecommend(body: {
  records: Record<string, any>[];
  semantic_types?: Record<string, string> | null;
  pair_budget?: number;
}): Promise<Record<string, any>> {
  return post("/api/splink/recommend", body);
}

export function splinkTrain(body: {
  model_name: string;
  records: Record<string, any>[];
  config: Record<string, any>;
  parent_version?: number | null;
}): Promise<Record<string, any>> {
  return post("/api/splink/train", body);
}

export function splinkPredict(body: {
  model_name: string;
  version: number;
  records: Record<string, any>[];
  match_threshold?: number;
  exclude_threshold?: number;
  review_limit?: number;
}): Promise<Record<string, any>> {
  return post("/api/splink/predict", body);
}

export function splinkExplain(body: {
  model_name: string;
  version: number;
  records: Record<string, any>[];
  record_a: Record<string, any>;
  record_b: Record<string, any>;
}): Promise<Record<string, any>> {
  return post("/api/splink/explain", body);
}

export function splinkCluster(body: {
  model_name: string;
  version: number;
  records: Record<string, any>[];
  match_probability_threshold?: number;
}): Promise<Record<string, any>> {
  return post("/api/splink/cluster", body);
}

export function splinkEvaluate(body: {
  model_name: string;
  version: number;
  records: Record<string, any>[];
  labelled_pairs: any[][];
  current_threshold?: number;
  recall_floor?: number;
  precision_floor?: number;
}): Promise<Record<string, any>> {
  return post("/api/splink/evaluate", body);
}

export interface SplinkModelVersionSummary {
  version: number;
  status: string;
  parent_version: number | null;
  splink_version: string;
  created_at: string;
  is_active: boolean;
}

export function splinkListModels(): Promise<{
  models: Array<{ model_name: string; versions: SplinkModelVersionSummary[] }>;
}> {
  return get("/api/splink/models");
}

export function splinkGetModelVersion(name: string, version: number): Promise<Record<string, any>> {
  return get(`/api/splink/models/${encodeURIComponent(name)}/versions/${version}`);
}

export function splinkGetActiveConfig(name: string): Promise<Record<string, any>> {
  return get(`/api/splink/models/${encodeURIComponent(name)}/active`);
}

export function splinkActivate(name: string, version: number): Promise<Record<string, any>> {
  return post(`/api/splink/models/${encodeURIComponent(name)}/activate`, { version });
}

export function splinkRollback(name: string): Promise<Record<string, any>> {
  return post(`/api/splink/models/${encodeURIComponent(name)}/rollback`, {});
}

export function splinkArchive(name: string, version: number): Promise<Record<string, any>> {
  return post(`/api/splink/models/${encodeURIComponent(name)}/versions/${version}/archive`, {});
}

export function splinkCompare(
  name: string,
  versionA: number,
  versionB: number
): Promise<Record<string, any>> {
  return post(`/api/splink/models/${encodeURIComponent(name)}/compare`, {
    version_a: versionA,
    version_b: versionB,
  });
}


// ── ER-service registration admin (B6) ─────────────────────────────────
// Mirrors src/orchestrator/er_admin_contract.py (the ONE validator behind
// REST/MCP/UI — law O-4): keep these field names in lockstep with it.
// The ER admin key is typed per session; it is never persisted anywhere.

export interface ErConformanceVerdict {
  ok: boolean;
  missing_tables: string[];
  unknown_tables: string[];
  ledger_note?: string;
  checked_at?: string;
}

export interface ErRegistration {
  registration_id: string;
  name: string;
  client_kind: "enrichment" | "other";
  connection_env: Record<string, string>; // ENV VAR NAMES, never values
  enabled: boolean;
  limits: Record<string, unknown>;
  health: string;
  conformance: ErConformanceVerdict | null;
  mapping?: Record<string, unknown> | null;
  api_key?: string; // present ONLY on register/rotate responses
}

export interface ErRegisterBody {
  name: string;
  connection_env: Record<string, string>;
  client_kind?: "enrichment" | "other";
  limits?: Record<string, unknown>;
  mapping?: Record<string, unknown>;
}

async function erCall<T>(
  method: string,
  path: string,
  key: string,
  body?: unknown
): Promise<T> {
  const headers: Record<string, string> = { "X-API-Key": key };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/v1${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    // surface the SAME words REST/MCP produce (parity law O-4)
    const err = await res.json().catch(() => ({ message: res.statusText }));
    throw new Error(err.message || err.detail || `${res.status}`);
  }
  return res.json();
}

export function erListRegistrations(key: string): Promise<{ registrations: ErRegistration[] }> {
  return erCall("GET", "/registrations", key);
}

export function erRegister(key: string, body: ErRegisterBody): Promise<ErRegistration> {
  return erCall("POST", "/registrations", key, body);
}

export function erSetEnabled(
  key: string,
  ident: string,
  enabled: boolean
): Promise<ErRegistration> {
  return erCall("POST", `/registrations/${encodeURIComponent(ident)}/${enabled ? "enable" : "disable"}`, key, {});
}

export function erRotateKey(key: string, ident: string): Promise<ErRegistration> {
  return erCall("POST", `/registrations/${encodeURIComponent(ident)}/rotate-key`, key, {});
}

export function erSetLimits(
  key: string,
  ident: string,
  limits: Record<string, unknown>
): Promise<ErRegistration> {
  return erCall("POST", `/registrations/${encodeURIComponent(ident)}/limits`, key, { limits });
}

export function erConformanceTest(
  key: string,
  body: ErRegisterBody
): Promise<{ conformance: ErConformanceVerdict }> {
  return erCall("POST", "/registrations/conformance-test", key, body);
}
