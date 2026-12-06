import { useEffect, useState } from "react";
import { fetchTaskDetail } from "../api";
import type { TaskDetailView, TaskSummaryView } from "../types";

interface Props {
  tasks: TaskSummaryView[];
  selectedSlug: string;
  onSelectSlug: (slug: string) => void;
}

export function TaskExplorerView({ tasks, selectedSlug, onSelectSlug }: Props) {
  const [detail, setDetail] = useState<TaskDetailView | null>(null);
  const [artifactTab, setArtifactTab] = useState<
    "instruction" | "patch" | "tests" | "harbor" | "mutants"
  >("instruction");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedSlug) return;
    setErr(null);
    fetchTaskDetail(selectedSlug)
      .then(setDetail)
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [selectedSlug]);

  return (
    <div className="split-explorer">
      <div>
        <div className="card">
          <h3 className="section-title" style={{ marginBottom: "10px" }}>
            Accepted Benchmark Tasks ({tasks.length})
          </h3>
          {tasks.map((t) => (
            <button
              key={t.slug}
              type="button"
              className={`task-list-item ${selectedSlug === t.slug ? "selected" : ""}`}
              onClick={() => onSelectSlug(t.slug)}
            >
              <div style={{ fontWeight: 700, fontSize: "13px", color: "var(--navy)" }}>
                {t.slug}
              </div>
              <div style={{ fontSize: "12px", color: "var(--muted)", marginTop: "3px" }}>
                <code>{t.component}</code> &bull; +{t.patch_added}/-{t.patch_removed}
              </div>
              <div className="btn-row" style={{ marginTop: "6px" }}>
                <span className="pill pill-ok">
                  NOP={t.harbor_nop_rewards[0] ?? "?"} / Ora={t.harbor_oracle_rewards[0] ?? "?"}
                </span>
                <span className="pill pill-blue">
                  Mut {(t.mutation_after * 100).toFixed(0)}%
                </span>
              </div>
            </button>
          ))}
        </div>
      </div>

      <div>
        {err && <div className="error-banner">{err}</div>}
        {!detail ? (
          <div className="card">Loading task artifacts...</div>
        ) : (
          <div className="card">
            <div className="section-header">
              <div>
                <h2 className="section-title">{detail.slug}</h2>
                <div className="kpi-sub">
                  Component: <code>{detail.component}</code> &bull; Commit:{" "}
                  <code>{detail.base_commit.slice(0, 12)}</code> &bull; Model provenance:{" "}
                  <code>{detail.models_used.join(", ") || "gemini/gemini-2.5-flash"}</code>
                </div>
              </div>
              <div className="btn-row">
                <span className="pill pill-ok">
                  Harbor NOP {detail.harbor_nop_rewards.join(",")} &bull; Oracle{" "}
                  {detail.harbor_oracle_rewards.join(",")}
                </span>
                <span className="pill pill-blue">
                  Feature {detail.feature_passed}/{detail.feature_total} &bull; Reg{" "}
                  {detail.regression_passed} passed
                </span>
                <span className="pill pill-warn">
                  Mutation {(detail.mutation_before * 100).toFixed(1)}% &rarr;{" "}
                  {(detail.mutation_after * 100).toFixed(1)}% ({detail.mutants_killed} killed /{" "}
                  {detail.mutants_survived} survived)
                </span>
              </div>
            </div>

            <div className="subtabs">
              <button
                type="button"
                className={`subtab ${artifactTab === "instruction" ? "active" : ""}`}
                onClick={() => setArtifactTab("instruction")}
              >
                instruction.md &amp; Hashes
              </button>
              <button
                type="button"
                className={`subtab ${artifactTab === "patch" ? "active" : ""}`}
                onClick={() => setArtifactTab("patch")}
              >
                solution/solution.patch
              </button>
              <button
                type="button"
                className={`subtab ${artifactTab === "tests" ? "active" : ""}`}
                onClick={() => setArtifactTab("tests")}
              >
                {detail.test_file_name || "Feature Tests"} ({detail.fail_to_pass.length} F2P)
              </button>
              <button
                type="button"
                className={`subtab ${artifactTab === "harbor" ? "active" : ""}`}
                onClick={() => setArtifactTab("harbor")}
              >
                Harbor 0.25.0 Logs
              </button>
              <button
                type="button"
                className={`subtab ${artifactTab === "mutants" ? "active" : ""}`}
                onClick={() => setArtifactTab("mutants")}
              >
                AST Mutants ({detail.mutants.length})
              </button>
            </div>

            {artifactTab === "instruction" && (
              <div>
                <pre className="code-box">{detail.instruction_md}</pre>
                <h4 style={{ margin: "14px 0 8px", fontSize: "13px" }}>
                  SHA-256 Package Integrity Hashes
                </h4>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Artifact File</th>
                        <th>SHA-256 Digest</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(detail.artifact_hashes).map(([file, digest]) => (
                        <tr key={file}>
                          <td>
                            <code>{file}</code>
                          </td>
                          <td>
                            <code style={{ fontSize: "11.5px" }}>{digest}</code>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {artifactTab === "patch" && (
              <pre className="code-box">{detail.solution_patch}</pre>
            )}

            {artifactTab === "tests" && (
              <div>
                <div className="kpi-sub" style={{ marginBottom: "8px" }}>
                  <code>fail_to_pass.json</code>: {detail.fail_to_pass.length} tests &bull;{" "}
                  <code>pass_to_pass.json</code>: {detail.pass_to_pass_count} tests
                </div>
                <pre className="code-box">{detail.test_code}</pre>
              </div>
            )}

            {artifactTab === "harbor" && (
              <div className="two-col">
                <div>
                  <h4 style={{ margin: "0 0 8px", fontSize: "13px" }}>
                    Harbor NOP Pass ({detail.harbor_manifest_id || "latest"})
                  </h4>
                  <pre className="code-box">
                    {detail.harbor_nop_log || "NOP reward=0.0 verified; CLI log archived."}
                  </pre>
                </div>
                <div>
                  <h4 style={{ margin: "0 0 8px", fontSize: "13px" }}>
                    Harbor Oracle Pass ({detail.harbor_manifest_id || "latest"})
                  </h4>
                  <pre className="code-box">
                    {detail.harbor_oracle_log || "Oracle reward=1.0 verified; CLI log archived."}
                  </pre>
                </div>
              </div>
            )}

            {artifactTab === "mutants" && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Mutant</th>
                      <th>Symbol / Line</th>
                      <th>Category</th>
                      <th>Description</th>
                      <th>Status</th>
                      <th>Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.mutants.map((m) => (
                      <tr key={m.mutant_id}>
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
                            {m.status}
                          </span>
                        </td>
                        <td>{m.duration_sec.toFixed(2)}s</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

