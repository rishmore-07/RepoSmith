import { useEffect, useRef, useState } from "react";
import {
  cancelRun,
  fetchRunStatus,
  resumeRun,
  startDemoRun,
  startGenerateRun,
} from "../api";
import type { GenerateRunRequest, OverviewResponse, RunStatusView } from "../types";

interface Props {
  overview: OverviewResponse;
  activeRun: RunStatusView | null;
  onRunSelected: (run: RunStatusView) => void;
  onRefreshOverview: () => void;
}

export function FactoryControlView({
  overview,
  activeRun,
  onRunSelected,
  onRefreshOverview,
}: Props) {
  const { provider_info } = overview;
  const [form, setForm] = useState<GenerateRunRequest>({
    upstream_url: provider_info.approved_repositories[0] || "https://github.com/pallets/click",
    base_commit: provider_info.pinned_base_commit,
    llm_provider: (provider_info.active_provider as "gemini" | "openai") || "gemini",
    llm_model: provider_info.active_model || "gemini/gemini-2.5-flash",
    llm_fallback_model: provider_info.fallback_model ?? "gemini/gemini-3.1-flash-lite",
    max_tasks: 1,
    pool_size: 3,
    max_waves: 2,
    max_retries: 2,
    budget_tokens: 100_000,
    max_calls: 40,
    improve_tests: true,
    target_score: 0.9,
    run_harbor: false,
    harbor_repeats: 1,
    workers: 4,
    avoid_existing: true,
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const logEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!activeRun || !activeRun.is_active) return;
    const es = new EventSource(`/api/runs/${encodeURIComponent(activeRun.run_id)}/stream`);
    es.addEventListener("snapshot", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          run: RunStatusView;
          new_logs: RunStatusView["logs"];
        };
        onRunSelected({
          ...parsed.run,
          logs: [...activeRun.logs, ...parsed.new_logs].filter(
            (item, idx, arr) => arr.findIndex((x) => x.seq === item.seq) === idx
          ),
        });
      } catch {
        // ignore parse glitch
      }
    });
    es.addEventListener("done", () => {
      es.close();
      fetchRunStatus(activeRun.run_id)
        .then((finalRun) => {
          onRunSelected(finalRun);
          onRefreshOverview();
        })
        .catch(() => undefined);
    });
    es.onerror = () => {
      es.close();
    };
    return () => es.close();
  }, [activeRun?.run_id, activeRun?.is_active]);

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeRun?.logs.length]);

  const handleLaunchLive = async () => {
    setBusy(true);
    setErr(null);
    try {
      const started = await startGenerateRun(form);
      onRunSelected(started);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchDemo = async () => {
    setBusy(true);
    setErr(null);
    try {
      const demo = await startDemoRun();
      onRunSelected(demo);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!activeRun) return;
    setBusy(true);
    try {
      const updated = await cancelRun(activeRun.run_id);
      onRunSelected(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async (runId: string) => {
    setBusy(true);
    setErr(null);
    try {
      const resumed = await resumeRun(runId, {
        llm_provider: form.llm_provider,
        llm_model: form.llm_model,
        llm_fallback_model: form.llm_fallback_model,
        budget_tokens: form.budget_tokens,
        max_calls: form.max_calls,
        improve_tests: form.improve_tests,
        target_score: form.target_score,
        run_harbor: form.run_harbor,
        harbor_repeats: form.harbor_repeats,
        workers: form.workers,
      });
      onRunSelected(resumed);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const presets = provider_info.model_presets[form.llm_provider] || [];
  const budget = (activeRun?.budget || {}) as Record<string, unknown>;

  return (
    <div>
      {err && <div className="error-banner">{err}</div>}

      <div className="card">
        <div className="section-header">
          <div>
            <h2 className="section-title">Factory Run &amp; Provider Configuration</h2>
            <div className="kpi-sub">
              Keys configured:{" "}
              {Object.entries(provider_info.configured_keys)
                .map(([k, v]) => `${k}=${v ? "SET" : "unset"}`)
                .join(" | ")}
            </div>
          </div>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={handleLaunchLive}
            >
              Run Live Generation
            </button>
            <button
              type="button"
              className="btn btn-orange"
              disabled={busy}
              onClick={handleLaunchDemo}
            >
              Run Guided Demo (Offline Historical)
            </button>
            {activeRun?.is_active && (
              <button
                type="button"
                className="btn btn-danger"
                disabled={busy}
                onClick={handleCancel}
              >
                Cancel Run
              </button>
            )}
          </div>
        </div>

        <div className="form-grid">
          <div className="field">
            <label>Approved GitHub Repository</label>
            <select
              value={form.upstream_url}
              onChange={(e) => setForm({ ...form, upstream_url: e.target.value })}
            >
              {provider_info.approved_repositories.map((repo) => (
                <option key={repo} value={repo}>
                  {repo}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Pinned Base Commit (40-char SHA)</label>
            <input
              value={form.base_commit}
              onChange={(e) => setForm({ ...form, base_commit: e.target.value })}
            />
          </div>
          <div className="field">
            <label>LLM Provider</label>
            <select
              value={form.llm_provider}
              onChange={(e) => {
                const prov = e.target.value as "gemini" | "openai";
                const firstModel = provider_info.model_presets[prov]?.[0] || "";
                setForm({ ...form, llm_provider: prov, llm_model: firstModel });
              }}
            >
              {provider_info.available_providers.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Primary Model</label>
            <select
              value={form.llm_model}
              onChange={(e) => setForm({ ...form, llm_model: e.target.value })}
            >
              {presets.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Quota Fallback Model (Explicit)</label>
            <input
              value={form.llm_fallback_model ?? ""}
              onChange={(e) =>
                setForm({ ...form, llm_fallback_model: e.target.value || null })
              }
            />
          </div>
          <div className="field">
            <label>Max Tasks</label>
            <input
              type="number"
              min={1}
              max={5}
              value={form.max_tasks}
              onChange={(e) => setForm({ ...form, max_tasks: Number(e.target.value) })}
            />
          </div>
          <div className="field">
            <label>Pool / Waves / Retries</label>
            <div style={{ display: "flex", gap: "6px" }}>
              <input
                type="number"
                min={1}
                max={12}
                value={form.pool_size}
                onChange={(e) => setForm({ ...form, pool_size: Number(e.target.value) })}
              />
              <input
                type="number"
                min={1}
                max={4}
                value={form.max_waves}
                onChange={(e) => setForm({ ...form, max_waves: Number(e.target.value) })}
              />
              <input
                type="number"
                min={1}
                max={5}
                value={form.max_retries}
                onChange={(e) => setForm({ ...form, max_retries: Number(e.target.value) })}
              />
            </div>
          </div>
          <div className="field">
            <label>Token Budget / Max Calls</label>
            <div style={{ display: "flex", gap: "6px" }}>
              <input
                type="number"
                min={5000}
                step={5000}
                value={form.budget_tokens}
                onChange={(e) => setForm({ ...form, budget_tokens: Number(e.target.value) })}
              />
              <input
                type="number"
                min={5}
                max={500}
                value={form.max_calls}
                onChange={(e) => setForm({ ...form, max_calls: Number(e.target.value) })}
              />
            </div>
          </div>
          <div className="checkbox-row">
            <input
              id="chk-improve"
              type="checkbox"
              checked={form.improve_tests}
              onChange={(e) => setForm({ ...form, improve_tests: e.target.checked })}
            />
            <label htmlFor="chk-improve">AST Mutation Repair (&ge;{form.target_score})</label>
          </div>
          <div className="checkbox-row">
            <input
              id="chk-harbor"
              type="checkbox"
              checked={form.run_harbor}
              onChange={(e) => setForm({ ...form, run_harbor: e.target.checked })}
            />
            <label htmlFor="chk-harbor">Run Harbor Docker Gate</label>
          </div>
        </div>
      </div>

      {activeRun && (
        <div className="card">
          <div className="section-header">
            <div>
              <h3 className="section-title">
                Run <code>{activeRun.run_id}</code> &bull;{" "}
                <span className={`pill ${activeRun.mode === "demo" ? "pill-warn" : "pill-blue"}`}>
                  {activeRun.mode === "demo"
                    ? "DEMO MODE (Historical Evidence)"
                    : activeRun.is_historical
                    ? "HISTORICAL CHECKPOINT"
                    : "LIVE EXECUTION"}
                </span>
              </h3>
              <div className="kpi-sub">
                Status: <strong>{activeRun.status}</strong> | Models:{" "}
                <code>
                  {activeRun.models_used.length > 0
                    ? activeRun.models_used.join(", ")
                    : activeRun.llm_model || "n/a"}
                </code>{" "}
                | Budget: <code>{String(budget.spent_tokens ?? 0)}</code> /{" "}
                <code>{String(budget.max_total_tokens ?? "n/a")}</code> tokens (
                <code>{String(budget.calls_made ?? 0)}</code> calls)
                {activeRun.last_heartbeat && ` | Heartbeat: ${activeRun.last_heartbeat}`}
              </div>
            </div>
            {!activeRun.is_active && activeRun.mode === "live" && (
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => handleResume(activeRun.run_id)}
              >
                Resume From Checkpoint
              </button>
            )}
          </div>

          <div className="two-col">
            <div>
              <h4 style={{ margin: "0 0 8px", fontSize: "13px" }}>
                Real-Time Pipeline &amp; Execution Log Stream
              </h4>
              <div className="log-console">
                {activeRun.logs.length === 0 ? (
                  <div className="log-line">
                    No in-memory stream logs attached (persisted checkpoint run; inspect task state
                    on the right).
                  </div>
                ) : (
                  activeRun.logs.map((entry) => (
                    <div key={entry.seq} className="log-line">
                      [{entry.seq}] {entry.message}
                    </div>
                  ))
                )}
                <div ref={logEndRef} />
              </div>
            </div>

            <div>
              <h4 style={{ margin: "0 0 8px", fontSize: "13px" }}>
                Candidate Acceptance &amp; Rejection Tracking ({activeRun.tasks.length})
              </h4>
              <div className="table-wrap" style={{ maxHeight: "300px", overflowY: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Task</th>
                      <th>Module</th>
                      <th>Stage</th>
                      <th>Model / Tokens</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeRun.tasks.map((t) => (
                      <tr key={t.task_id}>
                        <td>
                          <strong>{t.slug || t.task_id}</strong>
                          {t.error_history && t.error_history.length > 0 && (
                            <div style={{ fontSize: "11px", color: "var(--red)" }}>
                              {t.error_history[t.error_history.length - 1].slice(0, 120)}
                            </div>
                          )}
                        </td>
                        <td>{t.target_module || "-"}</td>
                        <td>
                          <span
                            className={`pill ${
                              t.stage === "ACCEPTED"
                                ? "pill-ok"
                                : t.stage === "REJECTED"
                                ? "pill-bad"
                                : "pill-blue"
                            }`}
                          >
                            {t.stage} ({t.attempt}/{t.max_retries})
                          </span>
                        </td>
                        <td style={{ fontSize: "12px" }}>
                          {(t.models_used || []).join(", ") || "-"}
                          <div>{t.tokens_used ?? 0} tok &bull; {t.duration_sec ?? 0}s</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <h3 className="section-title" style={{ marginBottom: "10px" }}>
          Recorded Factory Runs &amp; Resumable Checkpoints
        </h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Mode / Status</th>
                <th>Models Used</th>
                <th>Accepted / Rejected</th>
                <th>Tokens / Calls</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {overview.recent_runs.map((r) => {
                const b = r.budget as Record<string, unknown>;
                return (
                  <tr key={r.run_id}>
                    <td>
                      <code>{r.run_id}</code>
                    </td>
                    <td>
                      <span className={`pill ${r.mode === "demo" ? "pill-warn" : "pill-blue"}`}>
                        {r.mode.toUpperCase()} &bull; {r.status}
                      </span>
                    </td>
                    <td style={{ fontSize: "12px" }}>
                      {r.models_used.length > 0 ? r.models_used.join(", ") : r.llm_model || "-"}
                    </td>
                    <td>
                      {r.accepted_task_ids.length} accepted / {r.rejected_task_ids.length} rejected
                    </td>
                    <td>
                      {String(b.spent_tokens ?? 0)} tok ({String(b.calls_made ?? 0)} calls)
                    </td>
                    <td className="btn-row">
                      <button type="button" className="btn" onClick={() => onRunSelected(r)}>
                        Inspect
                      </button>
                      {r.mode === "live" && r.status !== "completed" && (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => handleResume(r.run_id)}
                        >
                          Resume
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

