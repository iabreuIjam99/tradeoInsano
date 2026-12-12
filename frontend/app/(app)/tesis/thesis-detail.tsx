"use client";

import { Card } from "@/components/card";
import {
  ACTION_META,
  EVIDENCE_LABELS,
  GATE_META,
  asBoolean,
  asNullableString,
  asNumber,
  asString,
  fmtDate,
  fmtHorizon,
  fmtMoney,
  fmtNum,
  fmtPct,
  fmtQty,
  isRecord,
  localizeGateReason,
  metaFor,
  pnlTone,
  positionStatusLabel,
  signalStatusLabel,
  stringList,
} from "./format";

export interface EvidenceItem {
  kind: string;
  ref: string;
  detail: string;
  model: string | null;
  image_hash: string | null;
}

interface BacktestMetrics {
  total_return: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  deflated_sharpe: number | null;
  n_trades: number | null;
}

interface BacktestSnapshot {
  id: number | null;
  strategy: string | null;
  metrics: BacktestMetrics;
  is_metrics: BacktestMetrics;
  oos_metrics: BacktestMetrics;
  segments: number | null;
  data_hash: string | null;
  created_at: string | null;
  n_trials: number | null;
}

interface DetailSignal {
  id: number;
  symbol: string;
  action: string;
  entry: number | null;
  stop: number | null;
  target: number | null;
  confidence: number | null;
  size_qty: number | null;
  risk_dollars: number | null;
  status: string;
  created_at: string | null;
}

interface DetailPosition {
  id: number;
  symbol: string;
  quantity: number | null;
  entry_price: number | null;
  stop: number | null;
  target: number | null;
  status: string;
  entry_date: string | null;
}

interface DetailOutcome {
  status: string;
  current_price: number | null;
  pnl: number | null;
  pnl_pct: number | null;
  as_of: string | null;
  reason: string | null;
}

export interface ThesisDetail {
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
  gate_status: string;
  gate_reasons: string[];
  rr: number | null;
  model: string | null;
  created_at: string | null;
  as_of: string | null;
  stale: boolean | null;
  backtest_run_id: number | null;
  backtest: BacktestSnapshot | null;
  signal: DetailSignal | null;
  position: DetailPosition | null;
  outcome: DetailOutcome | null;
}

function normalizeEvidenceItem(value: unknown): EvidenceItem | null {
  if (!isRecord(value)) return null;
  const kind = asNullableString(value.kind);
  if (!kind) return null;
  return {
    kind,
    ref: asString(value.ref),
    detail: asString(value.detail),
    model: asNullableString(value.model),
    image_hash: asNullableString(value.image_hash),
  };
}

function normalizeEvidenceList(value: unknown): EvidenceItem[] {
  if (!Array.isArray(value)) return [];
  const items: EvidenceItem[] = [];
  for (const row of value) {
    const item = normalizeEvidenceItem(row);
    if (item) items.push(item);
  }
  return items;
}

function normalizeBacktestMetrics(value: unknown): BacktestMetrics {
  if (!isRecord(value)) {
    return {
      total_return: null,
      sharpe: null,
      max_drawdown: null,
      deflated_sharpe: null,
      n_trades: null,
    };
  }
  return {
    total_return: asNumber(value.total_return),
    sharpe: asNumber(value.sharpe),
    max_drawdown: asNumber(value.max_drawdown),
    deflated_sharpe: asNumber(value.deflated_sharpe),
    n_trades: asNumber(value.n_trades),
  };
}

function normalizeSegmentCount(value: unknown): number | null {
  return Array.isArray(value) ? value.length : null;
}

function normalizeBacktest(value: unknown): BacktestSnapshot | null {
  if (!isRecord(value)) return null;
  return {
    id: asNumber(value.id),
    strategy: asNullableString(value.strategy),
    metrics: normalizeBacktestMetrics(value.metrics),
    is_metrics: normalizeBacktestMetrics(value.is_metrics),
    oos_metrics: normalizeBacktestMetrics(value.oos_metrics),
    segments: normalizeSegmentCount(value.segments),
    data_hash: asNullableString(value.data_hash),
    created_at: asNullableString(value.created_at),
    n_trials: asNumber(value.n_trials),
  };
}

function normalizeSignal(value: unknown): DetailSignal | null {
  if (!isRecord(value)) return null;
  const id = asNumber(value.id);
  if (id === null) return null;
  return {
    id,
    symbol: asString(value.symbol),
    action: asString(value.action),
    entry: asNumber(value.entry),
    stop: asNumber(value.stop),
    target: asNumber(value.target),
    confidence: asNumber(value.confidence),
    size_qty: asNumber(value.size_qty),
    risk_dollars: asNumber(value.risk_dollars),
    status: asString(value.status),
    created_at: asNullableString(value.created_at),
  };
}

function normalizePosition(value: unknown): DetailPosition | null {
  if (!isRecord(value)) return null;
  const id = asNumber(value.id);
  if (id === null) return null;
  return {
    id,
    symbol: asString(value.symbol),
    quantity: asNumber(value.quantity),
    entry_price: asNumber(value.entry_price),
    stop: asNumber(value.stop),
    target: asNumber(value.target),
    status: asString(value.status),
    entry_date: asNullableString(value.entry_date),
  };
}

function normalizeOutcome(value: unknown): DetailOutcome | null {
  if (!isRecord(value)) return null;
  return {
    status: asString(value.status, "open"),
    current_price: asNumber(value.current_price),
    pnl: asNumber(value.pnl),
    pnl_pct: asNumber(value.pnl_pct),
    as_of: asNullableString(value.as_of),
    reason: asNullableString(value.reason),
  };
}

export function normalizeThesisDetail(value: unknown): ThesisDetail | null {
  if (!isRecord(value)) return null;
  const id = asNumber(value.id);
  const symbol = asNullableString(value.symbol);
  if (id === null || !symbol) return null;

  const evidence = normalizeEvidenceList(value.evidence);
  const chart = normalizeEvidenceItem(value.chart_vision);
  const mergedEvidence =
    chart &&
    !evidence.some(
      (item) => item.kind === chart.kind && item.ref === chart.ref,
    )
      ? [chart, ...evidence]
      : evidence;

  return {
    id,
    symbol,
    action: asString(value.action),
    confidence: asNumber(value.confidence),
    entry: asNumber(value.entry),
    stop: asNumber(value.stop),
    target: asNumber(value.target),
    horizon_days: asNumber(value.horizon_days),
    thesis: asString(value.thesis),
    evidence: mergedEvidence,
    risks: stringList(value.risks),
    gate_status: asString(value.gate_status),
    gate_reasons: stringList(value.gate_reasons),
    rr: asNumber(value.rr),
    model: asNullableString(value.model),
    created_at: asNullableString(value.created_at),
    as_of: asNullableString(value.as_of),
    stale: asBoolean(value.stale),
    backtest_run_id: asNumber(value.backtest_run_id),
    backtest: normalizeBacktest(value.backtest),
    signal: normalizeSignal(value.signal),
    position: normalizePosition(value.position),
    outcome: normalizeOutcome(value.outcome),
  };
}

/* ------------------------------------------------------------------ */
/* Presentación                                                        */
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

function shortHash(value: string | null): string {
  if (!value) return "—";
  return value.length > 12 ? `${value.slice(0, 12)}…` : value;
}

export function ThesisDetailView({ detail }: { detail: ThesisDetail }) {
  const action = metaFor(ACTION_META, detail.action);
  const gate = metaFor(GATE_META, detail.gate_status);
  const signal = detail.signal;
  const position = detail.position;
  const outcome = detail.outcome;
  const backtest = detail.backtest;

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
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <MiniStat label="Confianza" value={fmtPct(detail.confidence)} />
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
            <dd className="break-all text-tradeo-text">
              {detail.model || "—"}
            </dd>
          </div>
        </dl>

        <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-3">
          <p className="text-xs font-medium uppercase tracking-wide text-tradeo-muted">
            Motivos del gate
          </p>
          {detail.gate_reasons.length > 0 ? (
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-sm text-tradeo-text">
              {detail.gate_reasons.map((reason, index) => (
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
          <p className="mt-2 border-t border-tradeo-border pt-2 text-xs text-tradeo-muted">
            Evidencia del gate:{" "}
            {backtest ? (
              <>
                <span className="text-tradeo-text">
                  {backtest.strategy || "—"}
                </span>{" "}
                · {backtest.segments ?? "—"} pliegues OOS ·{" "}
                <span className="tabular-nums">
                  {fmtNum(backtest.metrics.n_trades, 0)}
                </span>{" "}
                operaciones ·{" "}
                <span
                  className="break-all font-mono"
                  title={backtest.data_hash ?? undefined}
                >
                  {shortHash(backtest.data_hash)}
                </span>{" "}
                · {fmtDate(backtest.created_at)} ·{" "}
                <a
                  href="#tesis-backtest"
                  className="text-tradeo-accent hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
                >
                  Ver detalle
                </a>
              </>
            ) : (
              "sin backtest registrado."
            )}
          </p>
        </div>
      </Card>

      <Card className="p-5 space-y-2">
        <h2 className="font-semibold text-tradeo-text">Tesis</h2>
        <p className="whitespace-pre-wrap break-words text-sm text-tradeo-text">
          {detail.thesis || "—"}
        </p>
      </Card>

      <div id="tesis-backtest" className="scroll-mt-6">
        <Card className="p-5 space-y-4">
          <div>
            <h2 className="font-semibold text-tradeo-text">Backtest</h2>
            {backtest ? (
              <p className="mt-0.5 text-xs text-tradeo-muted">
                #{backtest.id ?? detail.backtest_run_id ?? "—"} ·{" "}
                {backtest.strategy || "—"}
                {backtest.segments !== null
                  ? ` · ${backtest.segments} pliegues OOS`
                  : ""}
              </p>
            ) : (
              <p className="mt-0.5 text-xs text-tradeo-muted">
                Sin backtest asociado: el gate no puede aprobar sin evidencia
                cuantitativa.
              </p>
            )}
          </div>

          {backtest && (
            <>
              <section className="space-y-2" aria-label="Muestra completa">
                <h3 className="text-xs font-medium uppercase tracking-wide text-tradeo-muted">
                  Muestra completa
                </h3>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <MiniStat
                    label="Retorno total"
                    value={fmtPct(backtest.metrics.total_return)}
                    tone={pnlTone(backtest.metrics.total_return)}
                  />
                  <MiniStat
                    label="Sharpe"
                    value={fmtNum(backtest.metrics.sharpe)}
                  />
                  <MiniStat
                    label="Máx. drawdown"
                    value={fmtPct(backtest.metrics.max_drawdown, 2)}
                    tone={
                      backtest.metrics.max_drawdown !== null &&
                      backtest.metrics.max_drawdown > 0
                        ? "text-red-400"
                        : "text-tradeo-text"
                    }
                  />
                  <MiniStat
                    label="Sharpe deflactado (prob.)"
                    value={fmtPct(backtest.metrics.deflated_sharpe)}
                  />
                </div>
              </section>

              <section
                className="space-y-2"
                aria-label="Fuera de muestra (walk-forward)"
              >
                <h3 className="text-xs font-medium uppercase tracking-wide text-tradeo-muted">
                  Fuera de muestra (walk-forward)
                </h3>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <MiniStat
                    label="Retorno OOS"
                    value={fmtPct(backtest.oos_metrics.total_return)}
                    tone={pnlTone(backtest.oos_metrics.total_return)}
                  />
                  <MiniStat
                    label="Sharpe OOS"
                    value={fmtNum(backtest.oos_metrics.sharpe)}
                  />
                  <MiniStat
                    label="Máx. drawdown OOS"
                    value={fmtPct(backtest.oos_metrics.max_drawdown, 2)}
                    tone={
                      backtest.oos_metrics.max_drawdown !== null &&
                      backtest.oos_metrics.max_drawdown > 0
                        ? "text-red-400"
                        : "text-tradeo-text"
                    }
                  />
                </div>
              </section>

              <dl className="grid gap-x-5 gap-y-2 border-t border-tradeo-border pt-3 text-xs text-tradeo-muted sm:grid-cols-2">
                <div className="flex items-center gap-1">
                  <dt>Pliegues OOS:</dt>
                  <dd
                    className="text-tradeo-text tabular-nums"
                    title="Segmentos walk-forward persistidos"
                  >
                    {backtest.segments ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>Operaciones:</dt>
                  <dd className="text-tradeo-text tabular-nums">
                    {fmtNum(backtest.metrics.n_trades, 0)}
                  </dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>Estrategia:</dt>
                  <dd className="text-tradeo-text">
                    {backtest.strategy || "—"}
                  </dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>data_hash:</dt>
                  <dd
                    className="break-all font-mono text-tradeo-text"
                    title={backtest.data_hash ?? undefined}
                  >
                    {shortHash(backtest.data_hash)}
                  </dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>Creado:</dt>
                  <dd className="text-tradeo-text tabular-nums">
                    {fmtDate(backtest.created_at)}
                  </dd>
                </div>
                <div className="flex items-center gap-1">
                  <dt>Pruebas del catálogo:</dt>
                  <dd className="text-tradeo-text tabular-nums">
                    {fmtNum(backtest.n_trials, 0)}
                  </dd>
                </div>
              </dl>
            </>
          )}
        </Card>
      </div>

      <Card className="p-5 space-y-3">
        <h2 className="font-semibold text-tradeo-text">
          Evidencia ({detail.evidence.length})
        </h2>
        {detail.evidence.length === 0 ? (
          <p className="text-sm text-tradeo-muted">
            Sin evidencia registrada.
          </p>
        ) : (
          <ul className="space-y-3">
            {detail.evidence.map((item, index) => {
              const isVision = item.kind === "chart_vision";
              return (
                <li
                  key={`${item.kind}-${item.ref}-${index}`}
                  className={`rounded-lg border p-3 ${
                    isVision
                      ? "border-tradeo-accent/50 bg-[#151519]"
                      : "border-tradeo-border bg-tradeo-bg"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      label={EVIDENCE_LABELS[item.kind] ?? item.kind ?? "Dato"}
                      tone={
                        isVision
                          ? "border-tradeo-accent/60 bg-tradeo-accent/10 text-[#c4b5fd]"
                          : "border-tradeo-border bg-tradeo-panel text-tradeo-muted"
                      }
                    />
                    {item.ref && (
                      <span className="break-all font-mono text-xs text-tradeo-text">
                        {item.ref}
                      </span>
                    )}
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
              );
            })}
          </ul>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5 space-y-3">
          <h2 className="font-semibold text-tradeo-text">Señal</h2>
          {signal ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  label={signalStatusLabel(signal.status)}
                  tone="border-cyan-500/40 bg-cyan-500/10 text-cyan-300"
                />
                <span className="text-xs text-tradeo-muted">
                  {fmtDate(signal.created_at)}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <MiniStat label="Entrada" value={fmtMoney(signal.entry)} />
                <MiniStat
                  label="Stop"
                  value={fmtMoney(signal.stop)}
                  tone="text-red-400"
                />
                <MiniStat
                  label="Objetivo"
                  value={fmtMoney(signal.target)}
                  tone="text-green-400"
                />
                <MiniStat label="Tamaño" value={fmtQty(signal.size_qty)} />
              </div>
              <p className="text-xs text-tradeo-muted">
                Riesgo:{" "}
                <span className="text-tradeo-text tabular-nums">
                  {fmtMoney(signal.risk_dollars)}
                </span>{" "}
                · Confianza:{" "}
                <span className="text-tradeo-text tabular-nums">
                  {fmtPct(signal.confidence)}
                </span>
              </p>
            </>
          ) : (
            <p className="text-sm text-tradeo-muted">
              Sin señal registrada para esta tesis.
            </p>
          )}
        </Card>

        <Card className="p-5 space-y-3">
          <h2 className="font-semibold text-tradeo-text">Posición paper</h2>
          {position ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  label={positionStatusLabel(position.status)}
                  tone={
                    position.status === "closed"
                      ? "border-tradeo-border bg-tradeo-bg text-tradeo-muted"
                      : "border-green-500/40 bg-green-500/10 text-green-400"
                  }
                />
                <span className="text-xs text-tradeo-muted">
                  Desde {position.entry_date || "—"}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <MiniStat
                  label="Cantidad"
                  value={fmtQty(position.quantity)}
                />
                <MiniStat
                  label="Precio de entrada"
                  value={fmtMoney(position.entry_price)}
                />
                <MiniStat
                  label="Stop"
                  value={fmtMoney(position.stop)}
                  tone="text-red-400"
                />
                <MiniStat
                  label="Objetivo"
                  value={fmtMoney(position.target)}
                  tone="text-green-400"
                />
              </div>
            </>
          ) : (
            <p className="text-sm text-tradeo-muted">
              Sin posición paper: el gate o el anti-spam no abrieron una
              operación simulada.
            </p>
          )}
        </Card>
      </div>

      <Card className="p-5 space-y-3">
        <h2 className="font-semibold text-tradeo-text">
          Resultado hipotético
        </h2>
        {outcome ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <MiniStat
                label="Estado"
                value={positionStatusLabel(outcome.status)}
              />
              <MiniStat
                label={
                  outcome.status === "closed"
                    ? "Precio de salida"
                    : "Precio actual"
                }
                value={fmtMoney(outcome.current_price)}
              />
              <MiniStat
                label="P&L"
                value={fmtMoney(outcome.pnl)}
                tone={pnlTone(outcome.pnl_pct)}
              />
              <MiniStat
                label="P&L %"
                value={fmtPct(outcome.pnl_pct, 2)}
                tone={pnlTone(outcome.pnl_pct)}
              />
            </div>
            <p className="text-xs text-tradeo-muted">
              Datos al:{" "}
              <span className="text-tradeo-text tabular-nums">
                {outcome.as_of || "—"}
              </span>
            </p>
            {outcome.reason && (
              <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-xs text-amber-300">
                {outcome.reason}
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-tradeo-muted">
            Sin posición paper, no hay resultado hipotético que mostrar.
          </p>
        )}
      </Card>

      <Card className="p-5 space-y-3">
        <h2 className="font-semibold text-tradeo-text">
          Riesgos ({detail.risks.length})
        </h2>
        {detail.risks.length === 0 ? (
          <p className="text-sm text-tradeo-muted">
            Sin riesgos registrados.
          </p>
        ) : (
          <ul className="list-disc space-y-1 pl-4 text-sm text-tradeo-text">
            {detail.risks.map((risk, index) => (
              <li key={index} className="break-words whitespace-pre-wrap">
                {risk}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
