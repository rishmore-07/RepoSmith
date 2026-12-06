import { useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
  Sparkles,
} from "lucide-react";
import { startDemoRun } from "../../services/api";
import type { OverviewResponse, PageId } from "../../types";
import { formatOptionalPercent, formatReward } from "../../utils/format";
import { CodeDiffViewer } from "../code/CodeDiffViewer";
import { Modal } from "../feedback/Overlay";
import { AlertBanner, Badge, Button } from "../ui/Primitives";

interface DemoStep {
  title: string;
  stageLabel: string;
  summary: string;
  detail: string;
  highlightMetric: string;
}

const DEMO_STEPS: DemoStep[] = [
  {
    title: "1. Repository Analysis",
    stageLabel: "Stage 1 · Deterministic AST & Test Mapping",
    summary:
      "RepoSmith checks out an immutable upstream commit (Click 8.5.1 @ cf19179) and builds an AST knowledge graph of modules, public APIs, and existing tests.",
    detail:
      "Analyzes 17 Click source modules, 113 public symbols, and 43 upstream test files without touching the pristine base commit.",
    highlightMetric: "pallets/click @ cf19179 • 100% baseline passing",
  },
  {
    title: "2. Feature Generation",
    stageLabel: "Stage 2 · Novelty-Checked Proposals",
    summary:
      "Feature proposals target uncovered components and pass upstream novelty checks so RepoSmith never duplicates existing functionality.",
    detail:
      "Across 5 benchmark tasks, max pairwise spec similarity (Jaccard) stayed at 0.156 across exceptions, core, types, and shell completion.",
    highlightMetric: "5 distinct tasks • 0 overlapping patches",
  },
  {
    title: "3. Reference Solution Creation",
    stageLabel: "Stage 3 · Symbol-Aware Isolated Patch",
    summary:
      "A Solution Engineer implements the specification in an isolated worktree without ever seeing hidden evaluation tests.",
    detail:
      "For structured exceptions, ClickException.to_dict and subclasses received clean JSON serialization (+24 lines in src/click/exceptions.py).",
    highlightMetric: "+24 / -0 lines • syntax & git apply checked",
  },
  {
    title: "4. Independent Test Generation",
    stageLabel: "Stage 4 · Leakage-Free Behavioral Tests",
    summary:
      "An independent Test Engineer writes behavioral tests solely from instruction.md, then differential validation checks NOP fails and Oracle passes.",
    detail:
      "All 4 initial feature tests fail on the unpatched repository (NOP) and pass on the patched solution (Oracle) plus 556 CTRF regression entries.",
    highlightMetric: "NOP: 0/4 • Oracle: 4/4 • Regression: 556/556",
  },
  {
    title: "5. Weak Test Discovery (69.57%)",
    stageLabel: "Stage 5 · Adversarial AST Mutation Testing",
    summary:
      "Differential pass is not enough! RepoSmith injects 23 deterministic faults (mutants) into the solution to check whether the tests actually catch broken code.",
    detail:
      "16 mutants were killed immediately, but 7 survived — exposing untested edge cases like missing command_path when ctx is None and tuple param_hint fallback.",
    highlightMetric: "Before Repair: 16/23 killed • 7 survived (69.57%)",
  },
  {
    title: "6. Autonomous Test Repair (100%)",
    stageLabel: "Stage 6 · Bounded AI Repair Loop (Centerpiece)",
    summary:
      "Without exposing mutant source code, the AI Test Repair Agent closes those 7 behavioral gaps. Two invalid drafts are rejected by the Oracle gate; Iteration 3 passes.",
    detail:
      "Re-running AST mutation proves every surviving mutant is now caught: 23/23 killed (0 survived) in 3 bounded iterations (13,241 total tokens).",
    highlightMetric: "69.57% → 100.00% (23/23 killed, 0 survived)",
  },
  {
    title: "7. Harbor 0.25.0 Container Verification",
    stageLabel: "Stage 7 · Network-Isolated Docker Proof",
    summary:
      "Both the original repository (NOP) and patched solution (Oracle) run inside real --network=none Harbor Linux containers with exact reward grading.",
    detail:
      "Every task in the 5-task suite recorded Harbor reward 0.0 on NOP and 1.0 on Oracle with 0 lint findings and 0 security issues.",
    highlightMetric: "5/5 Harbor Verified • NOP [0.0] • Oracle [1.0]",
  },
  {
    title: "8. Reproducible Benchmark Export",
    stageLabel: "Stage 8 · Provenance & Portable Archive",
    summary:
      "Verified tasks, evidence logs, SHA-256 checksums, and replay guides are packaged into a portable Track 1 archive ready for clean-machine judging.",
    detail:
      "Bundle outputs/reposmith-track1-benchmark.zip (61.5 KB) verified end-to-end in 639.95s across all 5 exported copies.",
    highlightMetric: "Archive Verified • SHA-256 Tracked • 5/5 Accepted",
  },
];

export function GuidedDemoModal({
  open,
  onClose,
  overview,
  onNavigate,
}: {
  open: boolean;
  onClose: () => void;
  overview: OverviewResponse | null;
  onNavigate: (page: PageId) => void;
}) {
  const [stepIdx, setStepIdx] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!open) return;
    // Trigger backend deterministic demo buffer silently so live telemetry view stays synchronized
    void startDemoRun().catch(() => undefined);
  }, [open]);

  useEffect(() => {
    if (!open || !playing) return;
    const timer = window.setInterval(() => {
      setStepIdx((prev) => {
        if (prev >= DEMO_STEPS.length - 1) {
          setPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 3600);
    return () => window.clearInterval(timer);
  }, [open, playing]);

  const step = DEMO_STEPS[stepIdx];
  const showcase = overview?.mutation_showcase;
  const showAfter = stepIdx >= 5;

  const mutants = showcase
    ? showAfter
      ? showcase.after_mutants
      : showcase.before_mutants
    : [];

  return (
    <Modal
      open={open}
      onClose={() => {
        setPlaying(false);
        onClose();
      }}
      size="xl"
      title={
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <Sparkles size={17} style={{ color: "var(--accent)" }} />
          <span>RepoSmith Interactive Walkthrough</span>
          <Badge tone="warn">HISTORICAL EVIDENCE PLAYBACK (0 LLM Quota)</Badge>
        </div>
      }
      subtitle="Step-by-step tour of real Phase 3.1 & Phase 4 benchmark evidence from Click 8.5.1"
      footer={
        <>
          <div className="btn-row">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setPlaying(false);
                setStepIdx(0);
              }}
              leftIcon={<RotateCcw size={14} />}
            >
              Restart
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setPlaying(false);
                setStepIdx(DEMO_STEPS.length - 1);
              }}
              leftIcon={<SkipForward size={14} />}
            >
              Skip to Final
            </Button>
          </div>
          <div className="btn-row">
            <Button
              size="sm"
              disabled={stepIdx === 0}
              onClick={() => {
                setPlaying(false);
                setStepIdx((i) => Math.max(0, i - 1));
              }}
              leftIcon={<ChevronLeft size={14} />}
            >
              Previous
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() => setPlaying((p) => !p)}
              leftIcon={playing ? <Pause size={14} /> : <Play size={14} />}
            >
              {playing ? "Pause" : "Play Auto"}
            </Button>
            <Button
              size="sm"
              disabled={stepIdx === DEMO_STEPS.length - 1}
              onClick={() => {
                setPlaying(false);
                setStepIdx((i) => Math.min(DEMO_STEPS.length - 1, i + 1));
              }}
            >
              Next <ChevronRight size={14} />
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setPlaying(false);
                onClose();
              }}
            >
              Exit Demo
            </Button>
          </div>
        </>
      }
    >
      <div className="stack-md">
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(8, minmax(0, 1fr))",
            gap: 6,
          }}
          role="tablist"
          aria-label="Demo steps"
        >
          {DEMO_STEPS.map((s, idx) => (
            <button
              key={s.title}
              type="button"
              onClick={() => {
                setPlaying(false);
                setStepIdx(idx);
              }}
              style={{
                padding: "7px 8px",
                borderRadius: 6,
                border: `1px solid ${
                  idx === stepIdx
                    ? "var(--accent)"
                    : idx < stepIdx
                    ? "var(--ok-border)"
                    : "var(--border)"
                }`,
                background:
                  idx === stepIdx
                    ? "var(--bg-active)"
                    : idx < stepIdx
                    ? "var(--ok-soft)"
                    : "var(--bg-subtle)",
                color: "var(--text-primary)",
                fontSize: 11.5,
                fontWeight: idx === stepIdx ? 700 : 500,
                cursor: "pointer",
                textAlign: "left",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
              title={s.title}
            >
              {idx + 1}. {s.title.replace(/^\d+\.\s*/, "")}
            </button>
          ))}
        </div>

        <AlertBanner
          tone={stepIdx === 4 ? "warn" : stepIdx >= 5 ? "ok" : "info"}
          title={`${step.stageLabel} — ${step.title}`}
          message={
            <div className="stack-sm">
              <div>{step.summary}</div>
              <div style={{ fontSize: 12, opacity: 0.9 }}>{step.detail}</div>
            </div>
          }
          action={<Badge tone={stepIdx === 4 ? "warn" : "ok"}>{step.highlightMetric}</Badge>}
        />

        {showcase && (stepIdx === 4 || stepIdx === 5) && (
          <div className="card card-compact">
            <div className="card-header">
              <div>
                <h4 className="card-title">
                  {showAfter
                    ? "After Repair: 23 / 23 Mutants Killed (100.00%)"
                    : "Before Repair: 16 Killed · 7 Survived (69.57%)"}
                </h4>
                <p className="card-desc">
                  Each cell represents an AST mutation injected into{" "}
                  <code>src/click/exceptions.py</code>.
                </p>
              </div>
              <Badge tone={showAfter ? "ok" : "warn"}>
                {showAfter ? "0 survived" : "7 survived — gaps detected"}
              </Badge>
            </div>
            <div className="mutant-matrix">
              {mutants.map((m) => (
                <div
                  key={`${showAfter ? "a" : "b"}-${m.mutant_id}`}
                  className={`mutant-cell ${m.status === "killed" ? "killed" : "survived"}`}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11 }}>
                    <span className="mono" style={{ fontWeight: 600 }}>
                      {m.mutant_id}
                    </span>
                    <span
                      style={{
                        fontWeight: 700,
                        color: m.status === "killed" ? "var(--ok-ink)" : "var(--warn-ink)",
                      }}
                    >
                      {m.status === "killed" ? "KILLED" : "SURVIVED"}
                    </span>
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 10.5,
                      color: "var(--text-secondary)",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    :{m.line_number} {m.category}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {showcase && stepIdx === 5 && showcase.test_improvement_patch && (
          <CodeDiffViewer
            patch={showcase.test_improvement_patch}
            title="Iteration 3 Accepted Test Repair Patch"
            maxHeight={260}
          />
        )}

        {(stepIdx === 6 || stepIdx === 7) && overview && (
          <div className="card card-compact">
            <div className="card-header">
              <h4 className="card-title">Verified Five-Task Benchmark Suite</h4>
              <div className="btn-row">
                <Button
                  size="sm"
                  onClick={() => {
                    onClose();
                    onNavigate("proof-lab");
                  }}
                >
                  Open Proof Lab
                </Button>
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    onClose();
                    onNavigate("exports");
                  }}
                >
                  Go to Exports
                </Button>
              </div>
            </div>
            <div className="table-container">
              <table className="table">
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Module</th>
                    <th>Harbor NOP / Oracle</th>
                    <th>Mutation Before → After</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.tasks.map((t) => (
                    <tr key={t.slug}>
                      <td className="mono">{t.slug}</td>
                      <td className="mono">{t.component}</td>
                      <td className="mono">
                        NOP {formatReward(t.harbor_nop_rewards[0])} / Oracle{" "}
                        {formatReward(t.harbor_oracle_rewards[0])}
                      </td>
                      <td className="mono">
                        {formatOptionalPercent(t.mutation_before, 1)} →{" "}
                        <strong style={{ color: "var(--ok-ink)" }}>
                          {formatOptionalPercent(t.mutation_after, 1)}
                        </strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
