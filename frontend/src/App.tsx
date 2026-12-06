import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Play } from "lucide-react";
import { ErrorBoundary } from "./components/feedback/ErrorBoundary";
import { ToastProvider } from "./components/feedback/ToastContext";
import { GuidedDemoModal } from "./components/layout/GuidedDemoModal";
import { PRIMARY_NAV, SECONDARY_NAV, Sidebar } from "./components/layout/Sidebar";
import { TopHeader } from "./components/layout/TopHeader";
import { AlertBanner, Button, Card, Skeleton } from "./components/ui/Primitives";
import { useTheme } from "./hooks/useTheme";
import { OverviewPage } from "./pages/overview/OverviewPage";
import { fetchOverview } from "./services/api";
import type { OverviewResponse, PageId, RunStatusView } from "./types";
import { formatFriendlyError } from "./utils/format";

const FactoryPage = lazy(() =>
  import("./pages/factory/FactoryPage").then((m) => ({ default: m.FactoryPage }))
);
const ProofLabPage = lazy(() =>
  import("./pages/proof-lab/ProofLabPage").then((m) => ({ default: m.ProofLabPage }))
);
const TaskExplorerPage = lazy(() =>
  import("./pages/tasks/TaskExplorerPage").then((m) => ({ default: m.TaskExplorerPage }))
);
const RepoIntelPage = lazy(() =>
  import("./pages/repository/RepoIntelPage").then((m) => ({ default: m.RepoIntelPage }))
);
const RunsPage = lazy(() =>
  import("./pages/runs/RunsPage").then((m) => ({ default: m.RunsPage }))
);
const ReportsPage = lazy(() =>
  import("./pages/reports/ReportsPage").then((m) => ({ default: m.ReportsPage }))
);
const ExportsPage = lazy(() =>
  import("./pages/exports/ExportsPage").then((m) => ({ default: m.ExportsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/settings/SettingsAndHelpPage").then((m) => ({ default: m.SettingsPage }))
);
const HelpDocsPage = lazy(() =>
  import("./pages/settings/SettingsAndHelpPage").then((m) => ({ default: m.HelpDocsPage }))
);

const ALL_PAGE_IDS = new Set<PageId>([...PRIMARY_NAV, ...SECONDARY_NAV].map((i) => i.id));

function parseHashRoute(): { page: PageId; param?: string } {
  const raw = window.location.hash.replace(/^#/, "").trim();
  if (!raw) return { page: "overview" };
  const [seg, ...rest] = raw.split("/");
  const page = ALL_PAGE_IDS.has(seg as PageId) ? (seg as PageId) : "overview";
  const param = rest.join("/") || undefined;
  return { page, param };
}

function PageLoaderFallback() {
  return (
    <Card>
      <div className="stack-md">
        <Skeleton height={28} width="35%" />
        <div className="grid-metrics">
          <Skeleton height={92} />
          <Skeleton height={92} />
          <Skeleton height={92} />
        </div>
        <Skeleton height={240} />
      </div>
    </Card>
  );
}

function AppContent() {
  const initialRoute = parseHashRoute();
  const [page, setPage] = useState<PageId>(initialRoute.page);
  const [selectedSlug, setSelectedSlug] = useState<string>(
    initialRoute.page === "tasks" && initialRoute.param ? initialRoute.param : ""
  );
  const [selectedRunId, setSelectedRunId] = useState<string>(
    initialRoute.page === "runs" && initialRoute.param ? initialRoute.param : ""
  );
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [activeRun, setActiveRun] = useState<RunStatusView | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [demoOpen, setDemoOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const { theme, toggleTheme } = useTheme();

  const navigate = useCallback((nextPage: PageId, param?: string) => {
    setPage(nextPage);
    const hash = param ? `#${nextPage}/${encodeURIComponent(param)}` : `#${nextPage}`;
    if (window.location.hash !== hash) {
      window.history.pushState(null, "", hash);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  useEffect(() => {
    const onHash = () => {
      const parsed = parseHashRoute();
      setPage(parsed.page);
      if (parsed.page === "tasks" && parsed.param) {
        setSelectedSlug(decodeURIComponent(parsed.param));
      } else if (parsed.page === "runs" && parsed.param) {
        setSelectedRunId(decodeURIComponent(parsed.param));
      }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchOverview();
      setOverview(data);
      setErr(null);
      setSelectedSlug((prev) => prev || data.tasks[0]?.slug || "");
      setActiveRun((prev) => prev ?? data.recent_runs[0] ?? null);
    } catch (e) {
      setErr(formatFriendlyError(e instanceof Error ? e.message : String(e)));
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const shellClass = [
    "app-shell",
    sidebarCollapsed ? "sidebar-collapsed" : "",
    mobileMenuOpen ? "mobile-nav-open" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={shellClass}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <Sidebar
        activePage={page}
        collapsed={sidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        taskCount={overview?.tasks.length ?? 0}
        runCount={overview?.recent_runs.length ?? 0}
        onSelectPage={(p) => navigate(p)}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onOpenDemo={() => setDemoOpen(true)}
      />

      <div className="main-column">
        <TopHeader
          activePage={page}
          selectedSlug={selectedSlug}
          overview={overview}
          theme={theme}
          onToggleTheme={toggleTheme}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onNavigate={(p) => navigate(p)}
          pageAction={
            page !== "overview" ? (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setDemoOpen(true)}
                leftIcon={<Play size={13} />}
                className="desktop-only"
              >
                Guided Demo
              </Button>
            ) : undefined
          }
        />

        <main id="main-content" className="page-viewport">
          {err && (
            <div style={{ marginBottom: 16 }}>
              <AlertBanner
                tone="bad"
                title="Connection Issue"
                message={err}
                action={
                  <Button size="sm" onClick={() => void loadOverview()}>
                    Retry
                  </Button>
                }
              />
            </div>
          )}

          {!overview ? (
            <PageLoaderFallback />
          ) : (
            <ErrorBoundary onReset={() => navigate("overview")}>
              <Suspense fallback={<PageLoaderFallback />}>
              {page === "overview" && (
                <OverviewPage
                  overview={overview}
                  onNavigate={(p) => navigate(p)}
                  onSelectTask={(slug) => {
                    setSelectedSlug(slug);
                    navigate("tasks", slug);
                  }}
                  onInspectRun={(runId) => {
                    setSelectedRunId(runId);
                    navigate("runs", runId);
                  }}
                  onOpenDemo={() => setDemoOpen(true)}
                />
              )}

              {page === "factory" && (
                <FactoryPage
                  overview={overview}
                  activeRun={activeRun}
                  onRunSelected={setActiveRun}
                  onRefreshOverview={() => void loadOverview()}
                  onOpenDemo={() => setDemoOpen(true)}
                />
              )}

              {page === "proof-lab" && (
                <ProofLabPage
                  overview={overview}
                  onSelectTask={(slug) => {
                    setSelectedSlug(slug);
                    navigate("tasks", slug);
                  }}
                  onNavigate={(p) => navigate(p)}
                />
              )}

              {page === "tasks" && (
                <TaskExplorerPage
                  tasks={overview.tasks}
                  selectedSlug={selectedSlug}
                  onSelectSlug={(slug) => {
                    setSelectedSlug(slug);
                    navigate("tasks", slug);
                  }}
                />
              )}

              {page === "repository" && (
                <RepoIntelPage
                  overview={overview}
                  onSelectTask={(slug) => {
                    setSelectedSlug(slug);
                    navigate("tasks", slug);
                  }}
                  onNavigate={(p) => navigate(p)}
                />
              )}

              {page === "runs" && (
                <RunsPage
                  overview={overview}
                  initialRunId={selectedRunId}
                  onOpenInFactory={(run) => setActiveRun(run)}
                  onNavigate={(p) => navigate(p)}
                />
              )}

              {page === "reports" && <ReportsPage overview={overview} />}

              {page === "exports" && <ExportsPage overview={overview} />}

              {page === "settings" && (
                <SettingsPage overview={overview} theme={theme} onToggleTheme={toggleTheme} />
              )}

              {page === "help" && <HelpDocsPage />}
              </Suspense>
            </ErrorBoundary>
          )}
        </main>
      </div>

      <ErrorBoundary onReset={() => setDemoOpen(false)}>
        <GuidedDemoModal
          open={demoOpen}
          onClose={() => setDemoOpen(false)}
          overview={overview}
          onNavigate={(p) => navigate(p)}
        />
      </ErrorBoundary>
    </div>
  );
}

export function App() {
  return (
    <ToastProvider>
      <AppContent />
    </ToastProvider>
  );
}
