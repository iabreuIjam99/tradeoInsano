"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import {
  CheckCircle,
  Watch,
  Clock,
  RefreshCw,
} from "lucide-react";

interface Health {
  status: string;
}
interface Me {
  username: string;
}
interface SettingsFlag {
  configured: boolean;
}

type CardKind = "api" | "llm" | "telegram";

type SettledResult<T> =
  | { status: "fulfilled"; value: T }
  | { status: "rejected"; reason: unknown };

function errorMessage(reason: unknown): string {
  if (reason instanceof Error) return reason.message;
  if (typeof reason === "string") return reason;
  return "Error desconocido";
}

export default function DashboardPage() {
  const [user, setUser] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [llm, setLlm] = useState<SettingsFlag | null>(null);
  const [telegram, setTelegram] = useState<SettingsFlag | null>(null);
  const [endpointErrors, setEndpointErrors] = useState<Record<string, string>>(
    {},
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setError("");
    setLoading(true);
    setEndpointErrors({});
    try {
      const results = await Promise.allSettled([
        api<Me>("/api/auth/me"),
        api<Health>("/api/health"),
        api<SettingsFlag>("/api/settings/llm"),
        api<SettingsFlag>("/api/settings/telegram"),
      ]);

      const settled: Array<SettledResult<unknown>> = results as Array<
        SettledResult<unknown>
      >;

      const nextErrors: Record<string, string> = {};

      if (settled[0].status === "fulfilled") {
        setUser((settled[0].value as Me).username);
      } else {
        nextErrors.me = errorMessage(settled[0].reason);
      }
      if (settled[1].status === "fulfilled") {
        setHealth(settled[1].value as Health);
      } else {
        nextErrors.health = errorMessage(settled[1].reason);
      }
      if (settled[2].status === "fulfilled") {
        setLlm(settled[2].value as SettingsFlag);
      } else {
        nextErrors.llm = errorMessage(settled[2].reason);
      }
      if (settled[3].status === "fulfilled") {
        setTelegram(settled[3].value as SettingsFlag);
      } else {
        nextErrors.telegram = errorMessage(settled[3].reason);
      }

      setEndpointErrors(nextErrors);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error al actualizar");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let ignore = false;

    const run = async () => {
      setError("");
      setLoading(true);
      setEndpointErrors({});
      try {
        const results = await Promise.allSettled([
          api<Me>("/api/auth/me"),
          api<Health>("/api/health"),
          api<SettingsFlag>("/api/settings/llm"),
          api<SettingsFlag>("/api/settings/telegram"),
        ]);

        const settled: Array<SettledResult<unknown>> = results as Array<
          SettledResult<unknown>
        >;

        if (!ignore) {
          const nextErrors: Record<string, string> = {};

          if (settled[0].status === "fulfilled") {
            setUser((settled[0].value as Me).username);
          } else {
            nextErrors.me = errorMessage(settled[0].reason);
          }
          if (settled[1].status === "fulfilled") {
            setHealth(settled[1].value as Health);
          } else {
            nextErrors.health = errorMessage(settled[1].reason);
          }
          if (settled[2].status === "fulfilled") {
            setLlm(settled[2].value as SettingsFlag);
          } else {
            nextErrors.llm = errorMessage(settled[2].reason);
          }
          if (settled[3].status === "fulfilled") {
            setTelegram(settled[3].value as SettingsFlag);
          } else {
            nextErrors.telegram = errorMessage(settled[3].reason);
          }

          setEndpointErrors(nextErrors);
        }
      } catch (err) {
        if (!ignore) {
          setError(err instanceof Error ? err.message : "Error al actualizar");
        }
      } finally {
        if (!ignore) {
          setLoading(false);
        }
      }
    };

    run();
    return () => {
      ignore = true;
    };
  }, []);

  const statusLabel = (kind: CardKind): string => {
    if (kind === "api") {
      return health?.status === "ok" ? "Conectada" : "Sin respuesta";
    }
    if (kind === "llm") {
      return llm?.configured ? "Configurado" : "No configurado";
    }
    return telegram?.configured ? "Configurado" : "No configurado";
  };

  const failedEndpoints = Object.keys(endpointErrors);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-tradeo-text">
            Panel de operaciones
          </h1>
          <p className="text-tradeo-muted">
            {user ? `Bienvenido, ${user}` : "Sesión iniciada"}
          </p>
        </div>
        <Button
          onClick={refresh}
          disabled={loading}
          className="flex items-center gap-2"
        >
          <RefreshCw className="w-4 h-4" aria-hidden="true" />
          Actualizar
        </Button>
      </div>

      {error && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          {error}
        </div>
      )}

      {failedEndpoints.length > 0 && (
        <div
          className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-400"
          role="alert"
        >
          No se pudo cargar:{ " "}
          {failedEndpoints
            .map((key) => {
              const labels: Record<string, string> = {
                me: "sesión",
                health: "API",
                llm: "LLM",
                telegram: "Telegram",
              };
              return `${labels[key] ?? key} (${endpointErrors[key]})`;
            })
            .join(", ")}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
        <Card className="p-4">
          <div className="flex items-center gap-3">
            <div className="rounded-lg p-2 bg-tradeo-bg">
              <CheckCircle className="w-5 h-5 text-green-400" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-tradeo-muted">API conectada</p>
              <p className="font-medium text-tradeo-text">
                {health ? statusLabel("api") : "—"}
              </p>
            </div>
          </div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-3">
            <div className="rounded-lg p-2 bg-tradeo-bg">
              <CheckCircle className="w-5 h-5 text-tradeo-accent" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-tradeo-muted">LLM configurado</p>
              <p className="font-medium text-tradeo-text">
                {llm ? statusLabel("llm") : "—"}
              </p>
            </div>
          </div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-3">
            <div className="rounded-lg p-2 bg-tradeo-bg">
              <CheckCircle className="w-5 h-5 text-tradeo-accent" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-tradeo-muted">Telegram configurado</p>
              <p className="font-medium text-tradeo-text">
                {telegram ? statusLabel("telegram") : "—"}
              </p>
            </div>
          </div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-3">
            <div className="rounded-lg p-2 bg-tradeo-bg">
              <Watch className="w-5 h-5 text-tradeo-muted" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-tradeo-muted">Watchlist</p>
              <p className="font-medium text-tradeo-text">0</p>
            </div>
          </div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-3">
            <div className="rounded-lg p-2 bg-tradeo-bg">
              <Clock className="w-5 h-5 text-tradeo-muted" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-tradeo-muted">Última ejecución</p>
              <p className="font-medium text-tradeo-text">—</p>
            </div>
          </div>
        </Card>
      </div>

      <p className="text-xs text-tradeo-muted">
        Watchlist y última ejecución se habilitan en la siguiente fase.
      </p>
    </div>
  );
}
