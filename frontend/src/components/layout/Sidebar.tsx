import {
  Activity,
  BarChart3,
  BookOpen,
  ChevronsLeft,
  ChevronsRight,
  Cpu,
  Download,
  FlaskConical,
  FolderGit2,
  History,
  LayoutDashboard,
  Play,
  Settings,
  X,
} from "lucide-react";
import type { PageId } from "../../types";
import { Button } from "../ui/Primitives";

export interface NavItemDef {
  id: PageId;
  label: string;
  shortLabel: string;
  badge?: string;
}

export const PRIMARY_NAV: Array<NavItemDef & { icon: typeof LayoutDashboard }> = [
  { id: "overview", label: "Overview", shortLabel: "Overview", icon: LayoutDashboard },
  { id: "factory", label: "Task Factory", shortLabel: "Factory", icon: Cpu },
  { id: "proof-lab", label: "Proof Lab", shortLabel: "Proof Lab", icon: FlaskConical, badge: "100%" },
  { id: "tasks", label: "Task Explorer", shortLabel: "Tasks", icon: Activity },
  { id: "repository", label: "Repository Intelligence", shortLabel: "Repo Intel", icon: FolderGit2 },
  { id: "runs", label: "Run History", shortLabel: "Runs", icon: History },
  { id: "reports", label: "Quality Reports", shortLabel: "Reports", icon: BarChart3 },
  { id: "exports", label: "Benchmark Exports", shortLabel: "Exports", icon: Download },
];

export const SECONDARY_NAV: Array<NavItemDef & { icon: typeof Settings }> = [
  { id: "settings", label: "Settings", shortLabel: "Settings", icon: Settings },
  { id: "help", label: "Help & Documentation", shortLabel: "Help", icon: BookOpen },
];

export function Sidebar({
  activePage,
  collapsed,
  mobileOpen,
  taskCount,
  runCount,
  onSelectPage,
  onToggleCollapse,
  onCloseMobile,
  onOpenDemo,
}: {
  activePage: PageId;
  collapsed: boolean;
  mobileOpen: boolean;
  taskCount: number;
  runCount: number;
  onSelectPage: (page: PageId) => void;
  onToggleCollapse: () => void;
  onCloseMobile: () => void;
  onOpenDemo: () => void;
}) {
  const renderNavItem = (
    item: NavItemDef & { icon: typeof LayoutDashboard },
    count?: number | string
  ) => {
    const Icon = item.icon;
    const isActive = activePage === item.id;
    return (
      <button
        key={item.id}
        type="button"
        className={`nav-item ${isActive ? "active" : ""}`}
        aria-current={isActive ? "page" : undefined}
        title={collapsed ? item.label : undefined}
        onClick={() => {
          onSelectPage(item.id);
          onCloseMobile();
        }}
      >
        <Icon size={17} style={{ flexShrink: 0 }} aria-hidden="true" />
        {!collapsed && <span className="nav-item-label">{item.label}</span>}
        {!collapsed && count !== undefined && <span className="nav-item-count">{count}</span>}
      </button>
    );
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="backdrop mobile-only"
          style={{ zIndex: 35 }}
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside className="sidebar" aria-label="Primary navigation">
        <div className="sidebar-brand">
          <div className="brand-cluster">
            <div className="brand-logo" aria-hidden="true">
              RS
            </div>
            {!collapsed && (
              <div style={{ minWidth: 0 }}>
                <div className="brand-name">RepoSmith</div>
                <div className="brand-tag">Track 1 Factory</div>
              </div>
            )}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-icon desktop-only"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon mobile-only"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
          >
            <X size={16} />
          </button>
        </div>

        <div className="sidebar-scroll">
          <div>
            {!collapsed && <div className="sidebar-group-label">Workspace</div>}
            <nav className="sidebar-nav">
              {PRIMARY_NAV.map((item) => {
                const count =
                  item.id === "tasks"
                    ? taskCount
                    : item.id === "runs"
                    ? runCount
                    : item.badge;
                return renderNavItem(item, count);
              })}
            </nav>
          </div>

          <div>
            {!collapsed && <div className="sidebar-group-label">System</div>}
            <nav className="sidebar-nav">
              {SECONDARY_NAV.map((item) => renderNavItem(item))}
            </nav>
          </div>
        </div>

        <div className="sidebar-footer">
          <Button
            variant="primary"
            size="sm"
            onClick={() => {
              onOpenDemo();
              onCloseMobile();
            }}
            leftIcon={<Play size={14} />}
            title="Start 8-Step Guided Demo"
            style={{ width: "100%" }}
          >
            {!collapsed && "Guided Demo"}
          </Button>
        </div>
      </aside>
    </>
  );
}
