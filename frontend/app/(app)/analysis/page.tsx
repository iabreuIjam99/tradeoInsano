"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { api } from "@/lib/api";
import Link from "next/link";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import {
  Activity,
  Briefcase,
  LineChart,
  ListChecks,
  Newspaper,
  Play,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface EvidenceItem {
  kind: string;
  ref: string;
  detail: string;
  model?: string | null;
  image_hash?: string | null;
}

interface AgentOutput {
  stance?: string;
  confidence?: number | null;
  observations?: string[];
  risks?: string[];
}

interface Usage {
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  total_tokens?: number | null;
}

interface BacktestMetrics {
  total_return?: number | null;
  sharpe?: number | null;
  max_drawdown?: number | null;
  deflated_sharpe?: number | null;
}

interface BacktestSnapshot {
  id?: number | null;
  symbol?: string | null;
  strategy?: string | null;
  data_hash?: string | null;
  metrics?: BacktestMetrics;
  is_metrics?: BacktestMetrics;
  oos_metrics?: BacktestMetrics;
  folds?: number | null;
}

interface AnalysisSignal {
  id: number;
  symbol: string;
  action: string;
  entry: number;
  size_qty: number;
  status: string;
}

interface AnalysisPosition {
  id: number;
  symbol: string;
  quantity: number;
  entry_price: number;
  status: string;
}

interface AnalysisNotification {
  id: number;
  channel: string;
  status: string;
  title: string;
}

interface Thesis {
  id: number;
  symbol: string;
  action: string;
  confidence: number | null;
  entry: number | null;
  stop: number | null;
  target: number | null;
  horizon_days: number | null;
  thesis: string;
  evidence: EvidenceItem[];
  risks: string[];
  agent_outputs: Record<string, AgentOutput>;
  gate_status: string;
  gate_reasons: string[];
  rr: number | null;
  model: string | null;
  usage: Usage;
  created_at: string | null;
  as_of: string | null;
  stale: boolean | null;
  context_hash: string | null;
  backtest_run_id: number | null;
  backtest: BacktestSnapshot | null;
  signal: AnalysisSignal | null;
  position: AnalysisPosition | null;
  notifications: AnalysisNotification[];
}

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

interface WatchlistResponse {
  items: Array<{ symbol: string }>;
}

type LoadStatus = "loading" | "ready" | "error";

interface UiError {
  message: string;
  detail?: string;
}

/* ------------------------------------------------------------------ */
/* Presentación                                                        */
/* ------------------------------------------------------------------ */

interface Tone {
  label: string;
  badge: string;
  text: string;
}

const ACTION_META: Record<string, Tone> = {
  buy: {
    label: "Comprar",
    badge: "border-green-500/40 bg-green-500/10 text-green-400",
    text: "text-green-400",
  },
  hold: {
    label: "Mantener",
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-400",
    text: "text-amber-400",
  },
  avoid: {
    label: "Evitar",
    badge: "border-red-500/40 bg-red-500/10 text-red-400",
    text: "text-red-400",
  },
};

const GATE_META: Record<string, Tone> = {
  approved: {
    label: "Aprobada",
    badge: "border-green-500/40 bg-green-500/10 text-green-400",
    text: "text-green-400",
  },
  needs_review: {
    label: "En revisión",
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-400",
    text: "text-amber-400",
  },
  rejected: {
    label: "Rechazada",
    badge: "border-red-500/40 bg-red-500/10 text-red-400",
    text: "text-red-400",
  },
  not_applicable: {
    label: "No aplica",
    badge: "border-tradeo-border bg-tradeo-bg text-tradeo-muted",
    text: "text-tradeo-muted",
  },
};

const STANCE_META: Record<string, Tone> = {
  bullish: {
    label: "Alcista",
    badge: "border-green-500/40 bg-green-500/10 text-green-400",
    text: "text-green-400",
  },
  bearish: {
    label: "Bajista",
    badge: "border-red-500/40 bg-red-500/10 text-red-400",
    text: "text-red-400",
  },
  neutral: {
    label: "Neutral",
    badge: "border-tradeo-border bg-tradeo-bg text-tradeo-muted",
    text: "text-tradeo-muted",
  },
};

const FALLBACK_TONE: Tone = {
  label: "Desconocido",
  badge: "border-tradeo-border bg-tradeo-bg text-tradeo-muted",
  text: "text-tradeo-muted",
};

const EVIDENCE_LABELS: Record<string, string> = {
  price: "Precio",
  indicator: "Indicador",
  news: "Noticia",
  observation: "Observación",
  chart_vision: "Visión del gráfico",
};

const PRICE_FORMAT = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const QTY_FORMAT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 4,
});

const TOKEN_FORMAT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

function metaFor(
  table: Record<string, Tone>,
  value: string | null | undefined,
): Tone {
  if (!value) return FALLBACK_TONE;
  return table[value] ?? { ...FALLBACK_TONE, label: value };
}

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function toUiError(reason: unknown): UiError {
  const raw = errorMessage(reason);
  const known: Record<string, string> = {
    "LLM not configured":
      "El proveedor LLM no está configurado. Configúralo en Ajustes.",
    "El proveedor LLM no está configurado.":
      "El proveedor LLM no está configurado. Configúralo en Ajustes.",
    "Analysis failed":
      "El análisis falló. Revisa la configuración del LLM e inténtalo de nuevo.",
    "Symbol is required": "El símbolo es obligatorio.",
    "Thesis not found": "La tesis ya no existe.",
  };
  if (known[raw]) return { message: known[raw] };

  const noData = raw.match(/^No market data for (\S+)$/);
  if (noData) {
    return {
      message: `No hay datos de mercado para ${noData[1]}. Sincronízalo en Mercado antes de analizar.`,
    };
  }

  // Mensajes que api.ts ya entrega en español y no necesitan detalle.
  if (
    raw === "No se pudo conectar con la API" ||
    raw === "No autorizado" ||
    raw === "Sesión no válida o expirada." ||
    raw.startsWith("Demasiados intentos")
  ) {
    return { message: raw };
  }

  return {
    message: "Ocurrió un error inesperado. Inténtalo de nuevo.",
    detail: raw || "Error sin detalle",
  };
}

function fmtPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${(value * 100).toFixed(digits)}%`;
}

function fmtNum(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(digits);
}

function fmtQty(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return QTY_FORMAT.format(value);
}

function fmtMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `$${PRICE_FORMAT.format(value)}`;
}

function fmtTokens(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return TOKEN_FORMAT.format(value);
}

function fmtHorizon(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `${Math.round(value)} días`;
}

function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-DO", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

function shortHash(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length > 12 ? `${value.slice(0, 12)}…` : value;
}

function toneClass(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value >= 0 ? "text-green-400" : "text-red-400";
}

function drawdownTone(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value > 0 ? "text-red-400" : "text-tradeo-text";
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function normalizeTheses(value: unknown): ThesisSummary[] {
  if (!Array.isArray(value)) return [];
  const rows: ThesisSummary[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const { id, symbol, action, confidence, gate_status, created_at } = item;
    if (typeof id !== "number" || typeof symbol !== "string") continue;
    rows.push({
      id,
      symbol,
      action: typeof action === "string" ? action : "",
      confidence: typeof confidence === "number" ? confidence : null,
      gate_status: typeof gate_status === "string" ? gate_status : "",
      created_at: typeof created_at === "string" ? created_at : null,
      entry: typeof item.entry === "number" ? item.entry : null,
      stop: typeof item.stop === "number" ? item.stop : null,
      target: typeof item.target === "number" ? item.target : null,
    });
  }
  return rows;
}

function normalizeEvidence(value: unknown): EvidenceItem[] {
  if (!Array.isArray(value)) return [];
  const items: EvidenceItem[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const { kind, ref, detail, model, image_hash } = item;
    if (typeof kind !== "string" || typeof ref !== "string") continue;
    items.push({
      kind,
      ref,
      detail: typeof detail === "string" ? detail : "",
      model: typeof model === "string" ? model : null,
      image_hash: typeof image_hash === "string" ? image_hash : null,
    });
  }
  return items;
}

function toNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeBacktestMetrics(value: unknown): BacktestMetrics {
  if (!isRecord(value)) return {};
  return {
    total_return: toNumber(value.total_return),
    sharpe: toNumber(value.sharpe),
    max_drawdown: toNumber(value.max_drawdown),
    deflated_sharpe: toNumber(value.deflated_sharpe),
  };
}

function normalizeBacktest(value: unknown): BacktestSnapshot | null {
  if (!isRecord(value)) return null;
  return {
    id: toNumber(value.id),
    symbol: typeof value.symbol === "string" ? value.symbol : null,
    strategy: typeof value.strategy === "string" ? value.strategy : null,
    data_hash: typeof value.data_hash === "string" ? value.data_hash : null,
    metrics: normalizeBacktestMetrics(value.metrics),
    is_metrics: normalizeBacktestMetrics(value.is_metrics),
    oos_metrics: normalizeBacktestMetrics(value.oos_metrics),
    folds: toNumber(value.folds),
  };
}

function normalizeAgentOutputs(value: unknown): Record<string, AgentOutput> {
  if (!isRecord(value)) return {};
  const outputs: Record<string, AgentOutput> = {};
  for (const [key, raw] of Object.entries(value)) {
    if (!isRecord(raw)) continue;
    outputs[key] = {
      stance: typeof raw.stance === "string" ? raw.stance : undefined,
      confidence: toNumber(raw.confidence),
      observations: stringList(raw.observations),
      risks: stringList(raw.risks),
    };
  }
  return outputs;
}

function normalizeUsage(value: unknown): Usage {
  if (!isRecord(value)) return {};
  return {
    prompt_tokens: toNumber(value.prompt_tokens),
    completion_tokens: toNumber(value.completion_tokens),
    total_tokens: toNumber(value.total_tokens),
  };
}

function normalizeSignal(value: unknown): AnalysisSignal | null {
  if (!isRecord(value)) return null;
  const id = toNumber(value.id);
  const entry = toNumber(value.entry);
  const sizeQty = toNumber(value.size_qty);
  if (id === null || entry === null || sizeQty === null) return null;
  return {
    id,
    symbol: typeof value.symbol === "string" ? value.symbol : "",
    action: typeof value.action === "string" ? value.action : "buy",
    entry,
    size_qty: sizeQty,
    status: typeof value.status === "string" ? value.status : "",
  };
}

function normalizePosition(value: unknown): AnalysisPosition | null {
  if (!isRecord(value)) return null;
  const id = toNumber(value.id);
  const quantity = toNumber(value.quantity);
  const entryPrice = toNumber(value.entry_price);
  if (id === null || quantity === null || entryPrice === null) return null;
  return {
    id,
    symbol: typeof value.symbol === "string" ? value.symbol : "",
    quantity,
    entry_price: entryPrice,
    status: typeof value.status === "string" ? value.status : "",
  };
}

function normalizeNotifications(value: unknown): AnalysisNotification[] {
  if (!Array.isArray(value)) return [];
  const rows: AnalysisNotification[] = [];
  for (const item of value) {
    if (!isRecord(item)) continue;
    const id = toNumber(item.id);
    if (id === null || typeof item.channel !== "string") continue;
    rows.push({
      id,
      channel: item.channel,
      status: typeof item.status === "string" ? item.status : "",
      title: typeof item.title === "string" ? item.title : "",
    });
  }
  return rows;
}

function normalizeThesis(value: unknown): Thesis | null {
  if (!isRecord(value)) return null;
  const id = toNumber(value.id);
  const symbol = typeof value.symbol === "string" ? value.symbol : null;
  if (id === null || !symbol) return null;
  return {
    id,
    symbol,
    action: typeof value.action === "string" ? value.action : "",
    confidence: toNumber(value.confidence),
    entry: toNumber(value.entry),
    stop: toNumber(value.stop),
    target: toNumber(value.target),
    horizon_days: toNumber(value.horizon_days),
    thesis: typeof value.thesis === "string" ? value.thesis : "",
    evidence: normalizeEvidence(value.evidence),
    risks: stringList(value.risks),
    agent_outputs: normalizeAgentOutputs(value.agent_outputs),
    gate_status:
      typeof value.gate_status === "string" ? value.gate_status : "",
    gate_reasons: stringList(value.gate_reasons),
    rr: toNumber(value.rr),
    model: typeof value.model === "string" ? value.model : null,
    usage: normalizeUsage(value.usage),
    created_at:
      typeof value.created_at === "string" ? value.created_at : null,
    as_of: typeof value.as_of === "string" ? value.as_of : null,
    stale: typeof value.stale === "boolean" ? value.stale : null,
    context_hash:
      typeof value.context_hash === "string" ? value.context_hash : null,
    backtest_run_id: toNumber(value.backtest_run_id),
    backtest: normalizeBacktest(value.backtest),
    signal: normalizeSignal(value.signal),
    position: normalizePosition(value.position),
    notifications: normalizeNotifications(value.notifications),
  };
}

const GATE_REASON_MAP: Record<string, string> = {
  "No aplica: acción hold": "No aplica: la acción propuesta es mantener.",
  "No aplica: acción avoid": "No aplica: la acción propuesta es evitar.",
};

function localizeGateReason(reason: string): string {
  return GATE_REASON_MAP[reason] ?? reason;
}

/* ------------------------------------------------------------------ */
/* Subcomponentes                                                      */
/* ------------------------------------------------------------------ */

function Badge({
  label,
  tone,
  title,
}: {
  label: string;
  tone: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${tone}`}
    >
      {label}
    </span>
  );
}

function MiniStat({
  label,
  value,
  tone = "text-tradeo-text",
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  return (
    <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-3">
      <p className="text-xs text-tradeo-muted">{label}</p>
      <p className={`mt-0.5 text-base font-semibold tabular-nums ${tone}`}>
        {value}
      </p>
    </div>
  );
}

function AgentCard({
  title,
  output,
  icon: Icon,
}: {
  title: string;
  output: AgentOutput | undefined;
  icon: React.ElementType;
}) {
  const observations = stringList(output?.observations);
  const risks = stringList(output?.risks);
  const stance = metaFor(STANCE_META, output?.stance);
  const long = observations.length > 3 || observations.join(" ").length > 280;
  const visible = long ? observations.slice(0, 2) : observations;
  const rest = long ? observations.slice(2) : [];

  return (
    <Card className="p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-tradeo-text">
          <Icon className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
          {title}
        </h3>
        <Badge
          label={stance.label}
          tone={stance.badge}
          title={output?.stance}
        />
      </div>
      <p className="text-xs text-tradeo-muted">
        Confianza{" "}
        <span className="text-tradeo-text tabular-nums">
          {fmtPct(output?.confidence)}
        </span>
      </p>

      {observations.length === 0 ? (
        <p className="text-sm text-tradeo-muted">Sin observaciones.</p>
      ) : (
        <>
          <ul className="list-disc space-y-1 pl-4 text-sm text-tradeo-text">
            {visible.map((observation, index) => (
              <li key={index} className="break-words whitespace-pre-wrap">
                {observation}
              </li>
            ))}
          </ul>
          {long && rest.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-tradeo-muted hover:text-tradeo-text">
                Ver {rest.length} observaciones más
              </summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-tradeo-text">
                {rest.map((observation, index) => (
                  <li key={index} className="break-words whitespace-pre-wrap">
                    {observation}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}

      {risks.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-tradeo-muted hover:text-tradeo-text">
            Riesgos del agente ({risks.length})
          </summary>
          <ul className="mt-2 list-disc space-y-1 pl-4 text-tradeo-text">
            {risks.map((risk, index) => (
              <li key={index} className="break-words whitespace-pre-wrap">
                {risk}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function ThesisResults({ detail }: { detail: Thesis }) {
  const action = metaFor(ACTION_META, detail.action);
  const gate = metaFor(GATE_META, detail.gate_status);
  const evidence = normalizeEvidence(detail.evidence);
  const risks = stringList(detail.risks);
  const gateReasons = stringList(detail.gate_reasons);
  const agents = detail.agent_outputs ?? {};
  const usage = detail.usage ?? {};
  const totalTokens = usage.total_tokens;
  const hasLevels = detail.action === "buy";
  const backtest = detail.backtest;
  const backtestId = backtest?.id ?? detail.backtest_run_id;
  const backtestMetrics = backtest?.metrics ?? {};

  return (
    <>
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-tradeo-text">
              {detail.symbol}
            </h2>
            <p className="text-xs text-tradeo-muted">
              Tesis #{detail.id} · {fmtDate(detail.created_at)}
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-tradeo-muted">
              <span>
                Datos al:{" "}
                <span className="text-tradeo-text tabular-nums">
                  {detail.as_of || "—"}
                </span>
              </span>
              {detail.stale && (
                <Badge
                  label="STALE"
                  tone="border-amber-500/40 bg-amber-500/10 text-amber-400"
                  title="Datos desactualizados: el gate lo penaliza"
                />
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              label={action.label}
              tone={action.badge}
              title={`Acción: ${detail.action}`}
            />
            <Badge
              label={`Gate: ${gate.label}`}
              tone={gate.badge}
              title={detail.gate_status}
            />
            <span className="rounded border border-tradeo-border bg-tradeo-bg px-1.5 py-0.5 font-mono text-xs text-tradeo-muted">
              {detail.gate_status}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <MiniStat label="Confianza" value={fmtPct(detail.confidence)} />
          {hasLevels ? (
            <>
              <MiniStat label="Entrada" value={fmtMoney(detail.entry)} />
              <MiniStat
                label="Stop"
                value={fmtMoney(detail.stop)}
                tone="text-red-400"
              />
              <MiniStat
                label="Objetivo"
                value={fmtMoney(detail.target)}
                tone="text-green-400"
              />
              <MiniStat label="R:R" value={fmtNum(detail.rr)} />
            </>
          ) : (
            <div className="col-span-2 rounded-lg border border-tradeo-border bg-tradeo-bg p-3 sm:col-span-2 lg:col-span-4">
              <p className="text-xs text-tradeo-muted">
                Niveles de operación
              </p>
              <p className="mt-0.5 text-sm text-tradeo-muted">
                Sin niveles de operación: la acción propuesta es{" "}
                {action.label.toLowerCase()}.
              </p>
            </div>
          )}
        </div>

        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-tradeo-muted">
          <div className="flex items-center gap-1">
            <dt>Horizonte:</dt>
            <dd className="text-tradeo-text tabular-nums">
              {fmtHorizon(detail.horizon_days)}
            </dd>
          </div>
          <div className="flex items-center gap-1">
            <dt>Modelo:</dt>
            <dd className="text-tradeo-text break-all">
              {detail.model || "—"}
            </dd>
          </div>
          <div className="flex items-center gap-1">
            <dt>Tokens:</dt>
            <dd
              className="text-tradeo-text tabular-nums"
              title={`Prompt ${fmtTokens(usage.prompt_tokens)} · Completion ${fmtTokens(
                usage.completion_tokens,
              )}`}
            >
              {fmtTokens(totalTokens)}
            </dd>
          </div>
          <div className="flex items-center gap-1">
            <dt>Contexto:</dt>
            <dd
              className="break-all font-mono text-tradeo-text"
              title={detail.context_hash ?? undefined}
            >
              {shortHash(detail.context_hash)}
            </dd>
          </div>
        </dl>

        <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-3">
          <p className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-tradeo-muted">
            <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
            Motivos del gate
          </p>
          {gateReasons.length > 0 ? (
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-sm text-tradeo-text">
              {gateReasons.map((reason, index) => (
                <li key={index} className="break-words">
                  {localizeGateReason(reason)}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1.5 text-sm text-tradeo-muted">
              {detail.gate_status === "approved"
                ? "Sin motivos de bloqueo."
                : "Sin motivos registrados."}
            </p>
          )}
        </div>
      </Card>

      {backtest ? (
        <Card className="p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
                <LineChart
                  className="w-4 h-4 text-tradeo-accent"
                  aria-hidden="true"
                />
                Backtest
              </h2>
              <p className="mt-0.5 text-xs text-tradeo-muted">
                #{backtestId ?? "—"} · {backtest.strategy || "—"}
              </p>
            </div>
            <Link
              href="/backtest"
              className="text-sm font-medium text-tradeo-accent hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
            >
              Ver backtest
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MiniStat
              label="Retorno total"
              value={fmtPct(backtestMetrics.total_return)}
              tone={toneClass(backtestMetrics.total_return)}
            />
            <MiniStat
              label="Sharpe"
              value={fmtNum(backtestMetrics.sharpe)}
            />
            <MiniStat
              label="Max drawdown"
              value={fmtPct(backtestMetrics.max_drawdown, 2)}
              tone={drawdownTone(backtestMetrics.max_drawdown)}
            />
            <MiniStat
              label="Deflated Sharpe (prob.)"
              value={fmtPct(backtestMetrics.deflated_sharpe, 1)}
            />
          </div>
          <p className="text-xs text-tradeo-muted">
            data_hash{" "}
            <span
              className="break-all font-mono"
              title={backtest.data_hash ?? undefined}
            >
              {shortHash(backtest.data_hash)}
            </span>
          </p>
        </Card>
      ) : (
        <Card className="p-4">
          <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-300">
            <ShieldAlert
              className="mt-0.5 w-4 h-4 shrink-0"
              aria-hidden="true"
            />
            <p>Sin backtest: el gate no puede aprobar.</p>
          </div>
        </Card>
      )}

      <Card className="p-5 space-y-2">
        <h2 className="font-semibold text-tradeo-text">Tesis</h2>
        <p className="whitespace-pre-wrap break-words text-sm text-tradeo-text">
          {detail.thesis || "—"}
        </p>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5 space-y-3">
          <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
            <ListChecks
              className="w-4 h-4 text-tradeo-accent"
              aria-hidden="true"
            />
            Evidencia ({evidence.length})
          </h2>
          {evidence.length === 0 ? (
            <p className="text-sm text-tradeo-muted">
              Sin evidencia registrada.
            </p>
          ) : (
            <ul className="space-y-3">
              {evidence.map((item, index) => (
                <li
                  key={index}
                  className="rounded-lg border border-tradeo-border bg-tradeo-bg p-3"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      label={
                        EVIDENCE_LABELS[item.kind] ?? item.kind ?? "Dato"
                      }
                      tone="border-tradeo-border bg-tradeo-panel text-tradeo-muted"
                    />
                    <span className="break-all font-mono text-xs text-tradeo-text">
                      {item.ref}
                    </span>
                  </div>
                  <p className="mt-1.5 whitespace-pre-wrap break-words text-sm text-tradeo-text">
                    {item.detail}
                  </p>
                  {item.model && (
                    <p className="mt-1 break-all font-mono text-xs text-tradeo-muted">
                      Modelo: {item.model}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="p-5 space-y-3">
          <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
            <ShieldAlert
              className="w-4 h-4 text-tradeo-accent"
              aria-hidden="true"
            />
            Riesgos ({risks.length})
          </h2>
          {risks.length === 0 ? (
            <p className="text-sm text-tradeo-muted">
              Sin riesgos registrados.
            </p>
          ) : (
            <ul className="list-disc space-y-1 pl-4 text-sm text-tradeo-text">
              {risks.map((risk, index) => (
                <li key={index} className="break-words whitespace-pre-wrap">
                  {risk}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <AgentCard
          title="Análisis técnico"
          output={agents.technical}
          icon={Activity}
        />
        <AgentCard title="Noticias" output={agents.news} icon={Newspaper} />
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function AnalysisPage() {
  const [symbol, setSymbol] = useState("");
  const [watchSymbols, setWatchSymbols] = useState<string[]>([]);
  const [watchError, setWatchError] = useState(false);
  const [running, setRunning] = useState(false);

  const [detail, setDetail] = useState<Thesis | null>(null);
  const [loadingThesisId, setLoadingThesisId] = useState<number | null>(null);

  const [theses, setTheses] = useState<ThesisSummary[]>([]);
  const [thesesStatus, setThesesStatus] = useState<LoadStatus>("loading");
  const [thesesError, setThesesError] = useState<UiError | null>(null);
  const [thesesWarning, setThesesWarning] = useState<UiError | null>(null);

  const [error, setError] = useState<UiError | null>(null);
  const [runBanner, setRunBanner] = useState<{
    message: string;
    alert: string | null;
    hasSignal: boolean;
  } | null>(null);

  const thesesRequestRef = useRef(0);
  const detailRequestRef = useRef(0);
  const hasThesesRef = useRef(false);
  const resultRef = useRef<HTMLDivElement>(null);

  const loadTheses = useCallback(async (silent = false) => {
    const requestId = ++thesesRequestRef.current;
    if (!silent) setThesesStatus("loading");
    setThesesWarning(null);
    try {
      const data = await api<{ theses?: unknown }>(
        "/api/analysis/theses?limit=20",
      );
      if (thesesRequestRef.current !== requestId) return;
      const rows = normalizeTheses(data?.theses);
      hasThesesRef.current = rows.length > 0;
      setTheses(rows);
      setThesesError(null);
      setThesesStatus("ready");
    } catch (err) {
      if (thesesRequestRef.current !== requestId) return;
      const ui = toUiError(err);
      if (silent) {
        // Refresco silencioso: la lista visible se conserva.
        setThesesWarning(ui);
        setThesesStatus((current) =>
          current === "loading" ? "ready" : current,
        );
        return;
      }
      if (hasThesesRef.current) {
        setThesesWarning(ui);
        setThesesStatus("ready");
      } else {
        setThesesError(ui);
        setThesesStatus("error");
      }
    }
  }, []);

  useEffect(() => {
    const load = async () => {
      await loadTheses();
    };
    void load();
  }, [loadTheses]);

  useEffect(() => {
    let active = true;
    api<WatchlistResponse>("/api/watchlist")
      .then((data) => {
        if (!active) return;
        setWatchSymbols(
          data.items
            .map((item) => item.symbol)
            .sort((a, b) => a.localeCompare(b)),
        );
      })
      .catch(() => {
        if (active) setWatchError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const detailId = detail?.id ?? null;

  useEffect(() => {
    if (detailId !== null) resultRef.current?.focus();
  }, [detailId]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanSymbol = symbol.trim().toUpperCase();
    if (!cleanSymbol) {
      setError({ message: "Introduce un símbolo (por ejemplo, AAPL)." });
      return;
    }

    const requestId = ++detailRequestRef.current;
    setRunning(true);
    setLoadingThesisId(null);
    setError(null);
    setRunBanner(null);
    try {
      const result = await api<Thesis>("/api/analysis/run", {
        method: "POST",
        body: JSON.stringify({ symbol: cleanSymbol }),
      });
      if (detailRequestRef.current !== requestId) return;
      const thesis = normalizeThesis(result);
      if (!thesis) {
        setError({
          message:
            "La respuesta del análisis no es válida. Inténtalo de nuevo.",
        });
        return;
      }
      // El aviso de análisis termina con el POST; el refresco es independiente.
      setRunning(false);
      setDetail(thesis);
      setSymbol(thesis.symbol);
      const signal = thesis.signal;
      const activeSignal =
        signal &&
        (signal.status === "created" || signal.status === "active")
          ? signal
          : null;
      const sentNotifications = thesis.notifications.filter(
        (item) => item.status === "sent",
      );
      const hasFailedNotification = thesis.notifications.some(
        (item) => item.status === "failed",
      );
      const channelLabels = Array.from(
        new Set(
          sentNotifications.map((item) =>
            item.channel === "inapp"
              ? "in-app"
              : item.channel === "telegram"
                ? "Telegram"
                : item.channel,
          ),
        ),
      );
      let alert: string | null = null;
      if (hasFailedNotification) {
        alert = "Alerta in-app; Telegram falló.";
      } else if (sentNotifications.length > 0) {
        alert = `Alerta enviada (${
          channelLabels.length > 0
            ? channelLabels.join(" / ")
            : "in-app/Telegram"
        }).`;
      }
      setRunBanner({
        message: activeSignal
          ? `Señal simulada creada: compra ${fmtQty(
              activeSignal.size_qty,
            )} uds a ${fmtMoney(activeSignal.entry)}; ${
              thesis.position
                ? "posición paper abierta"
                : "sin posición abierta"
            }.`
          : "Sin señal nueva (gate/anti-spam/posición).",
        alert,
        hasSignal: activeSignal !== null,
      });
      void loadTheses(true);
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setError(toUiError(err));
    } finally {
      if (detailRequestRef.current === requestId) setRunning(false);
    }
  };

  const openThesis = async (id: number) => {
    const requestId = ++detailRequestRef.current;
    setLoadingThesisId(id);
    setError(null);
    setRunBanner(null);
    try {
      const result = await api<Thesis>(`/api/analysis/theses/${id}`);
      if (detailRequestRef.current !== requestId) return;
      const thesis = normalizeThesis(result);
      if (!thesis) {
        setError({
          message:
            "La respuesta del análisis no es válida. Inténtalo de nuevo.",
        });
        return;
      }
      setDetail(thesis);
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setError(toUiError(err));
    } finally {
      // Solo se limpia el spinner si sigue siendo la misma carga.
      setLoadingThesisId((current) => (current === id ? null : current));
    }
  };

  const canAnalyze = useMemo(() => symbol.trim().length > 0, [symbol]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-tradeo-text">
          Mesa de análisis
        </h1>
        <p className="text-tradeo-muted">
          Guía de análisis con agentes técnico y de noticias. No ejecuta
          órdenes ni sustituye tu criterio.
        </p>
      </div>

      <Card className="p-5">
        <form onSubmit={submit} noValidate className="space-y-3" aria-busy={running}>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Field
                label="Símbolo"
                id="analysis-symbol"
                value={symbol}
                onChange={(value) => setSymbol(value.toUpperCase())}
                placeholder="ej. AAPL"
                list="analysis-symbols"
                disabled={running}
                helper={
                  watchError
                    ? "Watchlist no disponible; escribe el símbolo manualmente."
                    : "Texto libre o elige un símbolo de la watchlist."
                }
              />
              <datalist id="analysis-symbols">
                {watchSymbols.map((item) => (
                  <option key={item} value={item} />
                ))}
              </datalist>
            </div>
            <Button
              type="submit"
              className="h-[38px] w-full sm:w-auto sm:min-w-[170px]"
              disabled={running || loadingThesisId !== null || !canAnalyze}
            >
              <Play className="w-4 h-4 mr-1" aria-hidden="true" />
              {running ? "Analizando..." : "Analizar"}
            </Button>
          </div>
          {running && (
            <p
              className="flex items-center gap-2 text-sm text-tradeo-accent"
              role="status"
            >
              <span
                className="h-2 w-2 animate-pulse rounded-full bg-tradeo-accent"
                aria-hidden="true"
              />
              Analizando: técnico → noticias → síntesis
            </p>
          )}
        </form>
      </Card>

      {error && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          <p>{error.message}</p>
          {error.detail && (
            <details className="mt-2">
              <summary className="cursor-pointer text-xs text-red-300/80">
                Detalle técnico
              </summary>
              <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                {error.detail}
              </p>
            </details>
          )}
        </div>
      )}
      {runBanner && (
        <div
          className={`rounded-lg border p-3 text-sm ${
            runBanner.hasSignal
              ? "border-green-500/30 bg-green-500/10 text-green-300"
              : "border-amber-500/30 bg-amber-500/10 text-amber-300"
          }`}
          role="status"
        >
          <p>{runBanner.message}</p>
          {runBanner.alert && (
            <p className="mt-1 text-xs opacity-90">{runBanner.alert}</p>
          )}
          {runBanner.hasSignal && (
            <Link
              href="/portfolio"
              className="mt-2 inline-block text-sm font-medium underline underline-offset-2 hover:text-tradeo-accent focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
            >
              Ver portafolio
            </Link>
          )}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div
          ref={resultRef}
          tabIndex={-1}
          role="region"
          aria-label="Resultado del análisis"
          className="space-y-6 xl:col-span-2 outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
        >
          {detail ? (
            <ThesisResults detail={detail} />
          ) : (
            <Card className="p-8 text-center space-y-3">
              <Briefcase
                className="w-8 h-8 mx-auto text-tradeo-accent"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Aún no hay tesis seleccionada
              </p>
              <p className="text-sm text-tradeo-muted">
                Analiza un símbolo con el formulario o abre una tesis del
                historial para ver su detalle.
              </p>
            </Card>
          )}
        </div>

        <Card className="p-5 h-fit space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ScrollText
                className="w-4 h-4 text-tradeo-accent"
                aria-hidden="true"
              />
              <h2 className="font-semibold text-tradeo-text">Historial</h2>
            </div>
            <Button
              type="button"
              variant="ghost"
              className="px-2.5 py-1.5"
              onClick={() => void loadTheses()}
              disabled={thesesStatus === "loading" || running}
            >
              <RefreshCw
                className={`w-3.5 h-3.5 mr-1 ${
                  thesesStatus === "loading" ? "animate-spin" : ""
                }`}
                aria-hidden="true"
              />
              Actualizar
            </Button>
          </div>

          {thesesWarning && thesesStatus !== "error" && (
            <div
              className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-300"
              role="alert"
            >
              <p>
                No se pudo actualizar el historial: {thesesWarning.message}
              </p>
              {thesesWarning.detail && (
                <details>
                  <summary className="cursor-pointer text-amber-200/80">
                    Detalle técnico
                  </summary>
                  <p className="mt-1 break-all font-mono text-amber-200/80">
                    {thesesWarning.detail}
                  </p>
                </details>
              )}
              <Button
                type="button"
                variant="ghost"
                className="px-2.5 py-1.5"
                onClick={() => void loadTheses(true)}
              >
                Reintentar
              </Button>
            </div>
          )}

          {thesesStatus === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando historial...
            </p>
          ) : thesesStatus === "error" ? (
            <div
              className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>
                No se pudo cargar el historial:{" "}
                {thesesError?.message ?? "Error desconocido."}
              </p>
              {thesesError?.detail && (
                <details>
                  <summary className="cursor-pointer text-xs text-red-300/80">
                    Detalle técnico
                  </summary>
                  <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                    {thesesError.detail}
                  </p>
                </details>
              )}
              <Button
                type="button"
                variant="ghost"
                onClick={() => void loadTheses()}
              >
                Reintentar
              </Button>
            </div>
          ) : theses.length === 0 ? (
            <p className="text-sm text-tradeo-muted">
              Todavía no hay tesis guardadas. Analiza un símbolo para crear la
              primera.
            </p>
          ) : (
            <ul className="space-y-1">
              {theses.map((item) => {
                const active = detail?.id === item.id;
                const busy =
                  loadingThesisId === item.id || running;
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
                        <span className="font-medium text-tradeo-text truncate">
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
                        <span className={gate.text}>Gate: {gate.label}</span>
                      </p>
                      <p className="text-xs text-tradeo-muted">
                        {loadingThesisId === item.id
                          ? "Cargando tesis..."
                          : fmtDate(item.created_at)}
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
