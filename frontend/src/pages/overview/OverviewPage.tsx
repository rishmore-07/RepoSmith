import { useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Cpu,
  FlaskConical,
  FolderGit2,
  GitBranch,
  PackageCheck,
  Play,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { Badge, Button, Card, CardHeader, StatCard } from "../../components/ui/Primitives";
import type { OverviewResponse, PageId } from "../../types";
import {
  describeRunStatus,
  formatBytes,
  formatDuration,
  formatOptionalPercent,
  formatReward,
  humanizeTaskTitle,
} from "../../utils/format";

interface PipelineStageInfo {
  id: number;
  title: string;
  shortDesc: string;
  detail: string;
  icon: typeof FolderGit2;
}

const PIPELINE_STAGES: PipelineStageInfo[] = [
  {
    id: 1,
    title: "Repository Analysis",
    shortDesc: "Pin commit & AST map",
    detail:
      "Checks out an immutable upstream commit (Click 8.5.1 @ cf19179), maps public APIs, dependency edges, tests, and novelty gaps.",
    icon: FolderGit2,
  },
  {
    id: 2,
    title: "Task Generation",
    shortDesc: "Novel feature specs",
    detail:
      "Synthesizes realistic, non-trivial feature specifications targeting distinct modules while rejecting duplicates or bug fixes.",
    icon: Sparkles,
  },
  {
    id: 3,
    title: "Solution & Tests",
    shortDesc: "Isolated authoring",
    detail:
      "Solution Engineer and Test Engineer run in isolated contexts—hidden feature tests never see the reference patch.",
    icon: GitBranch,
  },
  {
    id: 4,
    title: "Differential Validation",
    shortDesc: "NOP fail · Oracle pass",
    detail:
      "Verifies every feature test fails against the unpatched baseline and passes cleanly with existing regressions against the solution.",
    icon: CheckCircle2,
  },
  {
    id: 5,
    title: "Mutation Testing",
    shortDesc: "Inject AST faults",
    detail:
      "Generates deterministic boundary, condition, return-value, and omission mutants to expose weak test assertions.",
    icon: FlaskConical,
  },
  {
    id: 6,
    title: "Autonomous Test Repair",
    shortDesc: "Self-heal surviving gaps",
    detail:
      "AI Test Repair Agent inspects uncovered behavioral contracts and iteratively repairs tests gated by strict Oracle checks.",
    icon: Wrench,
  },
  {
    id: 7,
    title: "Harbor Verification",
    shortDesc: "Isolated Linux sandbox",
    detail:
      "Executes both NOP and Oracle trials inside --network=none Harbor 0.25.0 containers with CTRF grading (0.0 vs 1.0).",
    icon: ShieldCheck,
  },
  {
    id: 8,
    title: "Benchmark Export",
    shortDesc: "Replay & SHA-256 ZIP",
    detail:
      "Validates patch disjointness, computes SHA-256 artifact manifests, and packages a clean-machine replay archive.",
    icon: PackageCheck,
  },
];

export function OverviewPage({
  overview,
  onNavigate,
  onSelectTask,
  onInspectRun,
  onOpenDemo,
}: {
  overview: OverviewResponse;
  onNavigate: (page: PageId) => void;
  onSelectTask: (slug: string) => void;
  onInspectRun: (runId: string) => void;
  onOpenDemo: () => void;
}) {
  const [selectedStage, setSelectedStage] = useState<number>(6);
  const quality = overview.benchmark_summary as Record<string, unknown>;
  const acceptedCount = Number(quality.accepted_tasks ?? overview.tasks.filter((t) => t.accepted).length);
  const totalTasks = Number(quality.total_tasks ?? overview.tasks.length);
  const scored = overview.tasks
    .map((t) => t.mutation_after)
    .filter((score): score is number => score !== null);
  const meanFromTasks = scored.length
    ? scored.reduce((sum, score) => sum + score, 0) / scored.length
    : null;
  const meanAfter =
    typeof quality.mean_mutation_score_after === "number"
      ? quality.mean_mutation_score_after
      : meanFromTasks;
  const showcase = overview.mutation_showcase;
  const exportPassed = overview.export_verification?.overall_passed === true;
  const archiveSize = overview.export_verification?.archive_size_bytes;
  const activeStageObj = PIPELINE_STAGES.find((s) => s.id === selectedStage) ?? PIPELINE_STAGES[0];
  const harborVerified = overview.tasks.filter(
    (t) => t.harbor_nop_rewards[0] === 0 && t.harbor_oracle_rewards[0] === 1
  ).length;

  const regSample = overview.tasks.find((t) => t.regression_passed > 0)?.regression_passed ?? 0;
  const regFailed = overview.tasks.reduce((acc, t) => acc + t.regression_failed, 0);

  return (
    <div className="stack-lg">
      {/* Hero Summary */}
      <Card>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 20,
            flexWrap: "wrap",
          }}
        >
          <div style={{ maxWidth: 680 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
              <Badge tone="info">Innodata Track 1 · Proof-Carrying Task Factory</Badge>
              <Badge tone={overview.docker.connected ? "ok" : "neutral"} dot>
                {overview.docker.connected ? "Harbor CLI ready" : "Safe Mode Verified"}
              </Badge>
            </div>
            <h1 className="page-title" style={{ fontSize: 22 }}>
              Turn real repositories into self-verified coding benchmarks
            </h1>
            <p className="page-subtitle" style={{ fontSize: 13.5, marginTop: 6 }}>
              RepoSmith converts real software repositories into validated coding benchmark tasks
              and automatically improves the quality of generated tests using AST mutation testing
              and isolated Harbor verification.
            </p>
          </div>
          <div className="btn-row">
            <Button
              variant="primary"
              leftIcon={<Cpu size={15} />}
              onClick={() => onNavigate("factory")}
            >
              Generate New Tasks
            </Button>
            <Button variant="secondary" leftIcon={<Play size={15} />} onClick={onOpenDemo}>
              Explore Guided Demo
            </Button>
          </div>
        </div>
      </Card>

      {/* High-Value Metrics */}
      <div className="grid-metrics">
        <StatCard
          label="Accepted Benchmark Tasks"
          value={`${acceptedCount} / ${totalTasks}`}
          badge={<Badge tone="ok">Disjoint</Badge>}
          hint={
            overview.tasks.length
              ? `${new Set(overview.tasks.map((t) => t.component)).size} components represented`
              : "No accepted tasks loaded"
          }
        />
        <StatCard
          label="Final Mutation Score"
          value={formatOptionalPercent(meanAfter, 1)}
          valueColor={meanAfter === null ? undefined : "var(--ok)"}
          badge={<Badge tone={meanAfter === null ? "neutral" : "ok"}>{meanAfter === null ? "Unmeasured" : "Measured"}</Badge>}
          hint={
            showcase
              ? `Flagship task repaired ${formatOptionalPercent(showcase.initial_mutation_score, 2)} → ${formatOptionalPercent(showcase.final_mutation_score, 2)}`
              : "Shown only when mutation reports exist"
          }
        />
        <StatCard
          label="Harbor 0.25.0 Validation"
          value={
            overview.tasks.length === 0
              ? "No tasks"
              : harborVerified === overview.tasks.length
                ? "NOP 0.0 / Oracle 1.0"
                : `${harborVerified} verified`
          }
          badge={
            <Badge tone={harborVerified === overview.tasks.length && overview.tasks.length > 0 ? "ok" : "warn"}>
              {harborVerified} / {overview.tasks.length}
            </Badge>
          }
          hint="Counts tasks whose recorded NOP reward is 0 and Oracle reward is 1"
        />
        <StatCard
          label="Regression Test Results"
          value={regSample > 0 ? `${regSample} passed` : "—"}
          hint={`${regFailed} regression failures across ${overview.tasks.length} tasks`}
        />
        <StatCard
          label="Benchmark Export Readiness"
          value={exportPassed ? "Ready" : "Pending"}
          badge={
            <Badge tone={exportPassed ? "ok" : "warn"}>
              {typeof archiveSize === "number" ? formatBytes(archiveSize) : "—"}
            </Badge>
          }
          hint="Ready only when export verification recorded an overall pass"
        />
      </div>

      {/* Interactive 8-Stage Pipeline */}
      <Card>
        <CardHeader
          title="Interactive 8-Stage Benchmark Pipeline"
          description="Select any stage below to inspect what RepoSmith executes and verifies."
          actions={
            <Button size="sm" variant="ghost" onClick={() => onNavigate("factory")}>
              Configure &amp; Run <ArrowRight size={14} />
            </Button>
          }
        />
        <div className="pipeline-flow">
          {PIPELINE_STAGES.map((stage) => {
            const Icon = stage.icon;
            const isSel = selectedStage === stage.id;
            return (
              <button
                key={stage.id}
                type="button"
                className={`pipeline-step ${isSel ? "selected" : ""}`}
                aria-pressed={isSel}
                onClick={() => setSelectedStage(stage.id)}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    color: isSel ? "var(--accent)" : "var(--text-muted)",
                  }}
                >
                  <span className="pipeline-step-num">0{stage.id}</span>
                  <Icon size={15} aria-hidden="true" />
                </div>
                <div className="pipeline-step-name">{stage.title}</div>
                <div className="pipeline-step-desc">{stage.shortDesc}</div>
              </button>
            );
          })}
        </div>

        <div
          style={{
            marginTop: 14,
            padding: "12px 14px",
            borderRadius: "var(--radius-md)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <div>
            <div style={{ fontSize: 13, fontWeight: 600 }}>
              Stage {activeStageObj.id}: {activeStageObj.title}
            </div>
            <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 2 }}>
              {activeStageObj.detail}
            </div>
          </div>
          {selectedStage === 5 || selectedStage === 6 ? (
            <Button size="sm" onClick={() => onNavigate("proof-lab")}>
              Open Proof Lab
            </Button>
          ) : selectedStage === 8 ? (
            <Button size="sm" onClick={() => onNavigate("exports")}>
              Open Exports
            </Button>
          ) : null}
        </div>
      </Card>

      {/* Historical USP Highlight + Recent Previews */}
      {showcase && (
        <Card>
          <CardHeader
            icon={<FlaskConical size={16} style={{ color: "var(--accent)" }} />}
            title="Autonomous Mutation Repair Highlight (69.57% → 100.00%)"
            description={`Measured on ${showcase.task_slug} across 3 bounded repair iterations.`}
            actions={
              <div className="btn-row">
                <Badge tone="warn">Historical Execution Evidence</Badge>
                <Button size="sm" variant="primary" onClick={() => onNavigate("proof-lab")}>
                  Explore Interactive Proof Lab
                </Button>
              </div>
            }
          />
          <div className="grid-2">
            <div
              style={{
                padding: 14,
                borderRadius: "var(--radius-md)",
                border: "1px solid var(--warn-border)",
                background: "var(--warn-soft)",
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--warn-ink)" }}>
                Before Autonomous Repair
              </div>
              <div className="metric-value tabular" style={{ fontSize: 22 }}>
                {(showcase.initial_mutation_score * 100).toFixed(2)}%
              </div>
              <div style={{ fontSize: 12.5, color: "var(--warn-ink)", marginTop: 4 }}>
                {showcase.initial_killed} of {showcase.total_mutants} mutants killed ·{" "}
                <strong>{showcase.initial_survived} survived</strong> (untested edge cases)
              </div>
            </div>
            <div
              style={{
                padding: 14,
                borderRadius: "var(--radius-md)",
                border: "1px solid var(--ok-border)",
                background: "var(--ok-soft)",
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--ok-ink)" }}>
                After Iteration 3 Repair Gate
              </div>
              <div className="metric-value tabular" style={{ fontSize: 22, color: "var(--ok-ink)" }}>
                {(showcase.final_mutation_score * 100).toFixed(2)}%
              </div>
              <div style={{ fontSize: 12.5, color: "var(--ok-ink)", marginTop: 4 }}>
                {showcase.final_killed} of {showcase.total_mutants} mutants killed ·{" "}
                <strong>{showcase.final_survived} survived</strong> (Iterations 1 &amp; 2 rejected
                by Oracle gate)
              </div>
            </div>
          </div>
        </Card>
      )}

      <div className="grid-2">
        {/* Accepted Tasks Compact Preview */}
        <Card>
          <CardHeader
            title="Accepted Benchmark Tasks"
            description="Tasks loaded from packaged evidence. Rewards appear only when a run recorded them."
            actions={
              <Button size="sm" variant="ghost" onClick={() => onNavigate("tasks")}>
                View All <ArrowRight size={14} />
              </Button>
            }
          />
          <div className="stack-sm">
            {overview.tasks.map((t) => (
              <button
                key={t.slug}
                type="button"
                className="list-item-btn"
                onClick={() => {
                  onSelectTask(t.slug);
                  onNavigate("tasks");
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                  }}
                >
                  <span style={{ fontWeight: 600, fontSize: 13 }}>
                    {humanizeTaskTitle(t.slug, t.title)}
                  </span>
                  <Badge tone={t.mutation_after === null ? "neutral" : "ok"}>
                    {formatOptionalPercent(t.mutation_after, 0)} mut
                  </Badge>
                </div>
                <div
                  style={{
                    display: "flex",
                    gap: 10,
                    marginTop: 4,
                    fontSize: 12,
                    color: "var(--text-muted)",
                  }}
                >
                  <span className="mono">{t.component}</span>
                  <span>
                    +{t.patch_added}/-{t.patch_removed}
                  </span>
                  <span>
                    NOP {formatReward(t.harbor_nop_rewards[0])} · Oracle{" "}
                    {formatReward(t.harbor_oracle_rewards[0])}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </Card>

        {/* Recent Runs Compact Preview */}
        <Card>
          <CardHeader
            title="Recent Factory Runs"
            description="Latest recorded generation checkpoints & demo playbacks."
            actions={
              <Button size="sm" variant="ghost" onClick={() => onNavigate("runs")}>
                Full History <ArrowRight size={14} />
              </Button>
            }
          />
          <div className="stack-sm">
            {overview.recent_runs.slice(0, 5).map((r) => {
              const st = describeRunStatus(r.status);
              const budget = r.budget as Record<string, unknown>;
              return (
                <button
                  key={r.run_id}
                  type="button"
                  className="list-item-btn"
                  onClick={() => {
                    onInspectRun(r.run_id);
                    onNavigate("runs");
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 8,
                    }}
                  >
                    <span className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                      {r.run_id}
                    </span>
                    <Badge tone={st.tone} dot pulse={r.is_active}>
                      {st.label}
                    </Badge>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      gap: 12,
                      marginTop: 4,
                      fontSize: 12,
                      color: "var(--text-muted)",
                    }}
                  >
                    <span>{r.accepted_task_ids.length} accepted</span>
                    <span>{r.rejected_task_ids.length} rejected</span>
                    <span>{Number(budget.spent_tokens ?? 0).toLocaleString()} tok</span>
                    {r.tasks[0]?.duration_sec !== undefined && (
                      <span>{formatDuration(Number(r.tasks[0].duration_sec))}</span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </Card>
      </div>
    </div>
  );
}
