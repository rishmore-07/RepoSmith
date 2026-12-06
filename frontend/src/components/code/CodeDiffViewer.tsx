import { useMemo, useRef, useState } from "react";
import { Maximize2 } from "lucide-react";
import { Modal } from "../feedback/Overlay";
import { Button, CopyButton, Tabs } from "../ui/Primitives";

interface DiffRow {
  kind: "meta" | "hunk" | "add" | "del" | "ctx";
  oldLine: number | null;
  newLine: number | null;
  text: string;
}

interface SplitRow {
  leftNum: number | null;
  leftText: string;
  leftKind: "del" | "ctx" | "empty";
  rightNum: number | null;
  rightText: string;
  rightKind: "add" | "ctx" | "empty";
}

function parseUnifiedDiff(patch: string): {
  rows: DiffRow[];
  split: SplitRow[];
  added: number;
  removed: number;
} {
  const lines = patch.split("\n");
  const rows: DiffRow[] = [];
  let oldLn = 0;
  let newLn = 0;
  let added = 0;
  let removed = 0;

  for (const raw of lines) {
    if (
      raw.startsWith("diff --git") ||
      raw.startsWith("index ") ||
      raw.startsWith("--- ") ||
      raw.startsWith("+++ ")
    ) {
      rows.push({ kind: "meta", oldLine: null, newLine: null, text: raw });
    } else if (raw.startsWith("@@")) {
      const m = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@/.exec(raw);
      oldLn = m ? Number(m[1]) : 1;
      newLn = m ? Number(m[2]) : 1;
      rows.push({ kind: "hunk", oldLine: null, newLine: null, text: raw });
    } else if (raw.startsWith("+")) {
      added += 1;
      rows.push({ kind: "add", oldLine: null, newLine: newLn, text: raw.slice(1) });
      newLn += 1;
    } else if (raw.startsWith("-")) {
      removed += 1;
      rows.push({ kind: "del", oldLine: oldLn, newLine: null, text: raw.slice(1) });
      oldLn += 1;
    } else {
      const clean = raw.startsWith(" ") ? raw.slice(1) : raw;
      rows.push({ kind: "ctx", oldLine: oldLn || null, newLine: newLn || null, text: clean });
      if (oldLn) oldLn += 1;
      if (newLn) newLn += 1;
    }
  }

  // Pair contiguous del/add blocks for split side-by-side comparison
  const split: SplitRow[] = [];
  let i = 0;
  while (i < rows.length) {
    const r = rows[i];
    if (r.kind === "meta" || r.kind === "hunk") {
      split.push({
        leftNum: null,
        leftText: r.text,
        leftKind: "ctx",
        rightNum: null,
        rightText: r.text,
        rightKind: "ctx",
      });
      i += 1;
    } else if (r.kind === "ctx") {
      split.push({
        leftNum: r.oldLine,
        leftText: r.text,
        leftKind: "ctx",
        rightNum: r.newLine,
        rightText: r.text,
        rightKind: "ctx",
      });
      i += 1;
    } else {
      const dels: DiffRow[] = [];
      const adds: DiffRow[] = [];
      while (i < rows.length && rows[i].kind === "del") {
        dels.push(rows[i]);
        i += 1;
      }
      while (i < rows.length && rows[i].kind === "add") {
        adds.push(rows[i]);
        i += 1;
      }
      const pairCount = Math.max(dels.length, adds.length);
      for (let k = 0; k < pairCount; k += 1) {
        const d = dels[k];
        const a = adds[k];
        split.push({
          leftNum: d?.oldLine ?? null,
          leftText: d?.text ?? "",
          leftKind: d ? "del" : "empty",
          rightNum: a?.newLine ?? null,
          rightText: a?.text ?? "",
          rightKind: a ? "add" : "empty",
        });
      }
    }
  }

  return { rows, split, added, removed };
}

export function CodeDiffViewer({
  patch,
  title = "Diff",
  maxHeight = 460,
}: {
  patch: string;
  title?: string;
  maxHeight?: number;
}) {
  const [mode, setMode] = useState<"unified" | "split">("unified");
  const [expanded, setExpanded] = useState(false);
  const splitScrollRef = useRef<HTMLDivElement | null>(null);

  const parsed = useMemo(() => parseUnifiedDiff(patch || ""), [patch]);

  const renderContent = (capHeight?: number) => (
    <div
      ref={splitScrollRef}
      className="diff-scroll"
      style={capHeight ? { maxHeight: `${capHeight}px` } : { maxHeight: "75vh" }}
    >
      {mode === "unified" ? (
        parsed.rows.map((row, idx) => (
          <div key={idx} className={`diff-row ${row.kind}`}>
            <span className="diff-ln">{row.oldLine ?? ""}</span>
            <span className="diff-ln">{row.newLine ?? ""}</span>
            <span className="diff-sig">
              {row.kind === "add" ? "+" : row.kind === "del" ? "-" : " "}
            </span>
            <span className="diff-code">{row.text}</span>
          </div>
        ))
      ) : (
        parsed.split.map((row, idx) => (
          <div key={idx} className="diff-row-split">
            <span className={`diff-ln ${row.leftKind === "del" ? "diff-cell-del" : ""}`}>
              {row.leftNum ?? ""}
            </span>
            <span className={`diff-code ${row.leftKind === "del" ? "diff-cell-del" : ""}`}>
              {row.leftText}
            </span>
            <span className={`diff-ln ${row.rightKind === "add" ? "diff-cell-add" : ""}`}>
              {row.rightNum ?? ""}
            </span>
            <span className={`diff-code ${row.rightKind === "add" ? "diff-cell-add" : ""}`}>
              {row.rightText}
            </span>
          </div>
        ))
      )}
    </div>
  );

  return (
    <>
      <div className="diff-surface">
        <div className="diff-toolbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className="mono" style={{ fontWeight: 600 }}>
              {title}
            </span>
            <span className="mono" style={{ color: "var(--ok-ink)", fontWeight: 600 }}>
              +{parsed.added}
            </span>
            <span className="mono" style={{ color: "var(--bad-ink)", fontWeight: 600 }}>
              -{parsed.removed}
            </span>
          </div>
          <div className="btn-row">
            <Tabs
              variant="segmented"
              active={mode}
              onChange={setMode}
              items={[
                { id: "unified", label: "Unified" },
                { id: "split", label: "Split" },
              ]}
            />
            <CopyButton value={patch} />
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setExpanded(true)}
              leftIcon={<Maximize2 size={13} />}
              aria-label={`Fullscreen ${title}`}
            >
              Expand
            </Button>
          </div>
        </div>
        {renderContent(maxHeight)}
      </div>

      <Modal
        open={expanded}
        onClose={() => setExpanded(false)}
        title={title}
        subtitle={`+${parsed.added} added, -${parsed.removed} removed`}
        size="xl"
      >
        <div className="diff-surface">
          <div className="diff-toolbar">
            <Tabs
              variant="segmented"
              active={mode}
              onChange={setMode}
              items={[
                { id: "unified", label: "Unified" },
                { id: "split", label: "Split" },
              ]}
            />
            <CopyButton value={patch} />
          </div>
          {renderContent()}
        </div>
      </Modal>
    </>
  );
}
