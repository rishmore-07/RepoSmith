import { useState, type ReactNode } from "react";
import { Maximize2 } from "lucide-react";
import { Modal } from "../feedback/Overlay";
import { Button, CopyButton } from "../ui/Primitives";

const PY_KEYWORDS = new Set([
  "def",
  "class",
  "return",
  "if",
  "elif",
  "else",
  "for",
  "while",
  "import",
  "from",
  "as",
  "with",
  "try",
  "except",
  "raise",
  "assert",
  "True",
  "False",
  "None",
  "and",
  "or",
  "not",
  "in",
  "is",
  "yield",
  "pass",
]);

function highlightLine(line: string, language: string): ReactNode {
  const trimmed = line.trimStart();
  if (trimmed.startsWith("#")) {
    return <span style={{ color: "#94a3b8" }}>{line}</span>;
  }
  if (language !== "python") {
    return line;
  }
  const parts = line.split(/(\b[A-Za-z_][A-Za-z0-9_]*\b|"[^"]*"|'[^']*')/g);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (
      (part.startsWith('"') && part.endsWith('"')) ||
      (part.startsWith("'") && part.endsWith("'"))
    ) {
      return (
        <span key={idx} style={{ color: "#86efac" }}>
          {part}
        </span>
      );
    }
    if (PY_KEYWORDS.has(part)) {
      return (
        <span key={idx} style={{ color: "#93c5fd", fontWeight: 600 }}>
          {part}
        </span>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function CodeBlock({
  code,
  title = "Code",
  language = "python",
  maxHeight = 460,
}: {
  code: string;
  title?: string;
  language?: string;
  maxHeight?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const lines = code.split("\n");

  const renderLines = (heightCap?: number) => (
    <div
      className="code-scroller"
      style={heightCap ? { maxHeight: `${heightCap}px` } : { maxHeight: "75vh" }}
    >
      {lines.map((line, i) => (
        <div key={i} className="code-line">
          <span className="code-ln">{i + 1}</span>
          <span className="code-txt">{highlightLine(line, language)}</span>
        </div>
      ))}
    </div>
  );

  return (
    <>
      <div className="code-surface">
        <div className="code-toolbar">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span className="mono" style={{ fontWeight: 600 }}>
              {title}
            </span>
            <span style={{ color: "#94a3b8" }}>{lines.length} lines</span>
          </div>
          <div className="btn-row">
            <CopyButton value={code} />
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setExpanded(true)}
              leftIcon={<Maximize2 size={13} />}
              aria-label={`Expand ${title}`}
              style={{ color: "#cbd5e1" }}
            >
              Expand
            </Button>
          </div>
        </div>
        {renderLines(maxHeight)}
      </div>

      <Modal open={expanded} onClose={() => setExpanded(false)} title={title} size="xl">
        <div className="code-surface">
          <div className="code-toolbar">
            <span>{lines.length} lines</span>
            <CopyButton value={code} />
          </div>
          {renderLines()}
        </div>
      </Modal>
    </>
  );
}
