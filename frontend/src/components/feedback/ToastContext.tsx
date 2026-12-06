import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

export type ToastTone = "info" | "ok" | "warn" | "bad";

interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
}

interface ToastContextValue {
  pushToast: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastContextValue>({
  pushToast: () => undefined,
});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback(
    (message: string, tone: ToastTone = "info") => {
      const id = Date.now() + Math.floor(Math.random() * 1000);
      setItems((prev) => [...prev.slice(-3), { id, tone, message }]);
      window.setTimeout(() => dismiss(id), 3600);
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div className="toast-region" aria-live="polite" aria-label="Notifications">
        {items.map((item) => {
          const Icon =
            item.tone === "ok"
              ? CheckCircle2
              : item.tone === "bad"
              ? AlertCircle
              : Info;
          const color =
            item.tone === "ok"
              ? "var(--ok)"
              : item.tone === "bad"
              ? "var(--bad)"
              : item.tone === "warn"
              ? "var(--warn)"
              : "var(--accent)";
          return (
            <div key={item.id} className="toast-card">
              <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                <Icon size={16} style={{ color, marginTop: 2, flexShrink: 0 }} />
                <span>{item.message}</span>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-icon"
                style={{ width: 24, height: 24 }}
                onClick={() => dismiss(item.id)}
                aria-label="Dismiss notification"
              >
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
