import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FlaskConical,
  Search,
  Sparkles,
  XCircle,
} from "lucide-react";
import { CodeDiffViewer } from "../../components/code/CodeDiffViewer";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  StatCard,
  Tabs,
} from "../../components/ui/Primitives";
import type { MutantSummaryView, OverviewResponse, PageId } from "../../types";
import { formatReward } from "../../utils/format";

const PAGE_SIZE = 8;

function explainWeaknessForMutant(m: MutantSummaryView): string {
  const sym = m.symbol_name || "target method";
  switch (m.category) {
    case "boundary_error":
      return `Original tests did not verify boundary or empty/None inputs around ${sym} (line ${m.line_number}).`;
    case "incorrect_condition":
      return `Conditional branch in ${sym} could be inverted without failing original assertions—tests checked only one branch.`;
    case "incorrect_return":
      return `Return dictionary keys or values in ${sym} lacked strict equality assertions in the initial test suite.`;
    case "missing_logic":
      return `Optional metadata field or fallback path in ${sym} was omitted in the mutant and never asserted before repair.`;
    default:
      return `Incomplete logic around ${sym} exposed an uncovered behavioral branch prior to Iteration 3.`;
  }
}

export function ProofLabPage({
  overview,
  onSelectTask,
  onNavigate,
}: {
  overview: OverviewResponse;
  onSelectTask: (slug: string) => void;
  onNavigate: (page: PageId) => void;
}) {
  const showcase = overview.mutation_showcase;
  const [phaseView, setPhaseView] = useState<"before" | "after">("before");
  const [onlySurvivors, setOnlySurvivors] = useState(false);
  const [selectedMutantId, setSelectedMutantId] = useState<string>("");
  const [ledgerOpen, setLedgerOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "killed" | "survived">("all");
  const [page, setPage] = useState(1);

  const previouslySurvivedIds = useMemo(() => {
    if (!showcase) return new Set<string>();
    return new Set(
      showcase.before_mutants.filter((m) => m.status !== "killed").map((m) => m.mutant_id)
    );
  }, [showcase]);

  const activeMutants = useMemo(() => {
    if (!showcase) return [];
    const base = phaseView === "before" ? showcase.before_mutants : showcase.after_mutants;
    if (onlySurvivors) {
      return base.filter((m) => previouslySurvivedIds.has(m.mutant_id));
    }
    return base;
  }, [showcase, phaseView, onlySurvivors, previouslySurvivedIds]);

  const selectedMutant = useMemo(() => {
    if (!activeMutants.length) return null;
    return (
      activeMutants.find((m) => m.mutant_id === selectedMutantId) ??
      activeMutants.find((m) => previouslySurvivedIds.has(m.mutant_id)) ??
      activeMutants[0]
    );
  }, [activeMutants, selectedMutantId, previouslySurvivedIds]);

  const ledgerFiltered = useMemo(() => {
    if (!showcase) return [];
    const source = phaseView === "before" ? showcase.before_mutants : showcase.after_mutants;
    const q = search.trim().toLowerCase();
    return source.filter((m) => {
      if (statusFilter === "killed" && m.status !== "killed") return false;
      if (statusFilter === "survived" && m.status === "killed") return false;
      if (!q) return true;
      return (
        m.mutant_id.toLowerCase().includes(q) ||
        m.symbol_name.toLowerCase().includes(q) ||
        m.category.toLowerCase().includes(q) ||
        m.description.toLowerCase().includes(q)
      );
    });
  }, [showcase, phaseView, search, statusFilter]);

  const totalPages = Math.max(1, Math.ceil(ledgerFiltered.length / PAGE_SIZE));
  const pagedLedger = ledgerFiltered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  if (!showcase) {
    return (
      <EmptyState
        icon={<FlaskConical size={20} />}
        title="No Mutation Repair Evidence Recorded"
        description="Run `reposmith improve` or load an exported benchmark directory to inspect before/after AST mutation scores."
      />
    );
  }

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <h1 className="page-title">Proof Lab — Self-Healing Adversarial Testing</h1>
            <Badge tone="warn">Historical Execution Evidence ({showcase.run_id})</Badge>
          </div>
          <p className="page-subtitle">
            Passing tests on a clean solution is not enough—a weak test suite can miss subtle bugs.
            RepoSmith deliberately injects synthetic faults (mutants) into its own reference
            solution and autonomously strengthens tests until those faults are caught.
          </p>
        </div>
        <Button
          variant="secondary"
          leftIcon={<ExternalLink size={14} />}
          onClick={() => {
            onSelectTask(showcase.task_slug);
            onNavigate("tasks");
          }}
        >
          Open Task Details
        </Button>
      </div>

      {/* Headline Comparison KPIs */}
      <div className="grid-metrics">
        <StatCard
          label="Before Repair"
          value={`${(showcase.initial_mutation_score * 100).toFixed(2)}%`}
          valueColor="var(--warn)"
          badge={<Badge tone="warn">{showcase.initial_survived} survived</Badge>}
          hint={`${showcase.initial_killed} of ${showcase.total_mutants} mutants caught`}
        />
        <StatCard
          label="After Autonomous Repair"
          value={`${(showcase.final_mutation_score * 100).toFixed(2)}%`}
          valueColor="var(--ok)"
          badge={<Badge tone="ok">{showcase.final_survived} survived</Badge>}
          hint={`${showcase.final_killed} of ${showcase.total_mutants} mutants caught`}
        />
        <StatCard
          label="Repair Efficiency"
          value={`${showcase.iterations.length} iterations`}
          hint={`${showcase.total_tokens.toLocaleString()} tokens · ${showcase.duration_sec.toFixed(1)}s`}
        />
        <StatCard
          label="Final Harbor 0.25.0 Gate"
          value={`NOP ${formatReward(showcase.harbor_nop_rewards[0])} / Ora ${formatReward(showcase.harbor_oracle_rewards[0])}`}
          badge={
            <Badge
              tone={
                showcase.harbor_nop_rewards[0] === 0 && showcase.harbor_oracle_rewards[0] === 1
                  ? "ok"
                  : "warn"
              }
            >
              {showcase.harbor_nop_rewards[0] === 0 && showcase.harbor_oracle_rewards[0] === 1
                ? "Verified"
                : "Unverified"}
            </Badge>
          }
          hint="Harbor rewards are taken from the recorded improvement report"
        />
      </div>

      {/* Interactive 23-Mutant Matrix */}
      <Card>
        <CardHeader
          icon={<FlaskConical size={16} style={{ color: "var(--accent)" }} />}
          title={`Interactive 23-Mutant Matrix (${showcase.task_slug})`}
          description="Switch between Before Repair and After Repair or filter the 7 surviving faults that drove test repair."
          actions={
            <div className="btn-row">
              <Tabs
                variant="segmented"
                active={phaseView}
                onChange={(v) => setPhaseView(v)}
                items={[
                  {
                    id: "before",
                    label: `Before Repair (${(showcase.initial_mutation_score * 100).toFixed(2)}%)`,
                  },
                  {
                    id: "after",
                    label: `After Repair (${(showcase.final_mutation_score * 100).toFixed(0)}%)`,
                  },
                ]}
              />
              <Button
                size="sm"
                variant={onlySurvivors ? "primary" : "secondary"}
                onClick={() => setOnlySurvivors((v) => !v)}
              >
                {onlySurvivors ? "Showing 7 Key Gaps" : "Highlight 7 Weaknesses"}
              </Button>
            </div>
          }
        />

        <div className="explorer-layout" style={{ gridTemplateColumns: "minmax(0, 1.35fr) minmax(280px, 1fr)" }}>
          <div className="mutant-matrix">
            {activeMutants.map((m) => {
              const killed = m.status === "killed";
              const wasSurvivor = previouslySurvivedIds.has(m.mutant_id);
              const isSelected = selectedMutant?.mutant_id === m.mutant_id;
              return (
                <button
                  key={`${phaseView}-${m.mutant_id}`}
                  type="button"
                  className={`mutant-cell ${killed ? "killed" : "survived"} ${
                    isSelected ? "selected" : ""
                  }`}
                  onClick={() => setSelectedMutantId(m.mutant_id)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11 }}>
                    <span className="mono" style={{ fontWeight: 700 }}>
                      {m.mutant_id}
                    </span>
                    {wasSurvivor && phaseView === "after" && (
                      <Sparkles size={12} style={{ color: "var(--accent)" }} aria-label="Previously survived" />
                    )}
                  </div>
                  <div
                    style={{
                      fontSize: 11.5,
                      fontWeight: 700,
                      color: killed ? "var(--ok-ink)" : "var(--warn-ink)",
                    }}
                  >
                    {killed ? "KILLED" : "SURVIVED"}
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 10.5,
                      color: "var(--text-secondary)",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    :{m.line_number} {m.category}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Selected Mutant Explanation Panel */}
          <div
            className="card card-compact"
            style={{ background: "var(--bg-subtle)", borderColor: "var(--border-strong)" }}
          >
            {selectedMutant ? (
              <div className="stack-sm">
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <span className="mono" style={{ fontWeight: 700, fontSize: 13 }}>
                    {selectedMutant.mutant_id}
                  </span>
                  <Badge tone={selectedMutant.status === "killed" ? "ok" : "warn"}>
                    {selectedMutant.status === "killed" ? "Caught by Tests" : "Survived Initial Tests"}
                  </Badge>
                </div>
                <div style={{ fontSize: 12.5 }}>
                  <strong>Target:</strong>{" "}
                  <code className="mono">
                    {selectedMutant.symbol_name}:{selectedMutant.line_number}
                  </code>
                </div>
                <div style={{ fontSize: 12.5 }}>
                  <strong>Injected Fault ({selectedMutant.category}):</strong>{" "}
                  {selectedMutant.description}
                </div>
                <div
                  style={{
                    padding: 10,
                    borderRadius: "var(--radius-sm)",
                    background: "var(--bg-card)",
                    border: "1px solid var(--border)",
                    fontSize: 12,
                    color: "var(--text-secondary)",
                  }}
                >
                  <strong style={{ color: "var(--text-primary)", display: "block", marginBottom: 2 }}>
                    Test Weakness Exposed
                  </strong>
                  {explainWeaknessForMutant(selectedMutant)}
                </div>
                {selectedMutant.patch_preview && (
                  <CodeDiffViewer
                    patch={selectedMutant.patch_preview}
                    title={`Mutant Diff (${selectedMutant.mutant_id})`}
                    maxHeight={210}
                  />
                )}
              </div>
            ) : (
              <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
                Select any mutant tile on the left to inspect the fault and test gap.
              </div>
            )}
          </div>
        </div>
      </Card>

      {/* Repair Timeline + Test Improvement Diff */}
      <div className="grid-2">
        <Card>
          <CardHeader
            title="Autonomous Repair Iteration Timeline"
            description="Every AI-proposed test edit must fail on NOP baseline and pass against the Oracle solution before mutation re-evaluation."
          />
          <div className="stack-sm">
            {showcase.iterations.map((it) => (
              <div
                key={it.iteration}
                style={{
                  padding: 14,
                  borderRadius: "var(--radius-md)",
                  border: `1px solid ${it.accepted ? "var(--ok-border)" : "var(--bad-border)"}`,
                  background: it.accepted ? "var(--ok-soft)" : "var(--bg-subtle)",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    flexWrap: "wrap",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {it.accepted ? (
                      <CheckCircle2 size={16} style={{ color: "var(--ok-ink)" }} />
                    ) : (
                      <XCircle size={16} style={{ color: "var(--bad-ink)" }} />
                    )}
                    <strong style={{ fontSize: 13.5 }}>Iteration #{it.iteration}</strong>
                  </div>
                  <div className="btn-row">
                    <Badge tone={it.accepted ? "ok" : "bad"}>
                      {it.accepted ? "ACCEPTED" : "REJECTED (Oracle Gate)"}
                    </Badge>
                    <span className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {it.tokens_used.toLocaleString()} tok · {it.duration_sec.toFixed(1)}s
                    </span>
                  </div>
                </div>
                <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--text-secondary)" }}>
                  {it.accepted
                    ? it.reasoning_summary ||
                      "Passed baseline failure and Oracle gates; mutation kill rate rose to 100.00%."
                    : it.diagnostic_note ||
                      "Draft rejected by Oracle validation gate before burning mutation cycles."}
                </div>
                <div
                  className="mono"
                  style={{ marginTop: 6, fontSize: 11.5, color: "var(--text-muted)" }}
                >
                  Score: {(it.before_score_strict * 100).toFixed(2)}% →{" "}
                  <strong>{(it.after_score_strict * 100).toFixed(2)}%</strong> ({it.killed_after}/
                  {showcase.total_mutants} killed)
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Accepted Test Repair Diff"
            description="Exact behavioral assertions added by Iteration 3 to close all 7 surviving gaps."
          />
          <CodeDiffViewer
            patch={showcase.test_improvement_patch || "No test improvement patch recorded."}
            title="test_improvement.patch"
            maxHeight={420}
          />
        </Card>
      </div>

      {/* Methodology Accuracy Disclaimer */}
      <AlertBanner
        tone="info"
        icon-label="Methodology Note"
        title="Scope of 100% Measured Mutation Score"
        message={
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <AlertTriangle size={14} style={{ flexShrink: 0 }} />
            A 100% measured AST mutation score proves generated tests catch all tested syntactic
            boundary, condition, return-value, and missing-logic faults. It does not guarantee
            detection of every conceivable incorrect implementation or non-syntactic edge case.
          </span>
        }
      />

      {/* Expandable Searchable Paginated Full Mutant Ledger */}
      <Card compact>
        <button
          type="button"
          onClick={() => setLedgerOpen((o) => !o)}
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
          <span>
            Full Mutant Inspection Ledger ({ledgerFiltered.length} entries ·{" "}
            {phaseView === "before" ? "Before Repair" : "After Repair"})
          </span>
          {ledgerOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>

        {ledgerOpen && (
          <div className="stack-md" style={{ marginTop: 14 }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <div style={{ position: "relative", flex: "1 1 220px" }}>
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
                  placeholder="Filter by mutant ID, symbol, category, or description…"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
              </div>
              <Tabs
                variant="segmented"
                active={statusFilter}
                onChange={(v) => {
                  setStatusFilter(v);
                  setPage(1);
                }}
                items={[
                  { id: "all", label: "All" },
                  { id: "killed", label: "Killed" },
                  { id: "survived", label: "Survived" },
                ]}
              />
            </div>

            <div className="table-container">
              <table className="table">
                <thead>
                  <tr>
                    <th>Mutant ID</th>
                    <th>Symbol &amp; Line</th>
                    <th>Category</th>
                    <th>Mutation Applied</th>
                    <th>Status</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {pagedLedger.map((m) => (
                    <tr
                      key={`${phaseView}-${m.mutant_id}`}
                      className="table-row-clickable"
                      onClick={() => setSelectedMutantId(m.mutant_id)}
                    >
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

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                Page {page} of {totalPages} ({ledgerFiltered.length} total mutants)
              </span>
              <div className="btn-row">
                <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <Button
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
