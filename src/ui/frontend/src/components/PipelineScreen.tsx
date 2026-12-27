import { useEffect, useRef, useState } from "react";
import {
  abortWorkflow,
  getStatus,
  OriginConfig,
  DestinationConfig,
  sendFeedback,
  startWorkflow,
  listProfiles,
  ProfileSummary,
  WorkflowStatus,
  testConnection,
  type MergeTarget,
} from "../api";
import type { FeedbackOptions } from "../api";
import Stepper from "./Stepper";
import Gate, { type GateApproval } from "./Gates";
import EventLog, { LogLine } from "./EventLog";
import AdvancedPanel, { ADVANCED_DEFAULT, AdvancedState, buildRunOverrides } from "./AdvancedPanel";
import { saveRunIdToStorage } from "../store";

interface Props {
  origins: OriginConfig[];
  destination: DestinationConfig | null;
  /** FIX-32 (issue #10): a running/interrupted workflow the server found at
   * page mount (App.tsx's /api/workflow/active poll) — the screen attaches to
   * it, so a reload or crashed tab lands back on the live gate instead of a
   * blank Setup wizard. */
  reattachRunId?: string | null;
}

const POLL_MS = 2000;

const GATE_TITLES: Record<string, string> = {
  human_review_deps: "Dependency review required",
  human_review_scope: "Scope confirmation required",
  human_review_matches: "Entity match review required",
  human_review_mappings: "Field mapping review required",
  human_final_approval: "Final approval required",
};

const STATUS_MSG: Record<string, { msg: string; level: LogLine["level"] }> = {
  running: { msg: "Running workflow…", level: "info" },
  interrupted: { msg: "Review required at checkpoint.", level: "info" },
  completed: { msg: "Workflow completed successfully.", level: "success" },
  failed: { msg: "Workflow failed.", level: "error" },
  aborted: { msg: "Workflow aborted.", level: "warn" },
  rejected: { msg: "Rejected — nothing was written to the destination.", level: "warn" },
};

export default function PipelineScreen({ origins, destination, reattachRunId }: Props) {
  const [request, setRequest] = useState("");
  // Saved run profiles (Phase O). Selecting one replays the decisions an
  // earlier run made — which tables, how to match, how fields map — so the
  // same merge produces the same destination rather than re-asking the LLM.
  const [profiles, setProfiles] = useState<ProfileSummary[]>([]);
  const [profile, setProfile] = useState("");
  const [saveAs, setSaveAs] = useState("");
  const [fullRemerge, setFullRemerge] = useState(false);
  const [advanced, setAdvanced] = useState<AdvancedState>(ADVANCED_DEFAULT);
  // Phase 3.3: the company-name box is the default, primary way to start a
  // run — the pipeline discovers every related table structurally (Phase
  // 3.1/3.2's deterministic entity grouping), so there is no need to coax
  // the LLM with a hand-written list of dimensions any more. The free-text
  // textarea (`request`) becomes an opt-in "Advanced" path for a request
  // this box can't express, not the default.
  const [companyName, setCompanyName] = useState("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  // FIX-57 (ruling O-4): the three scope modes the wire contract exposes —
  // the same merge_target payload REST and MCP validate.
  const [scopeMode, setScopeMode] = useState<"named" | "full" | "tables">("named");
  const [tablesByOrigin, setTablesByOrigin] = useState<Record<string, string[]>>({});
  const [pickedTables, setPickedTables] = useState<Record<string, string[]>>({});
  const [tableNote, setTableNote] = useState("");
  const [threadId, setThreadId] = useState<string | null>(null);
  const [status, setStatus] = useState<WorkflowStatus | null>(null);
  const [log, setLog] = useState<LogLine[]>([]);
  const [busy, setBusy] = useState(false);

  // dedup keys, so the 2s poll never repeats identical log lines
  const lastStatusKey = useRef<string>("");
  const lastGateKey = useRef<string>("");
  const timer = useRef<number | null>(null);

  function addLog(level: LogLine["level"], msg: string) {
    const ts = new Date().toLocaleTimeString();
    setLog((prev) => [...prev, { ts, level, msg }].slice(-100));
  }

  // Reload after every run, so a profile saved by the run just finished
  // appears without a page refresh.
  useEffect(() => {
    listProfiles()
      .then((r) => setProfiles(r.profiles))
      .catch(() => setProfiles([]));
  }, [status?.status]);

  // Selecting a profile pre-fills its request — the point is to repeat the
  // same merge, and retyping the prompt is the easiest way to get it wrong.
  useEffect(() => {
    if (!profile) return;
    const found = profiles.find((p) => p.name === profile);
    if (found?.user_request) setRequest(found.user_request);
  }, [profile]);

  // ── Polling ────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!threadId) return;
    let cancelled = false;

    async function poll() {
      try {
        const s = await getStatus(threadId!);
        if (cancelled) return;
        setStatus(s);

        // status-transition log (dedup on the status string)
        const sm = STATUS_MSG[s.status];
        if (sm && lastStatusKey.current !== s.status) {
          lastStatusKey.current = s.status;
          addLog(sm.level, sm.msg);
        }

        // per-gate checkpoint log (dedup on thread:node)
        const node = s.interrupt_data?.node;
        if (s.status === "interrupted" && node) {
          const gateKey = `${threadId}:${node}`;
          if (lastGateKey.current !== gateKey) {
            lastGateKey.current = gateKey;
            const skipped = s.skipped_gates || {};
            for (const [sn, reason] of Object.entries(skipped)) {
              addLog("info", `${GATE_TITLES[sn] || sn} auto-skipped: ${reason}`);
            }
            addLog("warn", `Checkpoint: ${GATE_TITLES[node] || node}`);
          }
        }

        const done = ["completed", "failed", "aborted", "rejected"].includes(s.status);
        if (!done && !cancelled) {
          timer.current = window.setTimeout(poll, POLL_MS);
        }
      } catch (e) {
        if (!cancelled) {
          addLog("error", `Status poll failed: ${e}`);
          timer.current = window.setTimeout(poll, POLL_MS);
        }
      }
    }
    poll();

    return () => {
      cancelled = true;
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [threadId]);

  // ── Re-attach (FIX-32, issue #10) ────────────────────────────────────────
  // App.tsx polled /api/workflow/active at mount; if it found a live run,
  // adopt it here. The normal status poll below takes over, so the gate card
  // re-renders with the SAME payload the page had before the reload.
  useEffect(() => {
    if (reattachRunId && reattachRunId !== threadId) {
      setLog([]);
      lastStatusKey.current = "";
      lastGateKey.current = "";
      addLog("info", `Re-attached to workflow ${reattachRunId} — resuming live status.`);
      setThreadId(reattachRunId);
      setStatus({ status: "running" });
    }
    // threadId intentionally not in deps: only follow the server's finding.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reattachRunId]);

  // ── Scope modes (FIX-57) ───────────────────────────────────────────────
  // The tables picker lists each configured origin's tables via the same
  // connection-test endpoint Setup uses; FK-linked parents the selection
  // needs are auto-included BACKEND-side (deps gate), never guessed here.
  useEffect(() => {
    if (scopeMode !== "tables" || advancedOpen || running) return;
    let cancelled = false;
    (async () => {
      setTableNote("Discovering tables…");
      const next: Record<string, string[]> = {};
      for (const o of origins) {
        if (tablesByOrigin[o.id]) {
          next[o.id] = tablesByOrigin[o.id];
          continue;
        }
        try {
          const d = await testConnection({ conn_type: o.type, ...o.connection });
          next[o.id] = d.tables;
        } catch {
          next[o.id] = [];
        }
      }
      if (cancelled) return;
      setTablesByOrigin((prev) => ({ ...prev, ...next }));
      setTableNote(
        Object.values(next).some((t) => t.length === 0)
          ? "Some origins returned no tables — pick from what is listed, or use Advanced."
          : "",
      );
    })();
    return () => {
      cancelled = true;
    };
    // tablesByOrigin intentionally not in deps: fetch once per mode entry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeMode, advancedOpen]);

  function toggleTable(originId: string, table: string) {
    setPickedTables((prev) => {
      const have = prev[originId] || [];
      const next = have.includes(table) ? have.filter((t) => t !== table) : [...have, table];
      return { ...prev, [originId]: next };
    });
  }

  const pickedRefs = origins.flatMap((o) =>
    (pickedTables[o.id] || []).map((t) => ({ origin_id: o.id, table: t })),
  );

  // ── Actions ────────────────────────────────────────────────────────────
  async function onStart() {
    if (!destination || origins.length === 0) return;
    const subject = companyName.trim();
    if (!canStart) return;
    setBusy(true);
    setLog([]);
    lastStatusKey.current = "";
    lastGateKey.current = "";
    try {
      const overrides = buildRunOverrides(advanced);
      // Subject mode: the backend sets merge_scope directly from `subject`
      // rather than asking the LLM to extract it from free text (Phase
      // 3.3) — `request` still needs some text, since it's what parse_request
      // shows the LLM for group naming/explicit-vs-inferred classification.
      // FIX-57: the non-advanced paths send the explicit merge_target
      // contract (named/full/tables); Advanced keeps free-text request
      // semantics untouched.
      let mergeTarget: MergeTarget | undefined = undefined;
      let requestText = request;
      if (!advancedOpen) {
        if (scopeMode === "named") {
          mergeTarget = { mode: "named", company_name: subject };
          requestText = `Merge all information about ${subject}.`;
        } else if (scopeMode === "full") {
          mergeTarget = { mode: "full" };
          requestText = "Merge every table of every configured origin into the destination.";
        } else {
          mergeTarget = { mode: "tables", tables: pickedRefs };
          requestText =
            "Merge the selected tables (FK-linked parent tables are auto-included) into the destination.";
        }
      }
      const { thread_id } = await startWorkflow({
        request: requestText,
        merge_target: mergeTarget,
        origins,
        destination,
        profile_name: profile || undefined,
        save_as_profile: saveAs.trim() || undefined,
        full_remerge: fullRemerge || undefined,
        ...overrides,
      });
      if (profile) {
        addLog("info", `Replaying saved profile "${profile}".`);
      }
      if (fullRemerge) {
        addLog("info", "Full re-merge: ignoring previous progress, re-extracting every table.");
      }
      if (saveAs.trim()) {
        addLog("info", `This run's decisions will be saved as "${saveAs.trim()}".`);
      }
      if (overrides.run_config?.auto_approve_gates?.length) {
        addLog(
          "warn",
          `Auto-approving: ${overrides.run_config.auto_approve_gates.join(", ")} — ` +
            "these gates will not pause for review.",
        );
      }
      addLog("info", `Workflow ${thread_id} started with ${origins.length} origin(s).`);
      // FIX-32: remember this run so a reload after an app restart (whose
      // in-memory active list starts empty) can still find its checkpoint.
      saveRunIdToStorage(thread_id);
      setThreadId(thread_id);
      setStatus({ status: "running" });
    } catch (e) {
      addLog("error", `Failed to start: ${e}`);
    } finally {
      setBusy(false);
    }
  }

  async function onApprove(approval: GateApproval = {}) {
    if (!threadId) return;
    setBusy(true);
    try {
      // Which fields a gate is allowed to send is enforced by its own body —
      // each GateBody only ever fills in the slot its node consumes (the
      // backend keys off the paused node too). Enumerated explicitly so the
      // D2 acceptance guard (test_d2_acceptance C3) keeps proving the
      // matches gate's pair_decisions actually reach sendFeedback. FIX-33: the
      // final gate's body additionally carries thresholdOverrideAck when it
      // overrode a would_fail=True load; a plain approve there is 409-rejected
      // server-side, so an out-of-date client cannot sneak one through.
      const opts: FeedbackOptions = {
        mappingEdits: approval.mappingEdits,
        columnDependencies: approval.columnDependencies,
        scopePlan: approval.scopePlan,
        thresholds: approval.thresholds,
        pairDecisions: approval.pairDecisions,
        clusterDecisions: approval.clusterDecisions,
        thresholdOverrideAck: approval.thresholdOverrideAck,
      };
      const s = await sendFeedback(threadId, "approve", opts);
      addLog("success", "Approved.");
      setStatus(s);
      lastStatusKey.current = ""; // allow the next status line through
    } catch (e) {
      addLog("error", `Approve failed: ${e}`);
    } finally {
      setBusy(false);
    }
  }

  async function onReject() {
    if (!threadId) return;
    setBusy(true);
    try {
      // The backend ends the run itself on reject — no abort call needed.
      // Calling abort here used to mask the fact that rejection did nothing:
      // the UI said "aborted" while the graph carried on to load_data.
      await sendFeedback(threadId, "reject");
      addLog("warn", "Rejected — nothing will be written to the destination.");
    } catch (e) {
      addLog("error", `Reject failed: ${e}`);
    } finally {
      setBusy(false);
    }
  }

  async function onAbort() {
    if (!threadId) return;
    await abortWorkflow(threadId);
    addLog("warn", "Workflow aborted.");
    setStatus({ status: "aborted" });
  }


  // ── Derived UI state ───────────────────────────────────────────────────
  const wfStatus = status?.status ?? "idle";
  const interrupt = status?.interrupt_data ?? null;
  const activeGate = wfStatus === "interrupted" ? interrupt?.node ?? null : null;
  const skipped = status?.skipped_gates || {};
  const canStart =
    origins.length > 0 &&
    !!destination &&
    (advancedOpen
      ? request.trim().length > 0
      : scopeMode === "full"
        ? true
        : scopeMode === "named"
          ? companyName.trim().length > 0
          : pickedRefs.length > 0);
  const running = ["running", "interrupted"].includes(wfStatus);

  return (
    <div>
      <div className="card">
        <h3 className="card-title">Merge request</h3>
        <p className="card-hint">
          Pick the merge scope. A company name lets the pipeline discover every related
          table across all origins structurally; “everything” merges all origins in full;
          “selected tables” starts from tables you tick (FK-linked parents are added for
          you). Need something none of these express? Use Advanced below instead.
        </p>
        <div className="btn-row" style={{ gap: 12, marginBottom: 8 }}>
          {([
            ["named", "Company"],
            ["full", "Everything"],
            ["tables", "Selected tables"],
          ] as const).map(([mode, label]) => (
            <label key={mode} style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
              <input
                type="radio"
                name="scope-mode"
                checked={scopeMode === mode}
                disabled={running || advancedOpen}
                onChange={() => setScopeMode(mode)}
              />
              <span className="field-label">{label}</span>
            </label>
          ))}
        </div>
        {scopeMode === "named" && (
          <input
            type="text"
            value={companyName}
            disabled={running || advancedOpen}
            onChange={(e) => setCompanyName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !advancedOpen && canStart && onStart()}
            placeholder="e.g. Airbus"
          />
        )}
        {scopeMode === "full" && !advancedOpen && (
          <p className="card-hint">
            Merges every table of every origin. Expect large runs — the gates still pause
            for your review before anything is written.
          </p>
        )}
        {scopeMode === "tables" && !advancedOpen && (
          <div className="card-hint">
            {tableNote && <p>{tableNote}</p>}
            {origins.map((o) => (
              <div key={o.id} style={{ marginBottom: 6 }}>
                <div className="field-label">Origin {o.id}</div>
                {(tablesByOrigin[o.id] || []).map((t) => (
                  <label key={t} style={{ display: "block" }}>
                    <input
                      type="checkbox"
                      checked={(pickedTables[o.id] || []).includes(t)}
                      disabled={running}
                      onChange={() => toggleTable(o.id, t)}
                    />{" "}
                    {t}
                  </label>
                ))}
                {tablesByOrigin[o.id] && tablesByOrigin[o.id].length === 0 && (
                  <em>no tables listed for this origin</em>
                )}
              </div>
            ))}
            <p>Selected: {pickedRefs.length} table(s). FK-linked parent tables needed by
              the selection are auto-included and named at the dependency gate.</p>
          </div>
        )}

        <details
          className="advanced-request"
          open={advancedOpen}
          onToggle={(e) => setAdvancedOpen((e.target as HTMLDetailsElement).open)}
        >
          <summary>Advanced — custom request</summary>
          <p className="card-hint">
            Describe what to merge in plain language instead. The pipeline will pause at
            review gates and show you exactly what it found before doing anything.
          </p>
          <textarea
            rows={3}
            value={request}
            disabled={running}
            onChange={(e) => setRequest(e.target.value)}
            placeholder="e.g. Merge all companies and their people from both origins into the destination."
          />
        </details>

        <div className="profile-row">
          <label>
            <span className="field-label">Saved profile</span>
            <select
              value={profile}
              disabled={running}
              onChange={(e) => setProfile(e.target.value)}
            >
              <option value="">— none (decide everything fresh) —</option>
              {profiles.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name}
                  {p.entities.length ? ` · ${p.entities.join(", ")}` : ""}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="field-label">Save this run as</span>
            <input
              type="text"
              value={saveAs}
              disabled={running}
              onChange={(e) => setSaveAs(e.target.value)}
              placeholder="optional profile name"
            />
          </label>
        </div>
        <p className="card-hint">
          A profile remembers which tables held each entity, how records were
          matched, and how fields mapped onto destination columns — so running
          it again produces the same result instead of deciding afresh.
        </p>
        <label className="remerge-toggle">
          <input
            type="checkbox"
            checked={fullRemerge}
            disabled={running}
            onChange={(e) => setFullRemerge(e.target.checked)}
          />
          <span>
            Full re-merge — re-extract every table, ignoring previous progress.
            Turn this on if you deleted rows from the destination and want them
            merged back (an incremental run would find nothing new and load 0).
          </span>
        </label>

        <AdvancedPanel value={advanced} onChange={setAdvanced} disabled={running} />

        <div className="btn-row" style={{ marginTop: 14 }}>
          <button className="btn btn-primary" onClick={onStart} disabled={!canStart || running || busy}>
            ▶ Start merge
          </button>
          {running && (
            <button className="btn btn-danger" onClick={onAbort} disabled={busy}>
              ■ Abort
            </button>
          )}
        </div>
        {(origins.length === 0 || !destination) && (
          <div className="banner banner-warn">
            Configure {origins.length === 0 ? "at least one origin" : ""}
            {origins.length === 0 && !destination ? " and " : ""}
            {!destination ? "a destination" : ""} in the Setup tab first.
          </div>
        )}
        {/* FIX-31 (issue #1): the button was disabled with no stated reason,
            which read as a bug ("merge request is null"). Name the missing
            input, and point at the recipe a blank box is NOT: whole-database
            merges go through Advanced with an explicit text, exactly like the
            bench-proven request semantics. */}
        {origins.length > 0 &&
          !!destination &&
          !(advancedOpen ? request.trim() : companyName.trim()) && (
            <div className="banner banner-info">
              {advancedOpen ? (
                <>
                  Start is disabled until the request text is not blank — the server rejects an
                  empty request. For a whole-database merge, describe the scope explicitly, e.g.{" "}
                  <em>“merge all companies and people from the exports into the destination”</em>.
                </>
              ) : scopeMode === "tables" ? (
                <>
                  Start is disabled until you tick at least one table. Parent tables the
                  selection needs are added for you and named at the dependency gate.
                </>
              ) : (
                <>
                  Start is disabled until you type a company name. Want the whole database instead
                  of one company? Choose <strong>Everything</strong> above, or open{" "}
                  <strong>Advanced — custom request</strong> and describe
                  it explicitly (e.g.{" "}
                  <em>“merge all companies and people from the exports into the destination”</em>) —
                  a blank box is never a whole-database merge.
                </>
              )}
            </div>
          )}
      </div>

      {wfStatus !== "idle" && (
        <>
          <StatusLine status={wfStatus} interrupt={interrupt} />
          <Stepper activeGate={activeGate} skippedGates={skipped} />
        </>
      )}

      {/* FIX-33 (issue #11): a failed run used to say "see log below" with no
          reason. Name the failure and the honest repair path — the pre-load
          guardrail runs BEFORE any INSERT, so nothing was written and every
          checkpoint survived. */}
      {wfStatus === "failed" && status?.error && (
        <div className="banner banner-error">
          ✗ {String(status.error)}
          {String(status.error).includes("Pre-load invariants violated") && (
            <div style={{ marginTop: 6, fontWeight: 400 }}>
              Nothing was written and nothing was lost — the guardrail refused the load before any
              INSERT. Repair: start the same merge again (extraction and checkpoints are intact —
              a retry costs the load step, not the run), or at the final gate fix the flagged
              clusters/thresholds, or override explicitly with the typed acknowledgement.
            </div>
          )}
        </div>
      )}

      {/* FIX-33: an override that loaded despite would_fail=True is stated on
          the finished run, not just in the server log. */}
      {status?.summary?.operator_override && (
        <div className="banner banner-warn">
          ⚠ Operator threshold override recorded: this run was loaded despite its own pre-load
          gate reporting would_fail=True (
          {(status.summary.operator_override.violated_invariants || []).join(", ") ||
            "invariants not itemised"}
          ; acknowledged{" "}
          {String(status.summary.operator_override.recorded_at || "").slice(0, 19).replace(
            "T",
            " ",
          )}
          ).
        </div>
      )}

      {(wfStatus === "completed" || wfStatus === "failed") && (
        <RunScorecard report={status?.summary?.reconciliation_report} />
      )}

      {interrupt && wfStatus === "interrupted" && (
        <Gate
          interrupt={interrupt}
          skippedGates={skipped}
          busy={busy}
          onApprove={onApprove}
          onReject={onReject}
        />
      )}

      {wfStatus !== "idle" && <EventLog lines={log} />}
    </div>
  );
}

function StatusLine({
  status,
  interrupt,
}: {
  status: string;
  interrupt: WorkflowStatus["interrupt_data"];
}) {
  let cls = "idle";
  let text = "Idle";
  let spin = false;
  if (status === "interrupted") {
    cls = "warn";
    text = `⏸ Awaiting your review — ${interrupt?.title || "Review required"}`;
  } else if (status === "running") {
    cls = "info";
    text = "Running…";
    spin = true;
  } else if (status === "completed") {
    cls = "success";
    text = "✅ Workflow completed successfully.";
  } else if (status === "failed") {
    cls = "error";
    text = "❌ Workflow failed — see log below.";
  } else if (status === "aborted") {
    cls = "warn";
    text = "⏹ Workflow aborted.";
  }
  return (
    <div className={`status-line ${cls}`}>
      {spin && <span className="spinner" />}
      {text}
    </div>
  );
}

// Phase 6.3 (merge-engine-remediation-1-to-6): a read-only summary of the
// data-quality scorecard build_reconciliation_report attaches to every run —
// grade + red flags, plus how many of the requested entity families
// actually landed. Renders once the run has stopped (completed or failed);
// there is nothing to show mid-run since the report is only built at the
// load step.
//
// Bug #8 / Bug #1: the scorecard also flags entity families that loaded
// ZERO rows and inferred entity types that were dropped for having no
// source table — a run that "succeeded" while silently writing nothing
// for half the requested entities must not look like a clean success.
function RunScorecard({ report }: { report?: Record<string, any> }) {
  const [showExplanation, setShowExplanation] = useState(false);
  if (!report) return null;
  const dq = report.data_quality || {};
  const grade: string = dq.grade || "A";
  const redFlags: string[] = dq.red_flags || [];

  // Bug #8: requested families that ended with no rows at all.
  const entities: Record<string, any> = report.entities || {};
  const loadedEntities = Object.entries(entities).filter(([, e]) => {
    const inserted = Number(e.rows_inserted ?? 0);
    const updated = Number(e.rows_updated ?? 0);
    return inserted + updated > 0;
  });
  const loadedNames = new Set(loadedEntities.map(([name]) => name));
  const zeroRowEntities = Object.keys(entities).filter(
    (name) => !loadedNames.has(name),
  );

  // Bug #1: inferred entity types that had no source table anywhere and
  // were dropped before extraction.
  const droppedInferred: string[] = report.dropped_inferred_entities || [];

  return (
    <div style={{ marginTop: 14 }}>
      <div className="section-label">Data-quality scorecard</div>
      <div className="summary-grid">
        <div className="stat">
          <div className={`value grade-${grade}`}>{grade}</div>
          <div className="label">Grade</div>
        </div>
        <Stat label="Families requested" value={report.families_requested ?? 0} />
        <Stat label="Families loaded" value={report.families_loaded ?? 0} />
        <Stat label="Completeness" value={`${report.completeness_pct ?? 0}%`} />
        <Stat label="Zero-row entities" value={zeroRowEntities.length} />
        <Stat label="Dropped inferred" value={droppedInferred.length} />
      </div>

      <div style={{ marginTop: 10, marginBottom: 10 }}>
        <button
          className="btn btn-ghost"
          style={{ fontSize: 12, padding: "4px 10px" }}
          onClick={() => setShowExplanation((prev) => !prev)}
        >
          {showExplanation ? "▾ Hide score breakdown" : "📊 Why this score?"}
        </button>
      </div>

      {showExplanation && (
        <div
          style={{
            background: "var(--card-bg, #f8f9fa)",
            border: "1px solid var(--border-color, #e0e0e0)",
            borderRadius: 6,
            padding: 14,
            marginBottom: 14,
            fontSize: 13,
            lineHeight: 1.5,
          }}
        >
          <div style={{ fontWeight: 700, marginBottom: 8, fontSize: 14 }}>
            Data Quality Score Breakdown
          </div>
          
          <div style={{ marginBottom: 10 }}>
            <strong>Grade Assessment (Grade {grade}):</strong>
            <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
              <li><strong>Grade A</strong>: No red flags. All target entity families extracted and loaded cleanly.</li>
              <li><strong>Grade B</strong>: Minor issues (e.g. inferred entity types with no matching source table).</li>
              <li><strong>Grade C</strong>: Type coercion errors or skipped field mappings.</li>
              <li><strong>Grade F</strong>: Transaction rollback or zero auto-merges across all entities.</li>
            </ul>
            {redFlags.length > 0 && (
              <div style={{ marginTop: 6, color: "#c62828" }}>
                <strong>Active Red Flags:</strong>
                <ul style={{ margin: "2px 0 0 18px", padding: 0 }}>
                  {redFlags.map((flag, idx) => (
                    <li key={idx}>{flag}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div style={{ marginBottom: 10 }}>
            <strong>Completeness Calculation:</strong>
            <p style={{ margin: "4px 0 0 0" }}>
              <code>Completeness = Families Loaded ({report.families_loaded ?? 0}) / Families Requested ({report.families_requested ?? 0}) × 100 = {report.completeness_pct ?? 0}%</code>
            </p>
            <p style={{ margin: "4px 0 0 0", color: "var(--muted-color, #6c757d)", fontSize: 12 }}>
              <em>Families Requested</em> represents target entities identified from schemas. <em>Families Loaded</em> represents entities with ≥1 row inserted/updated into destination.
            </p>
            <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
              <li>Loaded entities: {Array.from(loadedNames).join(", ") || "None"}</li>
              {zeroRowEntities.length > 0 && (
                <li>Zero-row entities: {zeroRowEntities.join(", ")}</li>
              )}
            </ul>
          </div>

          {droppedInferred.length > 0 && (
            <div>
              <strong>Dropped Inferred Entities ({droppedInferred.length}):</strong>
              <p style={{ margin: "4px 0 0 0" }}>
                The following inferred entity types had no matching source table in any connected origin database and were dropped prior to extraction:
              </p>
              <code style={{ display: "block", marginTop: 4, background: "rgba(0,0,0,0.04)", padding: 6, borderRadius: 4 }}>
                {droppedInferred.join(", ")}
              </code>
            </div>
          )}
        </div>
      )}

      {zeroRowEntities.length > 0 && (
        <div className="banner banner-warn">
          ⚠ {zeroRowEntities.length} entity family(ies) loaded zero rows:{" "}
          {zeroRowEntities.join(", ")}
        </div>
      )}

      {droppedInferred.length > 0 && (
        <div className="banner banner-warn">
          ⚠ {droppedInferred.length} inferred entity type(s) had no source
          table and were dropped: {droppedInferred.join(", ")}
        </div>
      )}

      {redFlags.length > 0 &&
        redFlags.map((flag, i) => (
          <div key={i} className="banner banner-warn">
            ⚠ {flag}
          </div>
        ))}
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
