import { useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { AlertCircle, Check, CheckCircle2, Copy, Info, AlertTriangle } from "lucide-react";

export type ButtonVariant = "default" | "primary" | "secondary" | "ghost" | "danger";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "icon";
  leftIcon?: ReactNode;
}

export function Button({
  variant = "default",
  size = "md",
  leftIcon,
  className = "",
  children,
  ...rest
}: ButtonProps) {
  const variantClass = variant === "default" ? "" : `btn-${variant}`;
  const sizeClass = size === "sm" ? "btn-sm" : size === "icon" ? "btn-icon" : "";
  return (
    <button
      type={rest.type ?? "button"}
      className={`btn ${variantClass} ${sizeClass} ${className}`.trim()}
      {...rest}
    >
      {leftIcon}
      {children}
    </button>
  );
}

export type BadgeTone = "neutral" | "ok" | "warn" | "bad" | "info";

export function Badge({
  tone = "neutral",
  dot = false,
  pulse = false,
  children,
  className = "",
}: {
  tone?: BadgeTone;
  dot?: boolean;
  pulse?: boolean;
  children: ReactNode;
  className?: string;
}) {
  const cls = tone === "neutral" ? "" : `badge-${tone}`;
  return (
    <span className={`badge ${cls} ${className}`.trim()}>
      {dot && <span className={`dot ${pulse ? "dot-pulse" : ""}`.trim()} aria-hidden="true" />}
      {children}
    </span>
  );
}

export function Card({
  compact = false,
  className = "",
  children,
}: {
  compact?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`card ${compact ? "card-compact" : ""} ${className}`.trim()}>
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  description,
  icon,
  actions,
}: {
  title: ReactNode;
  description?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="card-header">
      <div>
        <h3 className="card-title">
          {icon}
          <span>{title}</span>
        </h3>
        {description && <p className="card-desc">{description}</p>}
      </div>
      {actions && <div className="btn-row">{actions}</div>}
    </div>
  );
}

export function StatCard({
  label,
  value,
  hint,
  badge,
  valueColor,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  badge?: ReactNode;
  valueColor?: string;
}) {
  return (
    <div className="card card-compact">
      <div className="metric-label">
        <span>{label}</span>
        {badge}
      </div>
      <div className="metric-value" style={valueColor ? { color: valueColor } : undefined}>
        {value}
      </div>
      {hint && <div className="metric-hint">{hint}</div>}
    </div>
  );
}

export interface TabOption<T extends string> {
  id: T;
  label: string;
  count?: number;
  icon?: ReactNode;
}

export function Tabs<T extends string>({
  items,
  active,
  onChange,
  variant = "underline",
}: {
  items: TabOption<T>[];
  active: T;
  onChange: (id: T) => void;
  variant?: "underline" | "segmented";
}) {
  if (variant === "segmented") {
    return (
      <div className="segmented" role="tablist">
        {items.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={active === item.id}
            className={`segmented-btn ${active === item.id ? "active" : ""}`}
            onClick={() => onChange(item.id)}
          >
            {item.label}
            {item.count !== undefined ? ` (${item.count})` : ""}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="tabs-bar" role="tablist">
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={active === item.id}
          className={`tab-btn ${active === item.id ? "active" : ""}`}
          onClick={() => onChange(item.id)}
        >
          {item.icon}
          <span>{item.label}</span>
          {item.count !== undefined && <span className="nav-item-count">{item.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function CopyButton({
  value,
  label = "Copy",
  onCopied,
}: {
  value: string;
  label?: string;
  onCopied?: () => void;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      onCopied?.();
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <Button
      size="sm"
      variant="ghost"
      onClick={() => void handleCopy()}
      leftIcon={copied ? <Check size={14} /> : <Copy size={14} />}
      aria-label={copied ? "Copied to clipboard" : label}
    >
      {copied ? "Copied" : label}
    </Button>
  );
}

export function Skeleton({ height = 20, width = "100%" }: { height?: number; width?: string }) {
  return <div className="skeleton" style={{ height: `${height}px`, width }} aria-hidden="true" />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div
      className="card"
      style={{
        textAlign: "center",
        padding: "36px 24px",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: "10px",
      }}
    >
      {icon && (
        <div
          style={{
            width: 40,
            height: 40,
            borderRadius: 10,
            background: "var(--bg-subtle)",
            display: "grid",
            placeItems: "center",
            color: "var(--text-muted)",
          }}
        >
          {icon}
        </div>
      )}
      <div style={{ fontWeight: 600, fontSize: 15 }}>{title}</div>
      <div style={{ fontSize: 13, color: "var(--text-secondary)", maxWidth: 460 }}>
        {description}
      </div>
      {action && <div style={{ marginTop: 6 }}>{action}</div>}
    </div>
  );
}

export function AlertBanner({
  tone = "info",
  title,
  message,
  action,
}: {
  tone?: "info" | "ok" | "warn" | "bad";
  title?: string;
  message: ReactNode;
  action?: ReactNode;
}) {
  const Icon =
    tone === "bad"
      ? AlertCircle
      : tone === "warn"
      ? AlertTriangle
      : tone === "ok"
      ? CheckCircle2
      : Info;
  return (
    <div className={`alert alert-${tone}`} role={tone === "bad" ? "alert" : "status"}>
      <Icon size={16} style={{ marginTop: 2, flexShrink: 0 }} aria-hidden="true" />
      <div style={{ flex: 1, minWidth: 0 }}>
        {title && <div style={{ fontWeight: 600, marginBottom: 2 }}>{title}</div>}
        <div style={{ wordBreak: "break-word" }}>{message}</div>
      </div>
      {action}
    </div>
  );
}
