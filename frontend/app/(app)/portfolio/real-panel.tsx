"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import { ApiError, api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import {
  CircleDollarSign,
  Layers,
  Lock,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  TrendingDown,
  TrendingUp,
  Upload,
  Wallet,
  X,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Contrato de la API                                                  */
/* ------------------------------------------------------------------ */

interface RealPositionRow {
  id: number;
  symbol: string;
  quantity: number;
  avg_cost: number;
  opened_at: string | null;
  notes: string;
  current_price: number | null;
  price_as_of: string | null;
  stale: boolean;
  market_value: number;
  cost_basis: number;
  pnl: number;
  pnl_pct: number;
  concentration_pct: number;
  stop_suggested: number;
  warnings: string[];
}

interface RealSnapshot {
  simulated: false;
  read_only: true;
  label: string;
  total_value: number;
  total_cost: number;
  pnl: number;
  pnl_pct: number;
  positions: RealPositionRow[];
}

interface ImportRowError {
  line: number;
  symbol?: string;
  error: string;
}

interface ImportResult {
  imported: number;
  updated: number;
  errors: ImportRowError[];
}

type LoadStatus = "loading" | "ready" | "error";

interface Feedback {
  kind: "ok" | "error";
  message: string;
  detail?: string;
}

interface RealPositionPayload {
  symbol: string;
  quantity: number;
  avg_cost: number;
  opened_at: string | null;
  notes: string;
}

interface FormState {
  symbol: string;
  quantity: string;
  avg_cost: string;
  opened_at: string;
  notes: string;
}

type FormErrors = Partial<Record<keyof FormState, string>>;

/* ------------------------------------------------------------------ */
/* Constantes de validación                                            */
/* ------------------------------------------------------------------ */

const SYMBOL_RE = /^[A-Z0-9.-]{1,20}$/;
const MAX_NOTES = 500;
const MAX_CSV_CHARS = 200_000;

const EMPTY_FORM: FormState = {
  symbol: "",
  quantity: "",
  avg_cost: "",
  opened_at: "",
  notes: "",
};

const INPUT_CLASS =
  "w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed";

const SMALL_BUTTON_CLASS = "px-2 py-1 text-xs";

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

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function todayIso(): string {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 10);
}

function isValidPastOrTodayDate(value: string): boolean {
  if (!DATE_RE.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return false;
  if (parsed.toISOString().slice(0, 10) !== value) return false;
  return value <= todayIso();
}

function parsePositive(raw: string): number | null {
  const text = raw.trim().replace(",", ".");
  if (text === "") return null;
  const value = Number(text);
  if (!Number.isFinite(value) || value <= 0) return null;
  return value;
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

function normalizePosition(value: unknown): RealPositionRow | null {
  if (!isRecord(value)) return null;
  const {
    id,
    symbol,
    quantity,
    avg_cost,
    opened_at,
    notes,
    current_price,
    price_as_of,
    stale,
    market_value,
    cost_basis,
    pnl,
    pnl_pct,
    concentration_pct,
    stop_suggested,
    warnings,
  } = value;

  if (!isFiniteNumber(id) || !Number.isInteger(id) || id <= 0) return null;
  if (typeof symbol !== "string" || symbol.trim() === "") return null;
  if (!isFiniteNumber(quantity) || !isFiniteNumber(avg_cost)) return null;
  if (opened_at !== null && typeof opened_at !== "string") return null;
  if (typeof notes !== "string") return null;
  if (current_price !== null && !isFiniteNumber(current_price)) return null;
  if (price_as_of !== null && typeof price_as_of !== "string") return null;
  if (typeof stale !== "boolean") return null;
  if (
    !isFiniteNumber(market_value) ||
    !isFiniteNumber(cost_basis) ||
    !isFiniteNumber(pnl) ||
    !isFiniteNumber(pnl_pct) ||
    !isFiniteNumber(concentration_pct) ||
    !isFiniteNumber(stop_suggested)
  ) {
    return null;
  }
  if (
    !Array.isArray(warnings) ||
    !warnings.every((item): item is string => typeof item === "string")
  ) {
    return null;
  }

  return {
    id,
    symbol,
    quantity,
    avg_cost,
    opened_at,
    notes,
    current_price,
    price_as_of,
    stale,
    market_value,
    cost_basis,
    pnl,
    pnl_pct,
    concentration_pct,
    stop_suggested,
    warnings,
  };
}

function normalizeSnapshot(value: unknown): RealSnapshot | null {
  if (!isRecord(value)) return null;
  if (value.simulated !== false || value.read_only !== true) return null;
  if (
    !isFiniteNumber(value.total_value) ||
    !isFiniteNumber(value.total_cost) ||
    !isFiniteNumber(value.pnl) ||
    !isFiniteNumber(value.pnl_pct)
  ) {
    return null;
  }
  if (!Array.isArray(value.positions)) return null;

  const positions: RealPositionRow[] = [];
  for (const item of value.positions) {
    const position = normalizePosition(item);
    if (!position) return null;
    positions.push(position);
  }

  return {
    simulated: false,
    read_only: true,
    label:
      typeof value.label === "string"
        ? value.label
        : "solo lectura, no se opera",
    total_value: value.total_value,
    total_cost: value.total_cost,
    pnl: value.pnl,
    pnl_pct: value.pnl_pct,
    positions,
  };
}

function normalizeImportResult(value: unknown): ImportResult | null {
  if (!isRecord(value)) return null;
  if (!isFiniteNumber(value.imported) || !isFiniteNumber(value.updated)) {
    return null;
  }
  if (!Array.isArray(value.errors)) return null;

  const errors: ImportRowError[] = [];
  for (const item of value.errors) {
    if (!isRecord(item)) return null;
    if (!isFiniteNumber(item.line) || typeof item.error !== "string") {
      return null;
    }
    errors.push({
      line: item.line,
      symbol: typeof item.symbol === "string" ? item.symbol : undefined,
      error: item.error,
    });
  }

  return {
    imported: value.imported,
    updated: value.updated,
    errors,
  };
}

/* ------------------------------------------------------------------ */
/* Errores                                                             */
/* ------------------------------------------------------------------ */

function toUiError(
  reason: unknown,
  fallback = "Ocurrió un error inesperado. Inténtalo de nuevo.",
): Feedback {
  if (reason instanceof ApiError) {
    switch (reason.status) {
      case 0:
        return { kind: "error", message: "No se pudo conectar con la API." };
      case 401:
        return { kind: "error", message: "Sesión no válida o expirada." };
      case 404:
        return {
          kind: "error",
          message: "La posición ya no existe. Actualiza la lista.",
        };
      case 409:
        return {
          kind: "error",
          message: "Ya existe una posición para ese símbolo.",
        };
      case 422:
        return {
          kind: "error",
          message: "Datos no válidos.",
          detail: reason.detail,
        };
      default:
        return { kind: "error", message: fallback, detail: reason.detail };
    }
  }
  if (reason instanceof Error) {
    return { kind: "error", message: fallback, detail: reason.message };
  }
  if (typeof reason === "string") {
    return { kind: "error", message: fallback, detail: reason };
  }
  return { kind: "error", message: fallback };
}

/* ------------------------------------------------------------------ */
/* Validación del formulario                                           */
/* ------------------------------------------------------------------ */

function validateForm(form: FormState): {
  errors: FormErrors;
  payload: RealPositionPayload | null;
} {
  const errors: FormErrors = {};
  const symbol = form.symbol.trim().toUpperCase();
  if (symbol === "") {
    errors.symbol = "El símbolo es obligatorio.";
  } else if (!SYMBOL_RE.test(symbol)) {
    errors.symbol =
      "Usa 1-20 caracteres A-Z, 0-9, punto o guion (sin espacios).";
  }

  const quantity = parsePositive(form.quantity);
  if (quantity === null) {
    errors.quantity = "La cantidad debe ser un número finito mayor que cero.";
  }

  const avgCost = parsePositive(form.avg_cost);
  if (avgCost === null) {
    errors.avg_cost = "El coste medio debe ser un número finito mayor que cero.";
  }

  const openedAt = form.opened_at.trim();
  if (openedAt !== "" && !isValidPastOrTodayDate(openedAt)) {
    errors.opened_at =
      "Usa una fecha válida (AAAA-MM-DD) que no esté en el futuro.";
  }

  if (form.notes.length > MAX_NOTES) {
    errors.notes = `Las notas no pueden superar ${MAX_NOTES} caracteres.`;
  }

  if (Object.keys(errors).length > 0 || quantity === null || avgCost === null) {
    return { errors, payload: null };
  }

  return {
    errors,
    payload: {
      symbol,
      quantity,
      avg_cost: avgCost,
      opened_at: openedAt === "" ? null : openedAt,
      notes: form.notes,
    },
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

function FeedbackBanner({ feedback }: { feedback: Feedback }) {
  const isError = feedback.kind === "error";
  return (
    <div
      className={`rounded-lg border p-3 text-sm ${
        isError
          ? "border-red-500/30 bg-red-500/10 text-red-400"
          : "border-green-500/30 bg-green-500/10 text-green-400"
      }`}
      role={isError ? "alert" : "status"}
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
/* Panel                                                               */
/* ------------------------------------------------------------------ */

export default function RealPanel() {
  const [snapshot, setSnapshot] = useState<RealSnapshot | null>(null);
  const [status, setStatus] = useState<LoadStatus>("loading");
  const [loadError, setLoadError] = useState<Feedback | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formErrors, setFormErrors] = useState<FormErrors>({});
  const [editingId, setEditingId] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const [csvText, setCsvText] = useState("");
  const [csvOpen, setCsvOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importFeedback, setImportFeedback] = useState<Feedback | null>(null);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);

  const requestRef = useRef(0);
  const formRef = useRef<HTMLDivElement | null>(null);

  const loadPortfolio = useCallback(async (mode: "load" | "silent" = "load") => {
    const requestId = ++requestRef.current;
    if (mode === "load") {
      setStatus("loading");
      setLoadError(null);
    }
    try {
      const data = await api<unknown>("/api/real-portfolio");
      if (requestRef.current !== requestId) return;
      const normalized = normalizeSnapshot(data);
      if (!normalized) {
        const ui: Feedback = {
          kind: "error",
          message:
            "La respuesta de la cartera real no es válida. Inténtalo de nuevo.",
        };
        if (mode === "silent") {
          setFeedback(ui);
          return;
        }
        setLoadError(ui);
        setStatus("error");
        return;
      }
      setSnapshot(normalized);
      setStatus("ready");
      setLoadError(null);
    } catch (err) {
      if (requestRef.current !== requestId) return;
      const ui = toUiError(
        err,
        "No se pudo cargar la cartera real. Inténtalo de nuevo.",
      );
      if (mode === "silent") {
        setFeedback({
          kind: "error",
          message: "No se pudo actualizar la lista.",
          detail: ui.detail ?? ui.message,
        });
        return;
      }
      setLoadError(ui);
      setStatus("error");
    }
  }, []);

  useEffect(() => {
    const load = async () => {
      await loadPortfolio("load");
    };
    void load();
  }, [loadPortfolio]);

  const positions = snapshot?.positions ?? [];

  const updateField = (key: keyof FormState, value: string) => {
    setForm((current) => ({ ...current, [key]: value }));
    setFormErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    if (feedback) setFeedback(null);
  };

  const resetForm = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormErrors({});
  };

  const cancelEdit = () => {
    resetForm();
    setFeedback(null);
  };

  const startEdit = (row: RealPositionRow) => {
    setEditingId(row.id);
    setForm({
      symbol: row.symbol,
      quantity: String(row.quantity),
      avg_cost: String(row.avg_cost),
      opened_at: row.opened_at ?? "",
      notes: row.notes,
    });
    setFormErrors({});
    setFeedback(null);
    formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const submitForm = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);

    const { errors, payload } = validateForm(form);
    setFormErrors(errors);
    if (!payload) return;

    setSaving(true);
    try {
      if (editingId === null) {
        await api<unknown>("/api/real-portfolio", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      } else {
        await api<unknown>(`/api/real-portfolio/${editingId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
      }
      setFeedback({
        kind: "ok",
        message:
          editingId === null
            ? `Posición ${payload.symbol} añadida.`
            : `Posición ${payload.symbol} actualizada.`,
      });
      resetForm();
      await loadPortfolio("silent");
    } catch (err) {
      setFeedback(toUiError(err));
      if (err instanceof ApiError && err.status === 409) {
        setFormErrors((current) => ({
          ...current,
          symbol: "Ya existe una posición para ese símbolo.",
        }));
      }
    } finally {
      setSaving(false);
    }
  };

  const removePosition = async (row: RealPositionRow) => {
    const confirmed = window.confirm(
      `¿Eliminar la posición real de ${row.symbol}? Solo se borra el registro manual; no se envía ninguna orden.`,
    );
    if (!confirmed) return;

    setFeedback(null);
    setDeletingId(row.id);
    try {
      await api<unknown>(`/api/real-portfolio/${row.id}`, {
        method: "DELETE",
      });
      if (editingId === row.id) resetForm();
      setFeedback({
        kind: "ok",
        message: `Posición ${row.symbol} eliminada del registro.`,
      });
      await loadPortfolio("silent");
    } catch (err) {
      setFeedback(toUiError(err));
      if (err instanceof ApiError && err.status === 404) {
        if (editingId === row.id) resetForm();
        await loadPortfolio("silent");
      }
    } finally {
      setDeletingId(null);
    }
  };

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;

    setImportFeedback(null);
    setImportResult(null);
    try {
      const text = await file.text();
      if (text.length > MAX_CSV_CHARS) {
        setImportFeedback({
          kind: "error",
          message: `El CSV supera el máximo de ${MAX_CSV_CHARS.toLocaleString(
            "es-ES",
          )} caracteres.`,
        });
        return;
      }
      setCsvText(text);
      setCsvOpen(true);
      setImportFeedback({
        kind: "ok",
        message: `Archivo ${file.name} cargado. Revisa el contenido y pulsa «Importar CSV».`,
      });
    } catch {
      setImportFeedback({
        kind: "error",
        message:
          "No se pudo leer el archivo. Prueba a pegar el CSV manualmente.",
      });
    } finally {
      input.value = "";
    }
  };

  const runImport = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setImportFeedback(null);
    setImportResult(null);

    const csv = csvText.trim();
    if (csv === "") {
      setImportFeedback({
        kind: "error",
        message: "Carga un archivo o pega un CSV antes de importar.",
      });
      return;
    }
    if (csv.length > MAX_CSV_CHARS) {
      setImportFeedback({
        kind: "error",
        message: `El CSV supera el máximo de ${MAX_CSV_CHARS.toLocaleString(
          "es-ES",
        )} caracteres.`,
      });
      return;
    }

    setImporting(true);
    try {
      const data = await api<unknown>("/api/real-portfolio/import", {
        method: "POST",
        body: JSON.stringify({ csv }),
      });
      const result = normalizeImportResult(data);
      if (!result) {
        setImportFeedback({
          kind: "error",
          message: "La respuesta de la importación no es válida.",
        });
        return;
      }
      setImportResult(result);
      const base = `Importación: ${result.imported} nueva(s) y ${result.updated} actualizada(s).`;
      if (result.errors.length > 0) {
        setImportFeedback({
          kind: "error",
          message: `${base} ${result.errors.length} fila(s) con error.`,
        });
      } else {
        setImportFeedback({ kind: "ok", message: base });
      }
      await loadPortfolio("silent");
    } catch (err) {
      setImportFeedback(
        toUiError(err, "No se pudo importar el CSV. Inténtalo de nuevo."),
      );
    } finally {
      setImporting(false);
    }
  };

  const busy = saving || deletingId !== null || importing;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold text-tradeo-text">
              Cartera real
            </h2>
            <span className="inline-flex items-center gap-1 rounded-full border border-sky-500/40 bg-sky-500/10 px-2.5 py-0.5 text-xs font-bold tracking-wide text-sky-400">
              <Lock className="h-3 w-3" aria-hidden="true" />
              SOLO LECTURA · NO SE OPERA
            </span>
          </div>
          <p className="max-w-2xl text-sm text-tradeo-muted">
            Registro manual de tus posiciones reales para tener una opinión
            informada. La app no ejecuta órdenes, no se conecta a ningún bróker
            y no mueve dinero.
          </p>
        </div>
        <Button
          type="button"
          variant="ghost"
          onClick={() => void loadPortfolio("load")}
          disabled={status === "loading" || busy}
        >
          <RefreshCw className="mr-1 h-4 w-4" aria-hidden="true" />
          Actualizar
        </Button>
      </div>

      {feedback && <FeedbackBanner feedback={feedback} />}

      {status === "loading" ? (
        <p className="text-sm text-tradeo-muted" role="status">
          Cargando cartera real...
        </p>
      ) : status === "error" ? (
        <Card className="p-5">
          <div className="space-y-3" role="alert">
            <p className="text-sm text-red-400">
              No se pudo cargar la cartera real:{" "}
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
              onClick={() => void loadPortfolio("load")}
            >
              Reintentar
            </Button>
          </div>
        </Card>
      ) : snapshot ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Valor actual"
              value={fmtMoney(snapshot.total_value)}
              hint="Precio de mercado o coste si falta el precio."
              icon={<Wallet className="h-4 w-4" aria-hidden="true" />}
            />
            <StatCard
              label="Coste"
              value={fmtMoney(snapshot.total_cost)}
              hint="Cantidad por coste medio."
              icon={
                <CircleDollarSign className="h-4 w-4" aria-hidden="true" />
              }
            />
            <StatCard
              label="P&L estimado"
              value={`${fmtMoney(snapshot.pnl)} (${fmtPct(snapshot.pnl_pct)})`}
              hint="No realizado; solo estimación."
              tone={toneClass(snapshot.pnl)}
              icon={
                snapshot.pnl >= 0 ? (
                  <TrendingUp className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <TrendingDown className="h-4 w-4" aria-hidden="true" />
                )
              }
            />
            <StatCard
              label="Posiciones"
              value={String(positions.length)}
              hint="Registro manual, sin órdenes."
              icon={<Layers className="h-4 w-4" aria-hidden="true" />}
            />
          </div>

          <div className="grid gap-4 xl:grid-cols-2">
            <div ref={formRef}>
              <Card className="space-y-4 p-5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-tradeo-text">
                      {editingId === null
                        ? "Añadir posición real"
                        : "Editar posición real"}
                    </h3>
                    <p className="text-sm text-tradeo-muted">
                      Entrada manual para el registro. No genera ninguna orden.
                    </p>
                  </div>
                  {editingId !== null && (
                    <Button
                      type="button"
                      variant="ghost"
                      className="px-2.5 py-1.5"
                      onClick={cancelEdit}
                      disabled={saving}
                    >
                      <X className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                      Cancelar
                    </Button>
                  )}
                </div>

                <form
                  onSubmit={submitForm}
                  noValidate
                  aria-busy={saving}
                  className="space-y-4"
                >
                  <div className="grid gap-4 sm:grid-cols-3">
                    <Field
                      label="Símbolo"
                      id="real-symbol"
                      value={form.symbol}
                      onChange={(value) => updateField("symbol", value)}
                      placeholder="AAPL"
                      helper="Ticker en mayúsculas."
                      error={formErrors.symbol}
                      disabled={saving}
                    />
                    <Field
                      label="Cantidad"
                      id="real-quantity"
                      type="number"
                      value={form.quantity}
                      onChange={(value) => updateField("quantity", value)}
                      placeholder="10"
                      helper="Número de unidades."
                      error={formErrors.quantity}
                      disabled={saving}
                    />
                    <Field
                      label="Coste medio"
                      id="real-avg-cost"
                      type="number"
                      value={form.avg_cost}
                      onChange={(value) => updateField("avg_cost", value)}
                      placeholder="150.00"
                      helper="USD por unidad."
                      error={formErrors.avg_cost}
                      disabled={saving}
                    />
                  </div>

                  <div className="sm:max-w-xs">
                    <Field
                      label="Fecha de apertura"
                      id="real-opened-at"
                      type="date"
                      value={form.opened_at}
                      onChange={(value) => updateField("opened_at", value)}
                      helper="Opcional, sin fechas futuras."
                      error={formErrors.opened_at}
                      disabled={saving}
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="real-notes"
                      className="block text-sm font-medium text-tradeo-text"
                    >
                      Notas
                    </label>
                    <textarea
                      id="real-notes"
                      name="real-notes"
                      value={form.notes}
                      onChange={(event) =>
                        updateField("notes", event.currentTarget.value)
                      }
                      rows={2}
                      maxLength={MAX_NOTES}
                      disabled={saving}
                      placeholder="Opcional: tesis, motivo de entrada, plan..."
                      aria-invalid={formErrors.notes ? true : undefined}
                      aria-describedby={
                        formErrors.notes ? "real-notes-error" : "real-notes-help"
                      }
                      className={INPUT_CLASS}
                    />
                    {formErrors.notes ? (
                      <p id="real-notes-error" className="text-sm text-red-400">
                        {formErrors.notes}
                      </p>
                    ) : (
                      <p
                        id="real-notes-help"
                        className="text-sm text-tradeo-muted"
                      >
                        Opcional, máximo {MAX_NOTES} caracteres.
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    <Button type="submit" disabled={saving}>
                      {editingId === null ? (
                        <Plus className="mr-1 h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Save className="mr-1 h-4 w-4" aria-hidden="true" />
                      )}
                      {saving
                        ? "Guardando..."
                        : editingId === null
                          ? "Añadir posición"
                          : "Guardar cambios"}
                    </Button>
                    <p className="text-xs text-tradeo-muted">
                      Registro informativo: la app nunca envía órdenes.
                    </p>
                  </div>
                </form>
              </Card>
            </div>

            <Card className="space-y-4 p-5">
              <div>
                <h3 className="font-semibold text-tradeo-text">
                  Añadir desde CSV
                </h3>
                <p className="text-sm text-tradeo-muted">
                  Cabecera{" "}
                  <code className="rounded bg-tradeo-bg px-1 py-0.5 text-xs">
                    symbol,quantity,avg_cost
                  </code>{" "}
                  con columnas opcionales{" "}
                  <code className="rounded bg-tradeo-bg px-1 py-0.5 text-xs">
                    opened_at,notes
                  </code>
                  . Máximo 200 filas.
                </p>
              </div>

              <form onSubmit={runImport} className="space-y-4" aria-busy={importing}>
                <div className="space-y-1.5">
                  <label
                    htmlFor="real-csv-file"
                    className="block text-sm font-medium text-tradeo-text"
                  >
                    Archivo CSV
                  </label>
                  <input
                    id="real-csv-file"
                    name="real-csv-file"
                    type="file"
                    accept=".csv,text/csv"
                    onChange={(event) => void handleFileChange(event)}
                    disabled={importing}
                    aria-describedby="real-csv-file-help"
                    className="block w-full cursor-pointer rounded-lg border border-tradeo-border bg-tradeo-bg text-sm text-tradeo-muted file:mr-3 file:rounded-lg file:border file:border-tradeo-border file:bg-tradeo-panel file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-tradeo-text hover:file:bg-[#151519] disabled:cursor-not-allowed disabled:opacity-60"
                  />
                  <p id="real-csv-file-help" className="text-xs text-tradeo-muted">
                    Se lee en el navegador y se envía como texto; el archivo no
                    se sube.
                  </p>
                </div>

                <Button
                  type="button"
                  variant="ghost"
                  className="px-2.5 py-1.5"
                  onClick={() => setCsvOpen((open) => !open)}
                  aria-expanded={csvOpen}
                  aria-controls="real-csv-paste"
                  disabled={importing}
                >
                  {csvOpen ? "Ocultar pegado manual" : "Pegar CSV manualmente"}
                </Button>

                <div id="real-csv-paste" hidden={!csvOpen} className="space-y-1.5">
                  <label
                    htmlFor="real-csv-text"
                    className="block text-sm font-medium text-tradeo-text"
                  >
                    Contenido CSV
                  </label>
                  <textarea
                    id="real-csv-text"
                    name="real-csv-text"
                    value={csvText}
                    onChange={(event) => {
                      setCsvText(event.currentTarget.value);
                      setImportFeedback(null);
                      setImportResult(null);
                    }}
                    rows={7}
                    disabled={importing}
                    placeholder={"symbol,quantity,avg_cost\nAAPL,10,150\nMSFT,5,200"}
                    aria-describedby="real-csv-text-help"
                    className={`${INPUT_CLASS} font-mono text-xs`}
                  />
                  <p id="real-csv-text-help" className="text-xs text-tradeo-muted">
                    Se importan las filas válidas; los errores se muestran por
                    línea.
                  </p>
                </div>

                <Button type="submit" variant="ghost" disabled={importing}>
                  <Upload className="mr-1 h-4 w-4" aria-hidden="true" />
                  {importing ? "Importando..." : "Importar CSV"}
                </Button>
              </form>

              {importFeedback && <FeedbackBanner feedback={importFeedback} />}

              {importResult && (
                <div className="space-y-2 rounded-lg border border-tradeo-border bg-tradeo-bg p-3">
                  <p className="text-sm text-tradeo-text">
                    Nuevas: {importResult.imported} · Actualizadas:{" "}
                    {importResult.updated}
                  </p>
                  {importResult.errors.length > 0 ? (
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-amber-400">
                        Filas con error
                      </p>
                      <ul className="space-y-1 text-xs text-red-300">
                        {importResult.errors.map((rowError, index) => (
                          <li key={`${rowError.line}-${index}`}>
                            Línea {rowError.line}
                            {rowError.symbol ? ` (${rowError.symbol})` : ""}:{" "}
                            {rowError.error}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <p className="text-xs text-green-400">
                      Todas las filas se procesaron correctamente.
                    </p>
                  )}
                </div>
              )}
            </Card>
          </div>

          <Card className="overflow-hidden p-0">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-tradeo-border px-5 py-3">
              <h3 className="font-semibold text-tradeo-text">
                Posiciones reales
              </h3>
              <span className="text-xs text-tradeo-muted">
                {positions.length} posici
                {positions.length === 1 ? "ón" : "ones"}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1100px] text-sm">
                <caption className="sr-only">
                  Posiciones reales registradas manualmente, sin órdenes
                </caption>
                <thead className="bg-tradeo-bg text-tradeo-muted">
                  <tr>
                    <th scope="col" className="px-4 py-2 text-left font-medium">
                      Símbolo
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Cantidad
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Coste medio
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Precio actual
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Valor
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      P&L
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Concentración
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Stop sugerido
                    </th>
                    <th scope="col" className="px-4 py-2 text-left font-medium">
                      Avisos
                    </th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">
                      Acciones
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {positions.length === 0 ? (
                    <tr>
                      <td
                        colSpan={10}
                        className="px-4 py-8 text-center text-sm text-tradeo-muted"
                      >
                        Aún no hay posiciones reales registradas. Añade una
                        arriba o importa un CSV.
                      </td>
                    </tr>
                  ) : (
                    positions.map((row) => (
                      <tr
                        key={row.id}
                        className="border-t border-tradeo-border align-top hover:bg-[#151519]"
                      >
                        <td className="px-4 py-2">
                          <p className="font-medium text-tradeo-text">
                            {row.symbol}
                          </p>
                          {row.notes && (
                            <p
                              className="max-w-[200px] truncate text-xs text-tradeo-muted"
                              title={row.notes}
                            >
                              {row.notes}
                            </p>
                          )}
                          {row.opened_at && (
                            <p className="text-[10px] text-tradeo-muted">
                              Desde {row.opened_at}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                          {fmtQty(row.quantity)}
                        </td>
                        <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                          {fmtMoney(row.avg_cost)}
                        </td>
                        <td className="px-4 py-2 text-right">
                          <div
                            className={
                              row.current_price === null
                                ? "text-tradeo-muted"
                                : "text-tradeo-text tabular-nums"
                            }
                          >
                            {row.current_price === null
                              ? "Sin precio"
                              : fmtMoney(row.current_price)}
                          </div>
                          <div className="mt-0.5 flex items-center justify-end gap-1 text-[10px] text-tradeo-muted">
                            <span>{row.price_as_of ?? "—"}</span>
                            {row.stale && row.current_price !== null && (
                              <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-0 text-[10px] font-semibold text-amber-400">
                                STALE
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                          {fmtMoney(row.market_value)}
                        </td>
                        <td
                          className={`px-4 py-2 text-right tabular-nums ${
                            row.current_price === null
                              ? "text-tradeo-muted"
                              : toneClass(row.pnl)
                          }`}
                        >
                          {row.current_price === null ? (
                            "—"
                          ) : (
                            <>
                              <div>{fmtMoney(row.pnl)}</div>
                              <div className="text-[10px] opacity-80">
                                {fmtPct(row.pnl_pct)}
                              </div>
                            </>
                          )}
                        </td>
                        <td className="px-4 py-2 text-right text-tradeo-text tabular-nums">
                          {fmtPct(row.concentration_pct)}
                        </td>
                        <td className="px-4 py-2 text-right text-tradeo-muted tabular-nums">
                          {fmtMoney(row.stop_suggested)}
                        </td>
                        <td className="px-4 py-2">
                          {row.warnings.length === 0 ? (
                            <span className="text-tradeo-muted">—</span>
                          ) : (
                            <ul className="space-y-1">
                              {row.warnings.map((warning, index) => (
                                <li
                                  key={`${row.id}-warning-${index}`}
                                  className="inline-block rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium leading-snug text-amber-400"
                                >
                                  {warning}
                                </li>
                              ))}
                            </ul>
                          )}
                        </td>
                        <td className="px-4 py-2">
                          <div className="flex items-center justify-end gap-1">
                            <Button
                              type="button"
                              variant="ghost"
                              className={SMALL_BUTTON_CLASS}
                              onClick={() => startEdit(row)}
                              disabled={busy}
                              aria-label={`Editar la posición ${row.symbol}`}
                            >
                              <Pencil
                                className="mr-1 h-3 w-3"
                                aria-hidden="true"
                              />
                              Editar
                            </Button>
                            <Button
                              type="button"
                              variant="danger"
                              className={SMALL_BUTTON_CLASS}
                              onClick={() => void removePosition(row)}
                              disabled={busy}
                              aria-label={`Eliminar la posición ${row.symbol}`}
                            >
                              <Trash2
                                className="mr-1 h-3 w-3"
                                aria-hidden="true"
                              />
                              {deletingId === row.id
                                ? "Eliminando..."
                                : "Eliminar"}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      ) : (
        <Card className="p-8 text-center text-sm text-tradeo-muted">
          No hay datos de la cartera real disponibles.
        </Card>
      )}
    </div>
  );
}
