import { useState } from "react";
import {
  ErRegistration,
  erConformanceTest,
  erListRegistrations,
  erRegister,
  erRotateKey,
  erSetEnabled,
} from "../api";

// B6: ER-service registration admin — the UI door of the SAME contract as
// REST /v1/registrations and the MCP er_* tools (law O-4). Field names here
// mirror src/orchestrator/er_admin_contract.py; error text shown below is
// the server's own words (all three doors share the validator).
// The admin key is typed per session and kept in memory only.

const ENV_FIELDS = ["host", "port", "user", "password", "database"] as const;

export default function ErRegistrationsCard() {
  const [key, setKey] = useState("");
  const [rows, setRows] = useState<ErRegistration[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState<Record<string, string>>({
    name: "",
    client_kind: "enrichment",
    ...Object.fromEntries(ENV_FIELDS.map((f) => [f, ""])),
  });

  function body() {
    const connection_env: Record<string, string> = {};
    for (const f of ENV_FIELDS) if (form[f].trim()) connection_env[f] = form[f].trim();
    const schema = (form.schema || "").trim();
    const er_schema = (form.er_schema || "").trim();
    if (schema) connection_env.schema = schema;
    if (er_schema) connection_env.er_schema = er_schema;
    return { name: form.name.trim(), connection_env, client_kind: form.client_kind as "enrichment" | "other" };
  }

  async function run(fn: () => Promise<void>, ok?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      if (ok) setNotice(ok);
    } catch (e) {
      setError(String((e as Error).message)); // server words verbatim (parity)
    } finally {
      setBusy(false);
    }
  }

  async function refresh() {
    await run(async () => {
      setRows((await erListRegistrations(key)).registrations);
      setLoaded(true);
    });
  }

  return (
    <div className="card" style={{ marginTop: 20 }}>
      <h3 className="card-title">ER service databases (registrations)</h3>
      <p className="card-hint">
        Register handed-over unified DBs for the ER service. Connection parameters are stored as{" "}
        <strong>ENV VAR NAMES only</strong> — values never leave <code>.env</code>. Live verification
        (connect + conformance + ledger bootstrap) runs before activation; the per-DB API key is
        shown <strong>exactly once</strong>. This panel speaks the same contract as{" "}
        <code>/v1/registrations</code> and the <code>er_register_db</code> MCP tool.
      </p>

      <div className="field" style={{ marginBottom: 12 }}>
        <input
          type="password"
          placeholder="ER service-admin key (session only — never stored)"
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
      </div>

      {error && <div className="banner banner-error" style={{ marginBottom: 12 }}>{error}</div>}
      {notice && <div className="banner banner-success" style={{ marginBottom: 12 }}>{notice}</div>}

      <div className="btn-row" style={{ marginBottom: 14 }}>
        <button className="btn btn-primary" onClick={refresh} disabled={busy || !key}>
          {busy ? "Working…" : "Load registrations"}
        </button>
      </div>

      {loaded && (
        <table className="mono" style={{ width: "100%", fontSize: 12, marginBottom: 16 }}>
          <thead>
            <tr>
              <td>name</td>
              <td>kind</td>
              <td>health</td>
              <td>enabled</td>
              <td>conformance</td>
              <td>actions</td>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.registration_id}>
                <td>{r.name}</td>
                <td>{r.client_kind}</td>
                <td>{r.health}</td>
                <td>{r.enabled ? "yes" : "no"}</td>
                <td>{r.conformance ? (r.conformance.ok ? "ok" : `missing: ${r.conformance.missing_tables.join(", ")}`) : "—"}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button
                    className="btn btn-ghost"
                    disabled={busy || !key}
                    onClick={() => run(async () => { await erSetEnabled(key, r.registration_id, !r.enabled); await erListRegistrations(key).then((x) => setRows(x.registrations)); })}
                  >
                    {r.enabled ? "disable" : "enable"}
                  </button>{" "}
                  <button
                    className="btn btn-ghost"
                    disabled={busy || !key}
                    onClick={() =>
                      run(async () => {
                        const rotated = await erRotateKey(key, r.registration_id);
                        setNotice(`New key for ${r.name} (shown once, copy now): ${rotated.api_key}`);
                        const x = await erListRegistrations(key);
                        setRows(x.registrations);
                      })
                    }
                  >
                    rotate key
                  </button>
                </td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={6}>none registered yet</td>
              </tr>
            )}
          </tbody>
        </table>
      )}

      <div className="section-label" style={{ marginTop: 18 }}>Register a new DB</div>
      <div className="form-grid" style={{ gap: 12, marginTop: 10 }}>
        <div className="field">
          <label>name (a-z0-9-)</label>
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="acme-crm" />
        </div>
        <div className="field">
          <label>client kind</label>
          <select value={form.client_kind} onChange={(e) => setForm({ ...form, client_kind: e.target.value })}>
            <option value="enrichment">enrichment</option>
            <option value="other">other</option>
          </select>
        </div>
        {ENV_FIELDS.map((f) => (
          <div className="field" key={f}>
            <label className="mono">{f} — ENV VAR NAME</label>
            <input
              value={form[f]}
              onChange={(e) => setForm({ ...form, [f]: e.target.value })}
              placeholder={f === "port" ? "ACME_PORT" : `ACME_${f.toUpperCase()}`}
            />
          </div>
        ))}
        <div className="field">
          <label className="mono">schema (optional, literal)</label>
          <input value={form.schema || ""} onChange={(e) => setForm({ ...form, schema: e.target.value })} placeholder="public" />
        </div>
        <div className="field">
          <label className="mono">er_schema (optional, literal)</label>
          <input value={form.er_schema || ""} onChange={(e) => setForm({ ...form, er_schema: e.target.value })} placeholder="merge_engine" />
        </div>
      </div>
      <div className="btn-row" style={{ marginTop: 14 }}>
        <button
          className="btn btn-primary"
          disabled={busy || !key}
          onClick={() =>
            run(async () => {
              const created = await erRegister(key, body());
              setNotice(`Registered ${created.name} — its per-DB key (shown ONCE, copy now): ${created.api_key}`);
              const x = await erListRegistrations(key);
              setRows(x.registrations);
              setLoaded(true);
            })
          }
        >
          Register (live-verified)
        </button>
        <button
          className="btn btn-ghost"
          disabled={busy || !key}
          onClick={() =>
            run(async () => {
              const v = await erConformanceTest(key, body());
              const c = v.conformance;
              setNotice(
                c.ok
                  ? "conformance: OK — every unified table present"
                  : `conformance: missing ${c.missing_tables.join(", ")}${c.unknown_tables.length ? `; unknown ${c.unknown_tables.join(", ")}` : ""}`
              );
            })
          }
        >
          Conformance test (dry run, stores nothing)
        </button>
      </div>
    </div>
  );
}
