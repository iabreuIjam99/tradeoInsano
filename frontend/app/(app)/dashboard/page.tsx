"use client";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import {
  Bell,
  CalendarClock,
  CheckCircle,
  Clock,
  Play,
  RefreshCw,
  Watch,
} from "lucide-react";

interface Health {
  status: string;
}
interface Me {
  username: string;
}
interface DashboardSummary {
  api: string;
  llm_configured: boolean;
  telegram_configured: boolean;
  watchlist_count: number;
  last_cycle_at: string | null;
  alerts_today: number;
  unread_alerts: number;
  next_run_at: string | null;
}
interface DegradedSummary {
  api: "degraded";
  db: string;
  detail: string;
}
type SummaryPayload = DashboardSummary | DegradedSummary;

function isDegradedSummary(value: SummaryPayload): value is DegradedSummary {
  return value.api === "degraded";
}
interface RunNowResult {
  ran_at: string;
  status: string;
}

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-DO", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

interface StatCardProps {
  label: string;
  value: string;
  icon: ReactNode;
  error?: string;
  href?: string;
}

function StatCard({ label, value, icon, error, href }: StatCardProps) {
  const card = (
    <Card className="p-4">
      <div className="flex items-center gap-3">
        <div className="rounded-lg p-2 bg-tradeo-bg">{icon}</div>
        <div className="min-w-0">
          <p className="text-xs text-tradeo-muted">{label}</p>
          <p className="font-medium text-tradeo-text truncate">{value}</p>
          {error && (
            <p className="text-xs text-red-400 truncate" role="alert">
              {error}
            </p>
          )}
        </div>
      </div>
    </Card>
  );

  if (href) {
    return (
      <Link
        href={href}
        className="block rounded-[12px] hover:opacity-90 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
      >
        {card}
      </Link>
    );
  }
  return card;
}

export default function DashboardPage() {
  const [user, setUser] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [degradedDetail, setDegradedDetail] = useState<string | null>(null);
  const [endpointErrors, setEndpointErrors] = useState<Record<string, string>>(
    {},
  );
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [runFeedback, setRunFeedback] = useState<{
    kind: "ok" | "error";
    text: string;
  } | null>(null);

  const refresh = useCallback(
    async (shouldApply: () => boolean = () => true, signal?: AbortSignal) => {
      setLoading(true);
      setEndpointErrors({});
      const [meResult, healthResult, summaryResult] = await Promise.allSettled([
        api<Me>("/api/auth/me", { signal }),
        api<Health>("/api/health", { signal }),
        api<SummaryPayload>("/api/dashboard/summary", { signal }),
      ]);

      if (!shouldApply()) return;

      const nextErrors: Record<string, string> = {};
      const hadUser = meResult.status === "fulfilled";
      const hadHealth = healthResult.status === "fulfilled";

      setUser(hadUser ? meResult.value.username : null);
      setHealth(hadHealth ? healthResult.value : null);

      let degraded: string | null = null;
      if (summaryResult.status === "fulfilled") {
        if (isDegradedSummary(summaryResult.value)) {
          setSummary(null);
          degraded =
            summaryResult.value.detail || "El resumen del panel no está disponible.";
        } else {
          setSummary(summaryResult.value);
        }
      } else {
        setSummary(null);
        const reason = summaryResult.reason;
        if (reason instanceof ApiError && reason.status === 503) {
          degraded = reason.detail || "La base de datos no responde.";
        } else {
          nextErrors.summary = errorMessage(reason);
        }
      }

      if (!hadUser) nextErrors.me = errorMessage(meResult.reason);
      if (!hadHealth) nextErrors.health = errorMessage(healthResult.reason);

      setDegradedDetail(degraded);
      setEndpointErrors(nextErrors);
      setLoading(false);
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    const run = async () => {
      await refresh(() => !controller.signal.aborted, controller.signal);
    };
    void run();
    return () => controller.abort();
  }, [refresh]);

  const runNow = async () => {
    setRunFeedback(null);
    setRunning(true);
    try {
      const result = await api<RunNowResult>("/api/scheduler/run-now", {
        method: "POST",
      });
      setRunFeedback({
        kind: "ok",
        text: `Ciclo ejecutado (${result.status}) a las ${formatDate(result.ran_at)}.`,
      });
      await refresh();
    } catch (err) {
      setRunFeedback({ kind: "error", text: errorMessage(err) });
    } finally {
      setRunning(false);
    }
  };

  const summaryError = endpointErrors.summary;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-tradeo-text">
            Panel de operaciones
          </h1>
          <p
            className={
              endpointErrors.me ? "text-sm text-red-400" : "text-tradeo-muted"
            }
            role={endpointErrors.me ? "alert" : undefined}
          >
            {user
              ? `Bienvenido, ${user}`
              : endpointErrors.me
                ? `No se pudo cargar la sesión: ${endpointErrors.me}`
                : "Sesión iniciada"}
          </p>
        </div>
        <div className="flex flex-col sm:flex-row gap-2">
          <Button
            onClick={runNow}
            disabled={running || loading}
            variant="ghost"
            className="flex items-center gap-2"
          >
            <Play className="w-4 h-4" aria-hidden="true" />
            {running ? "Ejecutando…" : "Ejecutar ciclo ahora"}
          </Button>
          <Button
            onClick={() => void refresh()}
            disabled={loading || running}
            className="flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" aria-hidden="true" />
            Actualizar
          </Button>
        </div>
      </div>

      {degradedDetail && (
        <div
          className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-300"
          role="alert"
        >
          <p className="font-semibold">Panel degradado</p>
          <p>{degradedDetail}</p>
        </div>
      )}

      {summaryError && (
        <div
          className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-400"
          role="alert"
        >
          No se pudo cargar el resumen del panel: {summaryError}
        </div>
      )}

      {runFeedback && (
        <div
          className={`rounded-lg border p-3 text-sm ${
            runFeedback.kind === "ok"
              ? "border-green-500/30 bg-green-500/10 text-green-400"
              : "border-red-500/30 bg-red-500/10 text-red-400"
          }`}
          role="status"
        >
          {runFeedback.text}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="API"
          value={
            health ? "Conectada" : endpointErrors.health ? "Sin respuesta" : "—"
          }
          icon={<CheckCircle className="w-5 h-5 text-green-400" />}
          error={endpointErrors.health}
        />
        <StatCard
          label="LLM"
          value={
            summary ? (summary.llm_configured ? "Configurado" : "No configurado") : "—"
          }
          icon={<CheckCircle className="w-5 h-5 text-tradeo-accent" />}
        />
        <StatCard
          label="Telegram"
          value={
            summary
              ? summary.telegram_configured
                ? "Configurado"
                : "No configurado"
              : "—"
          }
          icon={<CheckCircle className="w-5 h-5 text-tradeo-accent" />}
        />
        <StatCard
          label="Watchlist"
          value={summary ? String(summary.watchlist_count) : "—"}
          icon={<Watch className="w-5 h-5 text-tradeo-muted" />}
        />
        <StatCard
          label="Última ejecución"
          value={summary ? formatDate(summary.last_cycle_at) : "—"}
          icon={<Clock className="w-5 h-5 text-tradeo-muted" />}
        />
        <StatCard
          label="Alertas hoy"
          value={summary ? String(summary.alerts_today ?? 0) : "—"}
          icon={<Bell className="w-5 h-5 text-tradeo-muted" />}
          href="/alerts"
        />
        <StatCard
          label="Sin leer"
          value={summary ? String(summary.unread_alerts ?? 0) : "—"}
          icon={<Bell className="w-5 h-5 text-amber-400" />}
          href="/alerts"
        />
        <StatCard
          label="Próxima ejecución"
          value={summary ? formatDate(summary.next_run_at) : "—"}
          icon={<CalendarClock className="w-5 h-5 text-tradeo-muted" />}
        />
      </div>

      <p className="text-xs text-tradeo-muted">
        El ciclo diario analiza, genera señales simuladas y no ejecuta órdenes
        reales; se programa de lunes a viernes a las 18:15
        (America/Santo_Domingo). La cartera real es solo lectura y no se opera.
      </p>

      <p className="text-xs text-tradeo-muted">
        ¿Necesitas analizar un símbolo o revisar una tesis?{" "}
        <Link
          href="/analysis"
          className="font-medium text-tradeo-accent hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
        >
          Abrir análisis
        </Link>
      </p>
    </div>
  );
}
