"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { api, API_URL, localizeDetail } from "@/lib/api";
import { clearToken, getToken } from "@/lib/auth";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import {
  CalendarDays,
  Download,
  FileSpreadsheet,
  FileText,
  RefreshCw,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface TopPosition {
  symbol: string;
  quantity: number;
  price: number | null;
  market_value: number;
  pnl: number;
}

interface ReportSummary {
  kind: string;
  period_start: string;
  period_end: string;
  equity_start: number | null;
  equity_end: number | null;
  equity_start_date: string | null;
  equity_end_date: string | null;
  expected_equity_start_date: string | null;
  expected_equity_end_date: string | null;
  provisional: boolean;
  provisional_reason: string | null;
  alpha_reason: string | null;
  spy_as_of: string | null;
  return_pct: number | null;
  pnl: number | null;
  spy_return_pct: number | null;
  alpha_pct: number | null;
  realized_pnl: number | null;
  closed_trades: number | null;
  win_rate: number | null;
  signals: number | null;
  alerts: number | null;
  theses: number | null;
  positions_open: number | null;
  cash: number | null;
  top_positions: TopPosition[];
}

interface ReportListItem {
  id: number;
  kind: string;
  period_start: string;
  period_end: string;
  summary: ReportSummary;
  created: boolean;
  created_at: string | null;
}

interface ReportDetail extends ReportListItem {
  body: string;
}

type LoadStatus = "loading" | "ready" | "error";

interface Feedback {
  kind: "ok" | "error";
  message: string;
  detail?: string;
}

interface UiError {
  message: string;
  detail?: string;
}

/* ------------------------------------------------------------------ */
/* Formato                                                             */
/* ------------------------------------------------------------------ */

const MONEY_FORMAT = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const QTY_FORMAT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 4,
});

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function localizeReportError(raw: string): string {
  const known: Record<string, string> = {
    "Report not found": "El reporte ya no existe.",
    "kind must be 'daily' or 'weekly'": "Tipo de reporte no válido.",
  };
  return known[raw] ?? localizeDetail(raw);
}

function toUiError(reason: unknown): UiError {
  const raw = errorMessage(reason);
  const localized = localizeReportError(raw);
  if (localized !== raw) return { message: localized };
  if (
    raw === "No se pudo conectar con la API" ||
    raw === "No autorizado" ||
    raw === "Sesión no válida o expirada."
  ) {
    return { message: raw };
  }
  return {
    message: "Ocurrió un error inesperado. Inténtalo de nuevo.",
    detail: raw,
  };
}

function downloadErrorFromDetail(detail: string): UiError {
  const localized = localizeReportError(detail);
  if (localized !== detail) return { message: localized };
  return {
    message: "No se pudo descargar el CSV. Inténtalo de nuevo.",
    detail,
  };
}

function fmtMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const formatted = MONEY_FORMAT.format(Math.abs(value));
  return value < 0 ? `-$${formatted}` : `$${formatted}`;
}

function fmtQty(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return QTY_FORMAT.format(value);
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

function fmtInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return String(Math.round(value));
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

function fmtPeriod(start: string, end: string): string {
  if (!start && !end) return "—";
  if (start === end) return start;
  return `${start} → ${end}`;
}

function kindLabel(kind: string): string {
  if (kind === "daily") return "Diario";
  if (kind === "weekly") return "Semanal";
  return kind || "Reporte";
}

function fmtEquityAlignment(summary: ReportSummary): string {
  const parts: string[] = [];
  if (summary.equity_start_date && summary.equity_end_date) {
    parts.push(
      `Equity desde ${summary.equity_start_date} hasta ${summary.equity_end_date}`,
    );
  } else if (summary.equity_end_date) {
    parts.push(`Equity hasta ${summary.equity_end_date}`);
  } else if (summary.equity_start_date) {
    parts.push(`Equity desde ${summary.equity_start_date}`);
  }
  if (summary.provisional) {
    if (
      summary.expected_equity_start_date &&
      summary.expected_equity_end_date
    ) {
      parts.push(
        `Esperado desde ${summary.expected_equity_start_date} hasta ${summary.expected_equity_end_date}`,
      );
    } else if (summary.expected_equity_end_date) {
      parts.push(`Esperado hasta ${summary.expected_equity_end_date}`);
    } else if (summary.expected_equity_start_date) {
      parts.push(`Esperado desde ${summary.expected_equity_start_date}`);
    }
  }
  if (summary.spy_as_of) {
    parts.push(`SPY al ${summary.spy_as_of}`);
  }
  return parts.join("; ");
}

function provisionalText(summary: ReportSummary): string | null {
  if (!summary.provisional) return null;
  return summary.provisional_reason ?? "Snapshots no exactos.";
}

function toneClass(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value >= 0 ? "text-green-400" : "text-red-400";
}

function filenameFromDisposition(
  disposition: string | null,
  fallback: string,
): string {
  if (!disposition) return fallback;
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  if (!match) return fallback;
  const clean = match[1].replace(/[\\/:*?"<>|]/g, "_").trim();
  return clean || fallback;
}

/* ------------------------------------------------------------------ */
/* Normalización defensiva                                             */
/* ------------------------------------------------------------------ */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeTopPositions(value: unknown): TopPosition[] {
  if (!Array.isArray(value)) return [];
  const rows: TopPosition[] = [];
  for (const item of value) {
    if (!isRecord(item) || typeof item.symbol !== "string") continue;
    const quantity = toNumber(item.quantity);
    const marketValue = toNumber(item.market_value);
    const pnl = toNumber(item.pnl);
    if (quantity === null || marketValue === null || pnl === null) continue;
    rows.push({
      symbol: item.symbol,
      quantity,
      price: toNumber(item.price),
      market_value: marketValue,
      pnl,
    });
  }
  return rows;
}

function normalizeSummary(value: unknown): ReportSummary {
  if (!isRecord(value)) {
    return {
      kind: "",
      period_start: "",
      period_end: "",
      equity_start: null,
      equity_end: null,
      equity_start_date: null,
      equity_end_date: null,
      expected_equity_start_date: null,
      expected_equity_end_date: null,
      provisional: false,
      provisional_reason: null,
      alpha_reason: null,
      spy_as_of: null,
      return_pct: null,
      pnl: null,
      spy_return_pct: null,
      alpha_pct: null,
      realized_pnl: null,
      closed_trades: null,
      win_rate: null,
      signals: null,
      alerts: null,
      theses: null,
      positions_open: null,
      cash: null,
      top_positions: [],
    };
  }
  return {
    kind: typeof value.kind === "string" ? value.kind : "",
    period_start:
      typeof value.period_start === "string" ? value.period_start : "",
    period_end: typeof value.period_end === "string" ? value.period_end : "",
    equity_start: toNumber(value.equity_start),
    equity_end: toNumber(value.equity_end),
    equity_start_date:
      typeof value.equity_start_date === "string" &&
      value.equity_start_date.length > 0
        ? value.equity_start_date
        : null,
    equity_end_date:
      typeof value.equity_end_date === "string" &&
      value.equity_end_date.length > 0
        ? value.equity_end_date
        : null,
    expected_equity_start_date:
      typeof value.expected_equity_start_date === "string" &&
      value.expected_equity_start_date.length > 0
        ? value.expected_equity_start_date
        : null,
    expected_equity_end_date:
      typeof value.expected_equity_end_date === "string" &&
      value.expected_equity_end_date.length > 0
        ? value.expected_equity_end_date
        : null,
    provisional: value.provisional === true,
    provisional_reason:
      typeof value.provisional_reason === "string" &&
      value.provisional_reason.length > 0
        ? value.provisional_reason
        : null,
    alpha_reason:
      typeof value.alpha_reason === "string" &&
      value.alpha_reason.length > 0
        ? value.alpha_reason
        : null,
    spy_as_of:
      typeof value.spy_as_of === "string" && value.spy_as_of.length > 0
        ? value.spy_as_of
        : null,
    return_pct: toNumber(value.return_pct),
    pnl: toNumber(value.pnl),
    spy_return_pct: toNumber(value.spy_return_pct),
    alpha_pct: toNumber(value.alpha_pct),
    realized_pnl: toNumber(value.realized_pnl),
    closed_trades: toNumber(value.closed_trades),
    win_rate: toNumber(value.win_rate),
    signals: toNumber(value.signals),
    alerts: toNumber(value.alerts),
    theses: toNumber(value.theses),
    positions_open: toNumber(value.positions_open),
    cash: toNumber(value.cash),
    top_positions: normalizeTopPositions(value.top_positions),
  };
}

function normalizeListItem(value: unknown): ReportListItem | null {
  if (!isRecord(value)) return null;
  const id = toNumber(value.id);
  if (id === null) return null;
  if (typeof value.kind !== "string") return null;
  if (typeof value.period_start !== "string") return null;
  if (typeof value.period_end !== "string") return null;
  return {
    id,
    kind: value.kind,
    period_start: value.period_start,
    period_end: value.period_end,
    summary: normalizeSummary(value.summary),
    created: value.created === true,
    created_at:
      typeof value.created_at === "string" ? value.created_at : null,
  };
}

function normalizeReports(value: unknown): ReportListItem[] | null {
  if (!Array.isArray(value)) return null;
  const rows: ReportListItem[] = [];
  for (const item of value) {
    const report = normalizeListItem(item);
    if (!report) return null;
    rows.push(report);
  }
  return rows;
}

function normalizeDetail(value: unknown): ReportDetail | null {
  const item = normalizeListItem(value);
  if (!item || !isRecord(value)) return null;
  return {
    ...item,
    body: typeof value.body === "string" ? value.body : "",
  };
}

/* ------------------------------------------------------------------ */
/* Subcomponentes                                                      */
/* ------------------------------------------------------------------ */

function StatCard({
  label,
  value,
  hint,
  tone = "text-tradeo-text",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: string;
}) {
  return (
    <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-3">
      <p className="text-xs text-tradeo-muted">{label}</p>
      <p className={`mt-0.5 text-base font-semibold tabular-nums ${tone}`}>
        {value}
      </p>
      {hint && <p className="text-xs text-tradeo-muted">{hint}</p>}
    </div>
  );
}

function FeedbackBanner({ feedback }: { feedback: Feedback }) {
  return (
    <div
      className={`rounded-lg border p-3 text-sm ${
        feedback.kind === "ok"
          ? "border-green-500/30 bg-green-500/10 text-green-400"
          : "border-red-500/30 bg-red-500/10 text-red-400"
      }`}
      role={feedback.kind === "ok" ? "status" : "alert"}
    >
      <p>{feedback.message}</p>
      {feedback.detail && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs opacity-80">
            Detalle técnico
          </summary>
          <p className="mt-1 break-all font-mono text-xs opacity-80">
            {feedback.detail}
          </p>
        </details>
      )}
    </div>
  );
}

function KindBadge({ kind }: { kind: string }) {
  return (
    <span className="inline-flex rounded-full border border-tradeo-accent/40 bg-tradeo-accent/10 px-2 py-0.5 text-xs font-medium text-tradeo-accent">
      {kindLabel(kind)}
    </span>
  );
}

function ProvisionalBadge({ reason }: { reason: string | null }) {
  return (
    <span
      className="inline-flex rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-xs font-bold tracking-wide text-amber-400"
      title={reason ?? undefined}
    >
      PROVISIONAL
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function ReportsPage() {
  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [listStatus, setListStatus] = useState<LoadStatus>("loading");
  const [listError, setListError] = useState<UiError | null>(null);
  const [listWarning, setListWarning] = useState<UiError | null>(null);

  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [detailError, setDetailError] = useState<UiError | null>(null);
  const [loadingReportId, setLoadingReportId] = useState<number | null>(null);

  const [sendTelegram, setSendTelegram] = useState(true);
  const [generating, setGenerating] = useState<"daily" | "weekly" | null>(
    null,
  );
  const [generateFeedback, setGenerateFeedback] =
    useState<Feedback | null>(null);

  const [downloading, setDownloading] = useState<string | null>(null);
  const [downloadFeedback, setDownloadFeedback] =
    useState<Feedback | null>(null);

  const reportsRequestRef = useRef(0);
  const detailRequestRef = useRef(0);

  const loadReports = useCallback(async (silent = false) => {
    const requestId = ++reportsRequestRef.current;
    if (!silent) setListStatus("loading");
    setListError(null);
    setListWarning(null);
    try {
      const data = await api<unknown>("/api/reports?limit=20");
      if (reportsRequestRef.current !== requestId) return;
      const rows = normalizeReports(
        isRecord(data) ? data.reports : undefined,
      );
      if (!rows) {
        setListError({
          message:
            "La respuesta de reportes no es válida. Inténtalo de nuevo.",
        });
        setListStatus("error");
        return;
      }
      setReports(rows);
      setListStatus("ready");
    } catch (err) {
      if (reportsRequestRef.current !== requestId) return;
      const ui = toUiError(err);
      if (silent) {
        setListWarning(ui);
      } else {
        setListError(ui);
        setListStatus("error");
      }
    }
  }, []);

  useEffect(() => {
    const load = async () => {
      await loadReports();
    };
    void load();
  }, [loadReports]);

  const generate = async (kind: "daily" | "weekly") => {
    setGenerating(kind);
    setGenerateFeedback(null);
    setDetailError(null);
    try {
      const data = await api<unknown>(`/api/reports/${kind}`, {
        method: "POST",
        body: JSON.stringify({ send: sendTelegram }),
      });
      const report = normalizeDetail(data);
      if (!report) {
        setGenerateFeedback({
          kind: "error",
          message:
            "La respuesta del reporte no es válida. Inténtalo de nuevo.",
        });
        return;
      }
      detailRequestRef.current += 1;
      setDetail(report);
      setLoadingReportId(null);
      const label = kindLabel(kind).toLowerCase();
      setGenerateFeedback({
        kind: "ok",
        message: report.created
          ? sendTelegram
            ? `Reporte ${label} generado; envío por Telegram solicitado.`
            : `Reporte ${label} generado.`
          : `Reporte ${label} existente; no se reenvió.`,
      });
      void loadReports(true);
    } catch (err) {
      const ui = toUiError(err);
      setGenerateFeedback({
        kind: "error",
        message: ui.message,
        detail: ui.detail,
      });
    } finally {
      setGenerating(null);
    }
  };

  const openReport = async (id: number) => {
    const requestId = ++detailRequestRef.current;
    setLoadingReportId(id);
    setDetailError(null);
    try {
      const data = await api<unknown>(`/api/reports/${id}`);
      if (detailRequestRef.current !== requestId) return;
      const report = normalizeDetail(data);
      if (!report) {
        setDetailError({
          message:
            "La respuesta del reporte no es válida. Inténtalo de nuevo.",
        });
        return;
      }
      setDetail(report);
    } catch (err) {
      if (detailRequestRef.current !== requestId) return;
      setDetailError(toUiError(err));
    } finally {
      setLoadingReportId((current) => (current === id ? null : current));
    }
  };

  const downloadCsv = async (
    path: string,
    fallbackName: string,
    key: string,
  ) => {
    setDownloading(key);
    setDownloadFeedback(null);
    try {
      const token = getToken();
      const response = await fetch(`${API_URL}${path}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (response.status === 401) {
        clearToken();
        if (window.location.pathname !== "/login") {
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination
          window.location.href = "/login";
        }
        throw new Error("Sesión no válida o expirada.");
      }
      if (!response.ok) {
        let detail = `La descarga falló (HTTP ${response.status}).`;
        try {
          const body = await response.json();
          if (typeof body?.detail === "string") {
            detail = localizeReportError(body.detail);
          }
        } catch {
          // Respuesta sin JSON; se usa el mensaje genérico.
        }
        const ui = downloadErrorFromDetail(detail);
        setDownloadFeedback({
          kind: "error",
          message: ui.message,
          detail: ui.detail,
        });
        return;
      }
      const blob = await response.blob();
      const filename = filenameFromDisposition(
        response.headers.get("content-disposition"),
        fallbackName,
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setDownloadFeedback({
        kind: "ok",
        message: `Descarga iniciada: ${filename}.`,
      });
    } catch (err) {
      const ui = toUiError(err);
      setDownloadFeedback({
        kind: "error",
        message: ui.message,
        detail: ui.detail,
      });
    } finally {
      setDownloading(null);
    }
  };

  const summary = detail?.summary ?? null;

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold text-tradeo-text">Reportes</h1>
          <span className="inline-flex items-center rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-xs font-bold tracking-wide text-amber-400">
            SIMULADO
          </span>
        </div>
        <p className="text-tradeo-muted">
          Reportes de la cartera de papel y P&L bruto. No son extractos reales
          ni asesoría financiera.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="space-y-4 p-5 lg:col-span-2">
          <div>
            <h2 className="font-semibold text-tradeo-text">
              Generar reporte
            </h2>
            <p className="text-sm text-tradeo-muted">
              Crea un reporte con el estado actual de la cartera simulada.
              También refresca el historial.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3" aria-busy={generating !== null}>
            <Button
              type="button"
              onClick={() => void generate("daily")}
              disabled={generating !== null || loadingReportId !== null}
            >
              <CalendarDays className="w-4 h-4 mr-1" aria-hidden="true" />
              {generating === "daily"
                ? "Generando diario..."
                : "Generar diario"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => void generate("weekly")}
              disabled={generating !== null || loadingReportId !== null}
            >
              <FileText className="w-4 h-4 mr-1" aria-hidden="true" />
              {generating === "weekly"
                ? "Generando semanal..."
                : "Generar semanal"}
            </Button>
            <label className="flex items-center gap-2 text-sm text-tradeo-text">
              <input
                type="checkbox"
                checked={sendTelegram}
                onChange={(event) =>
                  setSendTelegram(event.currentTarget.checked)
                }
                disabled={generating !== null || loadingReportId !== null}
                className="h-4 w-4 accent-[#7c3aed]"
              />
              Enviar por Telegram
            </label>
          </div>
          {generateFeedback && (
            <FeedbackBanner feedback={generateFeedback} />
          )}
          <p className="text-xs text-tradeo-muted">
            El envío por Telegram solo ocurre si el canal está configurado.
          </p>
        </Card>

        <Card className="space-y-3 p-5">
          <div className="flex items-center gap-2">
            <FileSpreadsheet
              className="w-4 h-4 text-tradeo-accent"
              aria-hidden="true"
            />
            <h2 className="font-semibold text-tradeo-text">Exportar CSV</h2>
          </div>
          <p className="text-sm text-tradeo-muted">
            Descargas autenticadas de trades y señales simuladas.
          </p>
          <div className="flex flex-col gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() =>
                void downloadCsv("/api/export/trades.csv", "trades.csv", "trades")
              }
              disabled={downloading !== null}
            >
              <Download className="w-4 h-4 mr-1" aria-hidden="true" />
              {downloading === "trades"
                ? "Descargando trades..."
                : "Trades CSV"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() =>
                void downloadCsv(
                  "/api/export/signals.csv",
                  "signals.csv",
                  "signals",
                )
              }
              disabled={downloading !== null}
            >
              <Download className="w-4 h-4 mr-1" aria-hidden="true" />
              {downloading === "signals"
                ? "Descargando señales..."
                : "Señales CSV"}
            </Button>
          </div>
          {downloadFeedback && (
            <FeedbackBanner feedback={downloadFeedback} />
          )}
        </Card>
      </div>

      {detailError && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          <p>{detailError.message}</p>
          {detailError.detail && (
            <details className="mt-2">
              <summary className="cursor-pointer text-xs text-red-300/80">
                Detalle técnico
              </summary>
              <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                {detailError.detail}
              </p>
            </details>
          )}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          {detail && summary ? (
            <>
              <Card className="space-y-4 p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <KindBadge kind={detail.kind} />
                      {summary.provisional && (
                        <ProvisionalBadge
                          reason={summary.provisional_reason}
                        />
                      )}
                      <h2 className="font-semibold text-tradeo-text">
                        Reporte #{detail.id}
                      </h2>
                    </div>
                    <p className="mt-1 text-sm text-tradeo-muted">
                      {fmtPeriod(detail.period_start, detail.period_end)} ·{" "}
                      {fmtDate(detail.created_at)}
                    </p>
                    {fmtEquityAlignment(summary) && (
                      <p className="mt-1 text-xs text-tradeo-muted">
                        {fmtEquityAlignment(summary)}
                      </p>
                    )}
                    {provisionalText(summary) && (
                      <p className="mt-1 text-xs text-amber-300/90">
                        {provisionalText(summary)}
                      </p>
                    )}
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() =>
                      void downloadCsv(
                        `/api/reports/${detail.id}/csv`,
                        `trades_${detail.id}.csv`,
                        `report-${detail.id}`,
                      )
                    }
                    disabled={downloading !== null}
                  >
                    <Download className="w-4 h-4 mr-1" aria-hidden="true" />
                    {downloading === `report-${detail.id}`
                      ? "Descargando CSV..."
                      : "Descargar CSV"}
                  </Button>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                  <StatCard
                    label="Equity inicial"
                    value={fmtMoney(summary.equity_start)}
                  />
                  <StatCard
                    label="Equity final"
                    value={fmtMoney(summary.equity_end)}
                  />
                  <StatCard
                    label="Retorno"
                    value={fmtPct(summary.return_pct)}
                    tone={toneClass(summary.return_pct)}
                  />
                  <StatCard
                    label="P&L bruto"
                    value={fmtMoney(summary.pnl)}
                    hint={`Realizado: ${fmtMoney(summary.realized_pnl)}`}
                    tone={toneClass(summary.pnl)}
                  />
                  <StatCard
                    label="SPY"
                    value={fmtPct(summary.spy_return_pct)}
                    tone={toneClass(summary.spy_return_pct)}
                  />
                  <StatCard
                    label="Alpha"
                    value={fmtPct(summary.alpha_pct)}
                    tone={toneClass(summary.alpha_pct)}
                    hint={
                      summary.alpha_pct === null && summary.alpha_reason
                        ? summary.alpha_reason
                        : undefined
                    }
                  />
                  <StatCard
                    label="Trades cerrados"
                    value={fmtInt(summary.closed_trades)}
                  />
                  <StatCard
                    label="Win rate"
                    value={fmtPct(summary.win_rate, 1, false)}
                  />
                  <StatCard label="Señales" value={fmtInt(summary.signals)} />
                  <StatCard label="Alertas" value={fmtInt(summary.alerts)} />
                  <StatCard label="Tesis" value={fmtInt(summary.theses)} />
                  <StatCard
                    label="Posiciones abiertas"
                    value={fmtInt(summary.positions_open)}
                  />
                  <StatCard label="Cash" value={fmtMoney(summary.cash)} />
                </div>
              </Card>

              <Card className="space-y-2 p-5">
                <h2 className="font-semibold text-tradeo-text">Cuerpo</h2>
                <pre className="whitespace-pre-wrap break-words font-mono text-sm text-tradeo-text">
                  {detail.body || "Sin cuerpo registrado."}
                </pre>
              </Card>

              {summary.top_positions.length > 0 && (
                <Card className="space-y-3 p-5">
                  <h2 className="font-semibold text-tradeo-text">
                    Top posiciones
                  </h2>
                  <ul className="space-y-1 text-sm">
                    {summary.top_positions.map((position) => (
                      <li
                        key={position.symbol}
                        className="flex flex-wrap items-center justify-between gap-2 border-t border-tradeo-border py-1 first:border-t-0"
                      >
                        <span className="font-medium text-tradeo-text">
                          {position.symbol}
                        </span>
                        <span className="text-xs text-tradeo-muted tabular-nums">
                          {fmtQty(position.quantity)} uds ·{" "}
                          {fmtMoney(position.market_value)} ·{" "}
                          <span className={toneClass(position.pnl)}>
                            {fmtMoney(position.pnl)}
                          </span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </>
          ) : (
            <Card className="space-y-3 p-8 text-center">
              <FileText
                className="mx-auto h-8 w-8 text-tradeo-accent"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Aún no hay reporte seleccionado
              </p>
              <p className="text-sm text-tradeo-muted">
                Genera un reporte o selecciona uno del historial para ver su
                detalle.
              </p>
            </Card>
          )}
        </div>

        <Card className="order-2 h-fit space-y-3 p-5 xl:order-1 xl:col-span-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileText
                className="h-4 w-4 text-tradeo-accent"
                aria-hidden="true"
              />
              <h2 className="font-semibold text-tradeo-text">Historial</h2>
            </div>
            <Button
              type="button"
              variant="ghost"
              className="px-2.5 py-1.5"
              onClick={() => void loadReports()}
              disabled={listStatus === "loading" || generating !== null}
            >
              <RefreshCw
                className={`mr-1 h-3.5 w-3.5 ${
                  listStatus === "loading" ? "animate-spin" : ""
                }`}
                aria-hidden="true"
              />
              Actualizar
            </Button>
          </div>

          {listWarning && listStatus !== "error" && (
            <div
              className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-300"
              role="alert"
            >
              <p>No se pudo actualizar el historial: {listWarning.message}</p>
              <Button
                type="button"
                variant="ghost"
                className="px-2.5 py-1.5"
                onClick={() => void loadReports()}
              >
                Reintentar
              </Button>
            </div>
          )}

          {listStatus === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando historial...
            </p>
          ) : listStatus === "error" ? (
            <div
              className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>
                No se pudo cargar el historial:{" "}
                {listError?.message ?? "Error desconocido."}
              </p>
              <Button
                type="button"
                variant="ghost"
                onClick={() => void loadReports()}
              >
                Reintentar
              </Button>
            </div>
          ) : reports.length === 0 ? (
            <div className="space-y-2 py-6 text-center">
              <FileText
                className="mx-auto h-8 w-8 text-tradeo-muted"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Todavía no hay reportes
              </p>
              <p className="text-sm text-tradeo-muted">
                Genera un reporte diario o semanal para empezar.
              </p>
            </div>
          ) : (
            <ul className="space-y-1">
              {reports.map((report) => {
                const active = detail?.id === report.id;
                const busy =
                  generating !== null || loadingReportId !== null;
                const itemSummary = report.summary;
                return (
                  <li
                    key={report.id}
                    className={`rounded-lg border ${
                      active
                        ? "border-tradeo-accent bg-[#151519]"
                        : "border-transparent hover:bg-[#151519]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => void openReport(report.id)}
                      disabled={busy}
                      aria-pressed={active}
                      className="w-full rounded-lg px-3 py-2 text-left focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent disabled:opacity-60"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex flex-wrap items-center gap-1">
                          <KindBadge kind={report.kind} />
                          {itemSummary.provisional && (
                            <ProvisionalBadge
                              reason={itemSummary.provisional_reason}
                            />
                          )}
                        </span>
                        <span className="text-xs text-tradeo-muted">
                          {fmtDate(report.created_at)}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-tradeo-muted">
                        {fmtPeriod(report.period_start, report.period_end)}
                      </p>
                      {fmtEquityAlignment(itemSummary) && (
                        <p className="text-[10px] text-tradeo-muted">
                          {fmtEquityAlignment(itemSummary)}
                        </p>
                      )}
                      {provisionalText(itemSummary) && (
                        <p className="text-[10px] text-amber-300/90">
                          {provisionalText(itemSummary)}
                        </p>
                      )}
                      <dl className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-xs">
                        <div className="flex justify-between gap-2">
                          <dt className="text-tradeo-muted">Retorno</dt>
                          <dd
                            className={`tabular-nums ${toneClass(
                              itemSummary.return_pct,
                            )}`}
                          >
                            {fmtPct(itemSummary.return_pct)}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-tradeo-muted">SPY</dt>
                          <dd
                            className={`tabular-nums ${toneClass(
                              itemSummary.spy_return_pct,
                            )}`}
                          >
                            {fmtPct(itemSummary.spy_return_pct)}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-tradeo-muted">Alpha</dt>
                          <dd
                            className={`tabular-nums ${toneClass(
                              itemSummary.alpha_pct,
                            )}`}
                          >
                            {fmtPct(itemSummary.alpha_pct)}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-tradeo-muted">Win rate</dt>
                          <dd className="tabular-nums text-tradeo-text">
                            {fmtPct(itemSummary.win_rate, 1, false)}
                          </dd>
                        </div>
                      </dl>
                      {loadingReportId === report.id && (
                        <p className="mt-1 text-xs text-tradeo-muted">
                          Cargando detalle...
                        </p>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          <p className="text-xs text-tradeo-muted">
            Últimos 20 reportes generados.
          </p>
        </Card>
      </div>
    </div>
  );
}
