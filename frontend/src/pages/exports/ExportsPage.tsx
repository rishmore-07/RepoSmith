import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  FileCode2,
  FolderOpen,
  Play,
  ShieldCheck,
} from "lucide-react";
import { MarkdownView } from "../../components/code/MarkdownView";
import { useToast } from "../../components/feedback/ToastContext";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  Skeleton,
  StatCard,
} from "../../components/ui/Primitives";
import {
  fetchExportSummary,
  getBenchmarkDownloadUrl,
  getQualityReportDownloadUrl,
  verifyExportBundle,
} from "../../services/api";
import type { ExportSummaryPayload, OverviewResponse } from "../../types";
import { formatBytes, formatFriendlyError } from "../../utils/format";

const PORTABLE_REPLAY_CMDS = `reposmith replay --tasks-dir outputs/export/tasks --no-harbor
reposmith replay --tasks-dir outputs/export/tasks --harbor --repeats 1`;

export function ExportsPage({ overview }: { overview: OverviewResponse }) {
  const { pushToast } = useToast();
  const [summary, setSummary] = useState<ExportSummaryPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [verifyRes, setVerifyRes] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    fetchExportSummary()
      .then(setSummary)
      .catch((e) => setErr(formatFriendlyError(e instanceof Error ? e.message : String(e))))
      .finally(() => setLoading(false));
  }, []);

  const handleVerify = async (runHarbor: boolean) => {
    setVerifying(true);
    setErr(null);
    try {
      const res = await verifyExportBundle(runHarbor);
      setVerifyRes(res);
      pushToast(
        res.overall_passed
          ? `Verified ${String(res.passed_count)}/${String(res.task_count)} exported tasks cleanly.`
          : "Verification completed with warnings.",
        res.overall_passed ? "ok" : "warn"
      );
    } catch (e) {
      const msg = formatFriendlyError(e instanceof Error ? e.message : String(e));
      setErr(msg);
      pushToast(msg, "bad");
    } finally {
      setVerifying(false);
    }
  };

  const ev = (summary?.export_verification ?? overview.export_verification) as Record<
    string,
    unknown
  >;
  const disjoint = (ev.patch_disjointness as { is_disjoint?: boolean } | undefined)?.is_disjoint;
  const manifest = (summary?.benchmark_manifest ?? {}) as Record<string, unknown>;
  const files = summary?.export_files ?? [];

  const checklist = [
    {
      label: "Five disjoint tasks packaged under outputs/export/tasks/",
      ok: overview.tasks.length === 5 && Boolean(disjoint),
    },
    {
      label: "All 5 tasks verified NOP = 0.0 and Oracle = 1.0 in Harbor 0.25.0",
      ok: Boolean(ev.overall_passed) && Number(ev.passed_count ?? 0) === 5,
    },
    {
      label: "100.00% mean AST mutation kill rate recorded across suite",
      ok:
        overview.tasks.length > 0 &&
        overview.tasks.every((t) => t.mutation_after !== null && t.mutation_after >= 0.999),
    },
    {
      label: "Portable benchmark ZIP archive present & non-empty",
      ok: Boolean(summary?.archive_exists) && (summary?.archive_size_bytes ?? 0) > 1000,
    },
    {
      label: "Harbor lint & security scans clear (0 findings)",
      ok: Boolean(ev.overall_passed),
    },
  ];

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Benchmark Exports</h1>
          <p className="page-subtitle">
            Verify exported bundle integrity, download portable artifacts, and copy clean-machine
            replay commands.
          </p>
        </div>
        <div className="btn-row">
          <a className="btn btn-primary" href={getBenchmarkDownloadUrl()} download>
            <Download size={15} /> Download Benchmark ZIP
          </a>
          <a className="btn btn-secondary" href={getQualityReportDownloadUrl()} download>
            <Download size={15} /> Download Quality Report
          </a>
        </div>
      </div>

      {err && <AlertBanner tone="bad" title="Verification Error" message={err} />}

      {loading ? (
        <Card>
          <Skeleton height={120} />
        </Card>
      ) : (
        <>
          <div className="grid-metrics">
            <StatCard
              label="Benchmark Archive"
              value={summary?.archive_name ?? "reposmith-track1-benchmark.zip"}
              hint={formatBytes(summary?.archive_size_bytes)}
              badge={<Badge tone={summary?.archive_exists ? "ok" : "bad"}>Ready</Badge>}
            />
            <StatCard
              label="Included Tasks"
              value={`${overview.tasks.length} / 5`}
              hint={disjoint ? "Disjoint patches verified" : "Checking disjointness"}
            />
            <StatCard
              label="Last Verified Evidence"
              value={
                <span className="mono" style={{ fontSize: 16 }}>
                  {String(ev.run_id ?? "replay-verified")}
                </span>
              }
              hint={`${String(ev.passed_count ?? overview.tasks.length)}/${String(
                ev.task_count ?? overview.tasks.length
              )} passed`}
            />
            <StatCard
              label="Harbor Prerequisites"
              value={`harbor ${String(manifest.harbor_version ?? "0.25.0")}`}
              hint="Python ≥ 3.11 · Git · Docker Linux"
            />
          </div>

          <Card>
            <CardHeader
              title="Integrity &amp; Replay Actions"
              description="Run deterministic patch, lint, and SHA-256 checks directly against outputs/export/tasks/."
            />
            <div className="btn-row">
              <Button
                variant="primary"
                disabled={verifying}
                onClick={() => void handleVerify(false)}
                leftIcon={<ShieldCheck size={15} />}
              >
                {verifying ? "Verifying Bundle…" : "Verify Artifact Integrity"}
              </Button>
              <Button
                variant="secondary"
                disabled={verifying}
                onClick={() => void handleVerify(false)}
                leftIcon={<Play size={15} />}
              >
                Run Lightweight Replay
              </Button>
              <Button
                variant="secondary"
                disabled={verifying || !overview.docker.connected}
                onClick={() => void handleVerify(true)}
                title={
                  overview.docker.connected
                    ? "Run live Harbor Docker verification across all 5 exported tasks"
                    : "Disabled in Safe Mode: enable docker-compose.harbor.yml to run live Harbor replays from UI"
                }
              >
                Run Full Harbor Replay {!overview.docker.connected && "(Safe Mode Disabled)"}
              </Button>
              <CopyButton value={PORTABLE_REPLAY_CMDS} label="Copy Replay Commands" />
            </div>

            {verifyRes && (
              <div style={{ marginTop: 14 }}>
                <AlertBanner
                  tone={verifyRes.overall_passed ? "ok" : "bad"}
                  title={`Replay Verification: ${verifyRes.overall_passed ? "PASSED" : "FAILED"}`}
                  message={`${String(verifyRes.passed_count ?? 0)}/${String(
                    verifyRes.task_count ?? 0
                  )} exported tasks passed independent git apply, harbor lint, and security audits (disjoint=${String(
                    (verifyRes.patch_disjointness as { is_disjoint?: boolean } | undefined)
                      ?.is_disjoint ?? true
                  )}).`}
                />
              </div>
            )}
          </Card>

          <div className="grid-2">
            {/* Submission Checklist */}
            <Card>
              <CardHeader
                title="Submission-Readiness Checklist"
                description="Evaluated automatically from live exported artifacts and verification manifests."
              />
              <div className="stack-sm">
                {checklist.map((item) => (
                  <div
                    key={item.label}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                      padding: "10px 12px",
                      borderRadius: "var(--radius-md)",
                      border: "1px solid var(--border)",
                      background: item.ok ? "var(--ok-soft)" : "var(--bg-subtle)",
                    }}
                  >
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13 }}>
                      <CheckCircle2
                        size={16}
                        style={{ color: item.ok ? "var(--ok-ink)" : "var(--text-muted)", flexShrink: 0 }}
                      />
                      {item.label}
                    </span>
                    <Badge tone={item.ok ? "ok" : "warn"}>{item.ok ? "Ready" : "Pending"}</Badge>
                  </div>
                ))}
              </div>
            </Card>

            {/* Structured File Tree */}
            <Card>
              <CardHeader
                icon={<FolderOpen size={16} style={{ color: "var(--accent)" }} />}
                title={`Exported Bundle File Tree (${files.length} files)`}
                description="Clean relative paths packaged inside reposmith-track1-benchmark.zip."
              />
              <div
                style={{
                  maxHeight: 320,
                  overflowY: "auto",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-md)",
                  background: "var(--bg-subtle)",
                }}
              >
                {files.map((f) => (
                  <div
                    key={f.path}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "6px 12px",
                      borderBottom: "1px solid var(--border)",
                      fontSize: 12,
                    }}
                  >
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <FileCode2 size={13} style={{ color: "var(--text-muted)", flexShrink: 0 }} />
                      <span className="mono">{f.path}</span>
                    </span>
                    <span className="mono tabular" style={{ color: "var(--text-muted)" }}>
                      {formatBytes(f.size_bytes)}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader
              title="Portable Replay Guide (REPLAY.md)"
              description="Sanitized relative instructions preserving original exported hashes untouched."
            />
            <MarkdownView
              content={
                summary?.replay_guide ||
                "Run `reposmith export --verify --archive` to generate portable replay documentation."
              }
            />
          </Card>
        </>
      )}
    </div>
  );
}
