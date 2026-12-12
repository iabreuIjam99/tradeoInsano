"use client";

import {
  useMemo,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { Card } from "@/components/card";
import {
  EVIDENCE_LABELS,
  actionLabel,
  asNullableString,
  asNumber,
  fmtPct,
  fmtQty,
  gateLabel,
  isRecord,
  positionStatusLabel,
  signalStatusLabel,
} from "./format";

const GRAPH_NODE_TYPES = [
  "mission",
  "thesis",
  "evidence",
  "signal",
  "position",
  "result",
] as const;

export type GraphNodeType = (typeof GRAPH_NODE_TYPES)[number];

const EDGE_KINDS = ["spawns", "proves", "yields"] as const;

type EdgeKind = (typeof EDGE_KINDS)[number];

export interface GraphNode {
  id: string;
  label: string;
  type: GraphNodeType;
  symbol: string | null;
  action: string | null;
  gate_status: string | null;
  confidence: number | null;
  kind: string | null;
  ref: string | null;
  quantity: number | null;
  status: string | null;
  pnl_pct: number | null;
  created_at: string | null;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: EdgeKind;
}

export interface ThesisGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

function isGraphNodeType(value: unknown): value is GraphNodeType {
  return (
    typeof value === "string" &&
    (GRAPH_NODE_TYPES as readonly string[]).includes(value)
  );
}

function isEdgeKind(value: unknown): value is EdgeKind {
  return (
    typeof value === "string" &&
    (EDGE_KINDS as readonly string[]).includes(value)
  );
}

function normalizeGraphNode(value: unknown): GraphNode | null {
  if (!isRecord(value)) return null;
  const id = asNullableString(value.id);
  const label = asNullableString(value.label);
  if (!id || !label || !isGraphNodeType(value.type)) return null;
  return {
    id,
    label,
    type: value.type,
    symbol: asNullableString(value.symbol),
    action: asNullableString(value.action),
    gate_status: asNullableString(value.gate_status),
    confidence: asNumber(value.confidence),
    kind: asNullableString(value.kind),
    ref: asNullableString(value.ref),
    quantity: asNumber(value.quantity),
    status: asNullableString(value.status),
    pnl_pct: asNumber(value.pnl_pct),
    created_at: asNullableString(value.created_at),
  };
}

export function normalizeGraph(value: unknown): ThesisGraph | null {
  if (!isRecord(value)) return null;
  if (!Array.isArray(value.nodes) || !Array.isArray(value.edges)) {
    return null;
  }

  const nodes: GraphNode[] = [];
  for (const row of value.nodes) {
    const node = normalizeGraphNode(row);
    if (node) nodes.push(node);
  }

  const nodeIds = new Set(nodes.map((node) => node.id));
  const edges: GraphEdge[] = [];
  for (const row of value.edges) {
    if (!isRecord(row)) continue;
    const source = asNullableString(row.source);
    const target = asNullableString(row.target);
    if (
      !source ||
      !target ||
      !isEdgeKind(row.kind) ||
      !nodeIds.has(source) ||
      !nodeIds.has(target)
    ) {
      continue;
    }
    edges.push({ source, target, kind: row.kind });
  }

  return { nodes, edges };
}

export function thesisIdFromNodeId(id: string): number | null {
  const match = /^thesis:(\d+)$/.exec(id);
  if (!match) return null;
  const value = Number(match[1]);
  return Number.isInteger(value) ? value : null;
}

/* ------------------------------------------------------------------ */
/* Presentación                                                        */
/* ------------------------------------------------------------------ */

const LAYERS: GraphNodeType[] = [
  "mission",
  "thesis",
  "evidence",
  "signal",
  "position",
  "result",
];

const LAYER_LABELS: Record<GraphNodeType, string> = {
  mission: "Misión",
  thesis: "Tesis",
  evidence: "Evidencia",
  signal: "Señal",
  position: "Posición",
  result: "Resultado",
};

const NODE_META: Record<
  GraphNodeType,
  { fill: string; stroke: string; text: string; secondary: string }
> = {
  mission: {
    fill: "#7c3aed",
    stroke: "#a78bfa",
    text: "#ffffff",
    secondary: "#ddd6fe",
  },
  thesis: {
    fill: "#102a33",
    stroke: "#38bdf8",
    text: "#e5e5e7",
    secondary: "#7dd3fc",
  },
  evidence: {
    fill: "#121216",
    stroke: "#7c3aed",
    text: "#e5e5e7",
    secondary: "#a1a1aa",
  },
  signal: {
    fill: "#121216",
    stroke: "#38bdf8",
    text: "#e5e5e7",
    secondary: "#7dd3fc",
  },
  position: {
    fill: "#121216",
    stroke: "#34d399",
    text: "#e5e5e7",
    secondary: "#a1a1aa",
  },
  result: {
    fill: "#121216",
    stroke: "#f59e0b",
    text: "#e5e5e7",
    secondary: "#a1a1aa",
  },
};

const EDGE_META: Record<EdgeKind, { label: string; color: string }> = {
  spawns: { label: "origina", color: "#52525b" },
  proves: { label: "fundamenta", color: "#7c3aed" },
  yields: { label: "produce", color: "#38bdf8" },
};

const GRAPH_WIDTH = 1128;
const NODE_W = 136;
const NODE_H = 36;
const ROW_H = 56;
const MARGIN_X = 84;
const LAYER_GAP = 192;
const GRAPH_TOP = 44;
const GRAPH_BOTTOM = 28;

interface Point {
  x: number;
  y: number;
}

interface GraphLayout {
  positions: Record<string, Point>;
  groups: Array<{ type: GraphNodeType; nodes: GraphNode[] }>;
  height: number;
}

function layoutGraph(graph: ThesisGraph): GraphLayout {
  const groups = LAYERS.map((type) => ({
    type,
    nodes: graph.nodes.filter((node) => node.type === type),
  }));

  const maxCount = Math.max(
    0,
    ...groups.map((group) => group.nodes.length),
  );
  const height = Math.max(
    280,
    GRAPH_TOP + GRAPH_BOTTOM + maxCount * ROW_H,
  );
  const available = height - GRAPH_TOP - GRAPH_BOTTOM;
  const positions: Record<string, Point> = {};

  groups.forEach((group, layerIndex) => {
    const x = MARGIN_X + layerIndex * LAYER_GAP;
    const start =
      GRAPH_TOP +
      Math.max(0, (available - group.nodes.length * ROW_H) / 2);
    group.nodes.forEach((node, row) => {
      positions[node.id] = {
        x,
        y: start + row * ROW_H + ROW_H / 2,
      };
    });
  });

  return { positions, groups, height };
}

function truncate(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

function nodeLines(node: GraphNode): { primary: string; secondary: string } {
  switch (node.type) {
    case "mission":
      return { primary: "Misión", secondary: node.label };
    case "thesis": {
      const confidence =
        node.confidence !== null ? ` · ${fmtPct(node.confidence, 0)}` : "";
      return {
        primary: node.symbol ?? node.label,
        secondary: `${actionLabel(node.action)}${confidence}`,
      };
    }
    case "evidence":
      return {
        primary: EVIDENCE_LABELS[node.kind ?? ""] ?? node.label,
        secondary: node.ref ?? "",
      };
    case "signal":
      return {
        primary: node.symbol ?? node.label,
        secondary: `Señal ${signalStatusLabel(node.status).toLowerCase()}`,
      };
    case "position":
      return {
        primary: node.symbol ?? node.label,
        secondary:
          node.quantity !== null
            ? `Paper · ${fmtQty(node.quantity)}`
            : "Posición paper",
      };
    case "result":
      return {
        primary: node.symbol ?? node.label,
        secondary:
          node.pnl_pct !== null
            ? fmtPct(node.pnl_pct, 2)
            : positionStatusLabel(node.status),
      };
  }
}

function nodeAria(node: GraphNode): string {
  switch (node.type) {
    case "mission":
      return `Misión: ${node.label}`;
    case "thesis":
      return `Tesis de ${node.symbol ?? node.label}, acción ${actionLabel(
        node.action,
      )}, gate ${gateLabel(node.gate_status)}. Abrir detalle.`;
    case "evidence":
      return `Evidencia: ${
        EVIDENCE_LABELS[node.kind ?? ""] ?? node.label
      }${node.ref ? `, ${node.ref}` : ""}`;
    case "signal":
      return `Señal de ${node.symbol ?? node.label}: ${signalStatusLabel(
        node.status,
      )}`;
    case "position":
      return `Posición paper de ${
        node.symbol ?? node.label
      }: ${positionStatusLabel(node.status)}`;
    case "result":
      return `Resultado de ${node.symbol ?? node.label}: ${
        node.pnl_pct !== null
          ? fmtPct(node.pnl_pct, 2)
          : positionStatusLabel(node.status)
      }`;
  }
}

function nodeStroke(node: GraphNode, selected: boolean): string {
  if (selected) return "#e5e5e7";
  if (node.type === "result") {
    if (node.pnl_pct !== null && node.pnl_pct > 0) return "#22c55e";
    if (node.pnl_pct !== null && node.pnl_pct < 0) return "#ef4444";
    return "#52525b";
  }
  return NODE_META[node.type].stroke;
}

function rectEdge(from: Point, to: Point): Point {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  if (dx === 0 && dy === 0) return from;
  const scaleX = dx === 0 ? Infinity : NODE_W / 2 / Math.abs(dx);
  const scaleY = dy === 0 ? Infinity : NODE_H / 2 / Math.abs(dy);
  const scale = Math.min(scaleX, scaleY);
  return { x: from.x + dx * scale, y: from.y + dy * scale };
}

function GraphNodeShape({
  node,
  position,
  selected,
  onSelect,
}: {
  node: GraphNode;
  position: Point;
  selected: boolean;
  onSelect: (node: GraphNode) => void;
}) {
  const style = NODE_META[node.type];
  const lines = nodeLines(node);
  const aria = nodeAria(node);
  const stroke = nodeStroke(node, selected);
  const interactive = node.type === "thesis";

  const handleKeyDown = (event: ReactKeyboardEvent<SVGGElement>) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect(node);
    }
  };

  const content = (
    <>
      <title>{aria}</title>
      <rect
        x={position.x - NODE_W / 2}
        y={position.y - NODE_H / 2}
        width={NODE_W}
        height={NODE_H}
        rx={8}
        fill={style.fill}
        stroke={stroke}
        strokeWidth={selected ? 2.4 : 1.2}
      />
      <text
        x={position.x}
        y={position.y - 2}
        textAnchor="middle"
        fill={style.text}
        fontSize={11}
        fontWeight={600}
      >
        {truncate(lines.primary, 18)}
      </text>
      {lines.secondary && (
        <text
          x={position.x}
          y={position.y + 12}
          textAnchor="middle"
          fill={style.secondary}
          fontSize={9}
        >
          {truncate(lines.secondary, 20)}
        </text>
      )}
    </>
  );

  if (!interactive) {
    return (
      <g role="img" aria-label={aria}>
        {content}
      </g>
    );
  }

  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={aria}
      onClick={() => onSelect(node)}
      onKeyDown={handleKeyDown}
      className="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-tradeo-accent"
    >
      {content}
    </g>
  );
}

export function ThesisGraphView({
  graph,
  selectedId,
  onSelectThesis,
}: {
  graph: ThesisGraph;
  selectedId: number | null;
  onSelectThesis: (id: number) => void;
}) {
  const layout = useMemo(() => layoutGraph(graph), [graph]);

  const handleSelect = (node: GraphNode) => {
    const id = thesisIdFromNodeId(node.id);
    if (id !== null) onSelectThesis(id);
  };

  return (
    <Card className="overflow-hidden">
      <div className="overflow-auto p-2">
        <svg
          width={GRAPH_WIDTH}
          height={layout.height}
          viewBox={`0 0 ${GRAPH_WIDTH} ${layout.height}`}
          role="group"
          aria-label="Grafo de tesis: misión, tesis, evidencia, señal, posición y resultado"
          className="block max-w-none"
        >
          <rect width={GRAPH_WIDTH} height={layout.height} fill="#0a0a0b" />

          <defs>
            {EDGE_KINDS.map((kind) => (
              <marker
                key={kind}
                id={`thesis-arrow-${kind}`}
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto"
              >
                <path
                  d="M 0 0 L 10 5 L 0 10 z"
                  fill={EDGE_META[kind].color}
                />
              </marker>
            ))}
          </defs>

          {layout.groups.map((group, index) => (
            <text
              key={group.type}
              x={MARGIN_X + index * LAYER_GAP}
              y={22}
              textAnchor="middle"
              fill="#52525b"
              fontSize={10}
              letterSpacing="0.08em"
            >
              {LAYER_LABELS[group.type].toUpperCase()}
            </text>
          ))}

          {graph.edges.map((edge, index) => {
            const source = layout.positions[edge.source];
            const target = layout.positions[edge.target];
            if (!source || !target) return null;
            const start = rectEdge(source, target);
            const end = rectEdge(target, source);
            return (
              <line
                key={`${edge.source}-${edge.target}-${index}`}
                x1={start.x}
                y1={start.y}
                x2={end.x}
                y2={end.y}
                stroke={EDGE_META[edge.kind].color}
                strokeWidth={1.2}
                strokeOpacity={0.55}
                markerEnd={`url(#thesis-arrow-${edge.kind})`}
              />
            );
          })}

          {graph.nodes.map((node) => {
            const position = layout.positions[node.id];
            if (!position) return null;
            const selected =
              node.type === "thesis" &&
              thesisIdFromNodeId(node.id) === selectedId;
            return (
              <GraphNodeShape
                key={node.id}
                node={node}
                position={position}
                selected={selected}
                onSelect={handleSelect}
              />
            );
          })}
        </svg>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-tradeo-border px-4 py-3 text-xs text-tradeo-muted">
        <span className="font-medium text-tradeo-text">Nodos:</span>
        {LAYERS.map((type) => (
          <span key={type} className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-sm border"
              style={{
                backgroundColor: NODE_META[type].fill,
                borderColor: NODE_META[type].stroke,
              }}
              aria-hidden="true"
            />
            {LAYER_LABELS[type]}
          </span>
        ))}
        <span className="font-medium text-tradeo-text">Aristas:</span>
        {EDGE_KINDS.map((kind) => (
          <span key={kind} className="inline-flex items-center gap-1.5">
            <span
              className="inline-block h-px w-5"
              style={{ backgroundColor: EDGE_META[kind].color }}
              aria-hidden="true"
            />
            {EDGE_META[kind].label}
          </span>
        ))}
      </div>
    </Card>
  );
}
