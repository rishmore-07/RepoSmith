const SLUG_LABELS: Record<string, string> = {
  "click-exception-structured-payload": "Structured Exception Serialization Payload",
  "context-persistent-state": "Persistent Context State Management",
  "param-type-resolution-fallback-hook": "ParamType Resolution Fallback Hook",
  "schema-introspection-descriptor-to-shellcomplete":
    "Schema Introspection Descriptor to Shell Completion",
  "shell-completion-filtering-middleware": "Shell Completion Filtering Middleware",
};

export function humanizeTaskTitle(slug: string, fallbackTitle?: string): string {
  if (SLUG_LABELS[slug]) return SLUG_LABELS[slug];
  if (fallbackTitle && fallbackTitle !== slug && fallbackTitle.length <= 72) {
    return fallbackTitle;
  }
  return slug
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function formatNumber(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "0";
  return new Intl.NumberFormat("en-US").format(n);
}

export function formatBytes(bytes: number | undefined | null): string {
  const value = Number(bytes ?? 0);
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDuration(seconds: number | undefined | null): string {
  const sec = Number(seconds ?? 0);
  if (!Number.isFinite(sec) || sec <= 0) return "0.0s";
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${mins}m ${rem.toFixed(0)}s`;
}

export function formatPercent(ratio: number | undefined | null, digits = 2): string {
  const val = Number(ratio ?? 0) * 100;
  if (!Number.isFinite(val)) return "0%";
  return `${val.toFixed(digits)}%`;
}

export function formatOptionalPercent(ratio: number | null | undefined, digits = 1): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return "—";
  return `${(ratio * 100).toFixed(digits)}%`;
}

export function formatReward(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return String(value);
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "Not recorded";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function sanitizeDisplayPath(raw: string): string {
  return raw
    .replace(/^[A-Za-z]:\\[^\n"']*?RepoSmith\\/i, "")
    .replace(/^\/app\//, "")
    .replaceAll("\\", "/");
}

export function formatFriendlyError(raw: string): string {
  const msg = raw.trim();
  if (!msg) return "An unexpected error occurred.";
  if (msg.includes("dubious ownership")) {
    return "Workspace git ownership verification failed inside container. Refresh or rebuild via scripts/docker-build.ps1 to apply scoped safe.directory.";
  }
  if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
    return "Unable to reach the RepoSmith API server. Verify the backend or Docker container is running.";
  }
  if (msg.includes("RESOURCE_EXHAUSTED") || msg.includes("429") || msg.includes("quota")) {
    return "Provider rate/quota limit reached. Switch to the explicit fallback model in Task Factory or use Guided Demo mode.";
  }
  return msg.length > 260 ? `${msg.slice(0, 260)}…` : msg;
}

export type RunStatusTone = "ok" | "warn" | "bad" | "info" | "neutral";

export function describeRunStatus(status: string): {
  label: string;
  tone: RunStatusTone;
  explanation: string;
} {
  switch (status.toLowerCase()) {
    case "running":
      return {
        label: "Running",
        tone: "info",
        explanation: "Active background pipeline process running.",
      };
    case "completed":
      return {
        label: "Completed",
        tone: "ok",
        explanation: "Reached target accepted task count.",
      };
    case "completed_partial":
      return {
        label: "Partial Results",
        tone: "warn",
        explanation: "Finished wave limit with fewer tasks than target; checkpoint is resumable.",
      };
    case "interrupted":
      return {
        label: "Interrupted",
        tone: "warn",
        explanation: "Previous process stopped before completion; safe to inspect or resume.",
      };
    case "budget_exhausted":
      return {
        label: "Budget Exhausted",
        tone: "warn",
        explanation: "Stopped cleanly when token or call limit was reached.",
      };
    case "cancelled":
      return {
        label: "Cancelled",
        tone: "neutral",
        explanation: "Stopped cleanly after user cancellation request.",
      };
    case "failed":
      return {
        label: "Failed",
        tone: "bad",
        explanation: "Exited with an error before reaching target.",
      };
    default:
      return {
        label: status || "Unknown",
        tone: "neutral",
        explanation: "Recorded checkpoint status.",
      };
  }
}

export function extractRepoName(url: string): string {
  const cleaned = url.replace(/\/+$/, "");
  const parts = cleaned.split("/");
  return parts.length >= 2 ? `${parts[parts.length - 2]}/${parts[parts.length - 1]}` : url;
}
