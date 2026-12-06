import { useState } from "react";
import { inspectRepository } from "../api";
import type { OverviewResponse, RepoInspectResult } from "../types";

interface Props {
  overview: OverviewResponse;
}

export function RepoIntelView({ overview }: Props) {
  const [repo, setRepo] = useState(
    overview.provider_info.approved_repositories[0] || "https://github.com/pallets/click"
  );
  const [commit, setCommit] = useState(overview.provider_info.pinned_base_commit);
  const [useCache, setUseCache] = useState(true);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [result, setResult] = useState<RepoInspectResult | null>(null);

  const handleInspect = async () => {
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
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      {err && <div className="error-banner">{err}</div>}
      <div className="card">
        <div className="section-header">
          <div>
            <h2 className="section-title">Repository Intelligence Engine</h2>
            <div className="kpi-sub">
              Deterministic AST extraction, dependency components, test mapping &amp; novelty-checked
              feature opportunities
            </div>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            disabled={loading}
            onClick={handleInspect}
          >
            {loading ? "Inspecting AST Graph..." : "Inspect Pinned Repository"}
          </button>
        </div>

        <div className="form-grid">
          <div className="field">
            <label>Approved Repository</label>
            <select value={repo} onChange={(e) => setRepo(e.target.value)}>
              {overview.provider_info.approved_repositories.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Commit SHA</label>
            <input value={commit} onChange={(e) => setCommit(e.target.value)} />
          </div>
          <div className="checkbox-row">
            <input
              id="intel-cache"
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
            />
            <label htmlFor="intel-cache">Use commit-SHA analysis cache</label>
          </div>
        </div>
      </div>

      {result && (
        <>
          <div className="grid-kpi" style={{ marginTop: "16px" }}>
            <div className="card">
              <div className="kpi-label">Package</div>
              <div className="kpi-value">{result.package_name}</div>
            </div>
            <div className="card">
              <div className="kpi-label">AST Modules</div>
              <div className="kpi-value">{result.module_count}</div>
            </div>
            <div className="card">
              <div className="kpi-label">Public APIs</div>
              <div className="kpi-value">{result.public_api_count}</div>
            </div>
            <div className="card">
              <div className="kpi-label">Test Files Mapped</div>
              <div className="kpi-value">{result.test_file_count}</div>
            </div>
          </div>

          <div className="two-col">
            <div className="card">
              <h3 className="section-title" style={{ marginBottom: "10px" }}>
                Discovered Feature Opportunities ({result.opportunities.length})
              </h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Opportunity</th>
                      <th>Module / Symbols</th>
                      <th>Confidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.opportunities.map((op) => (
                      <tr key={op.opportunity_id}>
                        <td>
                          <strong>{op.title}</strong>
                          <div style={{ fontSize: "12px", color: "var(--muted)" }}>
                            {op.rationale}
                          </div>
                        </td>
                        <td>
                          <code>{op.target_module}</code>
                          <div style={{ fontSize: "11.5px" }}>
                            {op.target_symbols.join(", ")}
                          </div>
                        </td>
                        <td>{(op.confidence_score * 100).toFixed(0)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <h3 className="section-title" style={{ marginBottom: "10px" }}>
                Public API Sample &amp; Components
              </h3>
              <div className="table-wrap" style={{ maxHeight: "420px", overflowY: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Public Symbol</th>
                      <th>Kind</th>
                      <th>Module</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.public_apis.map((api) => (
                      <tr key={api.public_name}>
                        <td>
                          <code>{api.public_name}</code>
                        </td>
                        <td>{api.kind}</td>
                        <td>{api.defined_in_module}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

