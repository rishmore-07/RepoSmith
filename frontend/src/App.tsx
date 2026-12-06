import { useCallback, useEffect, useState } from "react";
import { fetchOverview, startDemoRun } from "./api";
import { ExportReportView } from "./components/ExportReportView";
import { FactoryControlView } from "./components/FactoryControlView";
import { MutationShowcaseView } from "./components/MutationShowcaseView";
import { RepoIntelView } from "./components/RepoIntelView";
import { TaskExplorerView } from "./components/TaskExplorerView";
import type { OverviewResponse, RunStatusView } from "./types";

type TabId = "usp" | "factory" | "tasks" | "intel" | "export";

export function App() {
  const [tab, setTab] = useState<TabId>("usp");
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [activeRun, setActiveRun] = useState<RunStatusView | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchOverview();
      setOverview(data);
      if (!selectedSlug && data.tasks.length > 0) {
        setSelectedSlug(data.tasks[0].slug);
      }
      if (!activeRun && data.recent_runs.length > 0) {
        setActiveRun(data.recent_runs[0]);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }, [selectedSlug, activeRun]);

  useEffect(() => {
    void loadOverview();
  }, []);

  const handleStartDemo = async () => {
    try {
      const demo = await startDemoRun();
      setActiveRun(demo);
      setTab("factory");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div>
      <header className="topbar">
        <div className="brand-wrap">
          <div className="brand-mark">RS</div>
          <div>
            <div className="brand-title">RepoSmith Control Plane</div>
            <div className="brand-sub">
              Innodata Track 1 &bull; Proof-Carrying Coding Benchmark Factory
            </div>
          </div>
        </div>
        <div className="topbar-meta">
          {overview && (
            <>
              <span
                className={`pill ${
                  overview.docker.connected ? "pill-dark-ok" : "pill-dark-warn"
                }`}
              >
                Docker: {overview.docker.connected ? "Connected (Linux x86_64)" : "Disconnected"}
              </span>
              <span className="pill pill-dark-blue">
                {overview.provider_info.pinned_base_commit.slice(0, 12)} &bull; Click 8.5.1
              </span>
              <span
                className={`pill ${
                  activeRun?.mode === "demo"
                    ? "pill-dark-warn"
                    : activeRun?.is_active
                    ? "pill-dark-ok"
                    : "pill-dark-blue"
                }`}
              >
                {activeRun?.mode === "demo"
                  ? "DEMO MODE (Historical Evidence)"
                  : activeRun?.is_active
                  ? "LIVE PIPELINE RUNNING"
                  : "READY (Live + Demo Modes)"}
              </span>
            </>
          )}
        </div>
      </header>

      <nav className="nav-bar">
        <button
          type="button"
          className={`nav-tab ${tab === "usp" ? "active" : ""}`}
          onClick={() => setTab("usp")}
        >
          USP &amp; Proof Lab (69.57% &rarr; 100%)
        </button>
        <button
          type="button"
          className={`nav-tab ${tab === "factory" ? "active" : ""}`}
          onClick={() => setTab("factory")}
        >
          Live Factory &amp; Checkpoints
        </button>
        <button
          type="button"
          className={`nav-tab ${tab === "tasks" ? "active" : ""}`}
          onClick={() => setTab("tasks")}
        >
          Task Explorer ({overview?.tasks.length ?? 0}/5)
        </button>
        <button
          type="button"
          className={`nav-tab ${tab === "intel" ? "active" : ""}`}
          onClick={() => setTab("intel")}
        >
          Repository Intelligence
        </button>
        <button
          type="button"
          className={`nav-tab ${tab === "export" ? "active" : ""}`}
          onClick={() => setTab("export")}
        >
          Quality Report &amp; Export
        </button>
      </nav>

      <main className="container">
        {err && <div className="error-banner">{err}</div>}
        {!overview ? (
          <div className="card">Connecting to RepoSmith backend (`/api/overview`)...</div>
        ) : (
          <>
            {tab === "usp" && (
              <MutationShowcaseView
                overview={overview}
                onStartDemo={() => void handleStartDemo()}
                onSelectTask={(slug) => {
                  setSelectedSlug(slug);
                  setTab("tasks");
                }}
              />
            )}
            {tab === "factory" && (
              <FactoryControlView
                overview={overview}
                activeRun={activeRun}
                onRunSelected={setActiveRun}
                onRefreshOverview={() => void loadOverview()}
              />
            )}
            {tab === "tasks" && (
              <TaskExplorerView
                tasks={overview.tasks}
                selectedSlug={selectedSlug}
                onSelectSlug={setSelectedSlug}
              />
            )}
            {tab === "intel" && <RepoIntelView overview={overview} />}
            {tab === "export" && <ExportReportView overview={overview} />}
          </>
        )}
      </main>
    </div>
  );
}

