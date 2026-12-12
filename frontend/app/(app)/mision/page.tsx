"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import {
  AlertCircle,
  CheckCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingDown,
  Wallet,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Tipos de la API                                                     */
/* ------------------------------------------------------------------ */

interface MissionValues {
  name: string;
  reference_capital: number;
  tolerance: string;
  universe: string[];
  max_position_pct: number;
  max_daily_loss_pct: number;
  max_positions: number;
  risk_per_trade_pct: number;
}

interface MissionLimits {
  reference_capital: number;
  risk_per_trade_pct: number;
  risk_per_trade_dollars: number;
  max_position_pct: number;
  max_position_dollars: number;
  max_daily_loss_pct: number;
  max_daily_loss_dollars: number;
  max_positions: number;
  stop_loss_pct: number;
}

interface MissionResponse {
  mission: MissionValues | null;
  defaults: MissionValues;
  universe: string[];
  limits: MissionLimits;
}

interface MissionForm {
  name: string;
  referenceCapital: string;
  tolerance: string;
  maxPositionPct: string;
  maxDailyLossPct: string;
  maxPositions: string;
  universe: string[];
}

type LoadState = "loading" | "ready" | "error";
type SaveState = "idle" | "saving" | "saved" | "error";

const TOLERANCES = [
  { value: "conservadora", label: "Conservadora" },
  { value: "moderada", label: "Moderada" },
  { value: "agresiva", label: "Agresiva" },
] as const;

const MONEY_FORMAT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const PCT_FORMAT = new Intl.NumberFormat("es-ES", {
  maximumFractionDigits: 2,
});

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

function fmtMoney(value: number): string {
  return Number.isFinite(value) ? MONEY_FORMAT.format(value) : "—";
}

function fmtPct(fraction: number): string {
  return Number.isFinite(fraction)
    ? `${PCT_FORMAT.format(fraction * 100)} %`
    : "—";
}

/** Fraction (0.25) -> percent input value ("25"). */
function pctToInput(fraction: number): string {
  return String(Math.round(fraction * 100 * 100) / 100);
}

function toForm(values: MissionValues): MissionForm {
  return {
    name: values.name,
    referenceCapital: String(values.reference_capital),
    tolerance: values.tolerance,
    maxPositionPct: pctToInput(values.max_position_pct),
    maxDailyLossPct: pctToInput(values.max_daily_loss_pct),
    maxPositions: String(values.max_positions),
    universe: [...values.universe],
  };
}

const EMPTY_FORM: MissionForm = {
  name: "",
  referenceCapital: "10000",
  tolerance: "moderada",
  maxPositionPct: "25",
  maxDailyLossPct: "5",
  maxPositions: "5",
  universe: [],
};

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function MissionPage() {
  const [data, setData] = useState<MissionResponse | null>(null);
  const [form, setForm] = useState<MissionForm>(EMPTY_FORM);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [loadError, setLoadError] = useState("");
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState("");

  const fetchMission = useCallback(
    () => api<MissionResponse>("/api/mission"),
    [],
  );

  useEffect(() => {
    let cancelled = false;
    fetchMission()
      .then((response) => {
        if (cancelled) return;
        setData(response);
        setForm(toForm(response.mission ?? response.defaults));
        setLoadState("ready");
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setLoadError(errorMessage(error));
        setLoadState("error");
      });
    return () => {
      cancelled = true;
    };
  }, [fetchMission]);

  const retry = async () => {
    setLoadState("loading");
    setLoadError("");
    try {
      const response = await fetchMission();
      setData(response);
      setForm(toForm(response.mission ?? response.defaults));
      setLoadState("ready");
    } catch (error) {
      setLoadError(errorMessage(error));
      setLoadState("error");
    }
  };

  const setField = <K extends keyof MissionForm>(
    key: K,
    value: MissionForm[K],
  ) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const toggleSymbol = (symbol: string) => {
    setForm((prev) => ({
      ...prev,
      universe: prev.universe.includes(symbol)
        ? prev.universe.filter((item) => item !== symbol)
        : [...prev.universe, symbol],
    }));
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!data) return;

    const name = form.name.trim();
    const referenceCapital = Number(form.referenceCapital);
    const maxPositionPct = Number(form.maxPositionPct) / 100;
    const maxDailyLossPct = Number(form.maxDailyLossPct) / 100;
    const maxPositions = Number.parseInt(form.maxPositions, 10);

    setSaveState("idle");
    setSaveError("");

    if (!name) {
      setSaveState("error");
      setSaveError("El nombre de la misión no puede estar vacío.");
      return;
    }
    if (!Number.isFinite(referenceCapital) || referenceCapital <= 0) {
      setSaveState("error");
      setSaveError("El capital de referencia debe ser un número mayor que cero.");
      return;
    }
    if (!(maxPositionPct > 0 && maxPositionPct <= 1)) {
      setSaveState("error");
      setSaveError("El tamaño máximo por posición debe estar entre 0 y 100 %.");
      return;
    }
    if (!(maxDailyLossPct > 0 && maxDailyLossPct <= 1)) {
      setSaveState("error");
      setSaveError("El límite de pérdida diaria debe estar entre 0 y 100 %.");
      return;
    }
    if (!Number.isInteger(maxPositions) || maxPositions < 1 || maxPositions > 20) {
      setSaveState("error");
      setSaveError("El máximo de posiciones debe ser un entero entre 1 y 20.");
      return;
    }

    setSaveState("saving");
    try {
      const response = await api<MissionResponse>("/api/mission", {
        method: "PUT",
        body: JSON.stringify({
          name,
          reference_capital: referenceCapital,
          tolerance: form.tolerance,
          universe: form.universe,
          max_position_pct: maxPositionPct,
          max_daily_loss_pct: maxDailyLossPct,
          max_positions: maxPositions,
        }),
      });
      setData(response);
      setForm(toForm(response.mission ?? response.defaults));
      setSaveState("saved");
    } catch (error) {
      setSaveState("error");
      setSaveError(errorMessage(error));
    }
  };

  if (loadState === "loading") {
    return (
      <div className="space-y-6">
        <h1 className="text-xl font-semibold text-tradeo-text">Misión</h1>
        <Card className="p-5">
          <p className="flex items-center gap-2 text-sm text-tradeo-muted" role="status">
            <RefreshCw className="w-4 h-4 animate-spin" aria-hidden="true" />
            Cargando la misión...
          </p>
        </Card>
      </div>
    );
  }

  if (loadState === "error" || !data) {
    return (
      <div className="space-y-6">
        <h1 className="text-xl font-semibold text-tradeo-text">Misión</h1>
        <Card className="p-5">
          <div
            className="flex items-center gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
            role="alert"
          >
            <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
            No se pudo cargar la misión. {loadError}
          </div>
          <Button type="button" variant="ghost" onClick={retry} className="mt-3">
            <RefreshCw className="w-3 h-3 mr-1" aria-hidden="true" />
            Reintentar
          </Button>
        </Card>
      </div>
    );
  }

  const isNew = data.mission === null;
  const limits = data.limits;
  // Show the union of the watchlist and the saved universe so a symbol later
  // removed from the watchlist is still visible and can be unchecked.
  const universeSymbols = Array.from(
    new Set([...data.universe, ...form.universe]),
  ).sort();
  const staleSymbols = form.universe.filter(
    (symbol) => !data.universe.includes(symbol),
  );
  const universeEmpty = universeSymbols.length === 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-tradeo-text">Misión</h1>
        <p className="text-tradeo-muted">
          Define el capital de referencia y los límites de riesgo de la cuenta
          de papel. El código aplica estos límites; el capital de referencia no
          reescribe una cuenta existente.
        </p>
      </div>

      {isNew && (
        <div
          className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-300"
          role="status"
        >
          Aún no hay una misión guardada. Estos son los valores por defecto:
          ajústalos y pulsa «Crear misión».
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <div className="rounded-lg p-1.5 bg-tradeo-accent/10">
              <ShieldAlert className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-tradeo-text">
                Perfil de la misión
              </h2>
              <p className="text-xs text-tradeo-muted">
                La tolerancia fija el riesgo por operación cuando no indicas
                otros límites.
              </p>
            </div>
          </div>

          <Field
            id="mission-name"
            name="name"
            label="Nombre de la misión"
            value={form.name}
            onChange={(value) => setField("name", value)}
            placeholder="Misión principal"
          />

          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              id="mission-capital"
              name="reference_capital"
              label="Capital de referencia (USD)"
              type="number"
              value={form.referenceCapital}
              onChange={(value) => setField("referenceCapital", value)}
              min={0.01}
              step="any"
              helper="Solo siembra una cuenta de papel nueva."
            />
            <div className="space-y-1.5">
              <label
                htmlFor="mission-tolerance"
                className="block text-sm font-medium text-tradeo-text"
              >
                Tolerancia
              </label>
              <select
                id="mission-tolerance"
                name="tolerance"
                value={form.tolerance}
                onChange={(event) =>
                  setField("tolerance", event.currentTarget.value)
                }
                className="w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors"
              >
                {TOLERANCES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <Field
              id="mission-max-position"
              name="max_position_pct"
              label="Máx. por posición (%)"
              type="number"
              value={form.maxPositionPct}
              onChange={(value) => setField("maxPositionPct", value)}
              min={0.01}
              max={100}
              step="any"
              helper="Entre 0 y 100 % del capital."
            />
            <Field
              id="mission-max-daily-loss"
              name="max_daily_loss_pct"
              label="Pérdida diaria máx. (%)"
              type="number"
              value={form.maxDailyLossPct}
              onChange={(value) => setField("maxDailyLossPct", value)}
              min={0.01}
              max={100}
              step="any"
              helper="Entre 0 y 100 % del capital."
            />
            <Field
              id="mission-max-positions"
              name="max_positions"
              label="Máximo de posiciones"
              type="number"
              value={form.maxPositions}
              onChange={(value) => setField("maxPositions", value)}
              min={1}
              max={20}
              step={1}
              helper="Entero entre 1 y 20."
            />
          </div>

          <fieldset className="mt-4 space-y-2">
            <legend className="text-sm font-medium text-tradeo-text">
              Universo de la misión
            </legend>
            <p id="mission-universe-helper" className="text-sm text-tradeo-muted">
              Sin selección = toda la watchlist. Solo se analizan los símbolos
              marcados.
            </p>
            {staleSymbols.length > 0 && (
              <p className="text-sm text-amber-400" role="alert">
                El universo guardado incluye símbolos que ya no están en la
                watchlist ({staleSymbols.join(", ")}). Desmárcalos para poder
                guardar.
              </p>
            )}
            {universeEmpty ? (
              <p className="text-sm text-amber-400" role="status">
                La watchlist está vacía. Agrega símbolos en Mercado para poder
                elegir un universo.
              </p>
            ) : (
              <div
                className="grid gap-2 sm:grid-cols-3"
                aria-describedby="mission-universe-helper"
              >
                {universeSymbols.map((symbol) => {
                  const stale = !data.universe.includes(symbol);
                  return (
                    <label
                      key={symbol}
                      className={`flex items-center gap-2 text-sm ${stale ? "text-amber-300" : "text-tradeo-text"}`}
                    >
                      <input
                        type="checkbox"
                        checked={form.universe.includes(symbol)}
                        onChange={() => toggleSymbol(symbol)}
                        className="h-4 w-4 rounded border-tradeo-border bg-tradeo-bg accent-tradeo-accent"
                      />
                      {symbol}
                      {stale && (
                        <span className="text-[10px] text-amber-400">
                          ya no está en la watchlist
                        </span>
                      )}
                    </label>
                  );
                })}
              </div>
            )}
          </fieldset>

          <div className="flex items-center gap-2 pt-4">
            <Button type="submit" disabled={saveState === "saving"}>
              {saveState === "saving"
                ? "Guardando..."
                : isNew
                  ? "Crear misión"
                  : "Guardar cambios"}
            </Button>
            {saveState === "saved" && (
              <span
                className="flex items-center gap-1 text-xs text-green-400"
                role="status"
              >
                <CheckCircle className="w-3 h-3" aria-hidden="true" />
                Misión guardada.
              </span>
            )}
            {saveState === "error" && (
              <span
                className="flex items-center gap-1 text-xs text-red-400"
                role="alert"
              >
                <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
                {saveError}
              </span>
            )}
          </div>
        </Card>
      </form>

      <Card className="p-5">
        <div className="flex items-center gap-2 mb-4">
          <div className="rounded-lg p-1.5 bg-tradeo-accent/10">
            <ShieldCheck className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-tradeo-text">
              Límites derivados
            </h2>
            <p className="text-xs text-tradeo-muted">
              Calculados con el capital de referencia y los porcentajes
              elegidos.
            </p>
          </div>
        </div>

        <dl className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="flex items-center gap-1 text-xs text-tradeo-muted">
              <Wallet className="w-3 h-3" aria-hidden="true" />
              Capital de referencia
            </dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {fmtMoney(limits.reference_capital)}
            </dd>
          </div>
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="text-xs text-tradeo-muted">
              Riesgo por operación ({fmtPct(limits.risk_per_trade_pct)})
            </dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {fmtMoney(limits.risk_per_trade_dollars)}
            </dd>
          </div>
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="text-xs text-tradeo-muted">
              Tamaño máximo por posición ({fmtPct(limits.max_position_pct)})
            </dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {fmtMoney(limits.max_position_dollars)}
            </dd>
          </div>
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="flex items-center gap-1 text-xs text-tradeo-muted">
              <TrendingDown className="w-3 h-3" aria-hidden="true" />
              Límite de pérdida diaria ({fmtPct(limits.max_daily_loss_pct)})
            </dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {fmtMoney(limits.max_daily_loss_dollars)}
            </dd>
          </div>
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="text-xs text-tradeo-muted">Stop sugerido</dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {fmtPct(limits.stop_loss_pct)}
            </dd>
          </div>
          <div className="rounded-lg border border-tradeo-border p-3">
            <dt className="text-xs text-tradeo-muted">Máximo de posiciones</dt>
            <dd className="text-sm font-semibold text-tradeo-text">
              {limits.max_positions}
            </dd>
          </div>
        </dl>

        <p className="mt-4 text-xs text-tradeo-muted">
          El capital de referencia solo financia una cuenta de papel nueva (o
          sirve de sugerencia para reiniciarla). No reescribe una cuenta
          existente: los límites sí se aplican al tamaño de las operaciones.
        </p>
      </Card>
    </div>
  );
}
