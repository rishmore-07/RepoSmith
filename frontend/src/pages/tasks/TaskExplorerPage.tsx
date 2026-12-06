import { useEffect, useMemo, useState } from "react";
import { Download, Eye, Lock, Search } from "lucide-react";
import { CodeBlock } from "../../components/code/CodeBlock";
import { CodeDiffViewer } from "../../components/code/CodeDiffViewer";
import { MarkdownView } from "../../components/code/MarkdownView";
import {
  AlertBanner,
  Badge,
  Card,
  CardHeader,
  CopyButton,
  Skeleton,
  StatCard,
  Tabs,
} from "../../components/ui/Primitives";
import { fetchTaskDetail, getTaskDownloadUrl } from "../../services/api";
import type { TaskDetailView, TaskSummaryView } from "../../types";
import { formatFriendlyError, formatOptionalPercent, formatReward, humanizeTaskTitle } from "../../utils/format";

type TaskTab =
  | "overview"
  | "instructions"
  | "solution"
  | "tests"
  | "mutation"
  | "harbor"
  | "artifacts";

export function TaskExplorerPage({
  tasks,
  selectedSlug,
  onSelectSlug,
}: {
  tasks: TaskSummaryView[];
  selectedSlug: string;
  onSelectSlug: (slug: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState("all");
  const [difficultyFilter, setDifficultyFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "accepted" | "rejected">("all");
  const [minMutation, setMinMutation] = useState<"all" | "100" | "90">("all");
  const [activeTab, setActiveTab] = useState<TaskTab>("overview");
  const [detail, setDetail] = useState<TaskDetailView | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const uniqueModules = useMemo(
    () => Array.from(new Set(tasks.map((t) => t.component))).sort(),
    [tasks]
  );

  const filteredTasks = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tasks.filter((t) => {
      if (moduleFilter !== "all" && t.component !== moduleFilter) return false;
      if (difficultyFilter !== "all" && t.difficulty !== difficultyFilter) return false;
      if (statusFilter === "accepted" && !t.accepted) return false;
      if (statusFilter === "rejected" && t.accepted) return false;
      if (minMutation === "100" && (t.mutation_after === null || t.mutation_after < 0.999)) {
        return false;
      }
      if (minMutation === "90" && (t.mutation_after === null || t.mutation_after < 0.9)) {
        return false;
      }
      if (!q) return true;
      return (
        t.slug.toLowerCase().includes(q) ||
        t.title.toLowerCase().includes(q) ||
        humanizeTaskTitle(t.slug, t.title).toLowerCase().includes(q) ||
        t.component.toLowerCase().includes(q)
      );
    });
  }, [tasks, search, moduleFilter, difficultyFilter, statusFilter, minMutation]);

  useEffect(() => {
    if (!selectedSlug && filteredTasks.length > 0) {
      onSelectSlug(filteredTasks[0].slug);
    }
  }, [selectedSlug, filteredTasks, onSelectSlug]);

  useEffect(() => {
    if (!selectedSlug) return;
    setLoading(true);
    setErr(null);
    fetchTaskDetail(selectedSlug)
      .then(setDetail)
      .catch((e) => setErr(formatFriendlyError(e instanceof Error ? e.message : String(e))))
      .finally(() => setLoading(false));
  }, [selectedSlug]);

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Task Explorer</h1>
          <p className="page-subtitle">
            Browse generated coding tasks, inspect agent-facing specifications separately from
            private evaluation suites, and download verified packages.
          </p>
        </div>
      </div>

      <div className="explorer-layout">
        {/* Left Task List + Filters */}
        <Card compact>
          <div className="stack-sm">
            <div style={{ position: "relative" }}>
              <Search
                size={14}
                style={{
                  position: "absolute",
                  left: 10,
                  top: "50%",
                  transform: "translateY(-50%)",
                  color: "var(--text-muted)",
                }}
              />
              <input
                className="input"
                style={{ paddingLeft: 32 }}
                placeholder="Search tasks or modules…"
                aria-label="Search benchmark tasks"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>

            <div className="grid-2" style={{ gap: 8 }}>
              <select
                className="select"
                aria-label="Filter by module"
                value={moduleFilter}
                onChange={(e) => setModuleFilter(e.target.value)}
              >
                <option value="all">All modules</option>
                {uniqueModules.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
              <select
                className="select"
                aria-label="Filter by difficulty"
                value={difficultyFilter}
                onChange={(e) => setDifficultyFilter(e.target.value)}
              >
                <option value="all">All difficulties</option>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>

            <div className="grid-2" style={{ gap: 8 }}>
              <select
                className="select"
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(e) =>
                  setStatusFilter(e.target.value as "all" | "accepted" | "rejected")
                }
              >
                <option value="all">All statuses</option>
                <option value="accepted">Accepted only</option>
                <option value="rejected">Rejected only</option>
              </select>
              <select
                className="select"
                aria-label="Filter by mutation score"
                value={minMutation}
                onChange={(e) => setMinMutation(e.target.value as "all" | "100" | "90")}
              >
                <option value="all">Any mutation</option>
                <option value="100">100% killed</option>
                <option value="90">≥ 90% killed</option>
              </select>
            </div>

            <div style={{ fontSize: 12, color: "var(--text-muted)", paddingTop: 2 }}>
              Showing {filteredTasks.length} of {tasks.length} tasks
            </div>

            <div className="stack-sm">
              {filteredTasks.map((t) => (
                <button
                  key={t.slug}
                  type="button"
                  className={`list-item-btn ${selectedSlug === t.slug ? "selected" : ""}`}
                  onClick={() => onSelectSlug(t.slug)}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: 8,
                    }}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>
                      {humanizeTaskTitle(t.slug, t.title)}
                    </div>
                    <Badge tone={t.accepted ? "ok" : "bad"}>
                      {t.accepted ? "Accepted" : "Rejected"}
                    </Badge>
                  </div>
                  <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 3 }}>
                    {t.component} · +{t.patch_added}/-{t.patch_removed}
                  </div>
                  <div className="btn-row" style={{ marginTop: 6 }}>
                    <Badge tone="neutral">
                      NOP {formatReward(t.harbor_nop_rewards[0])} / Ora{" "}
                      {formatReward(t.harbor_oracle_rewards[0])}
                    </Badge>
                    <Badge tone={t.mutation_after === null ? "neutral" : "ok"}>
                      {formatOptionalPercent(t.mutation_after, 0)} mut
                    </Badge>
                  </div>
                </button>
              ))}
              {filteredTasks.length === 0 && (
                <div style={{ fontSize: 12.5, color: "var(--text-muted)", padding: 12 }}>
                  No tasks match the active filters.
                </div>
              )}
            </div>
          </div>
        </Card>

        {/* Right Detail Workspace */}
        <div className="stack-md">
          {err && <AlertBanner tone="bad" title="Failed to Load Task" message={err} />}

          {loading || !detail ? (
            <Card>
              <div className="stack-md">
                <Skeleton height={28} width="60%" />
                <Skeleton height={16} width="40%" />
                <Skeleton height={180} />
              </div>
            </Card>
          ) : (
            <Card>
              <CardHeader
                title={humanizeTaskTitle(detail.slug, detail.title)}
                description={
                  <span className="mono" style={{ fontSize: 12 }}>
                    {detail.slug} · {detail.component} · {detail.difficulty} · model:{" "}
                    {detail.models_used.join(", ") || "Not recorded"}
                  </span>
                }
                actions={
                  <div className="btn-row">
                    <Badge tone={detail.accepted ? "ok" : "bad"}>
                      {detail.accepted ? "Accepted" : "Rejected"}
                    </Badge>
                    <a
                      className="btn btn-sm btn-secondary"
                      href={getTaskDownloadUrl(detail.slug)}
                      download
                    >
                      <Download size={14} /> Download Task ZIP
                    </a>
                  </div>
                }
              />

              <Tabs
                active={activeTab}
                onChange={setActiveTab}
                items={[
                  { id: "overview", label: "Overview" },
                  { id: "instructions", label: "Instructions" },
                  { id: "solution", label: "Reference Solution" },
                  { id: "tests", label: "Tests", count: detail.fail_to_pass.length },
                  { id: "mutation", label: "Mutation Analysis", count: detail.mutants.length },
                  { id: "harbor", label: "Harbor Evidence" },
                  { id: "artifacts", label: "Artifacts" },
                ]}
              />

              <div style={{ marginTop: 18 }}>
                {activeTab === "overview" && (
                  <div className="stack-md">
                    <div className="grid-metrics">
                      <StatCard
                        label="Feature Tests"
                        value={`${detail.feature_passed}/${detail.feature_total}`}
                        hint={`${detail.fail_to_pass.length} fail-to-pass cases`}
                      />
                      <StatCard
                        label="Regression Tests"
                        value={`${detail.regression_passed} passed`}
                        hint={`${detail.regression_failed} failed (${detail.pass_to_pass_count} tracked)`}
                      />
                      <StatCard
                        label="Mutation Score"
                        value={formatOptionalPercent(detail.mutation_after, 1)}
                        valueColor={detail.mutation_after === null ? undefined : "var(--ok)"}
                        hint={`${formatOptionalPercent(detail.mutation_before, 1)} before · ${detail.mutants_killed} killed`}
                      />
                      <StatCard
                        label="Model Provenance"
                        value={detail.models_used[0] ?? "Not recorded"}
                        hint={<span className="mono">Commit {detail.base_commit.slice(0, 12)}</span>}
                      />
                    </div>

                    <div className="grid-2">
                      <div
                        className="card card-compact"
                        style={{ background: "var(--bg-subtle)" }}
                      >
                        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>
                          What Feature Is Requested
                        </div>
                        <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
                          {detail.title}
                        </p>
                      </div>
                      <div
                        className="card card-compact"
                        style={{ background: "var(--bg-subtle)" }}
                      >
                        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>
                          Visibility &amp; Evaluation Isolation
                        </div>
                        <div className="stack-sm" style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                            <Eye size={14} style={{ color: "var(--ok)" }} />
                            <strong>Agent sees only:</strong> <code>instruction.md</code> inside
                            sandbox repo
                          </span>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                            <Lock size={14} style={{ color: "var(--accent)" }} />
                            <strong>Private evaluator only:</strong> <code>solution.patch</code> &amp;{" "}
                            <code>tests/</code>
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {activeTab === "instructions" && (
                  <div className="stack-md">
                    <AlertBanner
                      tone="info"
                      title="Agent-Visible Specification (instruction.md)"
                      message="This is the exact prompt exposed to evaluated coding agents inside Harbor sandboxes."
                    />
                    <div className="card card-compact" style={{ background: "var(--bg-subtle)" }}>
                      <MarkdownView content={detail.instruction_md} />
                    </div>
                  </div>
                )}

                {activeTab === "solution" && (
                  <div className="stack-md">
                    <AlertBanner
                      tone="warn"
                      title="Private Evaluator Reference Solution"
                      message="Withheld from evaluated agents during Harbor evaluation; executed only in Oracle verification."
                    />
                    <CodeDiffViewer
                      patch={detail.solution_patch}
                      title="solution/solution.patch"
                    />
                  </div>
                )}

                {activeTab === "tests" && (
                  <div className="stack-md">
                    <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                      <Badge tone="info">Private Evaluator Suite</Badge>
                      <Badge tone="ok">{detail.fail_to_pass.length} fail_to_pass tests</Badge>
                      <Badge tone="neutral">{detail.pass_to_pass_count} pass_to_pass tests</Badge>
                    </div>
                    <CodeBlock
                      code={detail.test_code}
                      title={detail.test_file_name || "tests/test_feature.py"}
                      language="python"
                    />
                  </div>
                )}

                {activeTab === "mutation" && (
                  <div className="stack-md">
                    <div className="grid-3">
                      <StatCard
                        label="Before Repair"
                        value={formatOptionalPercent(detail.mutation_before, 2)}
                      />
                      <StatCard
                        label="After Repair"
                        value={formatOptionalPercent(detail.mutation_after, 2)}
                        valueColor={detail.mutation_after === null ? undefined : "var(--ok)"}
                      />
                      <StatCard
                        label="Mutants Killed / Survived"
                        value={`${detail.mutants_killed} / ${detail.mutants_survived}`}
                      />
                    </div>
                    <div className="table-container">
                      <table className="table">
                        <thead>
                          <tr>
                            <th>Mutant</th>
                            <th>Symbol &amp; Line</th>
                            <th>Category</th>
                            <th>Description</th>
                            <th>Status</th>
                            <th>Duration</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.mutants.map((m) => (
                            <tr key={m.mutant_id}>
                              <td className="mono">{m.mutant_id}</td>
                              <td className="mono">
                                {m.symbol_name}:{m.line_number}
                              </td>
                              <td>{m.category}</td>
                              <td>{m.description}</td>
                              <td>
                                <Badge tone={m.status === "killed" ? "ok" : "warn"}>
                                  {m.status.toUpperCase()}
                                </Badge>
                              </td>
                              <td className="mono tabular">{m.duration_sec.toFixed(2)}s</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {activeTab === "harbor" && (
                  <div className="stack-md">
                    <AlertBanner
                      tone="ok"
                      title={`Harbor 0.25.0 Sandbox Verification (${detail.harbor_manifest_id || "Export Replay"})`}
                      message={`NOP baseline reward: ${detail.harbor_nop_rewards.join(", ")} · Oracle solution reward: ${detail.harbor_oracle_rewards.join(", ")}`}
                    />
                    <div className="grid-2">
                      <CodeBlock
                        code={
                          detail.harbor_nop_log ||
                          "NOP reward=0.0 verified (feature tests fail; regression tests pass)."
                        }
                        title="Harbor NOP Trial Log"
                        language="log"
                        maxHeight={340}
                      />
                      <CodeBlock
                        code={
                          detail.harbor_oracle_log ||
                          "Oracle reward=1.0 verified (feature + regression tests pass)."
                        }
                        title="Harbor Oracle Trial Log"
                        language="log"
                        maxHeight={340}
                      />
                    </div>
                  </div>
                )}

                {activeTab === "artifacts" && (
                  <div className="stack-md">
                    <div>
                      <h4 style={{ margin: "0 0 8px", fontSize: 13.5 }}>
                        SHA-256 Package Integrity Digests
                      </h4>
                      <div className="table-container">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>File</th>
                              <th>SHA-256 Checksum</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {Object.entries(detail.artifact_hashes).map(([file, digest]) => (
                              <tr key={file}>
                                <td className="mono">{file}</td>
                                <td className="mono" style={{ fontSize: 11.5, wordBreak: "break-all" }}>
                                  {digest}
                                </td>
                                <td>
                                  <CopyButton value={digest} label="Copy Hash" />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>

                    <div className="grid-2">
                      <CodeBlock
                        code={detail.task_toml}
                        title="task.toml"
                        language="toml"
                        maxHeight={260}
                      />
                      <CodeBlock
                        code={detail.dockerfile}
                        title="environment/Dockerfile"
                        language="dockerfile"
                        maxHeight={260}
                      />
                    </div>
                  </div>
                )}
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
