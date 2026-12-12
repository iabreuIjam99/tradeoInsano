"use client";

import {
  useCallback,
  useEffect,
  useState,
  type ElementType,
  type FormEvent,
} from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import {
  Activity,
  CheckCircle,
  Eye,
  Newspaper,
  RefreshCw,
  Save,
  ScrollText,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface MesaAgent {
  key: string;
  label: string;
  configured: boolean;
  last_run_at: string | null;
  stance: string | null;
  confidence: number | null;
  model: string | null;
  summary: string | null;
}

interface MesaLimits {
  daily_token_limit: number;
  price_input_per_1k: number;
  price_output_per_1k: number;
}

interface MesaStatus {
  agents: MesaAgent[];
  limits: MesaLimits;
}

interface MesaRun {
  cycle_id: string | null;
  ran_at: string | null;
  duration_ms: number;
  trigger: string | null;
  status: string;
  analyzed: number;
  errors: number;
  symbols: string[];
  total_tokens: number;
  cost: number;
}

interface CoverageSymbol {
  symbol: string;
  last_thesis_at: string | null;
  thesis_count: number;
}

interface Coverage {
  total: number;
  covered: number;
  coverage_pct: number;
  next_symbols: string[];
  per_symbol: CoverageSymbol[];
}

interface AnalysisSettings {
  symbols_per_cycle: number;
  cache_days: number;
  daily_token_limit: number;
  price_input_per_1k: number;
  price_output_per_1k: number;
}

interface SettingsForm {
  symbols_per_cycle: string;
  cache_days: string;
  daily_token_limit: string;
  price_input_per_1k: string;
  price_output_per_1k: string;
}

type EndpointKey = "status" | "runs" | "coverage" | "settings";

interface Feedback {
  kind: "ok" | "error";
  text: string;
}

const EMPTY_FORM: SettingsForm = {
  symbols_per_cycle: "5",
  cache_days: "1",
  daily_token_limit: "0",
  price_input_per_1k: "0",
  price_output_per_1k: "0",
};

const ENDPOINT_LABELS: Record<EndpointKey, string> = {
  status: "el estado de los agentes",
  runs: "las corridas",
  coverage: "la cobertura",
  settings: "los ajustes",
};

const AGENT_ICONS: Record<string, ElementType> = {
  technical: Activity,
  news: Newspaper,
  vision: Eye,
};

const AGENT_LABELS: Record<string, string> = {
  technical: "Técnico",
  news: "Noticias",
  vision: "Visión",
};

const STANCE_LABELS: Record<string, string> = {
  bullish: "Alcista",
  bearish: "Bajista",
  neutral: "Neutral",
};

const RUN_STATUS: Record<string, { label: string; tone: string }> = {
  completed: { label: "Completado", tone: "text-green-400" },
  skipped: { label: "Omitido", tone: "text-amber-400" },
  failed: { label: "Fallido", tone: "text-red-400" },
};

const TRIGGER_LABELS: Record<string, string> = {
  scheduled: "Programado",
  manual: "Manual",
};

/* ------------------------------------------------------------------ */
/* Normalización y formato                                             */
/* ------------------------------------------------------------------ */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function toText(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function toNonNegative(value: unknown): number {
  const number = toNumber(value);
  return number !== null && number >= 0 ? number : 0;
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function normalizeStatus(value: unknown): MesaStatus | null {
  if (!isRecord(value) || !Array.isArray(value.agents)) return null;
  const agents: MesaAgent[] = [];
  for (const raw of value.agents) {
    if (!isRecord(raw) || typeof raw.key !== "string") continue;
    agents.push({
      key: raw.key,
      label:
        typeof raw.label === "string"
          ? raw.label
          : (AGENT_LABELS[raw.key] ?? raw.key),
      configured: raw.configured === true,
      last_run_at: toText(raw.last_run_at),
      stance: toText(raw.stance),
      confidence: toNumber(raw.confidence),
      model: toText(raw.model),
      summary: toText(raw.summary),
    });
  }
  if (agents.length === 0) return null;
  const limits = isRecord(value.limits) ? value.limits : {};
  return {
    agents,
    limits: {
      daily_token_limit: toNonNegative(limits.daily_token_limit),
      price_input_per_1k: toNonNegative(limits.price_input_per_1k),
      price_output_per_1k: toNonNegative(limits.price_output_per_1k),
    },
  };
}

function normalizeRuns(value: unknown): MesaRun[] | null {
  if (!isRecord(value) || !Array.isArray(value.runs)) return null;
  const runs: MesaRun[] = [];
  for (const raw of value.runs) {
    if (!isRecord(raw)) continue;
    const usage = isRecord(raw.usage) ? raw.usage : {};
    runs.push({
      cycle_id: toText(raw.cycle_id),
      ran_at: toText(raw.ran_at),
      duration_ms: toNonNegative(raw.duration_ms),
      trigger: toText(raw.trigger),
      status: toText(raw.status) ?? "completed",
      analyzed: toNonNegative(raw.analyzed),
      errors: toNonNegative(raw.errors),
      symbols: stringList(raw.symbols),
      total_tokens: toNonNegative(usage.total_tokens),
      cost: toNonNegative(raw.cost),
    });
  }
  return runs;
}

function normalizeCoverage(value: unknown): Coverage | null {
  if (!isRecord(value)) return null;
  if (!Array.isArray(value.per_symbol)) return null;
  const perSymbol: CoverageSymbol[] = [];
  for (const raw of value.per_symbol) {
    if (!isRecord(raw) || typeof raw.symbol !== "string") continue;
    perSymbol.push({
      symbol: raw.symbol,
      last_thesis_at: toText(raw.last_thesis_at),
      thesis_count: toNonNegative(raw.thesis_count),
    });
  }
  return {
    total: toNonNegative(value.total),
    covered: toNonNegative(value.covered),
    coverage_pct: toNonNegative(value.coverage_pct),
    next_symbols: stringList(value.next_symbols),
    per_symbol: perSymbol,
  };
}

function normalizeSettings(value: unknown): AnalysisSettings | null {
  if (!isRecord(value)) return null;
  const keys = [
    "symbols_per_cycle",
    "cache_days",
    "daily_token_limit",
    "price_input_per_1k",
    "price_output_per_1k",
  ] as const;
  const parsed = {} as AnalysisSettings;
  for (const key of keys) {
    const number = toNumber(value[key]);
    if (number === null) return null;
    parsed[key] = number;
  }
  return parsed;
}

function formFromSettings(settings: AnalysisSettings): SettingsForm {
  return {
    symbols_per_cycle: String(settings.symbols_per_cycle),
    cache_days: String(settings.cache_days),
    daily_token_limit: String(settings.daily_token_limit),
    price_input_per_1k: String(settings.price_input_per_1k),
    price_output_per_1k: String(settings.price_output_per_1k),
  };
}

function parseIntInRange(
  raw: string,
  minimum: number,
  maximum: number,
): number | null {
  const text = raw.trim();
  if (!text) return null;
  const value = Number(text);
  if (
    !Number.isFinite(value) ||
    !Number.isInteger(value) ||
    value < minimum ||
    value > maximum
  ) {
    return null;
  }
  return value;
}

function parseNonNegative(raw: string): number | null {
  const text = raw.trim();
  if (!text) return null;
  const value = Number(text);
  if (!Number.isFinite(value) || value < 0) return null;
  return value;
}

function parseSettingsForm(
  form: SettingsForm,
): { values: AnalysisSettings } | { error: string } {
  const symbols = parseIntInRange(form.symbols_per_cycle, 1, 50);
  if (symbols === null) {
    return { error: "Símbolos por ciclo debe ser un entero entre 1 y 50." };
  }
  const cacheDays = parseIntInRange(form.cache_days, 0, 30);
  if (cacheDays === null) {
    return { error: "Los días de cache deben ser un entero entre 0 y 30." };
  }
  const dailyLimit = parseIntInRange(
    form.daily_token_limit,
    0,
    1_000_000_000,
  );
  if (dailyLimit === null) {
    return { error: "El límite diario debe ser un entero mayor o igual a 0." };
  }
  const priceInput = parseNonNegative(form.price_input_per_1k);
  const priceOutput = parseNonNegative(form.price_output_per_1k);
  if (priceInput === null || priceOutput === null) {
    return {
      error: "Los precios por 1k tokens deben ser números finitos >= 0.",
    };
  }
  return {
    values: {
      symbols_per_cycle: symbols,
      cache_days: cacheDays,
      daily_token_limit: dailyLimit,
      price_input_per_1k: priceInput,
      price_output_per_1k: priceOutput,
    },
  };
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

function fmtDuration(milliseconds: number): string {
  const seconds = milliseconds / 1000;
  if (!Number.isFinite(seconds) || seconds <= 0) return "0.0 s";
  return `${seconds.toFixed(1)} s`;
}

function fmtInt(value: number): string {
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
  }).format(value);
}

function fmtPct(fraction: number): string {
  if (!Number.isFinite(fraction) || fraction <= 0) return "0.0%";
  return `${(fraction * 100).toFixed(1)}%`;
}

function fmtCost(cost: number): string {
  return `$${cost.toFixed(4)}`;
}

function compactSymbols(symbols: string[]): string {
  if (symbols.length === 0) return "—";
  if (symbols.length <= 4) return symbols.join(", ");
  return `${symbols.slice(0, 4).join(", ")} +${symbols.length - 4}`;
}

/* ------------------------------------------------------------------ */
/* Subcomponentes                                                      */
/* ------------------------------------------------------------------ */

function AgentTile({ agent }: { agent: MesaAgent }) {
  const Icon = AGENT_ICONS[agent.key] ?? Activity;
  const stance = agent.stance
    ? (STANCE_LABELS[agent.stance] ?? agent.stance)
    : null;

  return (
    <div className="rounded-lg border border-tradeo-border bg-tradeo-bg p-4 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-tradeo-text">
          <Icon className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
          {agent.label}
        </h3>
        <span
          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${
            agent.configured
              ? "border-green-500/40 bg-green-500/10 text-green-400"
              : "border-tradeo-border bg-tradeo-panel text-tradeo-muted"
          }`}
        >
          {agent.configured ? "Configurado" : "Sin configurar"}
        </span>
      </div>
      <p className="text-xs text-tradeo-muted">
        Última corrida:{" "}
        <span className="text-tradeo-text tabular-nums">
          {fmtDate(agent.last_run_at)}
        </span>
      </p>
      {agent.stance && (
        <p className="text-xs text-tradeo-muted">
          Postura:{" "}
          <span className="font-medium text-tradeo-text">{stance}</span>
          {agent.confidence !== null && (
            <>
              {" · Confianza "}
              <span className="text-tradeo-text tabular-nums">
                {(agent.confidence * 100).toFixed(0)}%
              </span>
            </>
          )}
        </p>
      )}
      {agent.key === "vision" && (agent.model || agent.summary) && (
        <p className="text-xs text-tradeo-muted break-words">
          {agent.model && (
            <>
              Modelo:{" "}
              <span className="font-mono text-tradeo-text">
                {agent.model}
              </span>
            </>
          )}
          {agent.model && agent.summary ? " · " : null}
          {agent.summary ? `Última observación: ${agent.summary}` : null}
        </p>
      )}
      {!agent.configured && (
        <p className="text-xs text-tradeo-muted">
          Configúralo en Ajustes para que participe en el ciclo.
        </p>
      )}
    </div>
  );
}

function SettingsCard({
  settings,
  form,
  saving,
  feedback,
  onChange,
  onSubmit,
}: {
  settings: AnalysisSettings | null;
  form: SettingsForm;
  saving: boolean;
  feedback: Feedback | null;
  onChange: (field: keyof SettingsForm, value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <Card className="p-5 space-y-4">
      <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
        <Save className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
        Ajustes de análisis
      </h2>
      {!settings && (
        <p className="text-xs text-amber-400" role="status">
          No se pudo cargar la configuración actual. Puedes guardar valores
          nuevos igualmente.
        </p>
      )}
      <form onSubmit={onSubmit} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field
            id="mesa-symbols-per-cycle"
            label="Símbolos por ciclo"
            type="number"
            min={1}
            max={50}
            step={1}
            value={form.symbols_per_cycle}
            onChange={(value) => onChange("symbols_per_cycle", value)}
            helper="1 a 50. El ciclo analiza los menos recientes."
            disabled={saving}
          />
          <Field
            id="mesa-cache-days"
            label="Cache de tesis (días)"
            type="number"
            min={0}
            max={30}
            step={1}
            value={form.cache_days}
            onChange={(value) => onChange("cache_days", value)}
            helper="0 desactiva el cache y fuerza un análisis nuevo."
            disabled={saving}
          />
          <Field
            id="mesa-daily-token-limit"
            label="Límite diario de tokens"
            type="number"
            min={0}
            step={1}
            value={form.daily_token_limit}
            onChange={(value) => onChange("daily_token_limit", value)}
            helper="0 = sin límite diario."
            disabled={saving}
          />
          <Field
            id="mesa-price-input"
            label="Precio entrada / 1k tokens"
            type="number"
            min={0}
            step="any"
            value={form.price_input_per_1k}
            onChange={(value) => onChange("price_input_per_1k", value)}
            helper="0 = sin tarifa (no se estima costo)."
            disabled={saving}
          />
          <Field
            id="mesa-price-output"
            label="Precio salida / 1k tokens"
            type="number"
            min={0}
            step="any"
            value={form.price_output_per_1k}
            onChange={(value) => onChange("price_output_per_1k", value)}
            helper="0 = sin tarifa (no se estima costo)."
            disabled={saving}
          />
        </div>
        {feedback && (
          <div
            className={`rounded-lg border p-3 text-sm ${
              feedback.kind === "ok"
                ? "border-green-500/30 bg-green-500/10 text-green-400"
                : "border-red-500/30 bg-red-500/10 text-red-400"
            }`}
            role={feedback.kind === "ok" ? "status" : "alert"}
          >
            {feedback.text}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={saving}>
            <Save className="w-4 h-4 mr-1" aria-hidden="true" />
            {saving ? "Guardando…" : "Guardar ajustes"}
          </Button>
          <span className="text-xs text-tradeo-muted">
            0 = sin límite / sin tarifa.
          </span>
        </div>
      </form>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function MesaPage() {
  const [status, setStatus] = useState<MesaStatus | null>(null);
  const [runs, setRuns] = useState<MesaRun[] | null>(null);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [settings, setSettings] = useState<AnalysisSettings | null>(null);
  const [form, setForm] = useState<SettingsForm>(EMPTY_FORM);

  const [errors, setErrors] = useState<Partial<Record<EndpointKey, string>>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setErrors({});
    const [statusResult, runsResult, coverageResult, settingsResult] =
      await Promise.allSettled([
        api<unknown>("/api/mesa/status", { signal }),
        api<unknown>("/api/mesa/runs?limit=20", { signal }),
        api<unknown>("/api/analysis/coverage", { signal }),
        api<unknown>("/api/analysis/settings", { signal }),
      ]);
    if (signal?.aborted) return;

    const nextErrors: Partial<Record<EndpointKey, string>> = {};

    if (statusResult.status === "fulfilled") {
      const parsed = normalizeStatus(statusResult.value);
      if (parsed) setStatus(parsed);
      else nextErrors.status = "Respuesta del servidor no válida.";
    } else {
      nextErrors.status = errorMessage(statusResult.reason);
    }

    if (runsResult.status === "fulfilled") {
      const parsed = normalizeRuns(runsResult.value);
      if (parsed) setRuns(parsed);
      else nextErrors.runs = "Respuesta del servidor no válida.";
    } else {
      nextErrors.runs = errorMessage(runsResult.reason);
    }

    if (coverageResult.status === "fulfilled") {
      const parsed = normalizeCoverage(coverageResult.value);
      if (parsed) setCoverage(parsed);
      else nextErrors.coverage = "Respuesta del servidor no válida.";
    } else {
      nextErrors.coverage = errorMessage(coverageResult.reason);
    }

    if (settingsResult.status === "fulfilled") {
      const parsed = normalizeSettings(settingsResult.value);
      if (parsed) {
        setSettings(parsed);
        setForm(formFromSettings(parsed));
      } else {
        nextErrors.settings = "Respuesta del servidor no válida.";
      }
    } else {
      nextErrors.settings = errorMessage(settingsResult.reason);
    }

    setErrors(nextErrors);
    setLoading(false);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const run = async () => {
      await refresh(controller.signal);
    };
    void run();
    return () => controller.abort();
  }, [refresh]);

  const saveSettings = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const parsed = parseSettingsForm(form);
    if ("error" in parsed) {
      setFeedback({ kind: "error", text: parsed.error });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const response = await api<unknown>("/api/analysis/settings", {
        method: "PUT",
        body: JSON.stringify(parsed.values),
      });
      const updated = normalizeSettings(response);
      if (!updated) {
        throw new Error("La respuesta del servidor no es válida.");
      }
      setSettings(updated);
      setForm(formFromSettings(updated));
      setFeedback({
        kind: "ok",
        text: "Ajustes guardados. Se aplicarán en el próximo ciclo.",
      });
    } catch (err) {
      setFeedback({ kind: "error", text: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  };

  const handleFormChange = (field: keyof SettingsForm, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
  };

  const priceInput =
    settings?.price_input_per_1k ??
    status?.limits.price_input_per_1k ??
    0;
  const priceOutput =
    settings?.price_output_per_1k ??
    status?.limits.price_output_per_1k ??
    0;
  const pricingConfigured = priceInput > 0 || priceOutput > 0;

  const errorEntries = Object.entries(errors) as Array<[EndpointKey, string]>;
  const fullyLoading =
    loading && !status && !runs && !coverage && !settings;
  const coveragePercent = coverage
    ? Math.max(0, Math.min(100, Math.round(coverage.coverage_pct * 100)))
    : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-tradeo-text">Mesa</h1>
          <p className="text-tradeo-muted">
            Agentes, corridas del ciclo, cobertura de la watchlist y ajustes de
            análisis. No ejecuta órdenes.
          </p>
        </div>
        <div className="flex flex-col sm:flex-row gap-2">
          <Link
            href="/analysis"
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-tradeo-border px-3 py-2 text-sm font-medium text-tradeo-text transition-colors hover:bg-[#151519] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
          >
            Abrir análisis
          </Link>
          <Button
            onClick={() => void refresh()}
            disabled={loading}
            variant="ghost"
            className="flex items-center gap-2"
          >
            <RefreshCw
              className={`w-4 h-4 ${loading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {loading ? "Actualizando…" : "Actualizar"}
          </Button>
        </div>
      </div>

      {errorEntries.length > 0 && (
        <div
          className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-300"
          role="alert"
        >
          <p className="font-medium">
            Algunos datos no se pudieron cargar:
          </p>
          <ul className="list-disc space-y-1 pl-4">
            {errorEntries.map(([key, message]) => (
              <li key={key}>
                {ENDPOINT_LABELS[key]}: {message}
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="ghost"
            className="px-2.5 py-1.5"
            onClick={() => void refresh()}
            disabled={loading}
          >
            Reintentar
          </Button>
        </div>
      )}

      {fullyLoading ? (
        <Card className="p-8 text-center">
          <p className="text-sm text-tradeo-muted" role="status">
            Cargando mesa…
          </p>
        </Card>
      ) : (
        <>
          <Card className="p-5 space-y-4">
            <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
              <Activity
                className="w-4 h-4 text-tradeo-accent"
                aria-hidden="true"
              />
              Agentes
            </h2>
            {status ? (
              <div className="grid gap-3 md:grid-cols-3">
                {status.agents.map((agent) => (
                  <AgentTile key={agent.key} agent={agent} />
                ))}
              </div>
            ) : (
              <p className="text-sm text-tradeo-muted" role="status">
                No se pudo cargar el estado de los agentes.
              </p>
            )}
          </Card>

          <Card className="p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
                <ScrollText
                  className="w-4 h-4 text-tradeo-accent"
                  aria-hidden="true"
                />
                Corridas recientes
              </h2>
              <span className="text-xs text-tradeo-muted">Últimas 20</span>
            </div>
            {runs === null ? (
              <p className="text-sm text-tradeo-muted" role="status">
                No se pudieron cargar las corridas.
              </p>
            ) : runs.length === 0 ? (
              <p className="text-sm text-tradeo-muted">
                Todavía no hay corridas registradas. Ejecuta un ciclo desde el
                panel o espera al ciclo programado.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-tradeo-border text-xs uppercase tracking-wide text-tradeo-muted">
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Fecha
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Duración
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Disparo
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Estado
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Símbolos
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Errores
                      </th>
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Tokens
                      </th>
                      <th scope="col" className="py-2 font-medium">
                        Costo
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-tradeo-border">
                    {runs.map((run, index) => {
                      const statusMeta =
                        RUN_STATUS[run.status] ?? RUN_STATUS.completed;
                      return (
                        <tr key={run.cycle_id ?? `run-${index}`}>
                          <td className="py-2 pr-3 whitespace-nowrap text-tradeo-text tabular-nums">
                            {fmtDate(run.ran_at)}
                          </td>
                          <td className="py-2 pr-3 text-tradeo-muted tabular-nums">
                            {fmtDuration(run.duration_ms)}
                          </td>
                          <td className="py-2 pr-3 text-tradeo-muted">
                            {run.trigger
                              ? (TRIGGER_LABELS[run.trigger] ?? run.trigger)
                              : "—"}
                          </td>
                          <td className="py-2 pr-3">
                            <span className={`font-medium ${statusMeta.tone}`}>
                              {statusMeta.label}
                            </span>
                          </td>
                          <td
                            className="max-w-[220px] truncate py-2 pr-3 text-tradeo-text"
                            title={run.symbols.join(", ")}
                          >
                            {compactSymbols(run.symbols)}
                          </td>
                          <td
                            className={`py-2 pr-3 tabular-nums ${
                              run.errors > 0
                                ? "text-red-400"
                                : "text-tradeo-muted"
                            }`}
                          >
                            {fmtInt(run.errors)}
                          </td>
                          <td className="py-2 pr-3 text-tradeo-text tabular-nums">
                            {fmtInt(run.total_tokens)}
                          </td>
                          <td className="py-2 text-tradeo-muted tabular-nums">
                            {pricingConfigured ? (
                              fmtCost(run.cost)
                            ) : (
                              <span className="text-tradeo-muted">
                                sin tarifa configurada
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 font-semibold text-tradeo-text">
                  <CheckCircle
                    className="w-4 h-4 text-tradeo-accent"
                    aria-hidden="true"
                  />
                  Cobertura de watchlist
                </h2>
                {coverage && (
                  <span className="text-xs text-tradeo-muted tabular-nums">
                    {coverage.covered} / {coverage.total}
                  </span>
                )}
              </div>
              {coverage ? (
                <>
                  <div>
                    <div className="flex flex-wrap items-end justify-between gap-2">
                      <p className="text-2xl font-semibold text-tradeo-text tabular-nums">
                        {fmtPct(coverage.coverage_pct)}
                      </p>
                      <p className="text-xs text-tradeo-muted">
                        {coverage.covered} de {coverage.total} símbolos con
                        tesis
                      </p>
                    </div>
                    <div
                      className="mt-2 h-2 overflow-hidden rounded-full bg-tradeo-bg"
                      role="progressbar"
                      aria-label="Cobertura de tesis de la watchlist"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={coveragePercent}
                    >
                      <div
                        className="h-full rounded-full bg-tradeo-accent"
                        style={{ width: `${coveragePercent}%` }}
                      />
                    </div>
                  </div>

                  <div>
                    <p className="text-xs font-medium uppercase tracking-wide text-tradeo-muted">
                      Próximos símbolos
                    </p>
                    {coverage.next_symbols.length === 0 ? (
                      <p className="mt-1.5 text-sm text-tradeo-muted">
                        Sin símbolos pendientes en la watchlist.
                      </p>
                    ) : (
                      <ul className="mt-1.5 flex flex-wrap gap-1.5">
                        {coverage.next_symbols.map((symbol) => (
                          <li
                            key={symbol}
                            className="rounded border border-tradeo-border bg-tradeo-bg px-2 py-0.5 font-mono text-xs text-tradeo-text"
                          >
                            {symbol}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {coverage.per_symbol.length > 0 && (
                    <details>
                      <summary className="cursor-pointer text-sm text-tradeo-muted hover:text-tradeo-text">
                        Detalle por símbolo ({coverage.total})
                      </summary>
                      <ul className="mt-2 max-h-64 space-y-1 overflow-y-auto pr-1">
                        {coverage.per_symbol.map((item) => (
                          <li
                            key={item.symbol}
                            className="flex flex-wrap items-center justify-between gap-2 rounded border border-tradeo-border bg-tradeo-bg px-2 py-1 text-xs"
                          >
                            <span className="font-medium text-tradeo-text">
                              {item.symbol}
                            </span>
                            <span className="text-tradeo-muted tabular-nums">
                              {item.thesis_count === 0
                                ? "sin tesis"
                                : `${item.thesis_count} tesis · ${fmtDate(
                                    item.last_thesis_at,
                                  )}`}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}

                  <Link
                    href="/analysis"
                    className="inline-block text-sm font-medium text-tradeo-accent hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
                  >
                    Abrir análisis
                  </Link>
                </>
              ) : (
                <p className="text-sm text-tradeo-muted" role="status">
                  No se pudo cargar la cobertura.
                </p>
              )}
            </Card>

            <SettingsCard
              settings={settings}
              form={form}
              saving={saving}
              feedback={feedback}
              onChange={handleFormChange}
              onSubmit={saveSettings}
            />
          </div>
        </>
      )}

      <p className="text-xs text-tradeo-muted">
        La mesa es de solo lectura salvo los ajustes de análisis. El costo es
        una estimación opcional a partir de los precios configurados; 0
        significa sin tarifa.
      </p>
    </div>
  );
}
