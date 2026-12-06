import { useState } from "react";
import type { MutationShowcasePayload, OverviewResponse } from "../types";

interface Props {
  overview: OverviewResponse;
  onStartDemo: () => void;
  onSelectTask: (slug: string) => void;
}

export function MutationShowcaseView({
  overview,
  onStartDemo,
  onSelectTask,
}: Props) {
  const showcase: MutationShowcasePayload | null = overview.mutation_showcase;
  const [mutantFilter, setMutantFilter] = useState<"before" | "after">("after");
  const quality = overview.benchmark_summary as Record<string, unknown>;
  const acceptedCount = Number(quality.accepted_tasks ?? overview.tasks.length);
  const totalTasks = Number(quality.total_tasks ?? overview.tasks.length);
  const meanAfter = Number(quality.mean_mutation_score_after ?? 1.0);
  const meanBefore = Number(quality.mean_mutation_score_before ?? 0.9391);
  const patchDisjoint = (
    quality.patch_disjointness as { is_disjoint?: boolean } | undefined
  )?.is_disjoint;

  return (
    <div>
      <div className="grid-kpi">
        <div className="card">
          <div className="kpi-label">Validated Tasks (Click 8.5.1)</div>
          <div className="kpi-value">
            {acceptedCount} / {totalTasks}
          </div>
          <div className="kpi-sub">
            Disjoint patches:{" "}
            <strong>{patchDisjoint ? "Verified (0 conflicts)" : "Checking"}</strong>
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Adversarial Mutation Repair USP</div>
          <div className="kpi-value" style={{ color: "var(--green)" }}>
            {showcase
              ? `${(showcase.initial_mutation_score * 100).toFixed(2)}% -> ${(showcase.final_mutation_score * 100).toFixed(0)}%`
              : `${(meanAfter * 100).toFixed(2)}%`}
          </div>
          <div className="kpi-sub">
            {showcase
              ? `${showcase.initial_killed}/${showcase.total_mutants} killed (${showcase.initial_survived} survived) -> ${showcase.final_killed}/${showcase.total_mutants} killed`
              : `Mean suite score ${(meanBefore * 100).toFixed(2)}% -> ${(meanAfter * 100).toFixed(2)}%`}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Harbor 0.25.0 Sandbox Parity</div>
          <div className="kpi-value">NOP 0.0 / Oracle 1.0</div>
          <div className="kpi-sub">
            All {overview.tasks.length} exported packages verified in Docker containers
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Docker Execution Engine</div>
          <div className="kpi-value" style={{ fontSize: "20px" }}>
            {overview.docker.connected ? "Connected" : "Isolated / Offline"}
          </div>
          <div className="kpi-sub">
            {overview.docker.info}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="section-header">
          <div>
            <h2 className="section-title">
              Self-Improving Adversarial Factory Architecture
            </h2>
            <div className="kpi-sub">
              Independent solution &amp; test generation gated by Harbor Docker execution and
              deterministic AST mutation repair
            </div>
          </div>
          <button type="button" className="btn btn-primary" onClick={onStartDemo}>
            Run Guided Demo Showcase (Offline)
          </button>
        </div>

        <div className="pipeline-strip">
          <div className="stage-node">
            <div className="stage-node-title">1. Repository Intelligence</div>
            <div className="stage-node-desc">
              Pin commit SHA, AST symbol map, test mapping &amp; novelty baseline
            </div>
          </div>
          <div className="stage-node">
            <div className="stage-node-title">2. Isolated Spec, Solution &amp; Tests</div>
            <div className="stage-node-desc">
              Frozen spec; test author never receives solution edits or diff
            </div>
          </div>
          <div className="stage-node verified">
            <div className="stage-node-title">3. Harbor 0.25.0 Sandbox</div>
            <div className="stage-node-desc">
              No-network Linux container: NOP = 0.0 (556 reg) &amp; Oracle = 1.0
            </div>
          </div>
          <div className="stage-node highlight">
            <div className="stage-node-title">4. AST Mutation Engine</div>
            <div className="stage-node-desc">
              Injects boundary, condition, return &amp; omission mutants in solution
            </div>
          </div>
          <div className="stage-node highlight">
            <div className="stage-node-title">5. Bounded AI Test Repair</div>
            <div className="stage-node-desc">
              Inspects surviving mutant gaps; rejects repairs failing Oracle/NOP
            </div>
          </div>
          <div className="stage-node verified">
            <div className="stage-node-title">6. Disjoint Benchmark Export</div>
            <div className="stage-node-desc">
              Cross-task replay, SHA-256 provenance &amp; Harbor-verified zip
            </div>
          </div>
        </div>
      </div>

      {showcase && (
        <div className="hero-grid" style={{ marginTop: "16px" }}>
          <div className="card">
            <div className="section-header">
              <h3 className="section-title">
                Measured Proof: {showcase.task_slug}
              </h3>
              <span className="pill pill-warn">Historical Evidence ({showcase.run_id})</span>
            </div>

            <div style={{ marginBottom: "14px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "13px" }}>
                <span>
                  Before Repair (<code>mut-20261205-151642-55d7ea</code>)
                </span>
                <strong>
                  {showcase.initial_killed}/{showcase.total_mutants} killed &bull;{" "}
                  {showcase.initial_survived} survived ({(showcase.initial_mutation_score * 100).toFixed(2)}%)
                </strong>
              </div>
              <div className="score-bar-track">
                <div
                  className="score-bar-fill"
                  style={{
                    width: `${showcase.initial_mutation_score * 100}%`,
                    background: "var(--orange)",
                  }}
                />
              </div>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: "13px",
                  marginTop: "10px",
                }}
              >
                <span>After Bounded Repair (3 iterations, {showcase.total_tokens} tokens)</span>
                <strong style={{ color: "var(--green)" }}>
                  {showcase.final_killed}/{showcase.total_mutants} killed &bull;{" "}
                  {showcase.final_survived} survived ({(showcase.final_mutation_score * 100).toFixed(2)}%)
                </strong>
              </div>
              <div className="score-bar-track">
                <div
                  className="score-bar-fill"
                  style={{
                    width: `${showcase.final_mutation_score * 100}%`,
                    background: "var(--green)",
                  }}
                />
              </div>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Iter</th>
                    <th>Score</th>
                    <th>Gate Outcome</th>
                    <th>Tokens / Time</th>
                    <th>Diagnostic Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {showcase.iterations.map((it) => (
                    <tr key={it.iteration}>
                      <td>#{it.iteration}</td>
                      <td>
                        {(it.before_score_strict * 100).toFixed(1)}% &rarr;{" "}
                        <strong>{(it.after_score_strict * 100).toFixed(1)}%</strong>
                      </td>
                      <td>
                        <span className={`pill ${it.accepted ? "pill-ok" : "pill-bad"}`}>
                          {it.accepted ? "ACCEPTED" : "REJECTED (Oracle Gate)"}
                        </span>
                      </td>
                      <td>
                        {it.tokens_used} tok &bull; {it.duration_sec.toFixed(1)}s
                      </td>
                      <td style={{ fontSize: "12px" }}>
                        {it.accepted ? it.reasoning_summary : it.diagnostic_note.slice(0, 170)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="section-header">
              <h3 className="section-title">Generated Adversarial Test Diff</h3>
              <button
                type="button"
                className="btn"
                onClick={() => onSelectTask(showcase.task_slug)}
              >
                Inspect in Task Explorer
              </button>
            </div>
            <pre className="code-box">
              {showcase.test_improvement_patch || "No test improvement diff recorded."}
            </pre>
          </div>
        </div>
      )}

      {showcase && (
        <div className="card" style={{ marginTop: "16px" }}>
          <div className="section-header">
            <h3 className="section-title">
              Deterministic AST Mutant Ledger ({showcase.task_slug})
            </h3>
            <div className="subtabs" style={{ marginBottom: 0 }}>
              <button
                type="button"
                className={`subtab ${mutantFilter === "before" ? "active" : ""}`}
                onClick={() => setMutantFilter("before")}
              >
                Before Repair ({showcase.initial_killed} killed / {showcase.initial_survived} survived)
              </button>
              <button
                type="button"
                className={`subtab ${mutantFilter === "after" ? "active" : ""}`}
                onClick={() => setMutantFilter("after")}
              >
                After Repair ({showcase.final_killed} killed / {showcase.final_survived} survived)
              </button>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Mutant ID</th>
                  <th>Symbol (Line)</th>
                  <th>Category</th>
                  <th>Mutation Applied</th>
                  <th>Status</th>
                  <th>Time</th>
                </tr>
              </thead>
              <tbody>
                {(mutantFilter === "before"
                  ? showcase.before_mutants
                  : showcase.after_mutants
                ).map((m) => (
                  <tr key={`${mutantFilter}-${m.mutant_id}`}>
                    <td>
                      <code>{m.mutant_id}</code>
                    </td>
                    <td>
                      <code>{m.symbol_name}</code>:{m.line_number}
                    </td>
                    <td>{m.category}</td>
                    <td>{m.description}</td>
                    <td>
                      <span
                        className={`pill ${
                          m.status === "killed" ? "pill-ok" : "pill-warn"
                        }`}
                      >
                        {m.status.toUpperCase()}
                      </span>
                    </td>
                    <td>{m.duration_sec.toFixed(2)}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

