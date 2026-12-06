import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Play,
  RotateCcw,
  ShieldAlert,
  Square,
  Terminal,
} from "lucide-react";
import { useToast } from "../../components/feedback/ToastContext";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  StatCard,
} from "../../components/ui/Primitives";
import { useRunStream } from "../../hooks/useRunStream";
import {
  cancelRun,
  inspectRepository,
  resumeRun,
  startDemoRun,
  startGenerateRun,
} from "../../services/api";
import type { GenerateRunRequest, OverviewResponse, RunStatusView } from "../../types";
import { describeRunStatus, formatDuration, formatFriendlyError } from "../../utils/format";

type PresetId = "quick" | "balanced" | "full";

const PRESETS: Record<
  PresetId,
  {
    label: string;
    subtitle: string;
    patch: Partial<GenerateRunRequest>;
  }
> = {
  quick: {
    label: "Quick Preview",
    subtitle: "1 task · small candidate pool · fast differential + AST repair (~100k tokens)",
    patch: {
      max_tasks: 1,
      pool_size: 2,
      max_waves: 1,
      max_retries: 2,
      budget_tokens: 90_000,
      max_calls: 35,
      improve_tests: true,
      target_score: 0.9,
      run_harbor: false,
    },
  },
  balanced: {
    label: "Balanced Generation",
    subtitle: "1–2 tasks · deeper proposal pool · multi-wave recovery + AST repair",
    patch: {
      max_tasks: 2,
      pool_size: 4,
      max_waves: 2,
      max_retries: 2,
      budget_tokens: 180_000,
      max_calls: 70,
      improve_tests: true,
      target_score: 0.9,
      run_harbor: false,
    },
  },
  full: {
    label: "Full Benchmark Validation",
    subtitle: "Up to 5 tasks · full AST repair + Harbor Docker gate when host socket is enabled",
    patch: {
      max_tasks: 5,
      pool_size: 6,
      max_waves: 3,
      max_retries: 3,
      budget_tokens: 450_000,
      max_calls: 160,
      improve_tests: true,
      target_score: 0.9,
      run_harbor: true,
    },
  },
};

export function FactoryPage({
  overview,
  activeRun,
  onRunSelected,
  onRefreshOverview,
  onOpenDemo,
}: {
  overview: OverviewResponse;
  activeRun: RunStatusView | null;
  onRunSelected: (run: RunStatusView) => void;
  onRefreshOverview: () => void;
  onOpenDemo: () => void;
}) {
  const { pushToast } = useToast();
  const { provider_info, docker } = overview;

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [preset, setPreset] = useState<PresetId>("quick");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [logsExpanded, setLogsExpanded] = useState(false);
  const [repoReadyInfo, setRepoReadyInfo] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);
  const [checkingRepo, setCheckingRepo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);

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

  useRunStream(activeRun, onRunSelected, onRefreshOverview);

  useEffect(() => {
    if (!activeRun?.is_active) {
      setElapsedSec(0);
      return;
    }
    const startMs = activeRun.created_at ? new Date(activeRun.created_at).getTime() : Date.now();
    const tick = () => setElapsedSec(Math.max(0, (Date.now() - startMs) / 1000));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [activeRun?.is_active, activeRun?.created_at, activeRun?.run_id]);

  const applyPreset = (id: PresetId) => {
    setPreset(id);
    const p = PRESETS[id];
    setForm((prev) => ({
      ...prev,
      ...p.patch,
      run_harbor: docker.connected ? Boolean(p.patch.run_harbor) : false,
    }));
  };

  const handleValidateRepo = async () => {
    setCheckingRepo(true);
    setRepoReadyInfo(null);
    setErr(null);
    try {
      const res = await inspectRepository({
        upstream_url: form.upstream_url,
        base_commit: form.base_commit,
        use_cache: true,
        max_opportunities: 6,
      });
      setRepoReadyInfo({
        ok: true,
        message: `Verified ${res.package_name}: ${res.module_count} AST modules, ${res.public_api_count} public symbols, ${res.test_file_count} test files ready.`,
      });
      pushToast("Repository snapshot verified cleanly.", "ok");
    } catch (e) {
      const msg = formatFriendlyError(e instanceof Error ? e.message : String(e));
      setRepoReadyInfo({ ok: false, message: msg });
      setErr(msg);
    } finally {
      setCheckingRepo(false);
    }
  };

  const handleLaunchLive = async () => {
    setBusy(true);
    setErr(null);
    try {
      const started = await startGenerateRun({
        ...form,
        run_harbor: docker.connected ? form.run_harbor : false,
      });
      onRunSelected(started);
      pushToast(`Started live factory run ${started.run_id}`, "info");
    } catch (e) {
      const msg = formatFriendlyError(e instanceof Error ? e.message : String(e));
      setErr(msg);
      pushToast(msg, "bad");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchDemoStream = async () => {
    setBusy(true);
    setErr(null);
    try {
      const demo = await startDemoRun();
      onRunSelected(demo);
      pushToast("Replaying historical evidence into execution panel.", "info");
    } catch (e) {
      setErr(formatFriendlyError(e instanceof Error ? e.message : String(e)));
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
      pushToast("Cancellation requested.", "warn");
    } catch (e) {
      setErr(formatFriendlyError(e instanceof Error ? e.message : String(e)));
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async () => {
    if (!activeRun?.resumable) return;
    setBusy(true);
    setErr(null);
    try {
      const resumed = await resumeRun(activeRun.run_id, {
        llm_provider: form.llm_provider,
        llm_model: form.llm_model,
        llm_fallback_model: form.llm_fallback_model,
        budget_tokens: form.budget_tokens,
        max_calls: form.max_calls,
        improve_tests: form.improve_tests,
        target_score: form.target_score,
        run_harbor: docker.connected ? form.run_harbor : false,
        harbor_repeats: form.harbor_repeats,
        workers: form.workers,
      });
      onRunSelected(resumed);
      pushToast(`Resuming checkpoint ${activeRun.run_id}`, "info");
    } catch (e) {
      setErr(formatFriendlyError(e instanceof Error ? e.message : String(e)));
    } finally {
      setBusy(false);
    }
  };

  const presets = provider_info.model_presets[form.llm_provider] || [];
  const activeKeyConfigured = Boolean(provider_info.configured_keys[form.llm_provider]);
  const budget = (activeRun?.budget || {}) as Record<string, unknown>;
  const activeCandidate = activeRun?.tasks.find(
    (t) => t.stage !== "ACCEPTED" && t.stage !== "REJECTED"
  );
  const stInfo = describeRunStatus(activeRun?.status ?? "unknown");

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Task Factory</h1>
          <p className="page-subtitle">
            Guided 3-step workflow to generate, test, mutation-repair, and verify new benchmark tasks.
          </p>
        </div>
        <div className="btn-row">
          <Button variant="secondary" leftIcon={<Play size={14} />} onClick={onOpenDemo}>
            Guided Walkthrough
          </Button>
          <Button variant="secondary" disabled={busy} onClick={() => void handleLaunchDemoStream()}>
            Replay Historical Run
          </Button>
        </div>
      </div>

      {err && <AlertBanner tone="bad" title="Execution Notice" message={err} />}

      {/* 3-Step Guided Wizard */}
      <Card>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
            gap: 10,
            marginBottom: 20,
          }}
        >
          {(
            [
              { n: 1, title: "1. Repository", desc: "Target repo & commit" },
              { n: 2, title: "2. Generation", desc: "Presets, model & mode" },
              { n: 3, title: "3. Review & Launch", desc: "Gates & budget check" },
            ] as const
          ).map((item) => (
            <button
              key={item.n}
              type="button"
              onClick={() => setStep(item.n)}
              style={{
                padding: "12px 14px",
                borderRadius: "var(--radius-md)",
                border: `1px solid ${step === item.n ? "var(--accent)" : "var(--border)"}`,
                background: step === item.n ? "var(--bg-active)" : "var(--bg-subtle)",
                textAlign: "left",
                cursor: "pointer",
                fontFamily: "inherit",
              }}
            >
              <div
                style={{
                  fontWeight: 600,
                  fontSize: 13.5,
                  color: step === item.n ? "var(--accent)" : "var(--text-primary)",
                }}
              >
                {item.title}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                {item.desc}
              </div>
            </button>
          ))}
        </div>

        {/* STEP 1: REPOSITORY */}
        {step === 1 && (
          <div className="stack-md">
            <div className="grid-2">
              <div className="field">
                <label className="field-label" htmlFor="factory-repo">
                  Approved Upstream Repository
                </label>
                <select
                  id="factory-repo"
                  className="select"
                  value={form.upstream_url}
                  onChange={(e) => {
                    setForm({ ...form, upstream_url: e.target.value });
                    setRepoReadyInfo(null);
                  }}
                >
                  {provider_info.approved_repositories.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
                <span className="field-help">
                  Pinned Track 1 starter repository (`pallets/click` verified on disk).
                </span>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="factory-commit">
                  Pinned Base Commit (40-char SHA)
                </label>
                <input
                  id="factory-commit"
                  className="input mono"
                  value={form.base_commit}
                  onChange={(e) => {
                    setForm({ ...form, base_commit: e.target.value });
                    setRepoReadyInfo(null);
                  }}
                />
                <span className="field-help">
                  Immutable git reference required for deterministic baseline &amp; solution diffs.
                </span>
              </div>
            </div>

            {repoReadyInfo && (
              <AlertBanner
                tone={repoReadyInfo.ok ? "ok" : "bad"}
                title={repoReadyInfo.ok ? "Repository Ready" : "Readiness Check Failed"}
                message={repoReadyInfo.message}
              />
            )}

            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <Button
                variant="secondary"
                disabled={checkingRepo}
                onClick={() => void handleValidateRepo()}
                leftIcon={<CheckCircle2 size={15} />}
              >
                {checkingRepo ? "Checking Repository..." : "Validate Repository Readiness"}
              </Button>
              <Button variant="primary" onClick={() => setStep(2)}>
                Continue to Generation <ChevronRight size={15} />
              </Button>
            </div>
          </div>
        )}

        {/* STEP 2: GENERATION */}
        {step === 2 && (
          <div className="stack-md">
            <div>
              <div className="field-label" style={{ marginBottom: 8 }}>
                Quality &amp; Scale Preset
              </div>
              <div className="grid-3">
                {(Object.keys(PRESETS) as PresetId[]).map((pid) => {
                  const p = PRESETS[pid];
                  const active = preset === pid;
                  return (
                    <button
                      key={pid}
                      type="button"
                      className={`list-item-btn ${active ? "selected" : ""}`}
                      onClick={() => applyPreset(pid)}
                    >
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>{p.label}</div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                        {p.subtitle}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid-3">
              <div className="field">
                <label className="field-label" htmlFor="factory-tasks">
                  Tasks to Generate
                </label>
                <input
                  id="factory-tasks"
                  className="input"
                  type="number"
                  min={1}
                  max={5}
                  value={form.max_tasks}
                  onChange={(e) => setForm({ ...form, max_tasks: Number(e.target.value) })}
                />
              </div>

              <div className="field">
                <label className="field-label" htmlFor="factory-provider">
                  LLM Provider
                </label>
                <select
                  id="factory-provider"
                  className="select"
                  value={form.llm_provider}
                  onChange={(e) => {
                    const prov = e.target.value as "gemini" | "openai";
                    const first = provider_info.model_presets[prov]?.[0] || "";
                    setForm({ ...form, llm_provider: prov, llm_model: first });
                  }}
                >
                  {provider_info.available_providers.map((p) => (
                    <option key={p} value={p}>
                      {p} ({provider_info.configured_keys[p] ? "API key configured" : "key missing"})
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="factory-model">
                  Primary Model
                </label>
                <select
                  id="factory-model"
                  className="select"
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
            </div>

            <div className="grid-2">
              <div className="field">
                <label className="field-label" htmlFor="factory-fallback">
                  Explicit Quota Fallback Model
                </label>
                <input
                  id="factory-fallback"
                  className="input mono"
                  value={form.llm_fallback_model ?? ""}
                  onChange={(e) =>
                    setForm({ ...form, llm_fallback_model: e.target.value || null })
                  }
                  placeholder="Optional fallback model"
                />
                <span className="field-help">
                  Used transparently only if primary hits rate/quota limits.
                </span>
              </div>

              <div className="field">
                <span className="field-label">Execution Mode &amp; Quality Gates</span>
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={form.run_harbor && docker.connected}
                    disabled={!docker.connected}
                    onChange={(e) => setForm({ ...form, run_harbor: e.target.checked })}
                  />
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>
                      Run Harbor 0.25.0 Container Gate
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                      {docker.connected
                        ? "Host Docker daemon connected — validates NOP & Oracle in Linux sandboxes."
                        : "Disabled in Safe Mode (host Docker socket not mounted)."}
                    </div>
                  </div>
                </label>
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <Button variant="secondary" onClick={() => setStep(1)}>
                Back to Repository
              </Button>
              <Button variant="primary" onClick={() => setStep(3)}>
                Continue to Review <ChevronRight size={15} />
              </Button>
            </div>
          </div>
        )}

        {/* STEP 3: REVIEW & LAUNCH */}
        {step === 3 && (
          <div className="stack-md">
            <div className="grid-3">
              <StatCard
                label="Target & Tasks"
                value={`${form.max_tasks} task${form.max_tasks > 1 ? "s" : ""}`}
                hint={<span className="mono">{form.base_commit.slice(0, 12)} · Click</span>}
              />
              <StatCard
                label="Model & Budget"
                value={form.llm_model}
                hint={`${form.budget_tokens.toLocaleString()} max tokens · ${form.max_calls} API calls`}
              />
              <StatCard
                label="Mandatory Gates"
                value={form.improve_tests ? `AST ≥ ${(form.target_score * 100).toFixed(0)}%` : "Diff Gate"}
                hint={
                  docker.connected && form.run_harbor
                    ? "Harbor NOP/Oracle Enabled"
                    : "Differential + AST (Harbor Offline)"
                }
              />
            </div>

            {!activeKeyConfigured && (
              <AlertBanner
                tone="warn"
                title="Provider API Key Not Detected"
                message={`No active API key configured for ${form.llm_provider} in container .env. Live generation will require a valid key; use Guided Demo for zero-quota showcase playback.`}
              />
            )}

            {!docker.connected && (
              <AlertBanner
                tone="info"
                title="Safe Mode Active (Harbor Disabled)"
                message="The control-plane container runs without a host Docker socket by default. Differential validation & AST mutation testing run inside isolated worktrees; to run live Harbor containers from the UI, enable docker-compose.harbor.yml."
              />
            )}

            {/* Collapsible Advanced Settings */}
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-md)",
                overflow: "hidden",
              }}
            >
              <button
                type="button"
                onClick={() => setAdvancedOpen((o) => !o)}
                style={{
                  width: "100%",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "10px 14px",
                  border: "none",
                  background: "var(--bg-subtle)",
                  color: "var(--text-primary)",
                  fontFamily: "inherit",
                  fontSize: 13,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <span>Advanced Settings (Pool, Waves, Retries, Mutation Workers &amp; Budget)</span>
                {advancedOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
              </button>
              {advancedOpen && (
                <div
                  style={{
                    padding: 14,
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
                    gap: 12,
                  }}
                >
                  <div className="field">
                    <label className="field-label" htmlFor="adv-pool">
                      Candidate Pool
                    </label>
                    <input
                      id="adv-pool"
                      className="input"
                      type="number"
                      min={1}
                      max={12}
                      value={form.pool_size}
                      onChange={(e) => setForm({ ...form, pool_size: Number(e.target.value) })}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="adv-waves">
                      Max Waves
                    </label>
                    <input
                      id="adv-waves"
                      className="input"
                      type="number"
                      min={1}
                      max={4}
                      value={form.max_waves}
                      onChange={(e) => setForm({ ...form, max_waves: Number(e.target.value) })}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="adv-retries">
                      Retries / Candidate
                    </label>
                    <input
                      id="adv-retries"
                      className="input"
                      type="number"
                      min={1}
                      max={5}
                      value={form.max_retries}
                      onChange={(e) => setForm({ ...form, max_retries: Number(e.target.value) })}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="adv-workers">
                      Mutation Workers
                    </label>
                    <input
                      id="adv-workers"
                      className="input"
                      type="number"
                      min={1}
                      max={8}
                      value={form.workers}
                      onChange={(e) => setForm({ ...form, workers: Number(e.target.value) })}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="adv-tokens">
                      Token Budget
                    </label>
                    <input
                      id="adv-tokens"
                      className="input"
                      type="number"
                      min={5000}
                      step={5000}
                      value={form.budget_tokens}
                      onChange={(e) =>
                        setForm({ ...form, budget_tokens: Number(e.target.value) })
                      }
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="adv-calls">
                      API Call Limit
                    </label>
                    <input
                      id="adv-calls"
                      className="input"
                      type="number"
                      min={5}
                      max={500}
                      value={form.max_calls}
                      onChange={(e) => setForm({ ...form, max_calls: Number(e.target.value) })}
                    />
                  </div>
                </div>
              )}
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <Button variant="secondary" onClick={() => setStep(2)}>
                Back to Generation
              </Button>
              <Button
                variant="primary"
                disabled={busy || Boolean(activeRun?.is_active)}
                onClick={() => void handleLaunchLive()}
                leftIcon={<Play size={15} />}
              >
                Launch Live Generation
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* Active / Selected Execution Monitor */}
      {activeRun && (
        <Card>
          <CardHeader
            title={
              <span style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <span>Execution Monitor</span>
                <code style={{ fontSize: 13 }}>{activeRun.run_id}</code>
                <Badge tone={stInfo.tone} dot pulse={activeRun.is_active}>
                  {stInfo.label}
                </Badge>
                {activeRun.mode === "demo" && <Badge tone="warn">Historical Demo Playback</Badge>}
              </span>
            }
            description={`Models: ${
              activeRun.models_used.length > 0
                ? activeRun.models_used.join(", ")
                : activeRun.llm_model || "Not recorded"
            }`}
            actions={
              <div className="btn-row">
                {activeRun.is_active && (
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={busy}
                    onClick={() => void handleCancel()}
                    leftIcon={<Square size={13} />}
                  >
                    Cancel Run
                  </Button>
                )}
                {activeRun.resumable && (
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={busy}
                    onClick={() => void handleResume()}
                    leftIcon={<RotateCcw size={13} />}
                  >
                    Resume Checkpoint
                  </Button>
                )}
              </div>
            }
          />

          <div className="grid-metrics" style={{ marginBottom: 16 }}>
            <StatCard
              label="Current Stage"
              value={activeCandidate ? activeCandidate.stage : stInfo.label}
              hint={
                activeCandidate
                  ? `Active: ${activeCandidate.slug || activeCandidate.task_id}`
                  : stInfo.explanation
              }
            />
            <StatCard
              label="Accepted / Rejected"
              value={`${activeRun.accepted_task_ids.length} / ${activeRun.rejected_task_ids.length}`}
              hint={`Target: ${activeRun.max_tasks} tasks`}
            />
            <StatCard
              label="Tokens & API Calls"
              value={Number(budget.spent_tokens ?? 0).toLocaleString()}
              hint={`${Number(budget.calls_made ?? 0)} API calls · limit ${
                budget.max_total_tokens ? Number(budget.max_total_tokens).toLocaleString() : "n/a"
              }`}
            />
            <StatCard
              label="Elapsed Time"
              value={
                activeRun.is_active
                  ? formatDuration(elapsedSec)
                  : formatDuration(
                      activeRun.tasks.reduce((acc, t) => acc + (t.duration_sec ?? 0), 0)
                    )
              }
              hint={docker.connected ? "Harbor Connected" : "Safe Mode (No Host Socket)"}
            />
          </div>

          {/* Candidate Table */}
          <div className="table-container" style={{ marginBottom: 14 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Candidate Task</th>
                  <th>Module</th>
                  <th>Stage</th>
                  <th>Model &amp; Usage</th>
                </tr>
              </thead>
              <tbody>
                {activeRun.tasks.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--text-muted)", textAlign: "center" }}>
                      Waiting for candidate generation proposals…
                    </td>
                  </tr>
                ) : (
                  activeRun.tasks.map((t) => (
                    <tr key={t.task_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{t.slug || t.task_id}</div>
                        {t.error_history && t.error_history.length > 0 && (
                          <div
                            style={{
                              fontSize: 12,
                              color: "var(--bad-ink)",
                              display: "flex",
                              alignItems: "center",
                              gap: 4,
                              marginTop: 2,
                            }}
                          >
                            <AlertTriangle size={12} />
                            <span>
                              {formatFriendlyError(t.error_history[t.error_history.length - 1])}
                            </span>
                          </div>
                        )}
                      </td>
                      <td className="mono">{t.target_module || "pending"}</td>
                      <td>
                        <Badge
                          tone={
                            t.stage === "ACCEPTED"
                              ? "ok"
                              : t.stage === "REJECTED"
                              ? "bad"
                              : "info"
                          }
                        >
                          {t.stage} ({t.attempt}/{t.max_retries})
                        </Badge>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {(t.models_used || []).join(", ") || activeRun.llm_model || "gemini/gemini-2.5-flash"}
                        <div style={{ color: "var(--text-muted)" }}>
                          {(t.tokens_used ?? 0).toLocaleString()} tok · {t.duration_sec ?? 0}s
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Expandable Execution Terminal Panel (Secondary) */}
          <div
            style={{
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-md)",
              overflow: "hidden",
            }}
          >
            <button
              type="button"
              onClick={() => setLogsExpanded((o) => !o)}
              style={{
                width: "100%",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "10px 14px",
                border: "none",
                background: "var(--bg-subtle)",
                color: "var(--text-primary)",
                fontFamily: "inherit",
                fontSize: 12.5,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                <Terminal size={14} />
                Execution Log Stream ({activeRun.logs.length} lines)
              </span>
              {logsExpanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
            </button>
            {logsExpanded && (
              <div
                style={{
                  background: "var(--bg-code)",
                  color: "var(--text-code)",
                  padding: 12,
                  maxHeight: 280,
                  overflowY: "auto",
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  lineHeight: 1.55,
                }}
              >
                {activeRun.logs.length === 0 ? (
                  <div style={{ color: "#94a3b8" }}>
                    No live stream buffer attached to this historical checkpoint.
                  </div>
                ) : (
                  activeRun.logs.map((entry) => (
                    <div key={entry.seq}>
                      <span style={{ color: "#64748b" }}>[{entry.seq}]</span> {entry.message}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {!activeRun.resumable && activeRun.status === "completed" && (
            <div style={{ marginTop: 12, fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
              <ShieldAlert size={14} />
              <span>Run completed cleanly — checkpoint resume disabled because target tasks were accepted.</span>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
