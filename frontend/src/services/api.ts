import type {
  ExportSummaryPayload,
  GenerateRunRequest,
  OverviewResponse,
  RepoInspectResult,
  RunStatusView,
  TaskDetailView,
} from "../types";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const err = (await resp.json()) as { detail?: string };
      if (err.detail) detail = err.detail;
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const fetchOverview = (): Promise<OverviewResponse> =>
  apiJson<OverviewResponse>("/api/overview");

export const fetchTaskDetail = (slug: string): Promise<TaskDetailView> =>
  apiJson<TaskDetailView>(`/api/tasks/${encodeURIComponent(slug)}`);

export const fetchRuns = (limit = 50): Promise<RunStatusView[]> =>
  apiJson<RunStatusView[]>(`/api/runs?limit=${encodeURIComponent(String(limit))}`);

export const fetchRunStatus = (runId: string): Promise<RunStatusView> =>
  apiJson<RunStatusView>(`/api/runs/${encodeURIComponent(runId)}`);

export const startDemoRun = (): Promise<RunStatusView> =>
  apiJson<RunStatusView>("/api/runs/demo", { method: "POST" });

export const startGenerateRun = (payload: GenerateRunRequest): Promise<RunStatusView> =>
  apiJson<RunStatusView>("/api/runs/generate", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const cancelRun = (runId: string): Promise<RunStatusView> =>
  apiJson<RunStatusView>(`/api/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });

export const resumeRun = (
  runId: string,
  payload: Partial<GenerateRunRequest>
): Promise<RunStatusView> =>
  apiJson<RunStatusView>(`/api/runs/${encodeURIComponent(runId)}/resume`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const inspectRepository = (payload: {
  upstream_url: string;
  base_commit: string;
  use_cache: boolean;
  max_opportunities: number;
}): Promise<RepoInspectResult> =>
  apiJson<RepoInspectResult>("/api/inspect-repo", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const fetchExportSummary = (): Promise<ExportSummaryPayload> =>
  apiJson<ExportSummaryPayload>("/api/export/summary");

export const verifyExportBundle = (runHarbor: boolean): Promise<Record<string, unknown>> =>
  apiJson<Record<string, unknown>>(
    `/api/export/verify?run_harbor=${runHarbor ? "true" : "false"}`,
    { method: "POST" }
  );

export const getTaskDownloadUrl = (slug: string): string =>
  `/api/tasks/${encodeURIComponent(slug)}/download`;

export const getBenchmarkDownloadUrl = (): string => "/api/export/download";

export const getQualityReportDownloadUrl = (): string => "/api/export/quality-report/download";
