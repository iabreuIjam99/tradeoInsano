"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import RealPanel from "./real-panel";
import {
  Building,
  CircleDollarSign,
  PiggyBank,
  RefreshCw,
  RotateCcw,
  TrendingDown,
  TrendingUp,
  Wallet,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface Position {
  symbol: string;
  quantity: number;
  entry_price: number;
  current_price: number | null;
  price_available: boolean;
  price_as_of: string | null;
  stale: boolean;
  market_value: number;
  unrealized_pnl: number;
  stop: number;
  target: number;
  thesis_id: number | null;
  status: string;
}

interface PortfolioSnapshot {
  simulated: boolean;
  account: { initial_cash: number; cash: number };
  equity: number;
  pnl_total: number;
  return_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
  positions: Position[];
}

type LoadStatus = "loading" | "ready" | "error";

type PortfolioTab = "paper" | "real";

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

function toUiError(reason: unknown): UiError {
  const raw = errorMessage(reason);
  if (raw === "initial_cash must be finite and > 0") {
    return {
      message: "El capital inicial debe ser un número finito mayor que cero.",
    };
  }
  if (raw === "No se pudo conectar con la API") {
    return { message: raw };
  }
  if (raw === "No autorizado" || raw === "Sesión no válida o expirada.") {
    return { message: raw };
  }
  return {
    message: "Ocurrió un error inesperado. Inténtalo de nuevo.",
    detail: raw,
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

function fmtPct(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  const pct = value * 100;
  return `${pct > 0 ? "+" : ""}${pct.toFixed(2)}%`;
}

function toneClass(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "text-tradeo-text";
  }
  return value >= 0 ? "text-green-400" : "text-red-400";
}

/* ------------------------------------------------------------------ */
/* Normalización defensiva                                             */
/* ------------------------------------------------------------------ */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function normalizePosition(value: unknown): Position | null {
  if (!isRecord(value)) return null;
  const {
    symbol,
    quantity,
    entry_price,
    current_price,
    price_available,
    price_as_of,
    stale,
    market_value,
    unrealized_pnl,
    stop,
    target,
    thesis_id,
    status,
  } = value;
  if (typeof symbol !== "string" || symbol.trim() === "") return null;
  if (
    !isFiniteNumber(quantity) ||
    !isFiniteNumber(entry_price) ||
    !isFiniteNumber(market_value) ||
    !isFiniteNumber(unrealized_pnl) ||
    !isFiniteNumber(stop) ||
    !isFiniteNumber(target)
  ) {
    return null;
  }
  if (current_price !== null && !isFiniteNumber(current_price)) return null;
  if (typeof price_available !== "boolean") return null;
  if (typeof stale !== "boolean") return null;
  if (price_as_of !== null && typeof price_as_of !== "string") return null;
  if (price_available && current_price === null) return null;
  if (!price_available && current_price !== null) return null;
  if (thesis_id !== null && !isFiniteNumber(thesis_id)) return null;
  if (typeof status !== "string") return null;
  return {
    symbol,
    quantity,
    entry_price,
    current_price,
    price_available,
    price_as_of,
    stale,
    market_value,
    unrealized_pnl,
    stop,
    target,
    thesis_id,
    status,
  };
}

function normalizePortfolio(value: unknown): PortfolioSnapshot | null {
  if (!isRecord(value) || !isRecord(value.account)) return null;
  if (typeof value.simulated !== "boolean") return null;
  if (!Array.isArray(value.positions)) return null;
  const { initial_cash, cash } = value.account;
  if (!isFiniteNumber(initial_cash) || !isFiniteNumber(cash)) return null;
  if (
    !isFiniteNumber(value.equity) ||
    !isFiniteNumber(value.pnl_total) ||
    !isFiniteNumber(value.return_pct) ||
    !isFiniteNumber(value.realized_pnl) ||
    !isFiniteNumber(value.unrealized_pnl)
  ) {
    return null;
  }
  const positions: Position[] = [];
  for (const item of value.positions) {
    const position = normalizePosition(item);
    if (!position) return null;
    positions.push(position);
  }
  return {
    simulated: value.simulated,
    account: { initial_cash, cash },
    equity: value.equity,
    pnl_total: value.pnl_total,
    return_pct: value.return_pct,
    realized_pnl: value.realized_pnl,
    unrealized_pnl: value.unrealized_pnl,
    positions,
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
  icon,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: string;
  icon: React.ReactNode;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start gap-3">
        <div className="rounded-lg bg-tradeo-bg p-2 text-tradeo-accent">
          {icon}
        </div>
        <div className="min-w-0">
          <p className="text-xs text-tradeo-muted">{label}</p>
          <p className={`font-semibold tabular-nums ${tone}`}>{value}</p>
          {hint && <p className="text-xs text-tradeo-muted">{hint}</p>}
        </div>
      </div>
    </Card>
  );
}

function StatusBadge({ status }: { status: string }) {
  const open = status === "open";
  return (
    <span
      className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${
        open
          ? "border-green-500/40 bg-green-500/10 text-green-400"
          : "border-tradeo-border bg-tradeo-bg text-tradeo-muted"
      }`}
    >
      {open ? "Abierta" : status === "closed" ? "Cerrada" : status}
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function PortfolioPage() {
  const [tab, setTab] = useState<PortfolioTab>("paper");
  const paperTabRef = useRef<HTMLButtonElement | null>(null);
  const realTabRef = useRef<HTMLButtonElement | null>(null);

  const [snapshot, setSnapshot] = useState<PortfolioSnapshot | null>(null);
  const [status, setStatus] = useState<LoadStatus>("loading");
  const [loadError, setLoadError] = useState<UiError | null>(null);

  const [initialCash, setInitialCash] = useState("10000");
  const [cashError, setCashError] = useState("");
  const [resetting, setResetting] = useState(false);
  const [actionError, setActionError] = useState<UiError | null>(null);
  const [notice, setNotice] = useState("");

  const requestRef = useRef(0);

  const loadPortfolio = useCallback(async () => {
    const requestId = ++requestRef.current;
    setStatus("loading");
    setLoadError(null);
    setActionError(null);
    setNotice("");
    setCashError("");
    try {
      const data = await api<unknown>("/api/portfolio");
      if (requestRef.current !== requestId) return;
      const normalized = normalizePortfolio(data);
      if (!normalized) {
        setLoadError({
          message:
            "La respuesta de la cartera no es válida. Inténtalo de nuevo.",
        });
        setStatus("error");
        return;
      }
      setSnapshot(normalized);
      setStatus("ready");
    } catch (err) {
      if (requestRef.current !== requestId) return;
      setLoadError(toUiError(err));
      setStatus("error");
    }
  }, []);

  useEffect(() => {
    const load = async () => {
      await loadPortfolio();
    };
    void load();
  }, [loadPortfolio]);

  const reset = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setActionError(null);
    setNotice("");
    const raw = initialCash.trim();
    if (raw === "") {
      setCashError("El capital inicial es obligatorio.");
      return;
    }
    const cash = Number(raw.replace(",", "."));
    if (!Number.isFinite(cash) || cash <= 0) {
      setCashError("El capital inicial debe ser un número mayor que cero.");
      return;
    }
    setCashError("");
    const confirmed = window.confirm(
      `¿Reiniciar la cartera simulada con ${fmtMoney(cash)}? Se borrarán las posiciones y el historial de P&L. También borra el historial de reportes y snapshots; las señales/alertas se conservan.`,
    );
    if (!confirmed) return;

    setResetting(true);
    setActionError(null);
    setNotice("");
    try {
      const data = await api<unknown>("/api/portfolio/reset", {
        method: "POST",
        body: JSON.stringify({ initial_cash: cash }),
      });
      const normalized = normalizePortfolio(data);
      if (!normalized) {
        setActionError({
          message:
            "La respuesta del reinicio no es válida. Actualiza e inténtalo de nuevo.",
        });
        return;
      }
      // Invalida cualquier carga en vuelo para no pisar el snapshot nuevo.
      requestRef.current += 1;
      setSnapshot(normalized);
      setStatus("ready");
      setLoadError(null);
      setActionError(null);
      setCashError("");

      // Refresco real tras el reset; si falla se conserva el snapshot devuelto.
      let applied = normalized;
      try {
        const freshData = await api<unknown>("/api/portfolio");
        const refreshed = normalizePortfolio(freshData);
        if (refreshed) {
          setSnapshot(refreshed);
          applied = refreshed;
        }
      } catch {
        // El POST del reset ya devolvió un snapshot válido.
      }

      setNotice(
        `Cartera reiniciada con ${fmtMoney(applied.account.initial_cash)}.`,
      );
    } catch (err) {
      setActionError(toUiError(err));
    } finally {
      setResetting(false);
    }
  };

  const positions = snapshot?.positions ?? [];

  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next: PortfolioTab = tab === "paper" ? "real" : "paper";
    setTab(next);
    const target = next === "paper" ? paperTabRef.current : realTabRef.current;
    target?.focus();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold text-tradeo-text">Portafolio</h1>
          <p className="text-tradeo-muted">
            Dos vistas separadas: la cartera simulada y tu registro real de
            solo lectura.
          </p>
        </div>
        <div
          role="tablist"
          aria-label="Tipo de cartera"
          className="inline-flex rounded-lg border border-tradeo-border bg-tradeo-panel p-1"
        >
          <button
            type="button"
            role="tab"
            id="portfolio-tab-paper"
            aria-selected={tab === "paper"}
            aria-controls="portfolio-panel-paper"
            tabIndex={tab === "paper" ? 0 : -1}
            onClick={() => setTab("paper")}
            onKeyDown={handleTabKeyDown}
            ref={paperTabRef}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent ${
              tab === "paper"
                ? "bg-tradeo-accent text-white"
                : "text-tradeo-muted hover:text-tradeo-text"
            }`}
          >
            Paper (simulada)
          </button>
          <button
            type="button"
            role="tab"
            id="portfolio-tab-real"
            aria-selected={tab === "real"}
            aria-controls="portfolio-panel-real"
            tabIndex={tab === "real" ? 0 : -1}
            onClick={() => setTab("real")}
            onKeyDown={handleTabKeyDown}
            ref={realTabRef}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent ${
              tab === "real"
                ? "bg-tradeo-accent text-white"
                : "text-tradeo-muted hover:text-tradeo-text"
            }`}
          >
            Real (solo lectura)
          </button>
        </div>
      </div>

      {tab === "paper" ? (
        <div
          role="tabpanel"
          id="portfolio-panel-paper"
          aria-labelledby="portfolio-tab-paper"
          className="space-y-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-xs font-bold tracking-wide text-amber-400">
                SIMULADO
              </span>
              <p className="text-sm text-tradeo-muted">
                Cartera de papel: no hay dinero real ni órdenes en el mercado.
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              onClick={() => void loadPortfolio()}
              disabled={status === "loading" || resetting}
            >
              <RefreshCw className="w-4 h-4 mr-1" aria-hidden="true" />
              Actualizar
            </Button>
          </div>

          {status === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando cartera...
            </p>
          ) : status === "error" ? (
            <Card className="p-5">
              <div className="space-y-3" role="alert">
                <p className="text-sm text-red-400">
                  No se pudo cargar la cartera:{" "}
                  {loadError?.message ?? "Error desconocido."}
                </p>
                {loadError?.detail && (
                  <details>
                    <summary className="cursor-pointer text-xs text-red-300/80">
                      Detalle técnico
                    </summary>
                    <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                      {loadError.detail}
                    </p>
                  </details>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => void loadPortfolio()}
                >
                  Reintentar
                </Button>
              </div>
            </Card>
          ) : snapshot ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <StatCard
                  label="Efectivo"
                  value={fmtMoney(snapshot.account.cash)}
                  hint={`Inicial ${fmtMoney(snapshot.account.initial_cash)}`}
                  icon={<Wallet className="w-4 h-4" aria-hidden="true" />}
                />
                <StatCard
                  label="Equity"
                  value={fmtMoney(snapshot.equity)}
                  icon={<Building className="w-4 h-4" aria-hidden="true" />}
                />
                <StatCard
                  label="P&L total"
                  value={`${fmtMoney(snapshot.pnl_total)} (${fmtPct(
                    snapshot.return_pct,
                  )})`}
                  tone={toneClass(snapshot.pnl_total)}
                  icon={
                    snapshot.pnl_total >= 0 ? (
                      <TrendingUp className="w-4 h-4" aria-hidden="true" />
                    ) : (
                      <TrendingDown className="w-4 h-4" aria-hidden="true" />
                    )
                  }
                />
                <StatCard
                  label="Realizado"
                  value={fmtMoney(snapshot.realized_pnl)}
                  tone={toneClass(snapshot.realized_pnl)}
                  icon={<CircleDollarSign className="w-4 h-4" aria-hidden="true" />}
                />
                <StatCard
                  label="No realizado"
                  value={fmtMoney(snapshot.unrealized_pnl)}
                  tone={toneClass(snapshot.unrealized_pnl)}
                  icon={<PiggyBank className="w-4 h-4" aria-hidden="true" />}
                />
              </div>

              <Card className="p-0 overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-tradeo-border px-5 py-3">
                  <h2 className="font-semibold text-tradeo-text">
                    Posiciones abiertas
                  </h2>
                  <span className="text-xs text-tradeo-muted">
                    {positions.length} posici{positions.length === 1 ? "ón" : "ones"}
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[900px] text-sm">
                    <caption className="sr-only">
                      Posiciones abiertas de la cartera simulada
                    </caption>
                    <thead className="bg-tradeo-bg text-tradeo-muted">
                      <tr>
                        <th scope="col" className="px-4 py-2 text-left font-medium">Símbolo</th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">
                          Cantidad
                        </th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">
                          Entrada
                        </th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">
                          Actual
                        </th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">Valor</th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">
                          P&L no realizado
                        </th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">Stop</th>
                        <th scope="col" className="px-4 py-2 text-right font-medium">
                          Objetivo
                        </th>
                        <th scope="col" className="px-4 py-2 text-left font-medium">Tesis</th>
                        <th scope="col" className="px-4 py-2 text-left font-medium">Estado</th>
                      </tr>
                    </thead>
                    <tbody>
                      {positions.length === 0 ? (
                        <tr>
                          <td
                            colSpan={10}
                            className="px-4 py-6 text-center text-sm text-tradeo-muted"
                          >
                            Sin posiciones abiertas.
                          </td>
                        </tr>
                      ) : (
                        positions.map((position) => (
                          <tr
                            key={position.symbol}
                            className="border-t border-tradeo-border hover:bg-[#151519]"
                          >
                            <td className="px-4 py-2 font-medium text-tradeo-text">
                              {position.symbol}
                            </td>
                            <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                              {fmtQty(position.quantity)}
                            </td>
                            <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                              {fmtMoney(position.entry_price)}
                            </td>
                            <td className="px-4 py-2 text-right tabular-nums">
                              <div
                                className={
                                  position.price_available &&
                                  position.current_price !== null
                                    ? "text-tradeo-text"
                                    : "text-tradeo-muted"
                                }
                              >
                                {position.price_available &&
                                position.current_price !== null
                                  ? fmtMoney(position.current_price)
                                  : "Sin precio"}
                              </div>
                              <div className="mt-0.5 flex items-center justify-end gap-1 text-[10px] text-tradeo-muted">
                                <span>{position.price_as_of ?? "—"}</span>
                                {position.stale && (
                                  <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-0 text-[10px] font-semibold text-amber-400">
                                    STALE
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                              {fmtMoney(position.market_value)}
                            </td>
                            <td
                              className={`px-4 py-2 text-right tabular-nums ${
                                position.price_available &&
                                position.current_price !== null
                                  ? toneClass(position.unrealized_pnl)
                                  : "text-tradeo-muted"
                              }`}
                            >
                              {position.price_available &&
                              position.current_price !== null
                                ? fmtMoney(position.unrealized_pnl)
                                : "—"}
                            </td>
                            <td className="px-4 py-2 text-right text-tradeo-muted tabular-nums">
                              {fmtMoney(position.stop)}
                            </td>
                            <td className="px-4 py-2 text-right text-tradeo-muted tabular-nums">
                              {fmtMoney(position.target)}
                            </td>
                            <td className="px-4 py-2">
                              {position.thesis_id !== null ? (
                                <Link
                                  href="/analysis"
                                  aria-label={`Abrir la Mesa de análisis (tesis ${position.thesis_id})`}
                                  className="text-tradeo-accent hover:underline"
                                >
                                  Ver en Mesa
                                </Link>
                              ) : (
                                <span className="text-tradeo-muted">—</span>
                              )}
                            </td>
                            <td className="px-4 py-2">
                              <StatusBadge status={position.status} />
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </Card>

              <Card className="p-5 space-y-4">
                <div>
                  <h2 className="font-semibold text-tradeo-text">
                    Reiniciar cartera
                  </h2>
                  <p className="text-sm text-tradeo-muted">
                    Borra todas las posiciones simuladas y vuelve a empezar con el
                    capital indicado.
                  </p>
                </div>
                <form
                  onSubmit={reset}
                  noValidate
                  aria-busy={resetting}
                  className="flex flex-col gap-3 sm:flex-row sm:items-start"
                >
                  <div className="w-full sm:max-w-xs">
                    <Field
                      label="Capital inicial"
                      id="portfolio-initial-cash"
                      type="number"
                      value={initialCash}
                      onChange={(value) => {
                        setInitialCash(value);
                        if (cashError) setCashError("");
                        if (actionError) setActionError(null);
                      }}
                      disabled={resetting}
                      error={cashError || undefined}
                      helper="USD. Debe ser mayor que cero."
                    />
                  </div>
                  <Button
                    type="submit"
                    variant="danger"
                    className="h-[38px] w-full sm:w-auto"
                    disabled={resetting}
                  >
                    <RotateCcw className="w-4 h-4 mr-1" aria-hidden="true" />
                    {resetting ? "Reiniciando..." : "Reiniciar cartera"}
                  </Button>
                </form>

                {actionError && (
                  <div
                    className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
                    role="alert"
                  >
                    <p>{actionError.message}</p>
                    {actionError.detail && (
                      <details className="mt-2">
                        <summary className="cursor-pointer text-xs text-red-300/80">
                          Detalle técnico
                        </summary>
                        <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                          {actionError.detail}
                        </p>
                      </details>
                    )}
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
              </Card>
            </>
          ) : (
            <Card className="p-8 text-center text-sm text-tradeo-muted">
              No hay datos de cartera disponibles.
            </Card>
          )}
        </div>
      ) : (
        <div
          role="tabpanel"
          id="portfolio-panel-real"
          aria-labelledby="portfolio-tab-real"
        >
          <RealPanel />
        </div>
      )}
    </div>
  );
}
