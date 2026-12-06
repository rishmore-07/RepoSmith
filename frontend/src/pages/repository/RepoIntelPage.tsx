import { useEffect, useMemo, useState } from "react";
import { FolderGit2, RefreshCw, Search } from "lucide-react";
import { ComponentDependencyGraph, type GraphModuleNode } from "../../components/charts/Charts";
import { useToast } from "../../components/feedback/ToastContext";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Skeleton,
  StatCard,
} from "../../components/ui/Primitives";
import { inspectRepository } from "../../services/api";
import type { OverviewResponse, PageId, RepoInspectResult } from "../../types";
import { extractRepoName, formatFriendlyError, formatOptionalPercent, humanizeTaskTitle } from "../../utils/format";

export function RepoIntelPage({
  overview,
  onSelectTask,
  onNavigate,
}: {
  overview: OverviewResponse;
  onSelectTask: (slug: string) => void;
  onNavigate: (page: PageId) => void;
}) {
  const { pushToast } = useToast();
  const [repo, setRepo] = useState(
    overview.provider_info.approved_repositories[0] || "https://github.com/pallets/click"
  );
  const [commit, setCommit] = useState(overview.provider_info.pinned_base_commit);
  const [useCache, setUseCache] = useState(true);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [result, setResult] = useState<RepoInspectResult | null>(null);
  const [componentSearch, setComponentSearch] = useState("");
  const [selectedModule, setSelectedModule] = useState<string>("");

  const runInspect = async () => {
    setLoading(true);
    setErr(null);
    try {
      const data = await inspectRepository({
        upstream_url: repo,
        base_commit: commit,
        use_cache: useCache,
        max_opportunities: 12,
      });
      setResult(data);
      if (data.modules.length > 0 && !selectedModule) {
        setSelectedModule(data.modules[0].module_name);
      }
      pushToast(`Analyzed ${data.package_name}: ${data.module_count} AST modules.`, "ok");
    } catch (e) {
      const msg = formatFriendlyError(e instanceof Error ? e.message : String(e));
      setErr(msg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // Load initial cached repository graph cleanly on first visit
    void runInspect();
  }, []);

  const taskCoverageByComponent = useMemo(() => {
    const map = new Map<string, typeof overview.tasks>();
    for (const t of overview.tasks) {
      const key = t.component;
      const arr = map.get(key) ?? [];
      arr.push(t);
      map.set(key, arr);
    }
    return map;
  }, [overview.tasks]);

  const filteredModules = useMemo(() => {
    if (!result) return [];
    const q = componentSearch.trim().toLowerCase();
    return result.modules.filter((m) => {
      if (!q) return true;
      return m.module_name.toLowerCase().includes(q) || m.file_path.toLowerCase().includes(q);
    });
  }, [result, componentSearch]);

  const graphNodes: GraphModuleNode[] = useMemo(() => {
    if (!result) return [];
    return result.modules.map((m) => ({
      module_name: m.module_name,
      symbol_count: m.symbol_count,
      imports: m.imports ?? [],
      coveredByTasks: (taskCoverageByComponent.get(m.module_name) ?? []).length,
    }));
  }, [result, taskCoverageByComponent]);

  const activeModObj = result?.modules.find((m) => m.module_name === selectedModule) ?? null;
  const activeSymbols = useMemo(() => {
    if (!result || !selectedModule) return [];
    return result.public_apis.filter((a) => a.defined_in_module === selectedModule);
  }, [result, selectedModule]);
  const activeOpportunities = useMemo(() => {
    if (!result || !selectedModule) return [];
    return result.opportunities.filter((o) => o.target_module === selectedModule);
  }, [result, selectedModule]);
  const activeTasks = taskCoverageByComponent.get(selectedModule) ?? [];

  const snapshot = (result?.snapshot ?? {}) as Record<string, unknown>;

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Repository Intelligence</h1>
          <p className="page-subtitle">
            Deterministic AST analysis, grounded import dependencies, existing task coverage, and
            novelty-checked feature opportunities.
          </p>
        </div>
        <Button
          variant="primary"
          disabled={loading}
          onClick={() => void runInspect()}
          leftIcon={<RefreshCw size={14} />}
        >
          {loading ? "Inspecting AST Graph…" : "Inspect Pinned Repository"}
        </Button>
      </div>

      {err && <AlertBanner tone="bad" title="Repository Inspection Failed" message={err} />}

      {/* Target Selector Bar */}
      <Card compact>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(220px, 1.3fr) minmax(240px, 1.4fr) auto",
            gap: 12,
            alignItems: "end",
          }}
        >
          <div className="field">
            <label className="field-label" htmlFor="intel-repo">
              Repository
            </label>
            <select
              id="intel-repo"
              className="select"
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
            >
              {overview.provider_info.approved_repositories.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="intel-commit">
              Pinned Commit SHA
            </label>
            <input
              id="intel-commit"
              className="input mono"
              value={commit}
              onChange={(e) => setCommit(e.target.value)}
            />
          </div>
          <label className="check-row" style={{ height: 36, alignItems: "center", padding: "0 12px" }}>
            <input
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
            />
            <span style={{ fontSize: 12.5, whiteSpace: "nowrap" }}>Use SHA cache</span>
          </label>
        </div>
      </Card>

      {loading && !result ? (
        <Card>
          <div className="stack-md">
            <Skeleton height={24} width="35%" />
            <div className="grid-metrics">
              <Skeleton height={80} />
              <Skeleton height={80} />
              <Skeleton height={80} />
              <Skeleton height={80} />
            </div>
            <Skeleton height={260} />
          </div>
        </Card>
      ) : !result ? (
        <EmptyState
          icon={<FolderGit2 size={20} />}
          title="No Repository Analysis Loaded"
          description="Click Inspect Pinned Repository above to run AST and dependency analysis."
        />
      ) : (
        <>
          <div className="grid-metrics">
            <StatCard
              label="Repository & License"
              value={extractRepoName(repo)}
              hint={`${String(snapshot.license_name ?? "BSD-3-Clause")} · Python ${String(
                snapshot.python_requires ?? ">=3.10"
              )}`}
            />
            <StatCard
              label="Pinned Commit"
              value={<span className="mono">{commit.slice(0, 12)}</span>}
              hint={`Package: ${result.package_name}`}
            />
            <StatCard
              label="Source Components"
              value={result.module_count}
              hint={`${result.public_api_count} public symbols analyzed`}
            />
            <StatCard
              label="Mapped Test Files"
              value={result.test_file_count}
              hint={`${taskCoverageByComponent.size} components with accepted tasks`}
            />
          </div>

          {/* Grounded Component Dependency Graph */}
          <Card>
            <CardHeader
              title="Grounded AST Component Dependency Graph"
              description="Nodes and edges come directly from analyzed source module imports. Green nodes already have accepted benchmark tasks; click any node to inspect."
            />
            <ComponentDependencyGraph
              modules={graphNodes}
              selectedModule={selectedModule}
              onSelectModule={setSelectedModule}
            />
          </Card>

          {/* Searchable Component Explorer + Detail Inspector */}
          <div className="explorer-layout">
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
                    placeholder="Filter source modules…"
                    aria-label="Filter components"
                    value={componentSearch}
                    onChange={(e) => setComponentSearch(e.target.value)}
                  />
                </div>
                <div className="stack-sm" style={{ maxHeight: 420, overflowY: "auto" }}>
                  {filteredModules.map((m) => {
                    const count = (taskCoverageByComponent.get(m.module_name) ?? []).length;
                    return (
                      <button
                        key={m.module_name}
                        type="button"
                        className={`list-item-btn ${
                          selectedModule === m.module_name ? "selected" : ""
                        }`}
                        onClick={() => setSelectedModule(m.module_name)}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                          <span className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                            {m.module_name}
                          </span>
                          {count > 0 && <Badge tone="ok">{count} task</Badge>}
                        </div>
                        <div
                          className="mono"
                          style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 2 }}
                        >
                          {m.file_path} · {m.symbol_count} symbols
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            </Card>

            <Card>
              {activeModObj ? (
                <div className="stack-md">
                  <CardHeader
                    title={<span className="mono">{activeModObj.module_name}</span>}
                    description={`File: ${activeModObj.file_path} · ${activeModObj.symbol_count} analyzed definitions`}
                    actions={
                      activeTasks.length > 0 ? (
                        <Badge tone="ok">{activeTasks.length} Accepted Benchmark Task(s)</Badge>
                      ) : (
                        <Badge tone="info">Uncovered Candidate Component</Badge>
                      )
                    }
                  />

                  {activeTasks.length > 0 && (
                    <div>
                      <div className="field-label" style={{ marginBottom: 6 }}>
                        Accepted Tasks Targeting This Component
                      </div>
                      <div className="stack-sm">
                        {activeTasks.map((t) => (
                          <button
                            key={t.slug}
                            type="button"
                            className="list-item-btn"
                            onClick={() => {
                              onSelectTask(t.slug);
                              onNavigate("tasks");
                            }}
                          >
                            <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                              <strong>{humanizeTaskTitle(t.slug, t.title)}</strong>
                              <Badge tone={t.mutation_after === null ? "neutral" : "ok"}>
                                {formatOptionalPercent(t.mutation_after, 0)} mut
                              </Badge>
                            </div>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {activeModObj.imports && activeModObj.imports.length > 0 && (
                    <div>
                      <div className="field-label" style={{ marginBottom: 6 }}>
                        Analyzed Module Imports
                      </div>
                      <div className="btn-row">
                        {activeModObj.imports.map((rawImp, idx) => {
                          const target =
                            typeof rawImp === "string" ? rawImp : rawImp.target_module;
                          const names =
                            typeof rawImp === "string" ? [] : rawImp.imported_names ?? [];
                          return (
                            <Badge key={`${idx}-${target}`} tone="neutral">
                              <span className="mono">
                                {target}
                                {names.length > 0 ? ` (${names.slice(0, 2).join(", ")}${names.length > 2 ? "…" : ""})` : ""}
                              </span>
                            </Badge>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  <div>
                    <div className="field-label" style={{ marginBottom: 6 }}>
                      Public Symbols Sample ({activeSymbols.length})
                    </div>
                    {activeSymbols.length === 0 ? (
                      <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                        No top-level public API entries sampled from this module.
                      </div>
                    ) : (
                      <div className="table-container">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>Symbol</th>
                              <th>Kind</th>
                              <th>Signature</th>
                            </tr>
                          </thead>
                          <tbody>
                            {activeSymbols.map((s) => (
                              <tr key={s.public_name}>
                                <td className="mono">{s.public_name}</td>
                                <td>{s.kind}</td>
                                <td className="mono" style={{ fontSize: 11.5 }}>
                                  {s.signature || "—"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  <div>
                    <div className="field-label" style={{ marginBottom: 6 }}>
                      Feature Opportunities in Component ({activeOpportunities.length} /{" "}
                      {result.opportunities.length} total)
                    </div>
                    {(activeOpportunities.length > 0
                      ? activeOpportunities
                      : result.opportunities.slice(0, 4)
                    ).map((op) => (
                      <div
                        key={op.opportunity_id}
                        style={{
                          padding: "10px 12px",
                          borderRadius: "var(--radius-md)",
                          border: "1px solid var(--border)",
                          background: "var(--bg-subtle)",
                          marginBottom: 8,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                          <strong style={{ fontSize: 13 }}>{op.title}</strong>
                          <Badge tone="info">{(op.confidence_score * 100).toFixed(0)}%</Badge>
                        </div>
                        <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 3 }}>
                          {op.rationale}
                        </div>
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 4 }}>
                          {op.target_module} · {op.target_symbols.join(", ")}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
                  Select a component on the left to inspect its symbols, tests, and opportunities.
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
