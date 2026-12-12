"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { BookOpen, RefreshCw } from "lucide-react";
import {
  ACTION_META,
  GATE_META,
  asNullableString,
  asNumber,
  asString,
  errorText,
  fmtDate,
  fmtPct,
  isRecord,
  metaFor,
} from "./format";
import {
  ThesisGraphView,
  normalizeGraph,
  thesisIdFromNodeId,
  type GraphNode,
  type ThesisGraph,
} from "./thesis-graph";
import {
  ThesisDetailView,
  normalizeThesisDetail,
  type ThesisDetail,
} from "./thesis-detail";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface ThesisSummary {
  id: number;
  symbol: string;
  action: string;
  confidence: number | null;
  gate_status: string;
  created_at: string | null;
  entry: number | null;
  stop: number | null;
  target: number | null;
}

type LoadStatus = "loading" | "ready" | "error";
type DetailStatus = "idle" | "loading" | "ready" | "error";

function normalizeThesisSummary(value: unknown): ThesisSummary | null {
  if (!isRecord(value)) return null;
  const id = asNumber(value.id);
  const symbol = asNullableString(value.symbol);
  if (id === null || !symbol) return null;
  return {
    id,
    symbol,
    action: asString(value.action),
    confidence: asNumber(value.confidence),
    gate_status: asString(value.gate_status),
    created_at: asNullableString(value.created_at),
    entry: asNumber(value.entry),
    stop: asNumber(value.stop),
    target: asNumber(value.target),
  };
}

function normalizeThesisList(value: unknown): ThesisSummary[] | null {
  if (!isRecord(value) || !Array.isArray(value.theses)) return null;
  const rows: ThesisSummary[] = [];
  for (const row of value.theses) {
    const item = normalizeThesisSummary(row);
    if (item) rows.push(item);
  }
  return rows;
}

function summariesFromGraph(nodes: GraphNode[]): ThesisSummary[] {
  const rows: ThesisSummary[] = [];
  for (const node of nodes) {
    if (node.type !== "thesis") continue;
    const id = thesisIdFromNodeId(node.id);
    if (id === null) continue;
    rows.push({
      id,
      symbol: node.symbol ?? node.label,
      action: node.action ?? "",
      confidence: node.confidence,
      gate_status: node.gate_status ?? "",
      created_at: node.created_at,
      entry: null,
      stop: null,
      target: null,
    });
  }
  return rows;
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function ThesesPage() {
  const [graph, setGraph] = useState<ThesisGraph | null>(null);
  const [theses, setTheses] = useState<ThesisSummary[]>([]);
  const [status, setStatus] = useState<LoadStatus>("loading");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ThesisDetail | null>(null);
  const [detailStatus, setDetailStatus] = useState<DetailStatus>("idle");
  const [detailError, setDetailError] = useState("");

  const listRequestRef = useRef(0);
  const detailRequestRef = useRef(0);
  const detailRegionRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async (silent = false) => {
    const requestId = ++listRequestRef.current;
    if (!silent) setStatus("loading");
    setError("");
    setNotice("");

    const [graphResult, listResult] = await Promise.allSettled([
      api<unknown>("/api/theses/graph?limit=20"),
      api<unknown>("/api/theses?limit=20"),
    ]);
    if (listRequestRef.current !== requestId) return;

    const nextGraph =
      graphResult.status === "fulfilled"
        ? normalizeGraph(graphResult.value)
        : null;
    const nextList =
      listResult.status === "fulfilled"
        ? normalizeThesisList(listResult.value)
        : null;

    if (nextGraph) setGraph(nextGraph);
    if (nextList !== null) {
      setTheses(nextList);
    } else if (nextGraph) {
      setTheses(summariesFromGraph(nextGraph.nodes));
    }

    if (!nextGraph && nextList === null) {
      if (silent) {
        setNotice(
          "No se pudieron actualizar las tesis. Se muestra lo último disponible.",
        );
        setStatus("ready");
      } else {
        setError(
          `No se pudieron cargar las tesis. ${errorText(
            listResult.status === "rejected"
              ? listResult.reason
              : graphResult.status === "rejected"
                ? graphResult.reason
                : "",
          )}`,
        );
        setStatus("error");
      }
      return;
    }

    const issues: string[] = [];
    if (!nextGraph) {
      issues.push(
        `el grafo (${errorText(
          graphResult.status === "rejected" ? graphResult.reason : "",
        )})`,
      );
    }
    if (nextList === null) {
      issues.push(
        `la lista (${errorText(
          listResult.status === "rejected" ? listResult.reason : "",
        )})`,
      );
    }
    setStatus("ready");
    if (issues.length > 0) {
      setNotice(`No se pudo cargar ${issues.join(" ni ")}.`);
    }
  }, []);

  useEffect(() => {
    // Se aísla en una función async para que el efecto solo arranque la
    // carga; los setState ocurren en callbacks de la petición.
    const run = async () => {
      await load();
    };
    void run();
    return () => {
      listRequestRef.current += 1;
      detailRequestRef.current += 1;
    };
  }, [load]);

  useEffect(() => {
    if (detail) detailRegionRef.current?.focus();
  }, [detail]);

  const openThesis = useCallback(async (id: number) => {
    const requestId = ++detailRequestRef.current;
    setSelectedId(id);
    setDetail(null);
    setDetailStatus("loading");
    setDetailError("");
    try {
      const raw = await api<unknown>(`/api/theses/${id}`);
      if (detailRequestRef.current !== requestId) return;
      const normalized = normalizeThesisDetail(raw);
      if (!normalized) {
        setDetailStatus("error");
        setDetailError(
          "La respuesta del detalle no es válida. Inténtalo de nuevo.",
        );
        return;
      }
      setDetail(normalized);
      setDetailStatus("ready");
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setDetailStatus("error");
      setDetailError(errorText(err));
    }
  }, []);

  const hasThesisNodes = useMemo(
    () => (graph?.nodes ?? []).some((node) => node.type === "thesis"),
    [graph],
  );

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-tradeo-text">Tesis</h1>
          <p className="text-tradeo-muted">
            Grafo de evidencia: misión → tesis → evidencia → señal → posición →
            resultado. Solo paper: no se ejecutan órdenes ni se custodia dinero.
          </p>
        </div>
        <Button
          type="button"
          variant="ghost"
          onClick={() => void load()}
          disabled={status === "loading"}
        >
          <RefreshCw
            className={`mr-1 h-4 w-4 ${
              status === "loading" ? "animate-spin" : ""
            }`}
            aria-hidden="true"
          />
          Actualizar
        </Button>
      </header>

      {error && (
        <div
          className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          <p>{error}</p>
          <Button type="button" variant="ghost" onClick={() => void load()}>
            Reintentar
          </Button>
        </div>
      )}

      {notice && (
        <div
          className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-300"
          role="status"
        >
          {notice}
        </div>
      )}

      {status === "loading" && !graph && (
        <Card className="p-8 text-center">
          <p className="text-sm text-tradeo-muted" role="status">
            Cargando grafo y tesis...
          </p>
        </Card>
      )}

      {graph && hasThesisNodes && (
        <ThesisGraphView
          graph={graph}
          selectedId={selectedId}
          onSelectThesis={(id) => void openThesis(id)}
        />
      )}

      {graph && !hasThesisNodes && (
        <Card className="space-y-2 p-8 text-center">
          <BookOpen
            className="mx-auto h-8 w-8 text-tradeo-accent"
            aria-hidden="true"
          />
          <p className="font-medium text-tradeo-text">
            Todavía no hay tesis en el grafo
          </p>
          <p className="text-sm text-tradeo-muted">
            {graph.nodes.some((node) => node.type === "mission")
              ? "La misión existe, pero todavía no ha generado tesis. Analiza un símbolo en la Mesa para empezar."
              : "Configura una misión y analiza un símbolo en la Mesa para crear la primera tesis."}
          </p>
        </Card>
      )}

      {!graph && status === "ready" && theses.length > 0 && (
        <Card className="p-5 text-sm text-tradeo-muted">
          El grafo no está disponible; la lista y el detalle siguen
          funcionando.
        </Card>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div
          ref={detailRegionRef}
          tabIndex={-1}
          role="region"
          aria-label="Detalle de la tesis"
          className="space-y-6 outline-none xl:col-span-2 focus-visible:ring-1 focus-visible:ring-tradeo-accent"
        >
          {detailStatus === "loading" && (
            <Card className="p-8 text-center">
              <p className="text-sm text-tradeo-muted" role="status">
                Cargando detalle de la tesis...
              </p>
            </Card>
          )}

          {detailStatus === "error" && (
            <Card className="space-y-3 p-5">
              <div
                className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
                role="alert"
              >
                No se pudo cargar el detalle: {detailError}
              </div>
              {selectedId !== null && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => void openThesis(selectedId)}
                >
                  Reintentar
                </Button>
              )}
            </Card>
          )}

          {detailStatus === "ready" && detail && (
            <ThesisDetailView detail={detail} />
          )}

          {detailStatus === "idle" && (
            <Card className="space-y-3 p-8 text-center">
              <BookOpen
                className="mx-auto h-8 w-8 text-tradeo-accent"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Ninguna tesis seleccionada
              </p>
              <p className="text-sm text-tradeo-muted">
                Haz clic en un nodo de tesis del grafo o en la lista para ver su
                tesis, evidencia, señal, posición y resultado hipotético.
              </p>
            </Card>
          )}
        </div>

        <Card className="h-fit space-y-4 p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-semibold text-tradeo-text">Tesis recientes</h2>
            <span className="text-xs text-tradeo-muted tabular-nums">
              {theses.length}
            </span>
          </div>

          {status === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando tesis...
            </p>
          ) : theses.length === 0 ? (
            <p className="text-sm text-tradeo-muted">
              {status === "error"
                ? "No se pudo cargar la lista de tesis."
                : "Todavía no hay tesis guardadas. Analiza un símbolo en la Mesa para crear la primera."}
            </p>
          ) : (
            <ul className="space-y-1">
              {theses.map((item) => {
                const active =
                  detail?.id === item.id || selectedId === item.id;
                const busy =
                  detailStatus === "loading" && selectedId === item.id;
                const action = metaFor(ACTION_META, item.action);
                const gate = metaFor(GATE_META, item.gate_status);
                return (
                  <li
                    key={item.id}
                    className={`rounded-lg border ${
                      active
                        ? "border-tradeo-accent bg-[#151519]"
                        : "border-transparent hover:bg-[#151519]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => void openThesis(item.id)}
                      disabled={busy}
                      aria-pressed={active}
                      className="w-full rounded-lg px-3 py-2 text-left focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent disabled:opacity-60"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium text-tradeo-text">
                          {item.symbol}
                        </span>
                        <span className="text-xs text-tradeo-muted tabular-nums">
                          {fmtPct(item.confidence, 0)}
                        </span>
                      </div>
                      <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs">
                        <span className={`font-medium ${action.text}`}>
                          {action.label}
                        </span>
                        <span className="text-tradeo-muted">·</span>
                        <span className={gate.text}>
                          Gate: {gate.label}
                        </span>
                      </p>
                      <p className="text-xs text-tradeo-muted">
                        {busy ? "Cargando tesis..." : fmtDate(item.created_at)}
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          <p className="text-xs text-tradeo-muted">
            Últimas 20 tesis del diario de análisis.
          </p>
        </Card>
      </div>
    </div>
  );
}
