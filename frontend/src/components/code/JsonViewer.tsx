import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { CopyButton, Tabs } from "../ui/Primitives";
import { CodeBlock } from "./CodeBlock";

function JsonNode({
  name,
  value,
  depth = 0,
}: {
  name?: string;
  value: unknown;
  depth?: number;
}) {
  const [open, setOpen] = useState(depth < 2);

  if (value === null || typeof value !== "object") {
    const color =
      typeof value === "string"
        ? "var(--ok-ink)"
        : typeof value === "number"
        ? "var(--accent)"
        : typeof value === "boolean"
        ? "var(--warn-ink)"
        : "var(--text-muted)";
    return (
      <div className="mono" style={{ paddingLeft: depth * 14, fontSize: 12, lineHeight: 1.6 }}>
        {name !== undefined && <span style={{ color: "var(--text-secondary)" }}>{name}: </span>}
        <span style={{ color }}>{JSON.stringify(value)}</span>
      </div>
    );
  }

  const isArr = Array.isArray(value);
  const entries = isArr
    ? value.map((v, idx) => [String(idx), v] as const)
    : Object.entries(value as Record<string, unknown>);

  return (
    <div style={{ paddingLeft: depth * 12 }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          border: "none",
          background: "transparent",
          cursor: "pointer",
          display: "inline-flex",
          alignItems: "center",
          gap: 4,
          color: "var(--text-primary)",
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          padding: "2px 0",
        }}
      >
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        {name !== undefined && <span style={{ fontWeight: 600 }}>{name}: </span>}
        <span style={{ color: "var(--text-muted)" }}>
          {isArr ? `Array(${entries.length})` : `Object(${entries.length})`}
        </span>
      </button>
      {open && (
        <div style={{ borderLeft: "1px dashed var(--border)", marginLeft: 6, paddingLeft: 6 }}>
          {entries.map(([k, v]) => (
            <JsonNode key={k} name={k} value={v} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

export function JsonViewer({
  data,
  title = "evidence.json",
}: {
  data: unknown;
  title?: string;
}) {
  const [mode, setMode] = useState<"tree" | "raw">("tree");
  const serialized = JSON.stringify(data, null, 2);

  return (
    <div className="stack-sm">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <Tabs
          variant="segmented"
          active={mode}
          onChange={setMode}
          items={[
            { id: "tree", label: "Interactive Tree" },
            { id: "raw", label: "Formatted JSON" },
          ]}
        />
        <CopyButton value={serialized} label="Copy JSON" />
      </div>
      {mode === "tree" ? (
        <div
          className="card card-compact"
          style={{ maxHeight: 460, overflow: "auto", background: "var(--bg-subtle)" }}
        >
          <JsonNode value={data} />
        </div>
      ) : (
        <CodeBlock code={serialized} title={title} language="json" maxHeight={460} />
      )}
    </div>
  );
}
