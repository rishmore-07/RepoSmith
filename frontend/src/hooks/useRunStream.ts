import { useEffect, useRef } from "react";
import { fetchRunStatus } from "../services/api";
import type { RunStatusView } from "../types";

export function useRunStream(
  activeRun: RunStatusView | null,
  onRunUpdated: (run: RunStatusView) => void,
  onRunCompleted: () => void
) {
  const latestRunRef = useRef<RunStatusView | null>(activeRun);
  latestRunRef.current = activeRun;

  const onRunUpdatedRef = useRef(onRunUpdated);
  onRunUpdatedRef.current = onRunUpdated;

  const onRunCompletedRef = useRef(onRunCompleted);
  onRunCompletedRef.current = onRunCompleted;

  useEffect(() => {
    if (!activeRun || !activeRun.is_active) return;

    const es = new EventSource(`/api/runs/${encodeURIComponent(activeRun.run_id)}/stream`);

    es.addEventListener("snapshot", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          run: RunStatusView;
          new_logs: RunStatusView["logs"];
        };
        const prevLogs = latestRunRef.current?.logs ?? [];
        const merged = [...prevLogs, ...(parsed.new_logs ?? [])];
        const deduped = merged.filter(
          (entry, idx, arr) => arr.findIndex((x) => x.seq === entry.seq) === idx
        );
        onRunUpdatedRef.current({
          ...parsed.run,
          logs: deduped,
        });
      } catch {
        // ignore malformed frame
      }
    });

    es.addEventListener("done", () => {
      es.close();
      fetchRunStatus(activeRun.run_id)
        .then((finalRun) => {
          onRunUpdatedRef.current(finalRun);
          onRunCompletedRef.current();
        })
        .catch(() => undefined);
    });

    es.onerror = () => {
      es.close();
    };

    return () => {
      es.close();
    };
  }, [activeRun?.run_id, activeRun?.is_active]);
}
