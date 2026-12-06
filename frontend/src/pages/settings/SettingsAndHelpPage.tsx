import { BookOpen, Moon, ShieldCheck, Sun } from "lucide-react";
import { CodeBlock } from "../../components/code/CodeBlock";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  StatCard,
} from "../../components/ui/Primitives";
import type { OverviewResponse, ThemeMode } from "../../types";

const OPT_IN_HARBOR_CMD = `# Standard Safe Mode (recommended for UI inspection, demo, & exports)
powershell -ExecutionPolicy Bypass -File .\\scripts\\docker-build.ps1
docker compose up -d --no-build --force-recreate

# Opt-In Live Harbor Mode (mounts host /var/run/docker.sock)
docker compose -f docker-compose.yml -f docker-compose.harbor.yml up -d --no-build`;

export function SettingsPage({
  overview,
  theme,
  onToggleTheme,
}: {
  overview: OverviewResponse;
  theme: ThemeMode;
  onToggleTheme: () => void;
}) {
  const { provider_info, docker } = overview;

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Settings &amp; Environment</h1>
          <p className="page-subtitle">
            Manage UI appearance, inspect configured provider capabilities, and configure container
            Harbor boundaries safely.
          </p>
        </div>
      </div>

      <div className="grid-metrics">
        <StatCard
          label="Active Provider"
          value={provider_info.active_provider}
          hint={`Model: ${provider_info.active_model}`}
        />
        <StatCard
          label="Quota Fallback Model"
          value={provider_info.fallback_model || "Disabled"}
          hint="Used transparently if quota limits trigger"
        />
        <StatCard
          label="Container Security Mode"
          value={docker.connected ? "Harbor Opt-In" : "Safe Mode"}
          badge={<Badge tone={docker.connected ? "warn" : "ok"}>{docker.connected ? "Socket Mounted" : "Least Privilege"}</Badge>}
          hint={`Harbor CLI ${docker.harbor_version}`}
        />
      </div>

      <Card>
        <CardHeader
          title="Appearance"
          description="Toggle between high-contrast light mode and dark mode (persisted in your browser)."
        />
        <Button
          variant="secondary"
          onClick={onToggleTheme}
          leftIcon={theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
        >
          Switch to {theme === "light" ? "Dark" : "Light"} Theme (Current: {theme})
        </Button>
      </Card>

      <Card>
        <CardHeader
          title="Provider Key Status (Read-Only)"
          description="API keys are injected exclusively via runtime .env variables and never exposed to the browser or sandbox containers."
        />
        <div className="btn-row">
          {Object.entries(provider_info.configured_keys).map(([prov, isSet]) => (
            <Badge key={prov} tone={isSet ? "ok" : "neutral"} dot>
              {prov}: {isSet ? "Configured" : "Not configured"}
            </Badge>
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader
          icon={<ShieldCheck size={16} style={{ color: "var(--ok)" }} />}
          title="Docker Safe Mode vs Opt-In Sibling Harbor"
          description="Why Harbor execution is disabled by default inside the web container and how to enable it intentionally."
        />
        <div className="stack-md">
          <AlertBanner
            tone="info"
            title={docker.connected ? "Host Docker Socket Enabled" : "Safe Mode Active (Default)"}
            message={docker.isolated_sandbox_policy}
          />
          <CodeBlock code={OPT_IN_HARBOR_CMD} title="OneDrive-Safe Docker Commands" language="bash" />
        </div>
      </Card>
    </div>
  );
}

export function HelpDocsPage() {
  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Help &amp; Documentation</h1>
          <p className="page-subtitle">
            Quick reference for reviewers, hackathon judges, and engineers exploring RepoSmith.
          </p>
        </div>
      </div>

      <div className="grid-2">
        <Card>
          <CardHeader
            icon={<BookOpen size={16} style={{ color: "var(--accent)" }} />}
            title="What RepoSmith Produces"
          />
          <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
            Every generated task package follows Harbor 0.25.0 layout with an agent-only{" "}
            <code>instruction.md</code>, an isolated reference patch (<code>solution.patch</code>),
            behavioral feature tests (<code>fail_to_pass.json</code>), regression guarantees (
            <code>pass_to_pass.json</code>), and a pinned Dockerfile.
          </p>
        </Card>

        <Card>
          <CardHeader title="How Grading Works (NOP vs Oracle)" />
          <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
            <strong>NOP (0.0 reward):</strong> runs tests on the unmodified pinned repository—new
            feature tests must fail while all upstream regressions pass.{" "}
            <strong>Oracle (1.0 reward):</strong> applies the reference patch—both feature tests
            and regression tests must pass inside a <code>--network=none</code> container.
          </p>
        </Card>

        <Card>
          <CardHeader title="Why AST Mutation Repair Matters" />
          <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
            Tests that pass on a valid solution can still miss edge cases. RepoSmith mutates its own
            solution AST (boundary checks, branch conditions, return payloads, missing logic) to
            score test strength, then repairs weak test suites automatically while holding the
            reference patch hidden.
          </p>
        </Card>

        <Card>
          <CardHeader title="Keyboard &amp; Navigation Tips" />
          <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
            Use <code>Tab</code> / <code>Shift+Tab</code> to traverse controls, <code>Escape</code>{" "}
            to dismiss drawers/modals/demos, and use the collapsible left sidebar or deep URLs (e.g.{" "}
            <code>#proof-lab</code>, <code>#tasks/click-exception-structured-payload</code>) to jump
            directly between sections.
          </p>
        </Card>
      </div>
    </div>
  );
}
