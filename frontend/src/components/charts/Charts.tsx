import { useState } from "react";

export interface ComparisonBarItem {
  id: string;
  label: string;
  sublabel?: string;
  primary: number;
  secondary?: number;
  unit?: string;
}

export function BarComparisonChart({
  items,
  primaryLabel,
  secondaryLabel,
  maxValue = 100,
  unit = "%",
}: {
  items: ComparisonBarItem[];
  primaryLabel: string;
  secondaryLabel?: string;
  maxValue?: number;
  unit?: string;
}) {
  const safeMax = maxValue > 0 ? maxValue : 100;
  return (
    <div className="stack-sm" role="region" aria-label={`${primaryLabel} chart`}>
      <div style={{ display: "flex", gap: 16, fontSize: 12, color: "var(--text-secondary)" }}>
        {secondaryLabel && (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: 3,
                background: "var(--warn)",
                display: "inline-block",
              }}
            />
            {secondaryLabel}
          </span>
        )}
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: 3,
              background: "var(--ok)",
              display: "inline-block",
            }}
          />
          {primaryLabel}
        </span>
      </div>

      <div className="stack-sm">
        {items.map((item) => {
          const pctPrimary = Math.min(100, Math.max(0, (item.primary / safeMax) * 100));
          const pctSecondary =
            item.secondary !== undefined
              ? Math.min(100, Math.max(0, (item.secondary / safeMax) * 100))
              : null;
          return (
            <div key={item.id} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 8,
                  fontSize: 12.5,
                }}
              >
                <span style={{ fontWeight: 500, color: "var(--text-primary)" }}>
                  {item.label}
                  {item.sublabel && (
                    <span className="mono" style={{ color: "var(--text-muted)", marginLeft: 6 }}>
                      {item.sublabel}
                    </span>
                  )}
                </span>
                <span className="mono tabular" style={{ color: "var(--text-secondary)" }}>
                  {item.secondary !== undefined &&
                    `${item.secondary.toFixed(unit === "%" ? 1 : 0)}${unit} → `}
                  <strong style={{ color: "var(--text-primary)" }}>
                    {item.primary.toFixed(unit === "%" ? 1 : 0)}
                    {unit}
                  </strong>
                </span>
              </div>
              {pctSecondary !== null && (
                <div className="progress-track" style={{ height: 6 }}>
                  <div
                    className="progress-fill progress-fill-warn"
                    style={{ width: `${pctSecondary}%` }}
                  />
                </div>
              )}
              <div className="progress-track" style={{ height: 8 }}>
                <div
                  className="progress-fill progress-fill-ok"
                  style={{ width: `${pctPrimary}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export interface MutantCountBar {
  id: string;
  label: string;
  killed: number;
  survived: number;
}

export function MutantCountChart({ items }: { items: MutantCountBar[] }) {
  const maxTotal = Math.max(1, ...items.map((i) => i.killed + i.survived));
  return (
    <div className="stack-sm" role="region" aria-label="Mutants killed vs survived chart">
      <div style={{ display: "flex", gap: 16, fontSize: 12, color: "var(--text-secondary)" }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: 3,
              background: "var(--ok)",
              display: "inline-block",
            }}
          />
          Killed by tests
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: 3,
              background: "var(--warn)",
              display: "inline-block",
            }}
          />
          Survived
        </span>
      </div>
      {items.map((item) => {
        const total = item.killed + item.survived;
        const killedPct = (item.killed / maxTotal) * 100;
        const survivedPct = (item.survived / maxTotal) * 100;
        return (
          <div key={item.id} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
              <span style={{ fontWeight: 500 }}>{item.label}</span>
              <span className="mono tabular" style={{ color: "var(--text-secondary)" }}>
                {item.killed}/{total} killed ({item.survived} survived)
              </span>
            </div>
            <div
              style={{
                display: "flex",
                height: 10,
                borderRadius: 999,
                background: "var(--bg-subtle)",
                overflow: "hidden",
              }}
            >
              <div style={{ width: `${killedPct}%`, background: "var(--ok)" }} />
              <div style={{ width: `${survivedPct}%`, background: "var(--warn)" }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export interface GraphModuleNode {
  module_name: string;
  symbol_count: number;
  imports?: Array<string | { target_module?: string }>;
  coveredByTasks: number;
}

export function ComponentDependencyGraph({
  modules,
  selectedModule,
  onSelectModule,
}: {
  modules: GraphModuleNode[];
  selectedModule: string;
  onSelectModule: (moduleName: string) => void;
}) {
  const [hovered, setHovered] = useState<string | null>(null);
  const shown = modules.slice(0, 14);
  const nameSet = new Set(shown.map((m) => m.module_name));

  // Build real import edges strictly from AST module.imports data
  const edges: Array<{ from: string; to: string }> = [];
  for (const mod of shown) {
    for (const rawImp of mod.imports ?? []) {
      const imp =
        typeof rawImp === "string"
          ? rawImp
          : typeof rawImp?.target_module === "string"
          ? rawImp.target_module
          : "";
      if (!imp) continue;
      const target = imp.startsWith(".") ? `click.${imp.replace(/^\.+/, "")}` : imp;
      if (nameSet.has(target) && target !== mod.module_name) {
        if (!edges.some((e) => e.from === mod.module_name && e.to === target)) {
          edges.push({ from: mod.module_name, to: target });
        }
      } else {
        // Check suffix match inside known package modules
        const matched = shown.find(
          (cand) =>
            cand.module_name !== mod.module_name &&
            (cand.module_name === imp ||
              cand.module_name.endsWith(`.${imp.replace(/^\.+/, "")}`))
        );
        if (matched && !edges.some((e) => e.from === mod.module_name && e.to === matched.module_name)) {
          edges.push({ from: mod.module_name, to: matched.module_name });
        }
      }
    }
  }

  const width = 680;
  const height = 340;
  const cx = width / 2;
  const cy = height / 2;
  const rx = 250;
  const ry = 122;

  const positions = new Map<string, { x: number; y: number }>();
  shown.forEach((mod, idx) => {
    const angle = (idx / Math.max(1, shown.length)) * Math.PI * 2 - Math.PI / 2;
    positions.set(mod.module_name, {
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
    });
  });

  const activeNode = hovered || selectedModule;

  return (
    <div style={{ width: "100%", overflowX: "auto" }}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "auto", minWidth: 460, display: "block" }}
        role="img"
        aria-label="Grounded AST component import graph"
      >
        {edges.map((edge, idx) => {
          const p1 = positions.get(edge.from);
          const p2 = positions.get(edge.to);
          if (!p1 || !p2) return null;
          const highlighted = activeNode === edge.from || activeNode === edge.to;
          return (
            <line
              key={idx}
              x1={p1.x}
              y1={p1.y}
              x2={p2.x}
              y2={p2.y}
              stroke={highlighted ? "var(--accent)" : "var(--border-strong)"}
              strokeWidth={highlighted ? 2 : 1}
              strokeOpacity={activeNode && !highlighted ? 0.25 : 0.7}
            />
          );
        })}

        {shown.map((mod) => {
          const pos = positions.get(mod.module_name);
          if (!pos) return null;
          const isSelected = selectedModule === mod.module_name;
          const shortLabel = mod.module_name.replace(/^click\./, "");
          const fill = isSelected
            ? "var(--accent)"
            : mod.coveredByTasks > 0
            ? "var(--ok-soft)"
            : "var(--bg-subtle)";
          const stroke = isSelected
            ? "var(--accent)"
            : mod.coveredByTasks > 0
            ? "var(--ok)"
            : "var(--border-strong)";
          const textColor = isSelected ? "#ffffff" : "var(--text-primary)";

          return (
            <g
              key={mod.module_name}
              transform={`translate(${pos.x}, ${pos.y})`}
              style={{ cursor: "pointer" }}
              onClick={() => onSelectModule(mod.module_name)}
              onMouseEnter={() => setHovered(mod.module_name)}
              onMouseLeave={() => setHovered(null)}
              role="button"
              tabIndex={0}
              aria-label={`Inspect component ${mod.module_name}`}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectModule(mod.module_name);
                }
              }}
            >
              <rect
                x={-62}
                y={-18}
                width={124}
                height={36}
                rx={8}
                fill={fill}
                stroke={stroke}
                strokeWidth={isSelected ? 2 : 1.25}
              />
              <text
                x={0}
                y={-1}
                textAnchor="middle"
                fill={textColor}
                fontSize={11}
                fontWeight={600}
                fontFamily="var(--font-mono)"
              >
                {shortLabel.length > 16 ? `${shortLabel.slice(0, 15)}…` : shortLabel}
              </text>
              <text
                x={0}
                y={12}
                textAnchor="middle"
                fill={isSelected ? "rgba(255,255,255,0.85)" : "var(--text-muted)"}
                fontSize={9.5}
              >
                {mod.symbol_count} sym
                {mod.coveredByTasks > 0 ? ` • ${mod.coveredByTasks} task` : ""}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
