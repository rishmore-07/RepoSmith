import { useState, type ReactNode } from "react";
import {
  ChevronRight,
  GitCommitHorizontal,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
} from "lucide-react";
import type { OverviewResponse, PageId, ThemeMode } from "../../types";
import { extractRepoName } from "../../utils/format";
import { Badge, Button } from "../ui/Primitives";
import { PRIMARY_NAV, SECONDARY_NAV } from "./Sidebar";

export function TopHeader({
  activePage,
  selectedSlug,
  overview,
  theme,
  onToggleTheme,
  onOpenMobileMenu,
  onNavigate,
  pageAction,
}: {
  activePage: PageId;
  selectedSlug?: string;
  overview: OverviewResponse | null;
  theme: ThemeMode;
  onToggleTheme: () => void;
  onOpenMobileMenu: () => void;
  onNavigate: (page: PageId) => void;
  pageAction?: ReactNode;
}) {
  const [envOpen, setEnvOpen] = useState(false);

  const navMeta = [...PRIMARY_NAV, ...SECONDARY_NAV].find((n) => n.id === activePage);
  const pageTitle = navMeta?.label ?? "Overview";

  const repoUrl = overview?.provider_info.approved_repositories[0] ?? "https://github.com/pallets/click";
  const commit = overview?.provider_info.pinned_base_commit ?? "cf19179e8e2f";
  const dockerConnected = overview?.docker.connected ?? false;

  return (
    <header className="top-header">
      <div className="header-left">
        <Button
          variant="ghost"
          size="icon"
          className="mobile-only"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
        >
          <Menu size={18} />
        </Button>

        <nav className="breadcrumbs" aria-label="Breadcrumb">
          <button
            type="button"
            onClick={() => onNavigate("overview")}
            style={{
              border: "none",
              background: "transparent",
              color: "inherit",
              font: "inherit",
              padding: 0,
              cursor: "pointer",
            }}
          >
            RepoSmith
          </button>
          <ChevronRight size={14} aria-hidden="true" />
          <span className="breadcrumb-current">{pageTitle}</span>
          {activePage === "tasks" && selectedSlug && (
            <>
              <ChevronRight size={14} className="desktop-only" aria-hidden="true" />
              <span className="mono desktop-only" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {selectedSlug}
              </span>
            </>
          )}
        </nav>
      </div>

      <div className="header-right">
        <div className="header-chip header-chip-hide-xs" title={repoUrl}>
          <GitCommitHorizontal size={14} aria-hidden="true" />
          <span>{extractRepoName(repoUrl)}</span>
          <span className="mono" style={{ color: "var(--text-muted)" }}>
            @{commit.slice(0, 8)}
          </span>
        </div>

        <div className="popover-anchor">
          <button
            type="button"
            className="header-chip header-chip-btn"
            onClick={() => setEnvOpen((o) => !o)}
            aria-expanded={envOpen}
            aria-haspopup="dialog"
          >
            <span
              className="dot"
              style={{ color: dockerConnected ? "var(--ok)" : "var(--accent)" }}
              aria-hidden="true"
            />
            <span className="header-chip-hide-xs">
              {dockerConnected ? "Harbor Ready" : "Safe Mode (Demo & Inspect Ready)"}
            </span>
            <span className="mobile-only">{dockerConnected ? "Docker On" : "Safe Mode"}</span>
          </button>

          {envOpen && (
            <div className="popover-menu" role="dialog" aria-label="Environment capability summary">
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  marginBottom: 10,
                }}
              >
                <strong style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
                  <ShieldCheck size={15} style={{ color: "var(--ok)" }} />
                  Environment Capabilities
                </strong>
                <button
                  type="button"
                  onClick={() => setEnvOpen(false)}
                  style={{
                    border: "none",
                    background: "transparent",
                    color: "var(--text-muted)",
                    cursor: "pointer",
                    fontSize: 12,
                  }}
                >
                  Close
                </button>
              </div>
              <div className="stack-sm" style={{ fontSize: 12.5 }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "var(--text-secondary)" }}>Web Application</span>
                  <Badge tone="ok" dot>
                    Healthy
                  </Badge>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "var(--text-secondary)" }}>Host Docker Socket</span>
                  <Badge tone={dockerConnected ? "ok" : "info"}>
                    {dockerConnected ? "Connected" : "Unmounted (Safe Mode)"}
                  </Badge>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "var(--text-secondary)" }}>Live Harbor Execution</span>
                  <Badge tone={dockerConnected ? "ok" : "warn"}>
                    {dockerConnected
                      ? `Harbor ${overview?.docker.harbor_version ?? "0.25.0"} Ready`
                      : "Disabled in Safe Mode"}
                  </Badge>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ color: "var(--text-secondary)" }}>Historical Evidence</span>
                  <Badge tone="ok">5/5 Harbor Verified</Badge>
                </div>
              </div>
              {!dockerConnected && (
                <p
                  style={{
                    margin: "10px 0 0",
                    paddingTop: 10,
                    borderTop: "1px solid var(--border)",
                    fontSize: 11.5,
                    color: "var(--text-secondary)",
                    lineHeight: 1.45,
                  }}
                >
                  Host Docker socket is intentionally omitted for least privilege. Guided Demo,
                  Repository Inspection, Task Explorer, Proof Lab, and ZIP Export work normally.
                  To enable sibling Harbor runs, launch with{" "}
                  <code>docker-compose.harbor.yml</code>.
                </p>
              )}
            </div>
          )}
        </div>

        <Button
          variant="ghost"
          size="icon"
          onClick={onToggleTheme}
          aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
          title={theme === "light" ? "Dark mode" : "Light mode"}
        >
          {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
        </Button>

        {pageAction}
      </div>
    </header>
  );
}
