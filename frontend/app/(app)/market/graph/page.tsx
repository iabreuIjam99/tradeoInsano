"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Card } from "@/components/card";
import { ArrowLeft } from "lucide-react";

interface GraphNode {
  id: string;
  label: string;
  name?: string;
  type: "instrument" | "sector";
  sector?: string;
}

interface GraphEdge {
  source: string;
  target: string;
  kind: "sector" | "correlation";
  weight?: number;
}

interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

const WIDTH = 900;
const HEIGHT = 560;
const CENTER_X = WIDTH / 2;
const CENTER_Y = HEIGHT / 2;
const ORBIT = 200;
const CLUSTER = 78;

export default function MarketGraphPage() {
  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api<GraphResponse>("/api/market/graph")
      .then((data) => {
        if (active) setGraph(data);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Error al cargar");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const positions = useMemo(() => {
    const result: Record<string, { x: number; y: number }> = {};
    if (!graph) return result;
    const sectors = graph.nodes.filter((node) => node.type === "sector");
    sectors.forEach((sector, index) => {
      const angle = (2 * Math.PI * index) / Math.max(sectors.length, 1) - Math.PI / 2;
      const cx = CENTER_X + Math.cos(angle) * ORBIT;
      const cy = CENTER_Y + Math.sin(angle) * ORBIT;
      result[sector.id] = { x: cx, y: cy };

      const members = graph.nodes.filter(
        (node) => node.type === "instrument" && node.sector === sector.label
      );
      members.forEach((member, memberIndex) => {
        const spread = (2 * Math.PI * memberIndex) / Math.max(members.length, 1);
        result[member.id] = {
          x: cx + Math.cos(spread) * CLUSTER,
          y: cy + Math.sin(spread) * CLUSTER,
        };
      });
    });
    return result;
  }, [graph]);

  const correlations =
    graph?.edges.filter((edge) => edge.kind === "correlation") ?? [];

  return (
    <div className="space-y-6">
      <div>
        <Link
          href="/market"
          className="inline-flex items-center gap-1 text-sm text-tradeo-muted hover:text-tradeo-accent"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          Mercado
        </Link>
        <h1 className="text-xl font-semibold text-tradeo-text mt-1">
          Grafo de mercado
        </h1>
        <p className="text-tradeo-muted">
          Instrumentos agrupados por sector; las aristas violetas son
          correlaciones diarias (90 días, |r| ≥ 0.6).
        </p>
      </div>

      {error && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          {error}
        </div>
      )}

      {graph && graph.nodes.length === 0 && (
        <Card className="p-6 text-center text-tradeo-muted">
          La watchlist está vacía. Añade símbolos en{" "}
          <Link href="/market" className="text-tradeo-accent">
            Mercado
          </Link>
          .
        </Card>
      )}

      {graph && graph.nodes.length > 0 && (
        <Card className="p-2 overflow-hidden">
          <svg
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            className="w-full h-auto"
            role="img"
            aria-label="Grafo de instrumentos, sectores y correlaciones"
          >
            <rect width={WIDTH} height={HEIGHT} fill="#0a0a0b" />
            {graph.edges.map((edge, index) => {
              const source = positions[edge.source];
              const target = positions[edge.target];
              if (!source || !target) return null;
              const isCorrelation = edge.kind === "correlation";
              const weight = Math.abs(edge.weight ?? 0);
              return (
                <line
                  key={`${edge.source}-${edge.target}-${index}`}
                  x1={source.x}
                  y1={source.y}
                  x2={target.x}
                  y2={target.y}
                  stroke={isCorrelation ? "#7c3aed" : "#26262c"}
                  strokeWidth={isCorrelation ? 1 + weight : 0.8}
                  strokeOpacity={isCorrelation ? 0.25 + weight * 0.6 : 1}
                />
              );
            })}
            {graph.nodes.map((node) => {
              const position = positions[node.id];
              if (!position) return null;
              const isSector = node.type === "sector";
              return (
                <g key={node.id}>
                  <circle
                    cx={position.x}
                    cy={position.y}
                    r={isSector ? 16 : 9}
                    fill={isSector ? "#7c3aed" : "#38bdf8"}
                    fillOpacity={isSector ? 0.9 : 0.8}
                  />
                  <text
                    x={position.x}
                    y={position.y + (isSector ? 30 : 20)}
                    fill="#e5e5e7"
                    fontSize={isSector ? 11 : 10}
                    textAnchor="middle"
                  >
                    {isSector ? node.label : node.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </Card>
      )}

      {correlations.length > 0 && (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-tradeo-text mb-3">
            Correlaciones más fuertes
          </h2>
          <ul className="space-y-1 text-sm">
            {correlations.slice(0, 10).map((edge) => (
              <li
                key={`${edge.source}-${edge.target}`}
                className="flex items-center justify-between text-tradeo-muted"
              >
                <span>
                  {edge.source} ↔ {edge.target}
                </span>
                <span className="text-tradeo-text">
                  {edge.weight?.toFixed(2)}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
