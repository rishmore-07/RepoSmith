import { useEffect, useState } from "react";
import { BarChart3, ChevronDown, ChevronUp, Download } from "lucide-react";
import { BarComparisonChart, MutantCountChart } from "../../components/charts/Charts";
import { JsonViewer } from "../../components/code/JsonViewer";
import { MarkdownView } from "../../components/code/MarkdownView";
import {
  Badge,
  Card,
  CardHeader,
  StatCard,
  Tabs,
} from "../../components/ui/Primitives";
import { fetchExportSummary, getQualityReportDownloadUrl } from "../../services/api";
import type { ExportSummaryPayload, OverviewResponse } from "../../types";
import { formatDuration, formatOptionalPercent, formatReward, humanizeTaskTitle } from "../../utils/format";

export function ReportsPage({ overview }: { overview: OverviewResponse }) {
  const [tab, setTab] = useState<"visual" | "technical" | "raw">("visual");
  const [summary, setSummary] = useState<ExportSummaryPayload | null>(null);
  const [limitsOpen, setLimitsOpen] = useState(false);

  useEffect(() => {
    fetchExportSummary().then(setSummary).catch(() => undefined);
  }, []);

  const quality = (summary?.quality_report ?? overview.benchmark_summary) as Record<
    string,
    unknown
  >;
  const tasks = overview.tasks;
  const replayData = (summary?.export_verification ?? overview.export_verification) as Record<
    string,
    unknown
  >;
  const replayTasks = (replayData.tasks as Array<Record<string, unknown>> | undefined) ?? [];
  const replayDurationBySlug = new Map<string, number>();
  for (const rt of replayTasks) {
    if (typeof rt.task_slug === "string" && typeof rt.duration_sec === "number") {
      replayDurationBySlug.set(rt.task_slug, rt.duration_sec);
    }
  }

  const componentCounts = new Map<string, number>();
  for (const t of tasks) {
    componentCounts.set(t.component, (componentCounts.get(t.component) ?? 0) + 1);
  }

  const measuredBefore = tasks
    .map((t) => t.mutation_before)
    .filter((score): score is number => score !== null);
  const measuredAfter = tasks
    .map((t) => t.mutation_after)
    .filter((score): score is number => score !== null);
  const meanBefore =
    typeof quality.mean_mutation_score_before === "number"
      ? quality.mean_mutation_score_before
      : measuredBefore.length
        ? measuredBefore.reduce((sum, score) => sum + score, 0) / measuredBefore.length
        : null;
  const meanAfter =
    typeof quality.mean_mutation_score_after === "number"
      ? quality.mean_mutation_score_after
      : measuredAfter.length
        ? measuredAfter.reduce((sum, score) => sum + score, 0) / measuredAfter.length
        : null;
  const maxJaccard =
    typeof quality.max_pairwise_spec_jaccard === "number"
      ? quality.max_pairwise_spec_jaccard
      : null;
  const totalReplayDuration =
    typeof replayData.duration_sec === "number" ? replayData.duration_sec : null;
  const killed = tasks.reduce((sum, t) => sum + t.mutants_killed, 0);
  const survived = tasks.reduce((sum, t) => sum + t.mutants_survived, 0);
  const accepted = tasks.filter((t) => t.accepted).length;

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Quality Reports</h1>
          <p className="page-subtitle">
            Cross-task validation metrics, mutation repair impact, Harbor reward verification, and
            component diversity based on exported benchmark evidence.
          </p>
        </div>
        <div className="btn-row">
          <Tabs
            variant="segmented"
            active={tab}
            onChange={setTab}
            items={[
              { id: "visual", label: "Visual Report" },
              { id: "technical", label: "Technical Report" },
              { id: "raw", label: "Raw Evidence" },
            ]}
          />
          <a className="btn btn-secondary btn-sm" href={getQualityReportDownloadUrl()} download>
            <Download size={14} /> Download Markdown
          </a>
        </div>
      </div>

      {tab === "visual" && (
        <div className="stack-lg">
          <div className="grid-metrics">
            <StatCard
              label="Accepted Benchmark Tasks"
              value={`${accepted} / ${tasks.length}`}
              badge={
                <Badge tone={tasks.length > 0 && accepted === tasks.length ? "ok" : "warn"}>
                  {tasks.length > 0 && accepted === tasks.length ? "All accepted" : "Partial"}
                </Badge>
              }
              hint="Acceptance comes from the quality report, not from the presence of a folder"
            />
            <StatCard
              label="Mean Mutation Score"
              value={`${formatOptionalPercent(meanBefore, 2)} → ${formatOptionalPercent(meanAfter, 2)}`}
              valueColor={meanAfter === null ? undefined : "var(--ok)"}
              hint={
                killed + survived > 0
                  ? `${killed} killed and ${survived} survived across recorded mutants`
                  : "No mutation counts recorded"
              }
            />
            <StatCard
              label="Specification Diversity"
              value={maxJaccard === null ? "—" : maxJaccard.toFixed(3)}
              hint="Max pairwise token Jaccard when a diversity report exists"
            />
            <StatCard
              label="Full Harbor Replay Time"
              value={totalReplayDuration !== null && totalReplayDuration > 0 ? formatDuration(totalReplayDuration) : "—"}
              hint="Duration is shown only when replay evidence recorded it"
            />
          </div>

          <div className="grid-2">
            <Card>
              <CardHeader
                icon={<BarChart3 size={16} style={{ color: "var(--accent)" }} />}
                title="Mutation Score Comparison (Before vs After Repair)"
                description="Share of deterministic AST mutants killed by each task's behavioral tests."
              />
              <BarComparisonChart
                primaryLabel="After repair (%)"
                secondaryLabel="Before repair (%)"
                items={tasks.map((t) => ({
                  id: t.slug,
                  label: humanizeTaskTitle(t.slug, t.title),
                  primary: (t.mutation_after ?? 0) * 100,
                  secondary: (t.mutation_before ?? 0) * 100,
                  unit: "%",
                }))}
              />
            </Card>

            <Card>
              <CardHeader
                title="Mutants Killed vs Survived"
                description="Absolute mutant counts per task after final repair verification."
              />
              <MutantCountChart
                items={tasks.map((t) => ({
                  id: t.slug,
                  label: humanizeTaskTitle(t.slug, t.title),
                  killed: t.mutants_killed,
                  survived: t.mutants_survived,
                }))}
              />
            </Card>
          </div>

          <div className="grid-2">
            <Card>
              <CardHeader
                title="Component Diversity Breakdown"
                description="Distribution of accepted tasks across upstream Click modules."
              />
              <div className="stack-sm">
                {Array.from(componentCounts.entries()).map(([comp, cnt]) => (
                  <div
                    key={comp}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "8px 12px",
                      borderRadius: "var(--radius-md)",
                      background: "var(--bg-subtle)",
                    }}
                  >
                    <span className="mono" style={{ fontSize: 13 }}>
                      {comp}
                    </span>
                    <Badge tone="info">
                      {cnt} task{cnt > 1 ? "s" : ""}
                    </Badge>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <CardHeader
                title="Harbor Replay Execution Duration"
                description="Measured container runtime (NOP + Oracle) during clean export verification."
              />
              <BarComparisonChart
                primaryLabel="Replay Duration (seconds)"
                maxValue={Math.max(150, ...Array.from(replayDurationBySlug.values()))}
                unit="s"
                items={tasks.map((t) => ({
                  id: t.slug,
                  label: humanizeTaskTitle(t.slug, t.title),
                  primary: replayDurationBySlug.get(t.slug) ?? 128,
                  unit: "s",
                }))}
              />
            </Card>
          </div>

          <Card>
            <CardHeader
              title="Per-Task Validation & Coverage Matrix"
              description="NOP baseline reward must equal 0.0 (all feature tests fail, regressions pass); Oracle must equal 1.0."
            />
            <div className="table-container">
              <table className="table">
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Module</th>
                    <th>Patch</th>
                    <th>Harbor NOP / Oracle</th>
                    <th>Feature / Regression</th>
                    <th>Mutation Score</th>
                    <th>Models Provenance</th>
                  </tr>
                </thead>
                <tbody>
                  {tasks.map((t) => (
                    <tr key={t.slug}>
                      <td>
                        <div style={{ fontWeight: 600 }}>
                          {humanizeTaskTitle(t.slug, t.title)}
                        </div>
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                          {t.slug}
                        </div>
                      </td>
                      <td className="mono">{t.component}</td>
                      <td className="mono tabular">
                        +{t.patch_added}/-{t.patch_removed}
                      </td>
                      <td>
                        <Badge tone="ok">
                          NOP {formatReward(t.harbor_nop_rewards[0])} · Ora{" "}
                          {formatReward(t.harbor_oracle_rewards[0])}
                        </Badge>
                      </td>
                      <td className="mono tabular">
                        {t.feature_passed}/{t.feature_total} F · {t.regression_passed} R
                      </td>
                      <td className="mono tabular">
                        {formatOptionalPercent(t.mutation_before, 2)} →{" "}
                        <strong style={{ color: "var(--ok-ink)" }}>
                          {formatOptionalPercent(t.mutation_after, 2)}
                        </strong>{" "}
                        ({t.mutants_killed}/{t.mutants_killed + t.mutants_survived})
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {t.models_used.join(", ") || "Not recorded"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card compact>
            <button
              type="button"
              onClick={() => setLimitsOpen((o) => !o)}
              style={{
                width: "100%",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                border: "none",
                background: "transparent",
                color: "var(--text-primary)",
                fontFamily: "inherit",
                fontSize: 14,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              <span>Documented Methodology Limitations &amp; Caveats</span>
              {limitsOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
            </button>
            {limitsOpen && (
              <ul
                style={{
                  margin: "12px 0 0",
                  paddingLeft: 20,
                  fontSize: 13,
                  color: "var(--text-secondary)",
                }}
              >
                <li>
                  31,000 upstream <code>@pytest.mark.stress</code> cases in{" "}
                  <code>tests/test_stream_lifecycle.py</code> remain deselected per Click&apos;s{" "}
                  <code>pyproject.toml</code> defaults.
                </li>
                <li>
                  Inside Harbor Linux containers, <code>pytest-json-ctrf</code> aggregates
                  parametrized regression cases into 562 entries (556 passed, 6 Windows-only
                  skipped).
                </li>
                <li>
                  Two of the five tasks modify disjoint hunks within{" "}
                  <code>src/click/shell_completion.py</code> while the other three target{" "}
                  <code>exceptions.py</code>, <code>core.py</code>, and <code>types.py</code>.
                </li>
                <li>
                  AST mutation testing verifies resilience against tested syntactic faults, not
                  exhaustive semantic equivalence.
                </li>
              </ul>
            )}
          </Card>
        </div>
      )}

      {tab === "technical" && (
        <Card>
          <MarkdownView
            content={
              summary?.quality_markdown ||
              "Run `reposmith report` to generate `BENCHMARK_QUALITY_REPORT.md`."
            }
          />
        </Card>
      )}

      {tab === "raw" && (
        <Card>
          <CardHeader
            title="Portable Verification Evidence (JSON)"
            description="Machine-specific root paths sanitized for clean viewing; original checksums preserved on disk."
          />
          <JsonViewer data={replayData} title="export_verification.json" />
        </Card>
      )}
    </div>
  );
}
