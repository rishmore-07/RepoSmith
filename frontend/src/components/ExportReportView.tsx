import { useEffect, useState } from "react";
import { fetchExportSummary, verifyExportBundle } from "../api";
import type { ExportSummaryPayload, OverviewResponse } from "../types";

interface Props {
  overview: OverviewResponse;
}

export function ExportReportView({ overview }: Props) {
  const [summary, setSummary] = useState<ExportSummaryPayload | null>(null);
  const [verifyRes, setVerifyRes] = useState<Record<string, unknown> | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    fetchExportSummary()
      .then(setSummary)
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, []);

  const handleVerify = async (runHarbor: boolean) => {
    setVerifying(true);
    setErr(null);
    try {
      const res = await verifyExportBundle(runHarbor);
      setVerifyRes(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setVerifying(false);
    }
  };

  return (
    <div>
      {err && <div className="error-banner">{err}</div>}
      <div className="card">
        <div className="section-header">
          <div>
            <h2 className="section-title">
              Submission Benchmark Export &amp; Replay Verification
            </h2>
            <div className="kpi-sub">
              Archive:{" "}
              <code>{summary?.archive_name || "outputs/reposmith-track1-benchmark.zip"}</code> (
              {summary
                ? `${(summary.archive_size_bytes / 1024).toFixed(1)} KB`
                : "checking..."}
              )
            </div>
          </div>
          <div className="btn-row">
            <button
              type="button"
              className="btn"
              disabled={verifying}
              onClick={() => handleVerify(false)}
            >
              {verifying ? "Verifying..." : "Verify Patches, Hashes & Lint"}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={verifying || !overview.docker.connected}
              onClick={() => handleVerify(true)}
            >
              Run Full Harbor Docker Replay
            </button>
            <a className="btn btn-orange" href="/api/export/download" download>
              Download Benchmark ZIP
            </a>
          </div>
        </div>

        {verifyRes && (
          <div
            className="pill pill-ok"
            style={{ marginBottom: "12px", padding: "8px 14px", borderRadius: "8px" }}
          >
            Replay Verification:{" "}
            {String(verifyRes.overall_passed ?? false) === "true" ? "PASSED" : "FAILED"} &mdash;{" "}
            {String(verifyRes.passed_count ?? 0)}/{String(verifyRes.task_count ?? 0)} tasks,
            disjoint={String((verifyRes.patch_disjointness as { is_disjoint?: boolean })?.is_disjoint)}
          </div>
        )}

        <div className="two-col">
          <div>
            <h3 className="section-title" style={{ marginBottom: "8px" }}>
              Benchmark Quality Report (`BENCHMARK_QUALITY_REPORT.md`)
            </h3>
            <pre className="code-box">
              {summary?.quality_markdown || "Run `reposmith report` to generate quality report."}
            </pre>
          </div>
          <div>
            <h3 className="section-title" style={{ marginBottom: "8px" }}>
              Exact Clean-Machine Replay Commands (`REPLAY.md`)
            </h3>
            <pre className="code-box">
              {summary?.replay_guide || "Run `reposmith export` to generate REPLAY.md."}
            </pre>
          </div>
        </div>
      </div>

      <div className="card">
        <h3 className="section-title" style={{ marginBottom: "8px" }}>
          Latest Export Replay Proof (`export_verification.json`)
        </h3>
        <pre className="code-box">
          {JSON.stringify(summary?.export_verification ?? overview.export_verification, null, 2)}
        </pre>
      </div>
    </div>
  );
}

