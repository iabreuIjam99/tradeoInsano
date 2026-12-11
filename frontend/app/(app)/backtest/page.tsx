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
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import {
  FlaskConical,
  History,
  LineChart,
  Play,
  Trash2,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface ParamSpec {
  name: string;
  default: number;
  minimum: number;
  maximum: number;
}

interface Strategy {
  name: string;
  label: string;
  params: ParamSpec[];
}

interface Metrics {
  total_return?: number | null;
  cagr?: number | null;
  volatility?: number | null;
  sharpe?: number | null;
  sortino?: number | null;
  max_drawdown?: number | null;
  win_rate?: number | null;
  positive_days?: number | null;
  exposure?: number | null;
  turnover?: number | null;
  n_trades?: number | null;
  deflated_sharpe?: number | null;
}

interface Segment {
  train_end: number;
  start: number;
  end: number;
  metrics: Metrics;
}

interface EquityPoint {
  date: string;
  equity: number;
  cash: number;
  shares: number;
  close: number;
}

interface Benchmark {
  strategy: string;
  max_position_pct?: number;
  rebalance_threshold_pct?: number;
  metrics: Metrics;
}

type ParamValue = string | number | boolean | null;

interface RunDetail {
  id: number;
  symbol: string;
  strategy: string;
  params: Record<string, ParamValue>;
  initial_cash: number;
  data_hash: string;
  created_at: string | null;
  config?: Record<string, number | null>;
  n_trials?: number | null;
  engine_version?: string | null;
  metrics: Metrics;
  is_metrics: Metrics;
  oos_metrics: Metrics;
  segments: Segment[];
  benchmark: Benchmark | null;
  equity: EquityPoint[];
  trades_count: number;
}

interface RunSummary {
  id: number;
  symbol: string;
  strategy: string;
  params: Record<string, ParamValue>;
  created_at: string | null;
  data_hash: string;
  metrics: Metrics;
}

interface WatchlistResponse {
  items: Array<{ symbol: string }>;
}

/* ------------------------------------------------------------------ */
/* Utilidades                                                          */
/* ------------------------------------------------------------------ */

// Parámetros de ventana que la API exige enteros.
const INTEGER_PARAMS = new Set(["fast", "slow", "lookback"]);

type LoadStatus = "loading" | "ready" | "error";

const INPUT_CLASS =
  "w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed";

const MONEY_FORMAT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

// La API responde en inglés; se traducen los casos conocidos.
function localizeBacktestError(message: string): string {
  const notEnough = message.match(
    /^Not enough bars for (\S+) \(need (\d+)\)$/,
  );
  if (notEnough) {
    return `No hay datos suficientes para ${notEnough[1]} (se necesitan ${notEnough[2]} velas).`;
  }
  const warmup = message.match(
    /^Not enough bars for (\S+): (\S+) needs at least (\d+) bars to cover its warmup$/,
  );
  if (warmup) {
    return `${warmup[1]}: la estrategia ${warmup[2]} necesita al menos ${warmup[3]} velas para cubrir su warmup.`;
  }
  if (message === "Backtest run not found") {
    return "La ejecución ya no existe.";
  }
  if (message === "Symbol is required") {
    return "El símbolo es obligatorio.";
  }
  if (message === "fast must be < slow") {
    return "El periodo rápido (fast) debe ser menor que el lento (slow).";
  }
  if (message.startsWith("unknown strategy")) {
    return "La estrategia seleccionada no existe.";
  }
  if (message === "params must be a mapping") {
    return "Los parámetros enviados no son válidos.";
  }
  const range = message.match(/^(\w+) must be in \[(\S+), (\S+)\]$/);
  if (range) {
    return `El parámetro ${range[1]} debe estar entre ${range[2]} y ${range[3]}.`;
  }
  const integer = message.match(/^(\w+) must be an integer$/);
  if (integer) {
    return `El parámetro ${integer[1]} debe ser un número entero.`;
  }
  const numeric = message.match(/^(\w+) must be a finite number$/);
  if (numeric) {
    return `El parámetro ${numeric[1]} debe ser un número válido.`;
  }
  return message;
}

function fmtPct(
  value: number | null | undefined,
  digits = 2,
  signed = true,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const pct = value * 100;
  const sign = signed && pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(digits)}%`;
}

function fmtNum(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toFixed(digits);
}

function fmtInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return Math.round(value).toString();
}

function fmtMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return `$${MONEY_FORMAT.format(value)}`;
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

function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length >= 10 ? value.slice(0, 10) : value;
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

// El drawdown llega en magnitud positiva; solo se colorea si hay valor.
function drawdownTone(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value > 0 ? "text-red-400" : "text-tradeo-text";
}

function labelFor(strategies: Strategy[], name: string): string {
  return strategies.find((strategy) => strategy.name === name)?.label ?? name;
}

function equityDate(
  equity: EquityPoint[],
  index: number,
  fallback = "—",
): string {
  if (equity.length === 0) return fallback;
  const clamped = Math.min(Math.max(index, 0), equity.length - 1);
  return shortDate(equity[clamped]?.date);
}

function buildParamDefaults(
  strategies: Strategy[],
): Record<string, Record<string, string>> {
  const result: Record<string, Record<string, string>> = {};
  for (const strategy of strategies) {
    result[strategy.name] = Object.fromEntries(
      strategy.params.map((param) => [param.name, String(param.default)]),
    );
  }
  return result;
}

/* ------------------------------------------------------------------ */
/* Subcomponentes                                                      */
/* ------------------------------------------------------------------ */

function StatCard({
  label,
  value,
  tone = "text-tradeo-text",
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  return (
    <Card className="p-4">
      <p className="text-xs text-tradeo-muted">{label}</p>
      <p className={`mt-1 text-lg font-semibold tabular-nums ${tone}`}>
        {value}
      </p>
    </Card>
  );
}

function MetricsRows({ metrics }: { metrics: Metrics }) {
  const rows: Array<{ label: string; value: string; tone: string }> = [
    {
      label: "Retorno",
      value: fmtPct(metrics.total_return),
      tone: toneClass(metrics.total_return),
    },
    {
      label: "Sharpe",
      value: fmtNum(metrics.sharpe),
      tone: "text-tradeo-text",
    },
    {
      label: "Max DD",
      value: fmtPct(metrics.max_drawdown, 2, false),
      tone: drawdownTone(metrics.max_drawdown),
    },
  ];
  return (
    <dl className="mt-2 space-y-1 text-sm">
      {rows.map((row) => (
        <div key={row.label} className="flex items-center justify-between gap-2">
          <dt className="text-tradeo-muted">{row.label}</dt>
          <dd className={`tabular-nums ${row.tone}`}>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function EquityChart({ equity }: { equity: EquityPoint[] }) {
  const points = equity.filter((row) => Number.isFinite(row.equity));
  if (points.length < 2) {
    return (
      <p className="text-sm text-tradeo-muted">
        Curva de equity no disponible para esta ejecución.
      </p>
    );
  }

  const width = 900;
  const height = 260;
  const padding = { top: 16, right: 20, bottom: 30, left: 64 };
  const values = points.map((point) => point.equity);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  const padValue = span > 0 ? span * 0.08 : Math.max(Math.abs(max) * 0.02, 1);
  const low = min - padValue;
  const high = max + padValue;
  const innerWidth = width - padding.left - padding.right;
  const innerHeight = height - padding.top - padding.bottom;
  const baseline = padding.top + innerHeight;

  // Se muestrean como máximo ~400 vértices para mantener el SVG ligero.
  const step = Math.max(1, Math.ceil(points.length / 400));
  const sampled = points
    .map((point, index) => ({ point, index }))
    .filter(
      ({ index }) => index % step === 0 || index === points.length - 1,
    );

  const x = (index: number) =>
    padding.left + (index / (points.length - 1)) * innerWidth;
  const y = (value: number) =>
    padding.top + (1 - (value - low) / (high - low)) * innerHeight;

  const line = sampled
    .map(({ point, index }) => `${x(index).toFixed(2)},${y(point.equity).toFixed(2)}`)
    .join(" ");
  const area = `M ${x(0).toFixed(2)} ${baseline.toFixed(2)} L ${line} L ${x(
    points.length - 1,
  ).toFixed(2)} ${baseline.toFixed(2)} Z`;

  const ticks = [0, 1, 2, 3, 4];
  const labelIndices = Array.from(
    new Set([0, Math.floor((points.length - 1) / 2), points.length - 1]),
  );

  return (
    <div className="overflow-x-auto">
      <div className="min-w-[560px]">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-auto"
      role="img"
      aria-label={`Curva de equity de ${points.length} sesiones, desde ${fmtMoney(
        points[0].equity,
      )} hasta ${fmtMoney(points[points.length - 1].equity)}`}
    >
      {ticks.map((tick) => {
        const tickValue = low + (high - low) * (tick / (ticks.length - 1));
        const tickY = y(tickValue);
        return (
          <g key={tick}>
            <line
              x1={padding.left}
              x2={width - padding.right}
              y1={tickY}
              y2={tickY}
              stroke="var(--color-tradeo-border)"
              strokeWidth="1"
              strokeDasharray={tick === 0 ? undefined : "4 4"}
            />
            <text
              x={padding.left - 8}
              y={tickY + 4}
              textAnchor="end"
              fontSize="11"
              fill="var(--color-tradeo-muted)"
            >
              {fmtMoney(tickValue)}
            </text>
          </g>
        );
      })}
      <path d={area} fill="var(--color-tradeo-accent)" fillOpacity="0.12" />
      <polyline
        points={line}
        fill="none"
        stroke="var(--color-tradeo-accent)"
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      {labelIndices.map((index) => (
        <text
          key={index}
          x={x(index)}
          y={height - 8}
          textAnchor={
            index === 0
              ? "start"
              : index === points.length - 1
                ? "end"
                : "middle"
          }
          fontSize="11"
          fill="var(--color-tradeo-muted)"
        >
          {shortDate(points[index].date)}
        </text>
      ))}
        </svg>
      </div>
    </div>
  );
}

function FoldsTable({
  segments,
  equity,
}: {
  segments: Segment[];
  equity: EquityPoint[];
}) {
  if (segments.length === 0) {
    return (
      <p className="text-sm text-tradeo-muted">
        Sin folds walk-forward para esta ejecución.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-tradeo-muted">
          <tr>
            <th className="text-left px-2 py-2 font-medium">Fold</th>
            <th className="text-left px-2 py-2 font-medium">Train end</th>
            <th className="text-left px-2 py-2 font-medium">Inicio</th>
            <th className="text-left px-2 py-2 font-medium">Fin</th>
            <th className="text-right px-2 py-2 font-medium">Retorno</th>
            <th className="text-right px-2 py-2 font-medium">Sharpe</th>
            <th className="text-right px-2 py-2 font-medium">Max DD</th>
            <th className="text-right px-2 py-2 font-medium">Trades</th>
          </tr>
        </thead>
        <tbody>
          {segments.map((segment, index) => (
            <tr
              key={`${segment.train_end}-${segment.start}-${segment.end}`}
              className="border-t border-tradeo-border"
            >
              <td className="px-2 py-2 text-tradeo-muted">{index + 1}</td>
              <td className="px-2 py-2 text-tradeo-text tabular-nums">
                {equityDate(equity, segment.train_end - 1)}
              </td>
              <td className="px-2 py-2 text-tradeo-text tabular-nums">
                {equityDate(equity, segment.start)}
              </td>
              <td className="px-2 py-2 text-tradeo-text tabular-nums">
                {equityDate(equity, segment.end - 1)}
              </td>
              <td
                className={`px-2 py-2 text-right tabular-nums ${toneClass(
                  segment.metrics?.total_return,
                )}`}
              >
                {fmtPct(segment.metrics?.total_return)}
              </td>
              <td className="px-2 py-2 text-right text-tradeo-text tabular-nums">
                {fmtNum(segment.metrics?.sharpe)}
              </td>
              <td className={`px-2 py-2 text-right tabular-nums ${drawdownTone(segment.metrics?.max_drawdown)}`}>
                {fmtPct(segment.metrics?.max_drawdown, 2, false)}
              </td>
              <td className="px-2 py-2 text-right text-tradeo-muted tabular-nums">
                {fmtInt(segment.metrics?.n_trades)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RunResults({
  detail,
  strategies,
}: {
  detail: RunDetail;
  strategies: Strategy[];
}) {
  const equity = detail.equity ?? [];
  const firstDate = equity[0]?.date;
  const lastDate = equity[equity.length - 1]?.date;
  const label = labelFor(strategies, detail.strategy);
  const params = detail.params ?? {};
  const metrics = detail.metrics ?? {};
  const config = detail.config ?? {};
  const benchmarkMetrics = detail.benchmark?.metrics;
  const lastEquity = equity[equity.length - 1]?.equity;
  const hasConfig = Object.keys(config).length > 0;

  return (
    <>
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-tradeo-text">
              {detail.symbol} · {label}
            </h2>
            <p className="text-sm text-tradeo-muted">
              {shortDate(firstDate)} → {shortDate(lastDate)} ·{" "}
              {equity.length} sesiones · cash inicial{" "}
              {fmtMoney(detail.initial_cash)}
            </p>
            {hasConfig && (
              <p className="text-xs text-tradeo-muted">
                Máx. posición{" "}
                {fmtPct(config.max_position_pct, 0, false)} · costos{" "}
                {fmtNum(config.commission_bps, 1)} bps comisión +{" "}
                {fmtNum(config.spread_bps, 1)} bps spread +{" "}
                {fmtNum(config.slippage_bps, 1)} bps slippage
              </p>
            )}
          </div>
          <div className="text-right text-xs text-tradeo-muted space-y-0.5">
            <p>
              #{detail.id} · {fmtDate(detail.created_at)}
            </p>
            <p title={detail.data_hash}>
              data_hash {shortHash(detail.data_hash)}
            </p>
          </div>
        </div>
        {Object.keys(params).length > 0 && (
          <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            {Object.entries(params).map(([name, value]) => (
              <div key={name} className="flex items-center gap-1.5">
                <dt className="text-tradeo-muted">{name}</dt>
                <dd className="text-tradeo-text tabular-nums">
                  {String(value)}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </Card>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <StatCard
          label="Retorno total"
          value={fmtPct(metrics.total_return)}
          tone={toneClass(metrics.total_return)}
        />
        <StatCard
          label="CAGR"
          value={fmtPct(metrics.cagr)}
          tone={toneClass(metrics.cagr)}
        />
        <StatCard label="Sharpe" value={fmtNum(metrics.sharpe)} />
        <StatCard
          label="Max drawdown"
          value={fmtPct(metrics.max_drawdown, 2, false)}
          tone={drawdownTone(metrics.max_drawdown)}
        />
        <StatCard
          label="Win rate (trades)"
          value={fmtPct(metrics.win_rate, 1, false)}
        />
        <StatCard
          label="Días positivos"
          value={fmtPct(metrics.positive_days, 1, false)}
        />
        <StatCard
          label="Exposición"
          value={fmtPct(metrics.exposure, 1, false)}
        />
        <StatCard
          label="Deflated Sharpe (prob.)"
          value={fmtPct(metrics.deflated_sharpe, 1, false)}
        />
        <StatCard label="Trades" value={fmtInt(detail.trades_count)} />
      </div>

      <Card className="p-5 space-y-3">
        <h2 className="font-semibold text-tradeo-text">Comparación vs SPY</h2>
        {detail.benchmark && benchmarkMetrics ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-tradeo-muted">
                <tr>
                  <th className="text-left px-2 py-2 font-medium">Métrica</th>
                  <th className="text-right px-2 py-2 font-medium">
                    {detail.symbol}
                  </th>
                  <th className="text-right px-2 py-2 font-medium">
                    SPY 100% buy &amp; hold
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-t border-tradeo-border">
                  <td className="px-2 py-2 text-tradeo-muted">
                    Retorno total
                  </td>
                  <td
                    className={`px-2 py-2 text-right tabular-nums ${toneClass(
                      metrics.total_return,
                    )}`}
                  >
                    {fmtPct(metrics.total_return)}
                  </td>
                  <td
                    className={`px-2 py-2 text-right tabular-nums ${toneClass(
                      benchmarkMetrics.total_return,
                    )}`}
                  >
                    {fmtPct(benchmarkMetrics.total_return)}
                  </td>
                </tr>
                <tr className="border-t border-tradeo-border">
                  <td className="px-2 py-2 text-tradeo-muted">Sharpe</td>
                  <td className="px-2 py-2 text-right text-tradeo-text tabular-nums">
                    {fmtNum(metrics.sharpe)}
                  </td>
                  <td className="px-2 py-2 text-right text-tradeo-text tabular-nums">
                    {fmtNum(benchmarkMetrics.sharpe)}
                  </td>
                </tr>
                <tr className="border-t border-tradeo-border">
                  <td className="px-2 py-2 text-tradeo-muted">Max drawdown</td>
                  <td className={`px-2 py-2 text-right tabular-nums ${drawdownTone(metrics.max_drawdown)}`}>
                    {fmtPct(metrics.max_drawdown, 2, false)}
                  </td>
                  <td className={`px-2 py-2 text-right tabular-nums ${drawdownTone(benchmarkMetrics.max_drawdown)}`}>
                    {fmtPct(benchmarkMetrics.max_drawdown, 2, false)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-tradeo-muted">
            Sin datos de SPY en el rango del backtest; no hay comparación
            disponible.
          </p>
        )}
      </Card>

      <Card className="p-5 space-y-4">
        <h2 className="font-semibold text-tradeo-text">
          In-sample vs out-of-sample
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-4">
            <p className="text-sm font-medium text-tradeo-text">In-sample</p>
            <MetricsRows metrics={detail.is_metrics ?? {}} />
          </div>
          <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-4">
            <p className="text-sm font-medium text-tradeo-text">
              Out-of-sample
            </p>
            <MetricsRows metrics={detail.oos_metrics ?? {}} />
          </div>
        </div>
      </Card>

      <Card className="p-5 space-y-3">
        <h2 className="font-semibold text-tradeo-text">
          Folds walk-forward
        </h2>
        <FoldsTable segments={detail.segments ?? []} equity={equity} />
      </Card>

      <Card className="p-5 space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold text-tradeo-text">Curva de equity</h2>
          <p className="text-xs text-tradeo-muted">
            Valor final: {fmtMoney(lastEquity)}
          </p>
        </div>
        <EquityChart equity={equity} />
      </Card>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function BacktestPage() {
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [watchSymbols, setWatchSymbols] = useState<string[]>([]);
  const [catalogStatus, setCatalogStatus] = useState<LoadStatus>("loading");
  const [catalogError, setCatalogError] = useState("");
  const [strategy, setStrategy] = useState("");
  const [paramValues, setParamValues] = useState<
    Record<string, Record<string, string>>
  >({});
  const [symbol, setSymbol] = useState("");
  const [initialCash, setInitialCash] = useState("10000");
  const [running, setRunning] = useState(false);

  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [loadingRunId, setLoadingRunId] = useState<number | null>(null);

  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runsStatus, setRunsStatus] = useState<LoadStatus>("loading");
  const [runsError, setRunsError] = useState("");
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [watchError, setWatchError] = useState(false);

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const catalogRequestRef = useRef(0);
  const runsRequestRef = useRef(0);
  const detailRequestRef = useRef(0);
  const removeRequestRef = useRef(0);

  const loadingCatalog = catalogStatus === "loading";

  const currentStrategy = useMemo(
    () => strategies.find((item) => item.name === strategy) ?? null,
    [strategies, strategy],
  );
  const currentParams = currentStrategy
    ? paramValues[currentStrategy.name] ?? {}
    : {};

  const loadCatalog = useCallback(async () => {
    const requestId = ++catalogRequestRef.current;
    setCatalogStatus("loading");
    setCatalogError("");
    try {
      const data = await api<{ strategies: Strategy[] }>(
        "/api/backtest/strategies",
      );
      if (catalogRequestRef.current !== requestId) return;
      setStrategies(data.strategies);
      setStrategy((current) => current || data.strategies[0]?.name || "");
      setParamValues(buildParamDefaults(data.strategies));
      setCatalogStatus("ready");
    } catch (err) {
      if (catalogRequestRef.current !== requestId) return;
      setCatalogError(errorMessage(err));
      setCatalogStatus("error");
    }
  }, []);

  const loadRuns = useCallback(async (silent = false) => {
    const requestId = ++runsRequestRef.current;
    if (!silent) setRunsStatus("loading");
    setRunsError("");
    try {
      const data = await api<{ runs: RunSummary[] }>(
        "/api/backtest/runs?limit=20",
      );
      if (runsRequestRef.current !== requestId) return;
      setRuns(data.runs);
      setRunsStatus("ready");
    } catch (err) {
      if (runsRequestRef.current !== requestId) return;
      setRunsError(errorMessage(err));
      setRunsStatus("error");
      throw err;
    }
  }, []);

  const retryRuns = useCallback(() => {
    // loadRuns already stores the error state; swallow the rejection so the
    // retry button never leaves an unhandled promise.
    void loadRuns().catch(() => {});
  }, [loadRuns]);

  useEffect(() => {
    const load = async () => {
      await loadCatalog();
    };
    void load();
  }, [loadCatalog]);

  useEffect(() => {
    let active = true;
    api<WatchlistResponse>("/api/watchlist")
      .then((data) => {
        if (!active) return;
        setWatchSymbols(
          data.items.map((item) => item.symbol).sort((a, b) => a.localeCompare(b)),
        );
      })
      .catch(() => {
        if (active) setWatchError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const load = async () => {
      try {
        await loadRuns();
      } catch {
        // loadRuns ya dejó runsStatus en "error" para mostrar el reintento.
      }
    };
    void load();
  }, [loadRuns]);

  const updateParam = (name: string, value: string) => {
    if (!currentStrategy) return;
    const strategyName = currentStrategy.name;
    setParamValues((prev) => ({
      ...prev,
      [strategyName]: { ...(prev[strategyName] ?? {}), [name]: value },
    }));
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!currentStrategy) {
      setError("Selecciona una estrategia para ejecutar el backtest.");
      return;
    }
    const cleanSymbol = symbol.trim().toUpperCase();
    if (!cleanSymbol) {
      setError("Introduce un símbolo (por ejemplo, AAPL).");
      return;
    }
    const cashRaw = initialCash.trim();
    if (cashRaw === "") {
      setError("El cash inicial es obligatorio.");
      return;
    }
    const cash = Number(cashRaw.replace(",", "."));
    if (!Number.isFinite(cash) || cash <= 0) {
      setError("El cash inicial debe ser un número mayor que cero.");
      return;
    }

    const params: Record<string, number> = {};
    for (const spec of currentStrategy.params) {
      const raw = (currentParams[spec.name] ?? String(spec.default)).trim();
      if (raw === "") {
        setError(`Parámetro ${spec.name}: no puede estar vacío.`);
        return;
      }
      const value = Number(raw.replace(",", "."));
      if (!Number.isFinite(value)) {
        setError(`Parámetro ${spec.name}: introduce un número válido.`);
        return;
      }
      if (value < spec.minimum || value > spec.maximum) {
        setError(
          `Parámetro ${spec.name}: debe estar entre ${spec.minimum} y ${spec.maximum}.`,
        );
        return;
      }
      if (INTEGER_PARAMS.has(spec.name) && !Number.isInteger(value)) {
        setError(`Parámetro ${spec.name}: debe ser un número entero.`);
        return;
      }
      params[spec.name] = value;
    }

    setRunning(true);
    setLoadingRunId(null);
    setError("");
    setNotice("");
    const requestId = ++detailRequestRef.current;
    try {
      const result = await api<RunDetail>("/api/backtest/run", {
        method: "POST",
        body: JSON.stringify({
          symbol: cleanSymbol,
          strategy: currentStrategy.name,
          params,
          initial_cash: cash,
        }),
      });
      if (detailRequestRef.current !== requestId) return;
      setDetail(result);
      setSymbol(cleanSymbol);
      setNotice(`Backtest #${result.id} ejecutado sobre ${result.symbol}.`);
      try {
        await loadRuns(true);
      } catch (err) {
        if (detailRequestRef.current !== requestId) return;
        setError(
          `El backtest terminó, pero no se pudo actualizar el historial: ${errorMessage(
            err,
          )}`,
        );
      }
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setError(localizeBacktestError(errorMessage(err)));
    } finally {
      if (detailRequestRef.current === requestId) setRunning(false);
    }
  };

  const openRun = async (id: number) => {
    const requestId = ++detailRequestRef.current;
    setLoadingRunId(id);
    setError("");
    setNotice("");
    try {
      const result = await api<RunDetail>(`/api/backtest/runs/${id}`);
      if (detailRequestRef.current !== requestId) return;
      setDetail(result);
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setError(localizeBacktestError(errorMessage(err)));
    } finally {
      if (detailRequestRef.current === requestId) setLoadingRunId(null);
    }
  };

  const removeRun = async (run: RunSummary) => {
    const confirmed = window.confirm(
      `¿Eliminar la ejecución #${run.id} de ${run.symbol}? Esta acción no se puede deshacer.`,
    );
    if (!confirmed) return;
    const requestId = ++removeRequestRef.current;
    setDeletingId(run.id);
    setError("");
    setNotice("");
    try {
      await api<unknown>(`/api/backtest/runs/${run.id}`, {
        method: "DELETE",
      });
      if (removeRequestRef.current !== requestId) return;
      setDetail((current) => (current?.id === run.id ? null : current));
      setNotice(`Ejecución #${run.id} eliminada.`);
      await loadRuns(true);
    } catch (err) {
      if (removeRequestRef.current !== requestId) return;
      setError(localizeBacktestError(errorMessage(err)));
    } finally {
      if (removeRequestRef.current === requestId) setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-tradeo-text">Backtest</h1>
        <p className="text-tradeo-muted">
          Simulación event-driven sobre datos históricos. No se ejecutan
          órdenes reales.
        </p>
      </div>

      <Card className="p-5">
        <form onSubmit={submit} noValidate className="space-y-4" aria-busy={running}>
          {catalogStatus === "error" && (
            <div
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>
                No se pudo cargar el catálogo de estrategias: {catalogError}
              </p>
              <Button
                type="button"
                variant="ghost"
                onClick={() => void loadCatalog()}
              >
                Reintentar
              </Button>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <div>
              <Field
                label="Símbolo"
                id="backtest-symbol"
                value={symbol}
                onChange={(value) => setSymbol(value.toUpperCase())}
                placeholder="ej. AAPL"
                list="backtest-symbols"
                disabled={running}
                helper={
                  watchError
                    ? "Watchlist no disponible; escribe el símbolo manualmente."
                    : "Texto libre o elige un símbolo de la watchlist."
                }
              />
              <datalist id="backtest-symbols">
                {watchSymbols.map((item) => (
                  <option key={item} value={item} />
                ))}
              </datalist>
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="backtest-strategy"
                className="block text-sm font-medium text-tradeo-text"
              >
                Estrategia
              </label>
              <select
                id="backtest-strategy"
                value={strategy}
                onChange={(event) => setStrategy(event.currentTarget.value)}
                disabled={running || loadingCatalog || strategies.length === 0}
                className={INPUT_CLASS}
              >
                {strategies.length === 0 && (
                  <option value="">
                    {loadingCatalog ? "Cargando…" : "Sin estrategias"}
                  </option>
                )}
                {strategies.map((item) => (
                  <option key={item.name} value={item.name}>
                    {item.label}
                  </option>
                ))}
              </select>
              <p className="text-sm text-tradeo-muted">
                Catálogo fijo del motor de backtest.
              </p>
            </div>

            <Field
              label="Cash inicial"
              id="backtest-cash"
              type="number"
              value={initialCash}
              onChange={setInitialCash}
              disabled={running}
              helper="Capital de partida en USD."
            />
          </div>

          {currentStrategy && currentStrategy.params.length > 0 && (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {currentStrategy.params.map((spec) => (
                <div key={spec.name} className="space-y-1.5">
                  <label
                    htmlFor={`backtest-param-${spec.name}`}
                    className="block text-sm font-medium text-tradeo-text"
                  >
                    {spec.name}
                  </label>
                  <input
                    id={`backtest-param-${spec.name}`}
                    type="number"
                    min={spec.minimum}
                    max={spec.maximum}
                    step={INTEGER_PARAMS.has(spec.name) ? 1 : "any"}
                    value={currentParams[spec.name] ?? String(spec.default)}
                    onChange={(event) =>
                      updateParam(spec.name, event.currentTarget.value)
                    }
                    disabled={running}
                    className={INPUT_CLASS}
                  />
                  <p className="text-sm text-tradeo-muted">
                    Entre {spec.minimum} y {spec.maximum}
                    {INTEGER_PARAMS.has(spec.name) ? " · entero" : ""}
                  </p>
                </div>
              ))}
            </div>
          )}

          <div className="flex justify-end">
            <Button
              type="submit"
              className="w-full sm:w-auto sm:min-w-[200px] h-[38px]"
              disabled={running || loadingCatalog || !currentStrategy}
            >
              <Play className="w-4 h-4 mr-1" aria-hidden="true" />
              {running ? "Ejecutando..." : "Ejecutar backtest"}
            </Button>
          </div>
        </form>
      </Card>

      {error && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          {error}
        </div>
      )}
      {notice && (
        <div
          className="rounded-lg border border-green-500/30 bg-green-500/10 p-3 text-sm text-green-400"
          role="status"
        >
          {notice}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          {detail ? (
            <RunResults detail={detail} strategies={strategies} />
          ) : (
            <Card className="p-8 text-center space-y-3">
              <LineChart
                className="w-8 h-8 mx-auto text-tradeo-accent"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Aún no hay resultados
              </p>
              <p className="text-sm text-tradeo-muted">
                Ejecuta un backtest con el formulario o selecciona una
                ejecución del historial para ver sus métricas.
              </p>
            </Card>
          )}
        </div>

        <Card className="p-5 h-fit space-y-4">
          <div className="flex items-center gap-2">
            <History
              className="w-4 h-4 text-tradeo-accent"
              aria-hidden="true"
            />
            <h2 className="font-semibold text-tradeo-text">Historial</h2>
          </div>

          {runsStatus === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando historial...
            </p>
          ) : runsStatus === "error" ? (
            <div
              className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>No se pudo cargar el historial: {runsError}</p>
              <Button
                type="button"
                variant="ghost"
                onClick={retryRuns}
              >
                Reintentar
              </Button>
            </div>
          ) : runs.length === 0 ? (
            <p className="text-sm text-tradeo-muted">
              Todavía no hay ejecuciones guardadas.
            </p>
          ) : (
            <ul className="space-y-1">
              {runs.map((run) => {
                const active = detail?.id === run.id;
                const busy =
                  loadingRunId === run.id || deletingId === run.id;
                return (
                  <li
                    key={run.id}
                    className={`flex items-stretch gap-1 rounded-lg border ${
                      active
                        ? "border-tradeo-accent bg-[#151519]"
                        : "border-transparent hover:bg-[#151519]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => void openRun(run.id)}
                      disabled={busy || running}
                      aria-pressed={active}
                      className="flex-1 min-w-0 rounded-lg px-3 py-2 text-left focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent disabled:opacity-60"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-tradeo-text truncate">
                          {run.symbol}
                        </span>
                        <span
                          className={`text-sm tabular-nums ${toneClass(
                            run.metrics?.total_return,
                          )}`}
                        >
                          {fmtPct(run.metrics?.total_return)}
                        </span>
                      </div>
                      <p className="text-xs text-tradeo-muted truncate">
                        {labelFor(strategies, run.strategy)} · Sharpe{" "}
                        {fmtNum(run.metrics?.sharpe)}
                      </p>
                      <p className="text-xs text-tradeo-muted">
                        {loadingRunId === run.id
                          ? "Cargando detalle..."
                          : fmtDate(run.created_at)}
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => void removeRun(run)}
                      disabled={busy || running}
                      aria-label={`Eliminar ejecución ${run.id} de ${run.symbol}`}
                      className="shrink-0 rounded-lg px-2 text-tradeo-muted hover:text-red-400 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent disabled:opacity-50"
                    >
                      <Trash2 className="w-4 h-4" aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          <p className="flex items-center gap-1.5 text-xs text-tradeo-muted">
            <FlaskConical className="w-3.5 h-3.5" aria-hidden="true" />
            Últimas 20 ejecuciones.
          </p>
        </Card>
      </div>
    </div>
  );
}
