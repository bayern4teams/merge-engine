import { Fragment, useEffect, useState } from "react";
import { ColumnDependency, InterruptData, MappingRow, PairDecision, ClusterDecision, PRELOAD_OVERRIDE_ACK } from "../api";
import Tooltip from "./Tooltip";

// Everything a gate body may hand to the approve action; each body fills only
// the slot its node consumes. PipelineScreen.onApprove receives this object.
export interface GateApproval {
  mappingEdits?: MappingRow[];
  columnDependencies?: ColumnDependency[];
  scopePlan?: Record<string, any>;
  thresholds?: Record<string, number>;
  pairDecisions?: PairDecision[];
  clusterDecisions?: ClusterDecision[];
  thresholdOverrideAck?: string;
}

interface GateProps {
  interrupt: InterruptData;
  skippedGates: Record<string, string>;
  busy: boolean;
  onApprove: (approval?: GateApproval) => void;
  onReject: () => void;
}

export default function Gate(props: GateProps) {
  const { interrupt } = props;
  const node = interrupt.node;
  let title = interrupt.title;
  let icon = "🔍";
  if (node === "human_review_deps") icon = "🗂";
  else if (node === "human_review_scope") icon = "🎯";
  else if (node === "human_review_matches") icon = "🔗";
  else if (node === "human_review_mappings") icon = "🧭";
  else if (node === "human_final_approval") icon = "✅";

  return (
    <div className="card gate-card">
      <h3 className="card-title">
        <span>{icon}</span> {title}
      </h3>
      {node === "human_review_deps" && <DependencyBody data={interrupt.data} {...props} />}
      {node === "human_review_scope" && (
        <ScopeBody data={interrupt.data} payloadVersion={interrupt.payload_version} {...props} />
      )}
      {node === "human_review_matches" && <MatchBody data={interrupt.data} {...props} />}
      {node === "human_review_mappings" && (
        <MappingBody
          data={interrupt.data}
          node={node}
          payloadVersion={interrupt.payload_version}
          {...props}
        />
      )}
      {node === "human_final_approval" && (
        <>
          {/* Truth-first (gate UX redesign): the machine's own safety verdict
              (pre_load_gate.would_fail + withheld domains) leads; the
              numbers-being-approved follow. */}
          <PreLoadGate data={interrupt.data} {...props} />
          <SummaryBody data={interrupt.data} skippedGates={props.skippedGates} />
        </>
      )}

      {/* human_review_mappings, human_review_deps and human_review_scope
          render their own approve/reject row — all three need to hand
          onApprove a local edit (mapping rows, custom dependency links,
          the checked/unchecked scope plan respectively) that only their
          own component state holds. */}
      {node !== "human_review_mappings" &&
        node !== "human_review_deps" &&
        node !== "human_review_scope" &&
        node !== "human_review_matches" &&
        node !== "human_final_approval" && <GateButtons {...props} />}
    </div>
  );
}

function GateButtons({
  busy,
  onApprove,
  onReject,
  approveLabel = "Approve",
  approval,
}: Pick<GateProps, "busy" | "onApprove" | "onReject"> & {
  approveLabel?: string;
  approval?: GateApproval;
}) {
  return (
    <div className="btn-row" style={{ marginTop: 18 }}>
      <button
        className="btn btn-success"
        disabled={busy}
        onClick={() => onApprove(approval)}
      >
        ✓ {approveLabel}
      </button>
      <button className="btn btn-danger" disabled={busy} onClick={onReject}>
        ✕ Reject
      </button>
    </div>
  );
}

// ── Dependency gate ─────────────────────────────────────────────────────────

// Bug #3: group the extraction order into tiers — tables with no dependencies
// are Tier 1, tables depending only on Tier 1 are Tier 2, and so on.
function computeTiers(
  order: string[],
  tree: Record<string, string[]>,
): Array<{ tier: number; items: Array<{ entity: string; deps: string[] }> }> {
  const memo: Record<string, number> = {};
  function tierOf(entity: string, seen: Set<string>): number {
    if (memo[entity] != null) return memo[entity];
    if (seen.has(entity)) return 1; // cycle guard — treat as a root
    seen.add(entity);
    const deps = tree[entity] || [];
    const t =
      deps.length === 0 ? 1 : 1 + Math.max(...deps.map((d) => tierOf(d, seen)));
    seen.delete(entity);
    memo[entity] = t;
    return t;
  }
  const byTier: Record<number, Array<{ entity: string; deps: string[] }>> = {};
  for (const entity of order) {
    const t = tierOf(entity, new Set());
    (byTier[t] = byTier[t] || []).push({ entity, deps: tree[entity] || [] });
  }
  return Object.keys(byTier)
    .map(Number)
    .sort((a, b) => a - b)
    .map((t) => ({ tier: t, items: byTier[t] }));
}

// Bug #2: one side (child or parent) of the "Add Custom Dependency Link"
// form — three cascading selects driven by the discovered origin schemas.
function SchemaCascade({
  label,
  originSchemas,
  origin,
  table,
  column,
  onOrigin,
  onTable,
  onColumn,
}: {
  label: string;
  originSchemas: Record<string, Record<string, string[]>>;
  origin: string;
  table: string;
  column: string;
  onOrigin: (v: string) => void;
  onTable: (v: string) => void;
  onColumn: (v: string) => void;
}) {
  const originIds = Object.keys(originSchemas);
  const tables = origin ? Object.keys(originSchemas[origin] || {}) : [];
  const columns = origin && table ? originSchemas[origin]?.[table] || [] : [];
  return (
    <div>
      <label style={{ fontSize: 11, fontWeight: 600, display: "block" }}>{label}</label>
      <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
        <select
          className="mini-input"
          value={origin}
          onChange={(e) => onOrigin(e.target.value)}
        >
          <option value="">Origin…</option>
          {originIds.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
        <select
          className="mini-input"
          value={table}
          disabled={!origin}
          onChange={(e) => onTable(e.target.value)}
        >
          <option value="">Table…</option>
          {tables.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <select
          className="mini-input"
          value={column}
          disabled={!origin || !table}
          onChange={(e) => onColumn(e.target.value)}
        >
          <option value="">Column…</option>
          {columns.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

function DependencyBody({
  data,
  busy,
  onApprove,
  onReject,
}: { data: Record<string, any> } & GateProps) {
  const order: string[] = data.extraction_order || [];
  const tree: Record<string, string[]> = data.dependency_tree || {};
  // Bug #2: {origin_id: {table_name: [column, ...]}} built by the backend
  // from the schema discovery step. Empty on runs resumed from a checkpoint
  // created before this field existed.
  const originSchemas: Record<string, Record<string, string[]>> =
    data.origin_schemas || {};
  const hasSchemas = Object.keys(originSchemas).length > 0;
  const [colDeps, setColDeps] = useState<any[]>(data.column_dependencies || []);

  const [newChildOrigin, setNewChildOrigin] = useState("");
  const [newChildTable, setNewChildTable] = useState("");
  const [newChildCol, setNewChildCol] = useState("");
  const [newParentOrigin, setNewParentOrigin] = useState("");
  const [newParentTable, setNewParentTable] = useState("");
  const [newParentCol, setNewParentCol] = useState("");
  const [newRationale, setNewRationale] = useState("");

  function addDependency() {
    if (!newChildOrigin || !newChildTable || !newChildCol) return;
    if (!newParentOrigin || !newParentTable || !newParentCol) return;
    const entry = {
      child_origin: newChildOrigin,
      child_table: newChildTable,
      child_column: newChildCol,
      parent_origin: newParentOrigin,
      parent_table: newParentTable,
      parent_column: newParentCol,
      rationale: newRationale || "Custom user-defined dependency link",
    };
    setColDeps((prev) => [...prev, entry]);
    setNewChildOrigin("");
    setNewChildTable("");
    setNewChildCol("");
    setNewParentOrigin("");
    setNewParentTable("");
    setNewParentCol("");
    setNewRationale("");
  }

  function removeDependency(index: number) {
    setColDeps((prev) => prev.filter((_, i) => i !== index));
  }

  // Bug #3: structured table grouped by extraction tier.
  const tiers = computeTiers(order, tree);
  let rowNumber = 0;

  return (
    <div>
      <div className="gate-explain">
        Confirm entity extraction order and cross-table column dependencies below. Prerequisites must be extracted before dependent tables.
      </div>
      {data.warning && <div className="banner banner-warn">⚠️ {data.warning}</div>}

      <div className="section-label">
        Extraction Order
        <Tooltip text="The topological sequence in which tables must be extracted so prerequisite entities exist first." />
      </div>
      <div className="table-scroll" style={{ marginBottom: 16 }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Table Name</th>
              <th>Dependencies</th>
              <th>Status</th>
            </tr>
          </thead>
          {tiers.map(({ tier, items }) => (
            <tbody key={tier}>
              <tr>
                <td
                  colSpan={4}
                  style={{
                    fontSize: 11,
                    fontWeight: 700,
                    letterSpacing: "0.04em",
                    textTransform: "uppercase",
                    background: "var(--card-bg, #f8f9fa)",
                    color: "var(--muted-color, #6c757d)",
                    borderBottom: "1px solid var(--border-color, #e0e0e0)",
                    padding: "4px 8px",
                  }}
                >
                  Tier {tier} —{" "}
                  {tier === 1
                    ? "no prerequisites (extract first)"
                    : `depends on Tier ${tier - 1}`}
                </td>
              </tr>
              {items.map(({ entity, deps }) => {
                rowNumber += 1;
                return (
                  <tr key={entity}>
                    <td className="mono muted">{rowNumber}</td>
                    <td className="mono">
                      <strong>{entity}</strong>
                    </td>
                    <td className="mono muted" style={{ fontSize: 12 }}>
                      {deps.length ? deps.join(", ") : "—"}
                    </td>
                    <td>
                      {deps.length === 0 ? (
                        <span
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background: "#d4edda",
                            color: "#155724",
                            border: "1px solid #c3e6cb",
                            fontWeight: 600,
                          }}
                        >
                          root
                        </span>
                      ) : (
                        <span
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background: "#e3f2fd",
                            color: "#1565c0",
                            border: "1px solid #bbdefb",
                            fontWeight: 600,
                          }}
                        >
                          has deps
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          ))}
        </table>
      </div>

      <div className="section-label">Column-Level Prerequisites ({colDeps.length})</div>
      {colDeps.length === 0 ? (
        <p className="muted" style={{ fontSize: 13 }}>
          No explicit column-level dependencies declared.
        </p>
      ) : (
        <div className="table-scroll" style={{ marginBottom: 16 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Child (Dependent)</th>
                <th>Parent (Prerequisite)</th>
                <th>Rationale / Link</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {colDeps.map((d, i) => (
                <tr key={i}>
                  <td className="mono">
                    <strong>{d.child_origin || "origin"}</strong>.{d.child_table}.{d.child_column || "*"}
                  </td>
                  <td className="mono">
                    <strong>{d.parent_origin || "origin"}</strong>.{d.parent_table}.{d.parent_column || "*"}
                  </td>
                  <td className="mono muted" style={{ fontSize: 12 }}>
                    {d.rationale || "Required relationship"}
                  </td>
                  <td>
                    <button
                      className="btn btn-danger"
                      style={{ padding: "2px 6px", fontSize: 11 }}
                      onClick={() => removeDependency(i)}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="section-label">Add Custom Dependency Link</div>
      {!hasSchemas && (
        <div className="banner banner-info" style={{ marginBottom: 8 }}>
          Origin schemas are unavailable for this run, so the dropdowns cannot
          be populated. Approve the tree as-is, or reject and restart the
          workflow to re-discover schemas.
        </div>
      )}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 12,
          background: "var(--card-bg, #f8f9fa)",
          padding: 12,
          borderRadius: 6,
          border: "1px solid var(--border-color, #e0e0e0)",
        }}
      >
        <SchemaCascade
          label="Child (Dependent) Origin, Table & Column"
          originSchemas={originSchemas}
          origin={newChildOrigin}
          table={newChildTable}
          column={newChildCol}
          onOrigin={(v) => {
            setNewChildOrigin(v);
            setNewChildTable("");
            setNewChildCol("");
          }}
          onTable={(v) => {
            setNewChildTable(v);
            setNewChildCol("");
          }}
          onColumn={setNewChildCol}
        />

        <SchemaCascade
          label="Parent (Prerequisite) Origin, Table & Column"
          originSchemas={originSchemas}
          origin={newParentOrigin}
          table={newParentTable}
          column={newParentCol}
          onOrigin={(v) => {
            setNewParentOrigin(v);
            setNewParentTable("");
            setNewParentCol("");
          }}
          onTable={(v) => {
            setNewParentTable(v);
            setNewParentCol("");
          }}
          onColumn={setNewParentCol}
        />

        <div style={{ gridColumn: "1 / -1" }}>
          <input
            className="mini-input"
            placeholder="Rationale / Explanation (e.g. Requires Person record first)"
            value={newRationale}
            onChange={(e) => setNewRationale(e.target.value)}
            style={{ width: "100%" }}
          />
        </div>

        <div style={{ gridColumn: "1 / -1", textAlign: "right" }}>
          <button
            className="btn btn-secondary"
            style={{ fontSize: 12 }}
            onClick={addDependency}
            disabled={!hasSchemas}
          >
            + Add Dependency Link
          </button>
        </div>
      </div>

      {/* Rendered here rather than by the parent Gate, so onApprove gets
          this component's own colDeps — a custom link added above and never
          sent anywhere until this button carries it (Phase 2.4). */}
      <GateButtons busy={busy} onApprove={onApprove} onReject={onReject} approval={{ columnDependencies: colDeps }} />
    </div>
  );
}

// ── Scope gate ──────────────────────────────────────────────────────────────

// Bug #5: one collapsible card per matching record. Collapsed shows the first
// 3 fields inline; expanded shows the full field/value table.
function CandidateCard({ candidate, index }: { candidate: any; index: number }) {
  const [open, setOpen] = useState(false);
  const fields: Array<[string, any]> = Object.entries(candidate.fields || {});
  const preview = fields.slice(0, 3);
  const hasMore = fields.length > preview.length;

  return (
    <div
      style={{
        border: "1px solid var(--border-color, #e0e0e0)",
        borderRadius: 6,
        marginBottom: 8,
        overflow: "hidden",
        background: "var(--card-bg, #fff)",
      }}
    >
      <div
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "flex",
          alignItems: "center",
          gap: 10,
          padding: "8px 12px",
          cursor: "pointer",
          userSelect: "none",
          flexWrap: "wrap",
        }}
      >
        <span style={{ fontSize: 12, color: "var(--muted-color, #6c757d)" }}>
          {open ? "▾" : "▸"} Record {index + 1}
        </span>
        <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>
          {candidate.origin_id}
        </span>
        <span className="mono muted" style={{ fontSize: 12 }}>
          {candidate.table || "Company"}
        </span>
        <span className="mono" style={{ fontSize: 12, color: "var(--muted-color, #6c757d)" }}>
          {preview.map(([k, v]) => `${k}=${String(v)}`).join(",  ")}
          {hasMore ? `,  +${fields.length - preview.length} more` : ""}
        </span>
      </div>
      {open && (
        <div style={{ padding: "4px 12px 10px" }}>
          <table className="data-table" style={{ width: "100%" }}>
            <thead>
              <tr>
                <th style={{ width: "40%" }}>Field Name</th>
                <th>Value</th>
              </tr>
            </thead>
            <tbody>
              {fields.map(([k, v]) => (
                <tr key={k}>
                  <td className="mono">{k}</td>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {v == null ? <em className="muted">null</em> : String(v)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function ScopeBody({
  data,
  payloadVersion,
  busy,
  onApprove,
  onReject,
}: { data: Record<string, any>; payloadVersion?: string } & Pick<
  GateProps,
  "busy" | "onApprove" | "onReject"
>) {
  const subject: string = data.subject || "";
  const candidates: any[] = data.candidates || [];
  const [rows, setRows] = useState<any[]>([]);

  // Keyed on payloadVersion, not `data` itself — same poll-clobbering fix
  // as MappingBody (Phase 2.2): every 2s poll parses a fresh JSON response,
  // so `data` is a new object reference every tick even when the plan
  // hasn't changed. A row's own "enabled" already reflects the backend's
  // default (true, or false for a high_fanout path) the first time it's
  // seen; this effect must not re-fire and silently undo a reviewer's
  // unchecked box just because another poll tick landed.
  useEffect(() => {
    setRows((data.plan || []).map((r: any) => ({ ...r, enabled: r.enabled !== false })));
  }, [payloadVersion]);

  function toggleRow(i: number) {
    setRows((prev) => prev.map((r, idx) => (idx === i ? { ...r, enabled: !r.enabled } : r)));
  }

  function toggleEntity(entityType: string, nextEnabled: boolean) {
    setRows((prev) =>
      prev.map((r) =>
        r.entity_type === entityType && r.mode !== "not_found" ? { ...r, enabled: nextEnabled } : r
      )
    );
  }

  // Rebuild the nested {entities: {entity_type: [...]}} shape
  // human_review_scope's node body expects (it replaces state.scope_plan
  // wholesale with whatever is sent) from the flat, checkbox-edited rows.
  // Recomputed every render — cheap (bounded by schema table count) and
  // keeps it in sync with `rows` without a separate effect.
  const editedEntities: Record<string, any[]> = {};
  for (const r of rows) {
    const { entity_type, ...rest } = r;
    (editedEntities[entity_type] ||= []).push(rest);
  }
  const editedScopePlan = {
    subject,
    subject_entity: data.subject_entity || "company",
    candidates,
    entities: editedEntities,
  };

  return (
    <div>
      <div className="gate-explain">
        This merge is scoped to <strong>{subject}</strong>. Only its records — and the people, products, and associated entities linked to it — will be extracted. Confirm the match and the scope plan below before proceeding. Uncheck any row you don't want extracted — a path spanning two or more one-to-many hops (marked "high fan-out") starts unchecked, since that's exactly the shape that can silently pull in unrelated records.
      </div>

      <div className="section-label">
        Matching {data.subject_entity || "company"} records ({candidates.length})
      </div>
      {candidates.length === 0 ? (
        <div className="muted">
          No preview rows (the origins may be unreachable for a probe) — the plan below still applies.
        </div>
      ) : (
        <div style={{ marginBottom: 16 }}>
          {candidates.slice(0, 20).map((c, i) => (
            <CandidateCard key={i} candidate={c} index={i} />
          ))}
        </div>
      )}

      <div className="section-label">How each entity is scoped</div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th style={{ width: 28 }}></th>
              <th>Entity</th>
              <th>Origin</th>
              <th>Table</th>
              <th>Scoping Mode / Link Path</th>
              <th>Est. Rows</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p, i) => {
              let how = "";
              if (p.mode === "match") {
                how = `name matches "${subject}"`;
              } else if (p.mode === "link") {
                how = `linked via ${(p.columns || []).join(", ")}`;
              } else if (p.mode === "link_via") {
                how = `linked via ${p.via_from_column || ""} -> ${p.via_table || ""} -> ${p.via_to_column || ""}`;
              } else if (p.mode === "link_path") {
                const hops = p.path || [];
                // high_fanout now comes straight from the backend
                // (JoinPath.high_fanout, computed from >= 2 compounding
                // one-to-many hops) -- no more guessing from hop count,
                // which mislabeled a 3-hop all-narrow path and missed a
                // genuine 2-hop/2-fanout one.
                const fanoutTag = p.high_fanout ? " ⚠️ high fan-out" : "";
                how = hops.length
                  ? `${hops.length}-hop join (${p.confidence || "?"}${fanoutTag}): ` +
                    hops
                      .map((h: any) => `${h.from_table}.${h.from_column} -> ${h.to_table}.${h.to_column}`)
                      .join(" -> ")
                  : "linked (path)";
              } else if (p.mode === "not_found") {
                how = p.reason || `No matching or linked table found in ${p.origin_id}`;
              }

              const isNotFound = p.mode === "not_found";
              const prevEntity = i > 0 ? rows[i - 1].entity_type : null;
              const showHeader = p.entity_type !== prevEntity;
              const groupRows = rows.filter((r) => r.entity_type === p.entity_type);
              const selectable = groupRows.filter((r) => r.mode !== "not_found");
              const checkedCount = selectable.filter((r) => r.enabled).length;
              const allChecked = selectable.length > 0 && checkedCount === selectable.length;
              const noneChecked = checkedCount === 0;

              return (
                <Fragment key={i}>
                  {showHeader && (
                    <tr style={{ background: "rgba(0, 0, 0, 0.03)" }}>
                      <td>
                        {selectable.length > 0 && (
                          <input
                            type="checkbox"
                            checked={allChecked}
                            ref={(el) => {
                              if (el) el.indeterminate = !allChecked && !noneChecked;
                            }}
                            onChange={(e) => toggleEntity(p.entity_type, e.target.checked)}
                          />
                        )}
                      </td>
                      <td colSpan={6} className="mono" style={{ fontWeight: 700 }}>
                        {p.entity_type}
                      </td>
                    </tr>
                  )}
                  <tr style={isNotFound ? { background: "rgba(255, 0, 0, 0.03)" } : {}}>
                    <td>
                      {!isNotFound && (
                        <input
                          type="checkbox"
                          checked={!!p.enabled}
                          onChange={() => toggleRow(i)}
                        />
                      )}
                    </td>
                    <td className="mono">{p.entity_type}</td>
                    <td className="mono muted">{p.origin_id}</td>
                    <td className="mono">{p.table}</td>
                    <td className="mono">{how}</td>
                    <td className="mono muted">
                      {typeof p.est_rows === "number" ? p.est_rows.toLocaleString() : "—"}
                    </td>
                    <td>
                      {isNotFound ? (
                        <span
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background: "#fff3cd",
                            color: "#856404",
                            border: "1px solid #ffeeba",
                            fontWeight: 600,
                          }}
                        >
                          ⚠️ Not Found in {p.origin_id}
                        </span>
                      ) : p.enabled ? (
                        <span
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background: "#d4edda",
                            color: "#155724",
                            border: "1px solid #c3e6cb",
                            fontWeight: 600,
                          }}
                        >
                          ✓ Active
                        </span>
                      ) : (
                        <span
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background: "#e2e3e5",
                            color: "#41464b",
                            border: "1px solid #d3d6d8",
                            fontWeight: 600,
                          }}
                        >
                          Excluded
                        </span>
                      )}
                    </td>
                  </tr>
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <GateButtons busy={busy} onApprove={onApprove} onReject={onReject} approval={{ scopePlan: editedScopePlan }} />
    </div>
  );
}

// ── Truth-first renderers (gate UX redesign: the machine's own verdicts go
// FIRST, in the color the machine meant) ──────────────────────────────────────
// Color law (owner): red = engine says WRONG (anomaly/veto/withheld),
// yellow = uncertain, green = machine-confirmed.
const BADGE_STYLES: Record<string, React.CSSProperties> = {
  red: { background: "#f8d7da", color: "#721c24", border: "1px solid #f5c6cb" },
  yellow: { background: "#fff3cd", color: "#856404", border: "1px solid #ffeeba" },
  green: { background: "#d4edda", color: "#155724", border: "1px solid #c3e6cb" },
  gray: { background: "#e2e3e5", color: "#41464b", border: "1px solid #d3d6d8" },
};

function Badge({ kind, children }: { kind: string; children: React.ReactNode }) {
  return (
    <span
      style={{
        fontSize: 11,
        padding: "2px 6px",
        borderRadius: 4,
        fontWeight: 600,
        whiteSpace: "nowrap",
        ...BADGE_STYLES[kind],
      }}
    >
      {children}
    </span>
  );
}

// FIX-30/08: the withheld-domains table. Absence-safe: renders nothing until
// the payload actually carries `withheld_domains`. Accepts either a list of
// per-entity rows or a {entity: row|count} map, and tolerates field aliases,
// so the table lands the moment the producer (load_data/D-agent) ships the
// key in ANY of these shapes:
//   [{entity|entity_type, table?, rows, withheld, reason?, pct?}]
//   {entity: {rows, withheld, reason?} | number}
function normalizeWithheld(raw: any): Array<Record<string, any>> {
  const out: Array<Record<string, any>> = [];
  const push = (entity: string, row: any) => {
    const r = typeof row === "number" ? { withheld: row } : row || {};
    const rows = Number(r.rows ?? r.total_rows ?? 0);
    const withheld = Number(r.withheld ?? r.withheld_rows ?? r.rows ?? 0);
    const pct =
      r.pct != null
        ? Number(r.pct)
        : rows > 0
          ? Math.round((1000 * withheld) / rows) / 10
          : undefined;
    out.push({
      entity,
      table: r.table || "",
      rows,
      withheld,
      reason: r.reason || r.why || "",
      pct,
    });
  };
  if (Array.isArray(raw)) {
    raw.forEach((row, i) =>
      push(String(row?.entity ?? row?.entity_type ?? row?.table ?? `#${i + 1}`), row),
    );
  } else if (raw && typeof raw === "object") {
    Object.entries(raw).forEach(([k, v]) => push(k, v));
  }
  return out;
}

function WithheldDomainsTable({ data }: { data: Record<string, any> }) {
  // Look at both placements the producer may use: gate-payload root, or
  // inside pre_load_gate (the D-agent's natural home for load-side truth).
  const raw = data.withheld_domains ?? (data.pre_load_gate || {}).withheld_domains;
  const rows = raw == null ? [] : normalizeWithheld(raw);
  if (rows.length === 0) return null;
  const totalRows = rows.reduce((s, r) => s + (Number(r.rows) || 0), 0);
  const totalWithheld = rows.reduce((s, r) => s + (Number(r.withheld) || 0), 0);
  const pctAll = totalRows > 0 ? Math.round((1000 * totalWithheld) / totalRows) / 10 : null;
  return (
    <div
      style={{
        border: "1px solid #f5c6cb",
        borderLeft: "4px solid #c0392b",
        borderRadius: 6,
        padding: "10px 12px",
        margin: "12px 0",
        background: "rgba(192, 57, 43, 0.04)",
      }}
    >
      <div style={{ fontWeight: 700, color: "#721c24", marginBottom: 6 }}>
        ✗ Data the loader will NOT write — withheld domains ({rows.length} entit
        {rows.length === 1 ? "y" : "ies"}, {totalWithheld.toLocaleString()} of{" "}
        {totalRows.toLocaleString()} rows
        {pctAll != null ? ` = ${pctAll}% withheld` : ""})
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Entity</th>
              <th>Table</th>
              <th>Rows</th>
              <th>Withheld</th>
              <th>% withheld</th>
              <th>Why withheld</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} style={{ background: "rgba(255, 0, 0, 0.03)" }}>
                <td className="mono">
                  <strong>{r.entity}</strong>
                </td>
                <td className="mono muted">{r.table || "—"}</td>
                <td className="mono">{Number(r.rows).toLocaleString()}</td>
                <td className="mono" style={{ color: "#c0392b", fontWeight: 700 }}>
                  {Number(r.withheld).toLocaleString()}
                </td>
                <td className="mono">{r.pct != null ? `${r.pct}%` : "—"}</td>
                <td className="muted" style={{ fontSize: 12 }}>
                  {r.reason || "reason not stated by the run"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// FIX-34: the anomaly table FIRST, red = machine says WRONG. Absence-safe
// until the matches-gate producer ships `anomalies` (A-agent). Accepted
// shapes per row: {entity_type|entity, cluster_id|id, size|n|member_count,
// mechanism|label|kind, reason|detail|why, evidence|links}. Evidence may be a
// string or {top_names, domains, weakest_edge, ...} — both render.
function normalizeAnomalies(raw: any): Array<Record<string, any>> {
  const out: Array<Record<string, any>> = [];
  const push = (fallbackKey: string, row: any) => {
    if (row == null) return;
    const r = typeof row === "string" || typeof row === "number" ? { reason: String(row) } : row;
    out.push({
      entity: String(r.entity_type ?? r.entity ?? fallbackKey ?? ""),
      cluster_id: String(r.cluster_id ?? r.id ?? ""),
      size: r.size ?? r.n ?? r.member_count ?? null,
      mechanism: String(r.mechanism ?? r.label ?? r.kind ?? ""),
      reason: String(r.reason ?? r.detail ?? r.why ?? ""),
      evidence: r.evidence ?? r.links ?? null,
    });
  };
  if (Array.isArray(raw)) raw.forEach((row) => push("", row));
  else if (raw && typeof raw === "object") Object.entries(raw).forEach(([k, v]) => push(k, v));
  return out;
}

function evidenceText(evidence: any): string {
  if (evidence == null) return "";
  if (typeof evidence === "string") return evidence;
  const parts: string[] = [];
  const list = (key: string, label: string) => {
    const v = evidence[key];
    if (Array.isArray(v) && v.length) parts.push(`${label}: ${v.slice(0, 4).join(", ")}`);
    else if (v != null && v !== "") parts.push(`${label}: ${String(v)}`);
  };
  list("top_names", "top names");
  list("domains", "domains");
  list("weakest_edge", "weakest edge");
  list("reason", "reason");
  if (parts.length === 0) {
    try {
      return JSON.stringify(evidence).slice(0, 160);
    } catch {
      return "";
    }
  }
  return parts.join(" · ");
}

function AnomalyTable({ data }: { data: Record<string, any> }) {
  const raw = data.anomalies ?? (data.pre_load_gate || {}).anomalies;
  const rows = raw == null ? [] : normalizeAnomalies(raw);
  if (rows.length === 0) return null;
  return (
    <div
      style={{
        border: "1px solid #f5c6cb",
        borderLeft: "4px solid #c0392b",
        borderRadius: 6,
        padding: "10px 12px",
        margin: "12px 0",
        background: "rgba(192, 57, 43, 0.04)",
      }}
    >
      <div style={{ fontWeight: 700, color: "#721c24", marginBottom: 6 }}>
        ✗ Machine-flagged anomalies ({rows.length}) — clusters the engine itself says look wrong
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Entity</th>
              <th>Cluster</th>
              <th>Size</th>
              <th>Machine verdict</th>
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a, i) => (
              <tr key={i} style={{ background: "rgba(255, 0, 0, 0.03)" }}>
                <td className="mono">{a.entity || "—"}</td>
                <td className="mono muted" style={{ fontSize: 11 }}>
                  {a.cluster_id ? a.cluster_id.slice(0, 12) + "…" : "—"}
                </td>
                <td className="mono">{a.size != null ? a.size : "—"}</td>
                <td>
                  {a.mechanism ? <Badge kind="red">{a.mechanism}</Badge> : <span className="muted">flagged</span>}
                  {a.reason ? (
                    <span style={{ fontSize: 12, marginLeft: 6 }}>{a.reason}</span>
                  ) : null}
                </td>
                <td className="muted" style={{ fontSize: 12 }}>
                  {evidenceText(a.evidence) || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── Match gate ──────────────────────────────────────────────────────────────

// The three decision classes from the adjudication funnel (REALUSER_
// adjudication §C): everything the deterministic rules R1–R4 decide needs ONE
// group-level acceptance, never 339 clicks. `decision_class` is the contract
// key a pair record carries when the backend has machine-classified it; a
// pair without one is honestly "needs your decision", never silently merged.
type PairClass = "auto_keep_separate" | "auto_merge_candidate" | "needs_human";

function classifyPair(p: any): PairClass {
  const dc = String(p.decision_class ?? p.verdict ?? p.machine_class ?? "").toLowerCase();
  if (/keep|separate|exclude|apart/.test(dc)) return "auto_keep_separate";
  if (/merge/.test(dc)) return "auto_merge_candidate";
  return "needs_human";
}

const CLASS_META: Record<PairClass, { label: string; badge: string; color: string; action: PairDecision["action"] | null }> = {
  auto_merge_candidate: { label: "Machine: merge", badge: "green", color: "rgba(0, 125, 60, 0.05)", action: "merge" },
  auto_keep_separate: { label: "Machine: keep separate (veto)", badge: "red", color: "rgba(192, 57, 43, 0.05)", action: "keep_separate" },
  needs_human: { label: "Needs your decision", badge: "yellow", color: "rgba(255, 193, 7, 0.06)", action: null },
};

function num(v: any): number | null {
  const n = Number(v);
  return v != null && v !== "" && Number.isFinite(n) ? n : null;
}

// Per-pair score components (fixes “high confidence says different???”):
// whenever the pair record carries its parts, show model vs floor vs llm
// instead of one overworked word "confidence". Contract: pair.components =
// {model?, floor?, llm?} or top-level model_score/floor_score/llm_score.
function pairComponents(p: any): Array<[string, number]> {
  const c = p.components || {};
  const out: Array<[string, number]> = [];
  const add = (label: string, v: any) => {
    const n = num(v);
    if (n != null) out.push([label, n]);
  };
  add("model", p.model_score ?? c.model);
  add("floor", p.floor_score ?? c.floor);
  add("llm", p.llm_score ?? c.llm);
  return out;
}

function memberLabel(rec: any): string {
  const f = rec.fields || {};
  const name = f.name || f.companyName || f.personName || f.title;
  return name ? `${rec.record_id} · ${name}` : String(rec.record_id);
}

function memberDomains(rec: any): string[] {
  const out: string[] = [];
  Object.entries((rec && rec.fields) || {}).forEach(([k, v]) => {
    if (!/web|site|url|domain|email/i.test(k) || typeof v !== "string" || !v) return;
    const s = v.trim().toLowerCase();
    const host = s.includes("@") ? s.split("@")[1] : s.replace(/^https?:\/\//, "").split(/[/?#]/)[0];
    if (host && host.includes(".")) out.push(host.replace(/^www\./, ""));
  });
  return out;
}

function memberMatches(rec: any, rule: string, mode: string): boolean {
  if (!rule) return false;
  if (mode === "domain") {
    const needle = rule.replace(/^\./, "").toLowerCase();
    return memberDomains(rec).some((d) => d === needle || d.endsWith("." + needle));
  }
  try {
    const re = new RegExp(rule, "i");
    return Object.entries((rec && rec.fields) || {}).some(([k, v]) => re.test(`${k}=${v}`));
  } catch {
    return false; // invalid regex matches nothing; never take the gate down
  }
}

interface ClusterEdit {
  action: "keep" | "split";
  evicted: string[];
  editing: boolean;
}

function MatchBody({
  data,
  busy,
  onApprove,
  onReject,
}: { data: Record<string, any> } & Pick<GateProps, "busy" | "onApprove" | "onReject">) {
  const clusters: any[] = data.low_confidence_clusters || [];
  const pending: any[] = data.pending_merge_candidates || [];
  const stats = data.auto_match_stats || {};
  const shown = data.pending_merge_shown || {};
  // P15: one answer per pair, keyed by entity + record ids; a pair left
  // unanswered is not sent and stays apart.
  const [answers, setAnswers] = useState<Record<string, PairDecision["action"]>>({});
  // FIX-34: ONE checkbox per machine-decided class accepts the whole group.
  const [groupAck, setGroupAck] = useState<Record<string, boolean>>({});
  // FIX-35: cluster split/evict decisions (apply_cluster_decisions shape).
  const [clusterEdits, setClusterEdits] = useState<Record<string, ClusterEdit>>({});
  // FIX-35: bulk evict-by-rule.
  const [rule, setRule] = useState("");
  const [ruleMode, setRuleMode] = useState<"regex" | "domain">("domain");
  const [ruleEntity, setRuleEntity] = useState("");
  const [ruleApplied, setRuleApplied] = useState<string>("");

  const pairKey = (p: any) => JSON.stringify([p.entity_type, p.record_ids]);
  const clusterKey = (c: any, i: number) =>
    `${c.entity_type || "?"}::${c.cluster_id || "cluster-" + i}`;

  const grouped: Record<PairClass, any[]> = {
    auto_keep_separate: [],
    auto_merge_candidate: [],
    needs_human: [],
  };
  pending.forEach((p) => grouped[classifyPair(p)].push(p));

  const decisions: PairDecision[] = pending
    .map((p) => {
      const cls = classifyPair(p);
      const action =
        answers[pairKey(p)] ?? (groupAck[cls] ? CLASS_META[cls].action : undefined);
      return action
        ? { entity_type: p.entity_type, record_ids: p.record_ids, action }
        : null;
    })
    .filter((d): d is PairDecision => d != null);

  // SPLIT decisions. An evict list that is non-empty and does not take EVERY
  // member is sent as `groups`: [core…, each evicted on its own] — exactly
  // what apply_cluster_decisions partitions; anything unplaced self-partitions
  // server-side, so no member can vanish. A split with no evictions sends no
  // groups, which breaks the cluster into one cluster per record.
  const clusterDecisions: ClusterDecision[] = clusters
    .map((c, i): ClusterDecision | null => {
      const edit = clusterEdits[clusterKey(c, i)];
      if (!edit || !c.cluster_id) return null;
      const members: any[] = (c.records || []).map((r: any) => r.record_id);
      const evicted = edit.evicted.filter((r) => members.includes(r));
      if (edit.action === "keep")
        return {
          cluster_id: String(c.cluster_id),
          entity_type: c.entity_type,
          action: "keep" as const,
        };
      const core = members.filter((r) => !evicted.includes(r));
      const groups =
        evicted.length > 0 && core.length > 0
          ? [core, ...evicted.map((r) => [r])]
          : undefined;
      return {
        cluster_id: String(c.cluster_id),
        entity_type: c.entity_type,
        action: "split" as const,
        groups,
      };
    })
    .filter((d): d is ClusterDecision => d != null);

  function setEdit(key: string, editPatch: Partial<ClusterEdit>) {
    const base: ClusterEdit = { action: "split", evicted: [], editing: false };
    setClusterEdits((prev) => ({
      ...prev,
      [key]: { ...base, ...(prev[key] || {}), ...editPatch },
    }));
  }

  function applyEvictRule() {
    if (!rule) return;
    let touched = 0;
    const next: Record<string, ClusterEdit> = { ...clusterEdits };
    clusters.forEach((c, i) => {
      if (ruleEntity && c.entity_type !== ruleEntity) return;
      const key = clusterKey(c, i);
      const hits: string[] = (c.records || [])
        .filter((rec: any) => memberMatches(rec, rule, ruleMode))
        .map((rec: any) => rec.record_id);
      if (hits.length === 0) return;
      const prev = next[key];
      const base = prev ? prev.evicted : [];
      next[key] = {
        action: "split",
        evicted: Array.from(new Set([...base, ...hits])),
        editing: true,
      };
      touched += hits.length;
    });
    setClusterEdits(next);
    setRuleApplied(
      touched
        ? `Applied: ${touched} member(s) staged for eviction (red) — shown below, adjust or un-check any.`
        : "No cluster member matched that rule.",
    );
  }

  const shownListed = num(shown.listed) ?? pending.length;
  const shownTotal = num(shown.total) ?? shownListed;

  // FIX-36: decision-memory indicator. Contract: payload.decision_memory =
  // {hits, misses, enabled?} (A-agent); a plain decisions_from_memory count is
  // also honored. Absent → no line.
  const dm = data.decision_memory;
  const dmHits = num(dm?.hits) ?? num(data.decisions_from_memory);
  const dmMisses = num(dm?.misses);

  return (
    <div>
      <div className="gate-explain">
        The system already auto-merged high-confidence matches and auto-excluded
        clear non-matches. Only the ambiguous band below needs your judgment —
        and where a deterministic rule already decided a group, one checkbox
        accepts the whole group.
      </div>

      {/* FIX-34 funnel header: every number with its meaning, and the shown
          slice of the band stated outright (339-shown-of-70,542 was never
          said, and operators assumed they were seeing everything). */}
      <div className="banner banner-info">
        <strong>Funnel:</strong>{" "}
        <Badge kind="green">{Number(stats.auto_matched_pairs || 0).toLocaleString()} pairs auto-merged (≥85%)</Badge>{" "}
        <Badge kind="red">{Number(stats.auto_excluded_pairs || 0).toLocaleString()} auto-excluded (&lt;70%)</Badge>{" "}
        <Badge kind="gray">{Number(stats.llm_scored_pairs || 0).toLocaleString()} LLM-scored</Badge>{" "}
        <Badge kind="yellow">
          {shownListed.toLocaleString()} of {shownTotal.toLocaleString()} band pairs shown for your
          decision
        </Badge>{" "}
        · {clusters.length} ambiguous cluster(s) need review
      </div>

      {dmHits != null && (
        <p className="muted" style={{ fontSize: 13, marginTop: 4 }}>
          🧠 Decision memory: <strong>{dmHits.toLocaleString()}</strong> pair decision(s) reused
          from earlier runs{dmMisses != null ? `, ${dmMisses.toLocaleString()} new` : ""}
          {dm?.enabled === false ? " (memory is off)" : ""}.
        </p>
      )}

      {/* Anomaly table FIRST (owner law: the machine's own suspicion leads). */}
      <AnomalyTable data={data} />
      <WithheldDomainsTable data={data} />

      {clusters.length === 0 ? (
        <p className="muted">No ambiguous matches — all clusters were clear.</p>
      ) : (
        <>
          {/* FIX-35 bulk action: evict members matching a rule from every
              (or one) cluster at once — the adjudication sheet's dealer-
              eviction pattern, finally sendable. */}
          <div className="section-label">Bulk evict-by-rule</div>
          <div
            style={{
              display: "flex",
              gap: 8,
              flexWrap: "wrap",
              alignItems: "center",
              marginBottom: 6,
            }}
          >
            <select
              className="mini-input"
              style={{ width: "auto" }}
              value={ruleMode}
              onChange={(e) => setRuleMode(e.target.value as "regex" | "domain")}
            >
              <option value="domain">member domain equals/ends-with</option>
              <option value="regex">regex over member fields</option>
            </select>
            <select
              className="mini-input"
              style={{ width: "auto" }}
              value={ruleEntity}
              onChange={(e) => setRuleEntity(e.target.value)}
            >
              <option value="">all entities</option>
              {Array.from(new Set(clusters.map((c) => c.entity_type).filter(Boolean))).map((e) => (
                <option key={e} value={e}>
                  {e}
                </option>
              ))}
            </select>
            <input
              className="mini-input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder={ruleMode === "domain" ? "e.g. satellite-locations.com" : "e.g. retailer|dealer"}
              value={rule}
              onChange={(e) => {
                setRule(e.target.value);
                setRuleApplied("");
              }}
            />
            <button
              className="btn btn-secondary"
              style={{ fontSize: 12 }}
              disabled={!rule || busy}
              onClick={applyEvictRule}
            >
              Stage eviction
            </button>
          </div>
          {ruleApplied && (
            <p className="muted" style={{ fontSize: 12, margin: "0 0 8px" }}>
              {ruleApplied}
            </p>
          )}

          <div className="section-label">Ambiguous clusters — keep, split, or evict members</div>
          {clusters.map((c, i) => {
            const key = clusterKey(c, i);
            const edit = clusterEdits[key];
            const members: any[] = c.records || [];
            return (
              <div key={key} className="cluster">
                <div className="cluster-head">
                  {c.entity_type} — {members.length || (c.record_ids || []).length} candidate
                  records, confidence {Number(c.confidence || 0).toFixed(2)}
                  {edit && (
                    <span style={{ marginLeft: 8 }}>
                      <Badge kind={edit.action === "split" ? "red" : "green"}>
                        {edit.action === "split"
                          ? edit.evicted.length
                            ? `staged: split, ${edit.evicted.length} evicted`
                            : "staged: split into singletons"
                          : "staged: keep merged"}
                      </Badge>
                    </span>
                  )}
                </div>
                <div className="record-grid">
                  {members.map((rec: any, j: number) => {
                    const evicted = !!edit && edit.evicted.includes(rec.record_id);
                    return (
                      <div
                        key={j}
                        className="record-card"
                        style={
                          evicted
                            ? { borderColor: "#c0392b", background: "rgba(192,57,43,0.08)" }
                            : undefined
                        }
                      >
                        {evicted && <Badge kind="red">evicted → own entity</Badge>}
                        {Object.keys(rec.fields || {}).length === 0 ? (
                          <em className="muted">record {rec.record_id} (fields unavailable)</em>
                        ) : (
                          Object.entries(rec.fields).map(([k, val]) => (
                            <div key={k} className="kv">
                              <strong>{k}:</strong> {String(val)}
                            </div>
                          ))
                        )}
                      </div>
                    );
                  })}
                </div>
                <div className="btn-row">
                  <button
                    className={edit?.action === "keep" ? "btn btn-success" : "btn"}
                    disabled={busy || !c.cluster_id}
                    onClick={() => setEdit(key, { action: "keep", evicted: [], editing: false })}
                  >
                    Keep merged
                  </button>
                  <button
                    className={edit?.action === "split" && !edit.evicted.length ? "btn btn-danger" : "btn"}
                    disabled={busy || !c.cluster_id}
                    onClick={() => setEdit(key, { action: "split", evicted: [], editing: false })}
                  >
                    ✂ Split into singletons
                  </button>
                  <button
                    className={edit?.editing ? "btn btn-danger" : "btn"}
                    disabled={busy || !c.cluster_id || members.length === 0}
                    onClick={() =>
                      setEdit(key, { action: "split", editing: !edit?.editing })
                    }
                  >
                    Evict members…
                  </button>
                  {edit && (
                    <button
                      className="btn btn-ghost"
                      style={{ fontSize: 12 }}
                      disabled={busy}
                      onClick={() => setClusterEdits((prev) => {
                        const next = { ...prev };
                        delete next[key];
                        return next;
                      })}
                    >
                      Clear
                    </button>
                  )}
                </div>
                {edit?.editing && members.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <p className="muted" style={{ fontSize: 12 }}>
                      Check the members that are <strong>NOT</strong> this entity — each becomes its
                      own entity; the rest stay merged:
                    </p>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 16px" }}>
                      {members.map((rec: any) => {
                        const on = edit.evicted.includes(rec.record_id);
                        return (
                          <label key={String(rec.record_id)} style={{ fontSize: 12, minWidth: 200 }}>
                            <input
                              type="checkbox"
                              checked={on}
                              disabled={busy}
                              onChange={() =>
                                setEdit(key, {
                                  action: "split",
                                  editing: true,
                                  evicted: on
                                    ? edit.evicted.filter((r) => r !== rec.record_id)
                                    : [...edit.evicted, rec.record_id],
                                })
                              }
                            />{" "}
                            <span className="mono" style={{ color: on ? "#c0392b" : undefined }}>
                              {memberLabel(rec)}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </>
      )}

      {pending.length > 0 && (
        <div>
          <h4>Pairs not decided automatically — grouped by decision class</h4>
          {data.pending_merge_note && <p className="muted">{data.pending_merge_note}</p>}
          {(Object.keys(grouped) as PairClass[]).map((cls) => {
            const group = grouped[cls];
            if (group.length === 0) return null;
            const meta = CLASS_META[cls];
            return (
              <div
                key={cls}
                style={{ border: "1px solid var(--border-color, #e0e0e0)", borderRadius: 6, padding: 10, marginBottom: 10, background: meta.color }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <Badge kind={meta.badge}>{meta.label}</Badge>
                  <strong style={{ fontSize: 13 }}>{group.length} pair(s)</strong>
                  {meta.action && (
                    <label style={{ fontSize: 12, fontWeight: 600 }}>
                      <input
                        type="checkbox"
                        checked={!!groupAck[cls]}
                        disabled={busy}
                        onChange={(e) => setGroupAck({ ...groupAck, [cls]: e.target.checked })}
                      />{" "}
                      Accept all {meta.action === "merge" ? "merges" : "separations"} in this group
                      — one checkbox, {group.length} decision(s)
                    </label>
                  )}
                </div>
                {group.map((p) => {
                  const comps = pairComponents(p);
                  const answered = answers[pairKey(p)];
                  const groupDecided = meta.action && groupAck[cls];
                  return (
                    <div key={pairKey(p)} style={{ borderTop: "1px dashed var(--border-color, #e0e0e0)", marginTop: 8, paddingTop: 8 }}>
                      <div className="mono muted" style={{ fontSize: 12 }}>
                        {p.entity_type} — confidence {Number(p.confidence || 0).toFixed(2)}
                        {comps.length > 0 && (
                          <>
                            {" · "}
                            {comps.map(([label, v], k) => (
                              <span key={label} style={{ marginRight: 8 }}>
                                {label}={v.toFixed(3)}
                                {k < comps.length - 1 ? "," : ""}
                              </span>
                            ))}
                            <em> (what “confidence” is made of)</em>
                          </>
                        )}
                        {p.mechanism ? <> · mechanism <Badge kind="gray">{String(p.mechanism)}</Badge></> : null}
                      </div>
                      <div className="record-grid">
                        {(p.records || []).map((rec: any, j: number) => (
                          <div key={j} className="record-card">
                            {Object.entries(rec.fields || {}).map(([k, val]) => (
                              <div key={k} className="kv">
                                <strong>{k}:</strong> {String(val)}
                              </div>
                            ))}
                          </div>
                        ))}
                      </div>
                      {(cls === "needs_human" || !groupDecided) && (
                        <div className="btn-row">
                          {(["merge", "keep_separate"] as const).map((action) => (
                            <button
                              key={action}
                              className={answered === action ? "btn btn-success" : "btn"}
                              disabled={busy}
                              onClick={() => setAnswers({ ...answers, [pairKey(p)]: action })}
                            >
                              {action === "merge" ? "Merge" : "Keep separate"}
                            </button>
                          ))}
                          {answered && (
                            <button
                              className="btn btn-ghost"
                              style={{ fontSize: 12 }}
                              disabled={busy}
                              onClick={() => {
                                const next = { ...answers };
                                delete next[pairKey(p)];
                                setAnswers(next);
                              }}
                            >
                              Undo
                            </button>
                          )}
                        </div>
                      )}
                      {groupDecided && !answered && (
                        <p className="muted" style={{ fontSize: 12, margin: "4px 0 0" }}>
                          Will be sent as “{meta.action}” via the group checkbox.
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}
      <div className="btn-row">
        <button
          className="btn btn-success"
          disabled={busy}
          onClick={() => onApprove({ pairDecisions: decisions, clusterDecisions })}
        >
          ✓ Approve
        </button>
        <button className="btn btn-danger" disabled={busy} onClick={onReject}>
          ✕ Reject
        </button>
      </div>
    </div>
  );
}

// ── Mapping gate (editable) ─────────────────────────────────────────────────

// Phase 2.3: "new_column" was removed. The destination schema is a fixed
// contract (CLAUDE.md's "No new destination columns, ever" — the backend's
// apply_mapping_feedback has always hard-rejected this action), so offering
// it here was a dead end: a reviewer could pick it, fill in a name and
// type, click Approve, and be told no. An unmappable field is now always
// "skip", explained by the Reason column below.
const ACTIONS = ["map", "skip"];

function MappingBody({
  data,
  node,
  payloadVersion,
  busy,
  onApprove,
  onReject,
}: { data: Record<string, any>; node: string; payloadVersion?: string } & GateProps) {
  const [rows, setRows] = useState<MappingRow[]>([]);
  const [selectedEntity, setSelectedEntity] = useState<string>("ALL");

  // Keyed on payloadVersion, not `data` itself: every 2s poll parses a
  // fresh JSON response, so `data` is a new object reference every tick
  // even when nothing changed. Depending on the whole object meant this
  // effect re-fired on every poll and wiped whatever the reviewer had just
  // edited. payloadVersion is a string that only changes when the gate's
  // actual content does (see WorkflowManager._build_interrupt_data).
  useEffect(() => {
    setRows((data.mapping_rows || []) as MappingRow[]);
  }, [node, payloadVersion]);

  function update(i: number, patch: Partial<MappingRow>) {
    setRows((prev) => prev.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
  }

  const entities = Array.from(new Set(rows.map((r) => r.entity_type))).filter(Boolean);
  const filteredRows =
    selectedEntity === "ALL" ? rows : rows.filter((r) => r.entity_type === selectedEntity);

  return (
    <div>
      <div className="gate-explain">
        Review every origin field mapping below. Auto-mapped fields are shown upfront. You can filter by Destination Table using the dropdown below.
      </div>
      {data.error && <div className="banner banner-error">✗ {data.error}</div>}

      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
        <label style={{ fontWeight: 600, fontSize: 13 }}>Filter by Destination Table / Entity:</label>
        <select
          className="mini-input"
          style={{ width: "auto", padding: "4px 8px" }}
          value={selectedEntity}
          onChange={(e) => setSelectedEntity(e.target.value)}
        >
          <option value="ALL">All Destination Tables ({rows.length} fields)</option>
          {entities.map((e) => (
            <option key={e} value={e}>
              {e} ({rows.filter((r) => r.entity_type === e).length} fields)
            </option>
          ))}
        </select>
      </div>

      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Dest Table</th>
              <th>Origin</th>
              <th>Source Table</th>
              <th>Source Field</th>
              <th className="mapping-action-col">Action</th>
              <th className="mapping-dest-col">Dest Column</th>
              <th>Reason</th>
              <th>Conf.</th>
            </tr>
          </thead>
          <tbody>
            {filteredRows.map((r, i) => {
              const globalIndex = rows.indexOf(r);
              return (
                <tr key={`${r.entity_type}.${r.origin_id || ""}.${r.table || ""}.${r.source_field}.${i}`}>
                  <td className="mono">
                    {r.dest_table || r.entity_type}
                    {r.dest_table && r.dest_table !== r.entity_type && (
                      <span
                        style={{
                          marginLeft: 6,
                          fontSize: 10,
                          padding: "2px 5px",
                          borderRadius: 4,
                          background: "#e2e3ff",
                          color: "#3730a3",
                          border: "1px solid #c7c9fa",
                          fontWeight: 600,
                        }}
                        title={`Mapped onto a related table (${r.dest_table}), not ${r.entity_type}'s own`}
                      >
                        ↗ cross-table
                      </span>
                    )}
                  </td>
                  <td className="mono muted">{r.origin_id || "—"}</td>
                  <td className="mono muted">{r.table || "—"}</td>
                  <td className="mono">
                    {r.source_field}
                    {r.is_coalesced && (
                      <span
                        style={{
                          marginLeft: 6,
                          fontSize: 10,
                          padding: "2px 5px",
                          borderRadius: 4,
                          background: "#fff3cd",
                          color: "#856404",
                          border: "1px solid #ffeeba",
                          fontWeight: 600,
                        }}
                        title="Multiple origin columns map to this same destination column"
                      >
                        ⚡ Coalesced
                      </span>
                    )}
                  </td>
                  <td className="mapping-action-col">
                    <select
                      className="mini-input"
                      value={r.action}
                      onChange={(e) => update(globalIndex, { action: e.target.value })}
                    >
                      {ACTIONS.map((a) => (
                        <option key={a} value={a}>
                          {a}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="mapping-dest-col">
                    <input
                      className="mini-input"
                      value={r.dest_column}
                      disabled={r.action !== "map"}
                      title={r.action !== "map" ? "Only used when Action is 'map'" : undefined}
                      onChange={(e) => update(globalIndex, { dest_column: e.target.value })}
                    />
                  </td>
                  <td className="muted">{r.reason || "—"}</td>
                  <td className="muted">
                    {r.confidence != null ? `${Math.round(Number(r.confidence) * 100)}%` : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="btn-row" style={{ marginTop: 18 }}>
        <button
          className="btn btn-success"
          disabled={busy}
          onClick={() => onApprove({ mappingEdits: rows })}
        >
          ✓ Approve mappings
        </button>
        <button className="btn btn-danger" disabled={busy} onClick={onReject}>
          ✕ Reject
        </button>
      </div>
    </div>
  );
}

// ── Final approval gate ─────────────────────────────────────────────────────

// P10: the invariants the load is refused on. The thresholds are the run's own
// proposals; the operator confirms or edits them, and load_data enforces what was
// confirmed (sent as `thresholds` on the approve feedback).
//
// FIX-33 (issue #11): when the payload says would_fail=True the plain approve
// is GONE — the machine already knows the guardrail will refuse the load, and
// clicking through used to end in an "unrecoverable" dead end. The only way
// past is the typed acknowledgement below (the same phrase the backend
// demands, see _PRELOAD_OVERRIDE_ACK in src/api/main.py), and sending it
// records the override into the run's report.
function PreLoadGate({
  data,
  busy,
  onApprove,
  onReject,
}: { data: Record<string, any> } & Pick<GateProps, "busy" | "onApprove" | "onReject">) {
  const gate = data.pre_load_gate || {};
  const invariants: Record<string, any> = gate.invariants || {};
  const entitiesViolating: Record<string, string[]> = gate.entities_violating || {};
  const unusable: string[] = gate.unusable_edits || [];
  const wouldFail = gate.would_fail === true;
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [ack, setAck] = useState("");
  const thresholds: Record<string, number> = {};
  for (const [name, inv] of Object.entries(invariants)) {
    const raw = edits[name];
    thresholds[name] = raw === undefined || raw.trim() === "" ? inv.threshold : Number(raw);
  }
  const fails = Object.entries(invariants).filter(([name, inv]) =>
    name === "mapping_coverage"
      ? inv.measured < thresholds[name]
      : !(thresholds[name] != null && Number.isFinite(thresholds[name])) ||
        inv.measured > thresholds[name],
  );
  const ackTyped = ack.trim().toUpperCase().replace(/\s+/g, " ") === PRELOAD_OVERRIDE_ACK;
  return (
    <div style={{ marginTop: 18 }}>
      {wouldFail && (
        <div className="banner banner-error" style={{ fontSize: 14 }}>
          ⛔ <strong>Machine verdict: at the proposed thresholds this load will be REFUSED.</strong>{" "}
          The engine will write nothing to the destination. Plain approve is disabled — the run
          knows what the guardrail will do. Repair options: split the flagged clusters at the
          matches gate, or raise a threshold below (that is a threshold override and must be
          acknowledged), and the load proceeds with your numbers enforced.
        </div>
      )}
      <WithheldDomainsTable data={data} />
      <AnomalyTable data={data} />
      <h4>Pre-load invariants</h4>
      <table className="table">
        <thead>
          <tr>
            <th>Invariant</th>
            <th>Measured (worst entity)</th>
            <th>Threshold (proposed by this run; edit to confirm another)</th>
            <th>Verdict</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(invariants).map(([name, inv]) => {
            const violating = (entitiesViolating[name] || []).join(", ");
            const violatedNow = fails.some(([n]) => n === name) || !!inv.violated;
            return (
              <tr
                key={name}
                style={inv.violated || violatedNow ? { background: "rgba(255, 0, 0, 0.05)" } : {}}
              >
                <td>
                  {name}
                  {name === "mapping_coverage" ? " (minimum)" : " (maximum)"}
                </td>
                <td>
                  {Number(inv.measured).toFixed(3)}{" "}
                  {(gate.entities_at_worst?.[name] || []).join(", ")}
                </td>
                <td>
                  <input
                    type="number"
                    step="any"
                    value={edits[name] ?? String(inv.threshold)}
                    onChange={(e) => setEdits({ ...edits, [name]: e.target.value })}
                  />
                </td>
                <td>
                  {inv.violated ? (
                    <Badge kind="red">
                      violated{violating ? ` — ${violating}` : ""}
                    </Badge>
                  ) : violatedNow ? (
                    <Badge kind="yellow">violated at your edited threshold</Badge>
                  ) : (
                    <Badge kind="green">ok</Badge>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {unusable.length > 0 && (
        <p className="text-danger">
          These confirmed thresholds are not numbers and will fail the load: {unusable.join(", ")}.
        </p>
      )}
      {!wouldFail && fails.length > 0 && (
        <p className="text-danger">
          At these thresholds the load will be refused and nothing written:{" "}
          {fails.map(([name]) => name).join(", ")}.
        </p>
      )}
      {wouldFail && (
        <div
          style={{
            border: "1px solid #f5c6cb",
            borderRadius: 6,
            padding: 12,
            marginTop: 10,
            background: "rgba(192, 57, 43, 0.04)",
          }}
        >
          <div style={{ fontWeight: 700, color: "#721c24", marginBottom: 6 }}>
            Override by acknowledgement
          </div>
          <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
            Loading anyway is possible, but only loudly: type the phrase below exactly. The
            override is <strong>recorded into this run's report</strong> (who, when, which
            invariants) — the same click that used to dead-end the run now leaves an audit trail.
          </p>
          <p className="mono" style={{ fontWeight: 700, letterSpacing: "0.02em" }}>
            {PRELOAD_OVERRIDE_ACK}
          </p>
          <input
            type="text"
            value={ack}
            onChange={(e) => setAck(e.target.value)}
            placeholder="type the phrase above exactly to enable Approve"
            style={{ width: "100%", fontFamily: "var(--mono, monospace)" }}
          />
        </div>
      )}
      <div className="btn-row" style={{ marginTop: 18 }}>
        <button
          className="btn btn-success"
          disabled={busy || (wouldFail && !ackTyped)}
          title={
            wouldFail && !ackTyped
              ? `Disabled: this load would_fail. Type the acknowledgement phrase to override.`
              : undefined
          }
          onClick={() =>
            onApprove({
              thresholds,
              thresholdOverrideAck: wouldFail ? PRELOAD_OVERRIDE_ACK : undefined,
            })
          }
        >
          ✓ {wouldFail ? "Approve WITH recorded override" : "Approve"}
        </button>
        <button className="btn btn-danger" disabled={busy} onClick={onReject}>
          ✕ Reject
        </button>
      </div>
    </div>
  );
}

function SummaryBody({
  data,
  skippedGates,
}: { data: Record<string, any>; skippedGates: Record<string, string> }) {
  const summary = data.summary || {};
  const recon = (data.reconciliation || {}).entities || {};
  const stats = data.auto_match_stats || {};
  const mappings: MappingRow[] = data.field_mappings_rows || [];
  // Phase 4.5: data quality gate results. Never auto-aborts the run itself
  // (validate_data_node computes this, human_final_approval is where a
  // human actually sees and decides on it) -- shown prominently since a
  // hard `fail` (most commonly row_count_ge_1, e.g. a scoped join path
  // that silently resolved to nothing) is exactly the class of failure
  // that otherwise reaches this gate as an unremarked yellow badge.
  // Phase 7.3: every multi-member cluster's Phase 7.1 match_evidence, per
  // entity. The matches gate only ever showed the sub-0.85 ambiguous ones;
  // the reviewer approving THIS gate is signing off on every merge.
  const clustersByEntity: Record<string, any[]> = data.clusters_by_entity || {};
  const quality = data.quality_report || {};
  const qualityEntities: Record<string, any> = quality.entities || {};
  // Gate UX redesign: a green quality section while the gx checks themselves
  // were skipped is a lie by omission — say so wherever quality is shown.
  const gxChecksSkipped =
    quality.gx_checks_skipped === true || data.gx_checks_skipped === true;
  const hasQualityFailure = !!data.has_quality_failure;
  const qualityFailedEntities = Object.entries(qualityEntities)
    .filter(([, e]: [string, any]) => e.severity === "fail")
    .map(([name]) => name);
  const qualityWarnEntities = Object.entries(qualityEntities)
    .filter(([, e]: [string, any]) => e.severity === "warn")
    .map(([name]) => name);

  // Phase 5.4 (O.3): which survivorship rule actually decided each conflict,
  // read-only — summed across every entity so the reviewer can see at a
  // glance whether, say, most conflicts fell through to an arbitrary
  // first_seen pick rather than being decided by priority/recency/etc.
  const winningRules: Record<string, number> = {};
  Object.values(recon).forEach((e: any) => {
    Object.entries(e.conflict_winning_rules || {}).forEach(([rule, count]) => {
      winningRules[rule] = (winningRules[rule] || 0) + (count as number);
    });
  });
  const winningRuleEntries = Object.entries(winningRules).sort((a, b) => b[1] - a[1]);
  const gateLabels: Record<string, string> = {
    human_review_scope: "Scope Confirmation",
    human_review_matches: "Entity Match Review",
    human_review_mappings: "Field Mapping Review",
  };

  return (
    <div>
      <div className="gate-explain">
        Final check before loading into the destination. You're approving these
        numbers — review them below.
      </div>

      <div className="summary-grid">
        <Stat label="Entities" value={summary.total_entities ?? 0} />
        <Stat label="Conflicts" value={summary.total_conflicts ?? 0} />
        <Stat label="Schema changes" value={summary.schema_changes ?? 0} />
        <Stat label="Errors" value={summary.errors ?? 0} />
      </div>

      {hasQualityFailure && (
        <div className="banner banner-error">
          ✗ Data quality check failed for: <strong>{qualityFailedEntities.join(", ")}</strong> —
          review the Data quality section below before approving.
        </div>
      )}
      {!hasQualityFailure && qualityWarnEntities.length > 0 && (
        <div className="banner banner-warn">
          ⚠️ Data quality warnings on: <strong>{qualityWarnEntities.join(", ")}</strong>.
        </div>
      )}
      {gxChecksSkipped && (
        <div className="banner banner-warn">
          ⚠️ Great-Expectations quality checks were <strong>skipped</strong> for this run
          (gx_checks_skipped=true) — any “completed/passing” quality row below is unchecked, not
          clean.
        </div>
      )}

      {Object.keys(skippedGates).length > 0 && (
        <>
          <div className="section-label">Automatic decisions (gates skipped)</div>
          {Object.entries(skippedGates).map(([gate, reason]) => (
            <div key={gate} className="banner banner-info">
              ⏭ <strong>{gateLabels[gate] || gate}</strong> was skipped: {reason}
            </div>
          ))}
        </>
      )}

      {(stats.auto_matched_pairs || stats.auto_excluded_pairs || stats.llm_scored_pairs) ? (
        <p className="muted" style={{ fontSize: 13 }}>
          Entity matching: <strong>{stats.auto_matched_pairs || 0}</strong> auto-matched
          (≥85%), <strong>{stats.auto_excluded_pairs || 0}</strong> auto-excluded (&lt;70%),{" "}
          <strong>{stats.llm_scored_pairs || 0}</strong> judged by LLM.
        </p>
      ) : null}

      {Object.keys(recon).length > 0 && (
        <>
          <div className="section-label">
            Reconciliation (pre-load)
            <Tooltip text="Shows per-entity counts: how many records were extracted from origins, grouped into clusters, reviewed by a human, unified into canonical records, and how many field-level conflicts arose during unification." />
          </div>
          <div className="table-scroll" style={{ marginBottom: 16 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity</th>
                  <th>Extracted</th>
                  <th>Clusters</th>
                  <th>Reviewed</th>
                  <th>Unified</th>
                  <th>Conflicts</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(recon).map(([name, e]: [string, any]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td>{e.extracted_total ?? 0}</td>
                    <td>{e.clusters_formed ?? 0}</td>
                    <td>{e.human_reviewed_clusters ?? 0}</td>
                    <td>{e.unified_records ?? 0}</td>
                    <td>{e.conflicts ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {Object.keys(qualityEntities).length > 0 && (
        <>
          <div className="section-label">
            Data quality
            <Tooltip text="Row-count, uniqueness, not-null and sane-date-bounds checks against each entity's extracted rows. Row count is always exact; the other checks run against a bounded sample for a large entity (shown as 'sampled'). This never blocks the run automatically — review any fail/warn below before approving." />
          </div>
          <div className="table-scroll" style={{ marginBottom: 16 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity</th>
                  <th>Severity</th>
                  <th>Rows</th>
                  <th>Issues</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(qualityEntities).map(([name, e]: [string, any]) => {
                  const issues = (e.checks || []).filter((c: any) => !c.success);
                  return (
                    <tr
                      key={name}
                      style={e.severity === "fail" ? { background: "rgba(255, 0, 0, 0.03)" } : {}}
                    >
                      <td className="mono">{name}</td>
                      <td>{e.severity}</td>
                      <td className="mono muted">
                        {e.row_count}
                        {e.sampled ? ` (sampled ${e.sample_size})` : ""}
                      </td>
                      <td className="muted" style={{ fontSize: 12 }}>
                        {issues.length > 0
                          ? issues.map((c: any) => c.details).join("; ")
                          : "all checks passed"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {Object.keys(clustersByEntity).length > 0 && (
        <>
          <div className="section-label">
            Merge lineage
            <Tooltip text="Every cluster with more than one source record, and the per-pair evidence that justified merging them — which fields agreed or disagreed and by how much, or the LLM's own rationale for a borderline pair. Persisted to merge_engine_merge_audit for later lookup." />
          </div>
          {Object.entries(clustersByEntity).map(([entity, clusters]) => (
            <details key={entity} style={{ marginBottom: 10 }}>
              <summary style={{ cursor: "pointer", fontWeight: 600 }}>
                {entity} ({clusters.length} merged cluster{clusters.length === 1 ? "" : "s"})
              </summary>
              <div style={{ paddingLeft: 12, marginTop: 8 }}>
                {clusters.map((c: any) => (
                  <div key={c.cluster_id} className="cluster">
                    <div className="cluster-head">
                      {(c.record_ids || []).length} records, confidence{" "}
                      {Number(c.match_confidence || 0).toFixed(2)}
                      {c.required_human_review && (
                        <span className="muted"> · reviewed by human</span>
                      )}
                    </div>
                    {c.match_evidence ? (
                      (c.match_evidence.pairs || []).map((p: any, i: number) => (
                        <div key={i} style={{ fontSize: 12, marginTop: 6 }}>
                          <div className="mono muted">
                            {p.a} ↔ {p.b} — {p.method} ({Number(p.confidence || 0).toFixed(2)})
                          </div>
                          {p.method === "llm" ? (
                            <div className="muted" style={{ marginTop: 2 }}>
                              {p.reason || "no rationale recorded"}
                            </div>
                          ) : (
                            <table className="data-table" style={{ marginTop: 4 }}>
                              <tbody>
                                {[...(p.matched_fields || []), ...(p.mismatched_fields || [])].map(
                                  (f: any, j: number) => (
                                    <tr key={j}>
                                      <td className="mono">{f.field}</td>
                                      <td className="mono muted">{String(f.a)}</td>
                                      <td className="mono muted">{String(f.b)}</td>
                                      <td
                                        style={{
                                          color: f.weight > 0 ? "#0a7d3c" : "#c0392b",
                                          fontWeight: 600,
                                        }}
                                      >
                                        {f.weight > 0 ? "+" : ""}
                                        {f.weight}
                                      </td>
                                    </tr>
                                  )
                                )}
                              </tbody>
                            </table>
                          )}
                        </div>
                      ))
                    ) : (
                      <span className="muted" style={{ fontSize: 12 }}>
                        no per-field evidence recorded for this merge
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </details>
          ))}
        </>
      )}

      {winningRuleEntries.length > 0 && (
        <>
          <div className="section-label">
            Conflicts resolved by
            <Tooltip text="Shows which survivorship rules (priority, recency, completeness, first_seen, etc.) decided each field-level conflict when merging duplicate records." />
          </div>
          <div className="table-scroll" style={{ marginBottom: 16 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Conflicts decided</th>
                </tr>
              </thead>
              <tbody>
                {winningRuleEntries.map(([rule, count]) => (
                  <tr key={rule}>
                    <td className="mono">{rule}</td>
                    <td>{count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {mappings.length > 0 && (
        <>
          <div className="section-label">
            Field mappings ({mappings.length})
            <Tooltip text="The final column-to-column mapping from source fields to destination columns. 'map' copies a value into an existing destination column; 'skip' drops the field (the destination schema is a fixed contract, so an unmappable field is always skipped, never given a new column)." />
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity</th>
                  <th>Source field</th>
                  <th>Action</th>
                  <th>Destination</th>
                  <th>Conf.</th>
                </tr>
              </thead>
              <tbody>
                {mappings.map((r, i) => {
                  let dest = r.dest_column;
                  if (r.action === "skip") dest = "— skipped";
                  return (
                    <tr key={i}>
                      <td className="mono">{r.entity_type}</td>
                      <td className="mono">{r.source_field}</td>
                      <td>{r.action}</td>
                      <td>{dest}</td>
                      <td className="muted">
                        {r.confidence != null ? `${Math.round(Number(r.confidence) * 100)}%` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="stat">
      <div className="value">{value}</div>
      <div className="label">{label}</div>
    </div>
  );
}
