import { useEffect, useState } from "react";
import { OriginConfig, DestinationConfig, getActive, getStatus } from "./api";
import SetupScreen from "./components/SetupScreen";
import PipelineScreen from "./components/PipelineScreen";
import SettingsScreen from "./components/SettingsScreen";
import InvestigateScreen from "./components/InvestigateScreen";
import MetadataGraphScreen from "./components/MetadataGraphScreen";
import SplinkWorkbenchScreen from "./components/SplinkWorkbenchScreen";
import {
  loadOriginsFromStorage,
  saveOriginsToStorage,
  loadDestinationFromStorage,
  saveDestinationToStorage,
  loadActiveTabFromStorage,
  saveActiveTabToStorage,
  loadRunIdFromStorage,
} from "./store";

type Tab = "setup" | "pipeline" | "settings" | "investigate" | "graph" | "splink";
type Theme = "light" | "dark";

export default function App() {
  const [tab, setTabState] = useState<Tab>(() => (loadActiveTabFromStorage() as Tab) || "setup");
  const [origins, setOriginsState] = useState<OriginConfig[]>(() => loadOriginsFromStorage());
  const [destination, setDestinationState] = useState<DestinationConfig | null>(() =>
    loadDestinationFromStorage(),
  );
  const [theme, setTheme] = useState<Theme>(
    () => (localStorage.getItem("me-theme") as Theme) || "light",
  );
  // FIX-32 (issue #10): a workflow the server reports as running/interrupted
  // when this page mounts — re-attach the Pipeline screen to it so a reload
  // or a crashed tab no longer loses sight of a paused run.
  const [reattachRunId, setReattachRunId] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("me-theme", theme);
  }, [theme]);

  useEffect(() => {
    let cancelled = false;
    async function findActiveRun() {
      // The server's own list is the source of truth (an interrupted run lives
      // there, not in this browser's memory). Fall back to the last run id this
      // browser started, for the case where the app restarted and the
      // in-memory list is empty but the checkpoint (and its gate) survived.
      let pick: string | null = null;
      try {
        const { active } = await getActive();
        const byStatus = (wanted: string) =>
          active.find((w) => w.status === wanted)?.thread_id || null;
        pick = byStatus("interrupted") || byStatus("running");
      } catch {
        /* backend unreachable — nothing to re-attach to */
      }
      if (!pick) {
        const saved = loadRunIdFromStorage();
        if (saved) {
          try {
            const s = await getStatus(saved);
            if (["running", "interrupted"].includes(s.status)) pick = saved;
          } catch {
            /* stale id — the run is gone */
          }
        }
      }
      if (!cancelled && pick) {
        setReattachRunId(pick);
        setTab("pipeline"); // the gate card lives here; orient the operator to it
      }
    }
    findActiveRun();
    return () => {
      cancelled = true;
    };
    // Mount only — later state changes must not yank the operator off a tab.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function setTab(t: Tab) {
    setTabState(t);
    saveActiveTabToStorage(t);
  }

  function setOrigins(o: OriginConfig[]) {
    setOriginsState(o);
    saveOriginsToStorage(o);
  }

  function setDestination(d: DestinationConfig | null) {
    setDestinationState(d);
    saveDestinationToStorage(d);
  }

  const ready = origins.length > 0 && !!destination;

  return (
    <div className="app">
      <div className="app-header">
        <div className="logo">⇄</div>
        <h1>merge-engine</h1>
        <button
          className="theme-toggle"
          onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          aria-label="Toggle dark mode"
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
      </div>
      <p className="app-subtitle">
        Merge multiple databases into one, with a human check at every step.
      </p>

      <div className="tabs">
        <button
          className={`tab ${tab === "setup" ? "active" : ""}`}
          onClick={() => setTab("setup")}
        >
          Setup
          {(origins.length > 0 || destination) && (
            <span className="tab-badge">{origins.length + (destination ? 1 : 0)}</span>
          )}
        </button>
        <button
          className={`tab ${tab === "pipeline" ? "active" : ""}`}
          onClick={() => setTab("pipeline")}
        >
          Pipeline
          {ready && <span className="tab-badge">✓</span>}
        </button>
        <button
          className={`tab ${tab === "settings" ? "active" : ""}`}
          onClick={() => setTab("settings")}
        >
          Settings
        </button>
        <button
          className={`tab ${tab === "investigate" ? "active" : ""}`}
          onClick={() => setTab("investigate")}
        >
          Investigate
        </button>
        <button
          className={`tab ${tab === "graph" ? "active" : ""}`}
          onClick={() => setTab("graph")}
        >
          Graph
        </button>
        <button
          className={`tab ${tab === "splink" ? "active" : ""}`}
          onClick={() => setTab("splink")}
        >
          Splink
        </button>
      </div>

      <div style={{ display: tab === "setup" ? "block" : "none" }}>
        <SetupScreen
          origins={origins}
          destination={destination}
          onOriginsChange={setOrigins}
          onDestinationChange={setDestination}
        />
      </div>
      <div style={{ display: tab === "pipeline" ? "block" : "none" }}>
        <PipelineScreen origins={origins} destination={destination} reattachRunId={reattachRunId} />
      </div>
      <div style={{ display: tab === "settings" ? "block" : "none" }}>
        <SettingsScreen />
      </div>
      <div style={{ display: tab === "investigate" ? "block" : "none" }}>
        <InvestigateScreen />
      </div>
      <div style={{ display: tab === "graph" ? "block" : "none" }}>
        <MetadataGraphScreen />
      </div>
      <div style={{ display: tab === "splink" ? "block" : "none" }}>
        <SplinkWorkbenchScreen />
      </div>
    </div>
  );
}
