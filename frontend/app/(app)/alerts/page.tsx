"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import {
  Bell,
  BellOff,
  CheckCheck,
  RefreshCw,
  Send,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface AlertItem {
  id: number;
  signal_id: number;
  channel: string;
  title: string;
  body: string;
  priority: string;
  status: string;
  created_at: string | null;
  read_at: string | null;
}

interface AlertSettings {
  enabled: boolean;
  analysis_enabled: boolean;
  signals_enabled: boolean;
  max_per_day: number;
  cooldown_days: number;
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
/* Presentación                                                        */
/* ------------------------------------------------------------------ */

const INPUT_CLASS =
  "w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed";

const CHANNEL_META: Record<string, { label: string; tone: string }> = {
  inapp: {
    label: "En app",
    tone: "border-tradeo-accent/40 bg-tradeo-accent/10 text-tradeo-accent",
  },
  telegram: {
    label: "Telegram",
    tone: "border-sky-500/40 bg-sky-500/10 text-sky-400",
  },
};

const STATUS_META: Record<string, { label: string; tone: string }> = {
  sent: {
    label: "Enviada",
    tone: "border-green-500/40 bg-green-500/10 text-green-400",
  },
  failed: {
    label: "Fallida",
    tone: "border-red-500/40 bg-red-500/10 text-red-400",
  },
  pending: {
    label: "Pendiente",
    tone: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  },
};

const FALLBACK_TONE = "border-tradeo-border bg-tradeo-bg text-tradeo-muted";

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function toUiError(reason: unknown): UiError {
  const raw = errorMessage(reason);
  if (raw === "Notification not found") {
    return { message: "La alerta ya no existe." };
  }
  if (raw === "At least one setting is required") {
    return { message: "No hay cambios de configuración que guardar." };
  }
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

function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("es-DO", {
    dateStyle: "short",
    timeStyle: "short",
  });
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

function normalizeAlert(value: unknown): AlertItem | null {
  if (!isRecord(value)) return null;
  const {
    id,
    signal_id,
    channel,
    title,
    body,
    priority,
    status,
    created_at,
    read_at,
  } = value;
  if (!isFiniteNumber(id) || !isFiniteNumber(signal_id)) return null;
  if (
    typeof channel !== "string" ||
    typeof title !== "string" ||
    typeof body !== "string" ||
    typeof priority !== "string" ||
    typeof status !== "string"
  ) {
    return null;
  }
  if (created_at !== null && typeof created_at !== "string") return null;
  if (read_at !== null && typeof read_at !== "string") return null;
  return {
    id,
    signal_id,
    channel,
    title,
    body,
    priority,
    status,
    created_at,
    read_at,
  };
}

function normalizeAlerts(value: unknown): AlertItem[] | null {
  if (!Array.isArray(value)) return null;
  const rows: AlertItem[] = [];
  for (const item of value) {
    const alert = normalizeAlert(item);
    if (!alert) return null;
    rows.push(alert);
  }
  return rows;
}

function normalizeSettings(value: unknown): AlertSettings | null {
  if (!isRecord(value)) return null;
  const {
    enabled,
    analysis_enabled,
    signals_enabled,
    max_per_day,
    cooldown_days,
  } = value;
  if (
    typeof enabled !== "boolean" ||
    typeof analysis_enabled !== "boolean" ||
    typeof signals_enabled !== "boolean" ||
    !isFiniteNumber(max_per_day) ||
    !isFiniteNumber(cooldown_days)
  ) {
    return null;
  }
  return {
    enabled,
    analysis_enabled,
    signals_enabled,
    max_per_day,
    cooldown_days,
  };
}

/* ------------------------------------------------------------------ */
/* Subcomponentes                                                      */
/* ------------------------------------------------------------------ */

function Badge({ label, tone }: { label: string; tone: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${tone}`}
    >
      {label}
    </span>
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

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function AlertsPage() {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [alertsStatus, setAlertsStatus] = useState<LoadStatus>("loading");
  const [alertsError, setAlertsError] = useState<UiError | null>(null);

  const [settingsStatus, setSettingsStatus] =
    useState<LoadStatus>("loading");
  const [settingsError, setSettingsError] = useState<UiError | null>(null);

  const [enabled, setEnabled] = useState(true);
  const [analysisEnabled, setAnalysisEnabled] = useState(true);
  const [signalsEnabled, setSignalsEnabled] = useState(true);
  const [maxPerDay, setMaxPerDay] = useState("3");
  const [cooldownDays, setCooldownDays] = useState("3");
  const [savingSettings, setSavingSettings] = useState(false);

  const [marking, setMarking] = useState<number | "all" | null>(null);
  const [listFeedback, setListFeedback] = useState<Feedback | null>(null);
  const [settingsFeedback, setSettingsFeedback] =
    useState<Feedback | null>(null);
  const [settingsFieldErrors, setSettingsFieldErrors] = useState<{
    max?: string;
    cooldown?: string;
  }>({});

  const alertsRequestRef = useRef(0);
  const settingsRequestRef = useRef(0);

  const loadAlerts = useCallback(async () => {
    const requestId = ++alertsRequestRef.current;
    setAlertsStatus("loading");
    setAlertsError(null);
    setListFeedback(null);
    try {
      const data = await api<unknown>("/api/alerts?limit=50");
      if (alertsRequestRef.current !== requestId) return;
      const rows = normalizeAlerts(
        isRecord(data) ? data.notifications : undefined,
      );
      if (!rows) {
        setAlertsError({
          message:
            "La respuesta de alertas no es válida. Inténtalo de nuevo.",
        });
        setAlertsStatus("error");
        return;
      }
      setAlerts(rows);
      setAlertsStatus("ready");
    } catch (err) {
      if (alertsRequestRef.current !== requestId) return;
      setAlertsError(toUiError(err));
      setAlertsStatus("error");
    }
  }, []);

  const loadSettings = useCallback(async () => {
    const requestId = ++settingsRequestRef.current;
    setSettingsStatus("loading");
    setSettingsError(null);
    setSettingsFeedback(null);
    setSettingsFieldErrors({});
    try {
      const data = await api<unknown>("/api/alerts/settings");
      if (settingsRequestRef.current !== requestId) return;
      const normalized = normalizeSettings(data);
      if (!normalized) {
        setSettingsError({
          message:
            "La respuesta de preferencias no es válida. Inténtalo de nuevo.",
        });
        setSettingsStatus("error");
        return;
      }
      setEnabled(normalized.enabled);
      setAnalysisEnabled(normalized.analysis_enabled);
      setSignalsEnabled(normalized.signals_enabled);
      setMaxPerDay(String(normalized.max_per_day));
      setCooldownDays(String(normalized.cooldown_days));
      setSettingsStatus("ready");
    } catch (err) {
      if (settingsRequestRef.current !== requestId) return;
      setSettingsError(toUiError(err));
      setSettingsStatus("error");
    }
  }, []);

  useEffect(() => {
    const load = async () => {
      await Promise.all([loadAlerts(), loadSettings()]);
    };
    void load();
  }, [loadAlerts, loadSettings]);

  const markRead = async (id: number) => {
    setMarking(id);
    setListFeedback(null);
    try {
      const data = await api<unknown>(`/api/alerts/${id}/read`, {
        method: "POST",
      });
      if (!isRecord(data) || data.ok !== true) {
        await loadAlerts();
        setListFeedback({
          kind: "error",
          message:
            "La respuesta de la alerta no es válida; la lista se ha actualizado.",
        });
        return;
      }
      const now = new Date().toISOString();
      setAlerts((prev) =>
        prev.map((item) =>
          item.id === id && !item.read_at
            ? { ...item, read_at: now }
            : item,
        ),
      );
      setListFeedback({
        kind: "ok",
        message: "Alerta marcada como leída.",
      });
    } catch (err) {
      const ui = toUiError(err);
      if (ui.message === "La alerta ya no existe.") {
        // El 404 deja la lista obsoleta: se recarga y se avisa después.
        await loadAlerts();
        setListFeedback({
          kind: "error",
          message: "La alerta ya no existía; la lista se ha actualizado.",
        });
        return;
      }
      setListFeedback({
        kind: "error",
        message: ui.message,
        detail: ui.detail,
      });
    } finally {
      setMarking(null);
    }
  };

  const markAll = async () => {
    setMarking("all");
    setListFeedback(null);
    try {
      const data = await api<unknown>("/api/alerts/read-all", {
        method: "POST",
      });
      if (!isRecord(data) || !isFiniteNumber(data.updated)) {
        await loadAlerts();
        setListFeedback({
          kind: "error",
          message:
            "La respuesta de marcado no es válida; la lista se ha actualizado.",
        });
        return;
      }
      const now = new Date().toISOString();
      setAlerts((prev) =>
        prev.map((item) =>
          item.read_at ? item : { ...item, read_at: now },
        ),
      );
      const updated = data.updated;
      setListFeedback({
        kind: "ok",
        message:
          updated === 1
            ? "1 alerta marcada como leída."
            : `${updated} alertas marcadas como leídas.`,
      });
    } catch (err) {
      const ui = toUiError(err);
      setListFeedback({
        kind: "error",
        message: ui.message,
        detail: ui.detail,
      });
    } finally {
      setMarking(null);
    }
  };

  const saveSettings = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const errors: { max?: string; cooldown?: string } = {};
    const maxRaw = maxPerDay.trim();
    if (maxRaw === "") {
      errors.max = "El máximo por día es obligatorio.";
    } else {
      const max = Number(maxRaw.replace(",", "."));
      if (!Number.isInteger(max) || max < 0 || max > 100) {
        errors.max = "Debe ser un entero entre 0 y 100.";
      }
    }
    const cooldownRaw = cooldownDays.trim();
    if (cooldownRaw === "") {
      errors.cooldown = "El cooldown es obligatorio.";
    } else {
      const cooldown = Number(cooldownRaw.replace(",", "."));
      if (!Number.isInteger(cooldown) || cooldown < 0 || cooldown > 365) {
        errors.cooldown = "Debe ser un entero entre 0 y 365 días.";
      }
    }
    if (errors.max || errors.cooldown) {
      setSettingsFieldErrors(errors);
      setSettingsFeedback(null);
      return;
    }

    const max = Number(maxRaw.replace(",", "."));
    const cooldown = Number(cooldownRaw.replace(",", "."));

    setSavingSettings(true);
    setSettingsFieldErrors({});
    setSettingsFeedback(null);
    try {
      const data = await api<unknown>("/api/alerts/settings", {
        method: "PUT",
        body: JSON.stringify({
          enabled,
          analysis_enabled: analysisEnabled,
          signals_enabled: signalsEnabled,
          max_per_day: max,
          cooldown_days: cooldown,
        }),
      });
      const normalized = normalizeSettings(data);
      if (!normalized) {
        setSettingsFeedback({
          kind: "error",
          message:
            "La respuesta de preferencias no es válida. Inténtalo de nuevo.",
        });
        return;
      }
      setEnabled(normalized.enabled);
      setAnalysisEnabled(normalized.analysis_enabled);
      setSignalsEnabled(normalized.signals_enabled);
      setMaxPerDay(String(normalized.max_per_day));
      setCooldownDays(String(normalized.cooldown_days));
      setSettingsFeedback({
        kind: "ok",
        message: "Preferencias de alertas guardadas.",
      });
    } catch (err) {
      const ui = toUiError(err);
      setSettingsFeedback({
        kind: "error",
        message: ui.message,
        detail: ui.detail,
      });
    } finally {
      setSavingSettings(false);
    }
  };

  const unreadInApp = alerts.filter(
    (item) => item.channel === "inapp" && !item.read_at,
  ).length;
  const unreadTotal = alerts.filter((item) => !item.read_at).length;

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold text-tradeo-text">Alertas</h1>
          <span className="inline-flex items-center rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-xs font-bold tracking-wide text-amber-400">
            SIMULADO
          </span>
        </div>
        <p className="text-tradeo-muted">
          Notificaciones sobre operaciones simuladas. No son órdenes reales ni
          asesoría financiera.
        </p>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="order-2 space-y-3 p-5 xl:order-1 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Bell
                className="w-4 h-4 text-tradeo-accent"
                aria-hidden="true"
              />
              <h2 className="font-semibold text-tradeo-text">
                Notificaciones
              </h2>
              {unreadInApp > 0 && (
                <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-xs text-amber-400">
                  {unreadInApp} en app sin leer
                </span>
              )}
              {unreadTotal > 0 && (
                <span className="text-xs text-tradeo-muted">
                  {unreadTotal} sin leer en total
                </span>
              )}
            </div>
            <Button
              type="button"
              variant="ghost"
              className="px-2.5 py-1.5"
              onClick={() => void markAll()}
              disabled={marking !== null || unreadTotal === 0}
              aria-label="Marcar todas las alertas como leídas"
            >
              <CheckCheck className="w-3.5 h-3.5 mr-1" aria-hidden="true" />
              {marking === "all" ? "Marcando..." : "Marcar todas"}
            </Button>
          </div>

          {listFeedback && <FeedbackBanner feedback={listFeedback} />}

          {alertsStatus === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando alertas...
            </p>
          ) : alertsStatus === "error" ? (
            <div
              className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>
                No se pudieron cargar las alertas:{" "}
                {alertsError?.message ?? "Error desconocido."}
              </p>
              {alertsError?.detail && (
                <details>
                  <summary className="cursor-pointer text-xs text-red-300/80">
                    Detalle técnico
                  </summary>
                  <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                    {alertsError.detail}
                  </p>
                </details>
              )}
              <Button
                type="button"
                variant="ghost"
                onClick={() => void loadAlerts()}
              >
                Reintentar
              </Button>
            </div>
          ) : alerts.length === 0 ? (
            <div className="py-8 text-center space-y-2">
              <BellOff
                className="w-8 h-8 mx-auto text-tradeo-muted"
                aria-hidden="true"
              />
              <p className="font-medium text-tradeo-text">
                Todavía no hay alertas
              </p>
              <p className="text-sm text-tradeo-muted">
                Se crearán cuando el ciclo diario encuentre una señal simulada
                aprobada.
              </p>
            </div>
          ) : (
            <ul className="space-y-2">
              {alerts.map((alert) => {
                const unread = !alert.read_at;
                const channel =
                  CHANNEL_META[alert.channel] ?? {
                    label: alert.channel || "Desconocido",
                    tone: FALLBACK_TONE,
                  };
                const statusMeta =
                  STATUS_META[alert.status] ?? {
                    label: alert.status || "Desconocido",
                    tone: FALLBACK_TONE,
                  };
                return (
                  <li
                    key={alert.id}
                    className={`rounded-lg border p-3 ${
                      unread
                        ? "border-tradeo-border bg-tradeo-bg"
                        : "border-tradeo-border/60 bg-tradeo-panel"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="break-words text-sm font-semibold text-tradeo-text">
                            {alert.title}
                          </h3>
                          <span
                            className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${
                              unread
                                ? "border-amber-500/40 bg-amber-500/10 text-amber-400"
                                : "border-tradeo-border bg-tradeo-panel text-tradeo-muted"
                            }`}
                          >
                            {unread ? "Sin leer" : "Leída"}
                          </span>
                        </div>
                        <p className="mt-1 whitespace-pre-wrap break-words text-sm text-tradeo-muted">
                          {alert.body}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-tradeo-muted">
                          <Badge label={channel.label} tone={channel.tone} />
                          <Badge
                            label={statusMeta.label}
                            tone={statusMeta.tone}
                          />
                          <span>{fmtDate(alert.created_at)}</span>
                          {alert.read_at && (
                            <span>· Leída {fmtDate(alert.read_at)}</span>
                          )}
                          {alert.priority === "high" && (
                            <span className="text-amber-400">
                              · Prioridad alta
                            </span>
                          )}
                        </div>
                      </div>
                      {unread && (
                        <Button
                          type="button"
                          variant="ghost"
                          className="px-2.5 py-1.5"
                          onClick={() => void markRead(alert.id)}
                          disabled={marking !== null}
                          aria-label={`Marcar como leída: ${alert.title}`}
                        >
                          {marking === alert.id
                            ? "Marcando..."
                            : "Marcar leída"}
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <p className="flex items-center gap-1.5 text-xs text-tradeo-muted">
            <Send className="w-3.5 h-3.5" aria-hidden="true" />
            Las notificaciones de Telegram salen solo si el canal está
            configurado.
          </p>
        </Card>

        <Card className="order-1 h-fit space-y-4 p-5 xl:order-2">
          <div className="flex items-center gap-2">
            <RefreshCw
              className="w-4 h-4 text-tradeo-accent"
              aria-hidden="true"
            />
            <h2 className="font-semibold text-tradeo-text">Preferencias</h2>
          </div>

          {settingsStatus === "loading" ? (
            <p className="text-sm text-tradeo-muted" role="status">
              Cargando preferencias...
            </p>
          ) : settingsStatus === "error" ? (
            <div
              className="space-y-3 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
              role="alert"
            >
              <p>
                No se pudieron cargar las preferencias:{" "}
                {settingsError?.message ?? "Error desconocido."}
              </p>
              {settingsError?.detail && (
                <details>
                  <summary className="cursor-pointer text-xs text-red-300/80">
                    Detalle técnico
                  </summary>
                  <p className="mt-1 break-all font-mono text-xs text-red-300/80">
                    {settingsError.detail}
                  </p>
                </details>
              )}
              <Button
                type="button"
                variant="ghost"
                onClick={() => void loadSettings()}
              >
                Reintentar
              </Button>
            </div>
          ) : (
            <form
              onSubmit={saveSettings}
              noValidate
              aria-busy={savingSettings}
              className="space-y-4"
            >
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(event) =>
                    setEnabled(event.currentTarget.checked)
                  }
                  disabled={savingSettings}
                  className="mt-1 h-4 w-4 accent-[#7c3aed]"
                />
                <span>
                  <span className="block text-sm text-tradeo-text">
                    Alertas activadas
                  </span>
                  <span className="block text-xs text-tradeo-muted">
                    Solo controla las notificaciones; no pausa el análisis ni
                    las señales.
                  </span>
                </span>
              </label>

              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={analysisEnabled}
                  onChange={(event) =>
                    setAnalysisEnabled(event.currentTarget.checked)
                  }
                  disabled={savingSettings}
                  className="mt-1 h-4 w-4 accent-[#7c3aed]"
                />
                <span>
                  <span className="block text-sm text-tradeo-text">
                    Análisis automático
                  </span>
                  <span className="block text-xs text-tradeo-muted">
                    Si se apaga, el ciclo no analiza.
                  </span>
                </span>
              </label>

              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={signalsEnabled}
                  onChange={(event) =>
                    setSignalsEnabled(event.currentTarget.checked)
                  }
                  disabled={savingSettings}
                  className="mt-1 h-4 w-4 accent-[#7c3aed]"
                />
                <span>
                  <span className="block text-sm text-tradeo-text">
                    Señales automáticas
                  </span>
                  <span className="block text-xs text-tradeo-muted">
                    Si se apaga, no se crean señales/posiciones; el análisis
                    sigue.
                  </span>
                </span>
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label
                    htmlFor="alerts-max-per-day"
                    className="block text-sm font-medium text-tradeo-text"
                  >
                    Máximo por día
                  </label>
                  <input
                    id="alerts-max-per-day"
                    type="number"
                    min={0}
                    max={100}
                    step={1}
                    value={maxPerDay}
                    onChange={(event) => {
                      setMaxPerDay(event.currentTarget.value);
                      if (settingsFieldErrors.max) {
                        setSettingsFieldErrors((prev) => ({
                          ...prev,
                          max: undefined,
                        }));
                      }
                    }}
                    disabled={savingSettings}
                    aria-invalid={
                      settingsFieldErrors.max ? true : undefined
                    }
                    aria-describedby={
                      settingsFieldErrors.max
                        ? "alerts-max-per-day-error"
                        : "alerts-max-per-day-help"
                    }
                    className={INPUT_CLASS}
                  />
                  {settingsFieldErrors.max ? (
                    <p
                      id="alerts-max-per-day-error"
                      className="text-sm text-red-400"
                    >
                      {settingsFieldErrors.max}
                    </p>
                  ) : (
                    <p
                      id="alerts-max-per-day-help"
                      className="text-xs text-tradeo-muted"
                    >
                      Entre 0 y 100.
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="alerts-cooldown-days"
                    className="block text-sm font-medium text-tradeo-text"
                  >
                    Cooldown (días)
                  </label>
                  <input
                    id="alerts-cooldown-days"
                    type="number"
                    min={0}
                    max={365}
                    step={1}
                    value={cooldownDays}
                    onChange={(event) => {
                      setCooldownDays(event.currentTarget.value);
                      if (settingsFieldErrors.cooldown) {
                        setSettingsFieldErrors((prev) => ({
                          ...prev,
                          cooldown: undefined,
                        }));
                      }
                    }}
                    disabled={savingSettings}
                    aria-invalid={
                      settingsFieldErrors.cooldown ? true : undefined
                    }
                    aria-describedby={
                      settingsFieldErrors.cooldown
                        ? "alerts-cooldown-days-error"
                        : "alerts-cooldown-days-help"
                    }
                    className={INPUT_CLASS}
                  />
                  {settingsFieldErrors.cooldown ? (
                    <p
                      id="alerts-cooldown-days-error"
                      className="text-sm text-red-400"
                    >
                      {settingsFieldErrors.cooldown}
                    </p>
                  ) : (
                    <p
                      id="alerts-cooldown-days-help"
                      className="text-xs text-tradeo-muted"
                    >
                      Entre 0 y 365.
                    </p>
                  )}
                </div>
              </div>

              <Button
                type="submit"
                className="w-full"
                disabled={savingSettings}
              >
                {savingSettings
                  ? "Guardando..."
                  : "Guardar preferencias"}
              </Button>
            </form>
          )}

          {settingsFeedback && (
            <FeedbackBanner feedback={settingsFeedback} />
          )}

          <p className="text-xs text-tradeo-muted">
            Estas alertas se refieren a operaciones simuladas; no mueven dinero
            real.
          </p>
        </Card>
      </div>
    </div>
  );
}
