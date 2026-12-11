"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import {
  Database,
  Minus,
  Plus,
  RefreshCw,
  Trash2,
  TrendingDown,
  TrendingUp,
} from "lucide-react";

interface WatchItem {
  symbol: string;
  name: string | null;
  sector: string | null;
  last_bar: string | null;
  close: number | null;
  day_change_pct: number | null;
  rsi14: number | null;
  trend: "up" | "down" | "flat" | "unknown";
  stale: boolean;
}

interface SyncRow {
  symbol: string;
  bars: number;
  news: number;
  error: string | null;
}

interface SyncResponse {
  results: SyncRow[];
}

function pct(value: number | null): string {
  if (value === null) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function TrendIcon({ trend }: { trend: WatchItem["trend"] }) {
  if (trend === "up") {
    return <TrendingUp className="w-4 h-4 text-green-400" aria-hidden="true" />;
  }
  if (trend === "down") {
    return <TrendingDown className="w-4 h-4 text-red-400" aria-hidden="true" />;
  }
  return <Minus className="w-4 h-4 text-tradeo-muted" aria-hidden="true" />;
}

export default function MarketPage() {
  const [items, setItems] = useState<WatchItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [symbol, setSymbol] = useState("");

  const load = useCallback(async () => {
    const data = await api<{ items: WatchItem[] }>("/api/watchlist");
    setItems(data.items);
  }, []);

  useEffect(() => {
    let active = true;
    const run = async () => {
      try {
        await load();
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Error al cargar");
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [load]);

  const run = async (label: string, action: () => Promise<string>) => {
    setBusy(label);
    setError("");
    setMessage("");
    try {
      const note = await action();
      await load();
      if (note) setMessage(note);
    } catch (err) {
      setError(err instanceof Error ? err.message : "La operación falló");
    } finally {
      setBusy("");
    }
  };

  const seed = () =>
    run("seed", async () => {
      const result = await api<{ seeded: number }>("/api/market/seed", {
        method: "POST",
      });
      return `Universo inicial cargado (${result.seeded} símbolos).`;
    });

  const syncAll = () =>
    run("sync", async () => {
      const result = await api<SyncResponse>("/api/market/sync", {
        method: "POST",
      });
      const failures = result.results.filter((row) => row.error);
      return failures.length
        ? `Sincronizado con ${failures.length} errores.`
        : `Sincronizados ${result.results.length} símbolos.`;
    });

  const addSymbol = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = symbol.trim().toUpperCase();
    if (!value) return;
    run("add", async () => {
      await api<WatchItem>("/api/watchlist", {
        method: "POST",
        body: JSON.stringify({ symbol: value }),
      });
      setSymbol("");
      return `${value} añadido y sincronizado.`;
    });
  };

  const removeSymbol = (value: string) =>
    run("remove", async () => {
      await api<unknown>(`/api/watchlist/${value}`, { method: "DELETE" });
      return `${value} eliminado de la watchlist.`;
    });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-tradeo-text">Mercado</h1>
          <p className="text-tradeo-muted">
            Watchlist con datos diarios, indicadores y frescura.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="ghost"
            onClick={syncAll}
            disabled={busy !== "" || items.length === 0}
          >
            <RefreshCw className="w-4 h-4 mr-1" aria-hidden="true" />
            {busy === "sync" ? "Sincronizando..." : "Sincronizar"}
          </Button>
          <Link
            href="/market/graph"
            className="inline-flex items-center gap-1 rounded-lg border border-tradeo-border px-3 py-2 text-sm text-tradeo-text hover:text-tradeo-accent"
          >
            Ver grafo
          </Link>
        </div>
      </div>

      {error && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          {error}
        </div>
      )}
      {message && (
        <div
          className="rounded-lg border border-green-500/30 bg-green-500/10 p-3 text-sm text-green-400"
          role="status"
        >
          {message}
        </div>
      )}

      {items.length === 0 && !loading ? (
        <Card className="p-6 text-center space-y-3">
          <Database
            className="w-8 h-8 mx-auto text-tradeo-accent"
            aria-hidden="true"
          />
          <p className="text-tradeo-text font-medium">
            La watchlist está vacía
          </p>
          <p className="text-sm text-tradeo-muted">
            Carga el universo inicial (12 acciones y ETFs) o añade un símbolo
            manualmente.
          </p>
          <Button type="button" onClick={seed} disabled={busy !== ""}>
            {busy === "seed" ? "Cargando..." : "Cargar universo inicial"}
          </Button>
        </Card>
      ) : (
        <Card className="p-0 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-tradeo-bg text-tradeo-muted">
                <tr>
                  <th className="text-left px-4 py-2 font-medium">Símbolo</th>
                  <th className="text-left px-4 py-2 font-medium">Sector</th>
                  <th className="text-right px-4 py-2 font-medium">Precio</th>
                  <th className="text-right px-4 py-2 font-medium">Día</th>
                  <th className="text-right px-4 py-2 font-medium">RSI14</th>
                  <th className="text-center px-4 py-2 font-medium">
                    Tendencia
                  </th>
                  <th className="text-left px-4 py-2 font-medium">Última</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr
                    key={item.symbol}
                    className="border-t border-tradeo-border hover:bg-[#151519]"
                  >
                    <td className="px-4 py-2">
                      <Link
                        href={`/market/${item.symbol}`}
                        className="font-medium text-tradeo-text hover:text-tradeo-accent"
                      >
                        {item.symbol}
                      </Link>
                      <div className="text-xs text-tradeo-muted truncate max-w-[180px]">
                        {item.name}
                      </div>
                    </td>
                    <td className="px-4 py-2 text-tradeo-muted">
                      {item.sector ?? "—"}
                    </td>
                    <td className="px-4 py-2 text-right text-tradeo-text">
                      {item.close === null ? "—" : item.close.toFixed(2)}
                    </td>
                    <td
                      className={`px-4 py-2 text-right ${
                        (item.day_change_pct ?? 0) >= 0
                          ? "text-green-400"
                          : "text-red-400"
                      }`}
                    >
                      {pct(item.day_change_pct)}
                    </td>
                    <td className="px-4 py-2 text-right text-tradeo-muted">
                      {item.rsi14 === null ? "—" : item.rsi14.toFixed(1)}
                    </td>
                    <td className="px-4 py-2">
                      <div className="flex justify-center">
                        <TrendIcon trend={item.trend} />
                      </div>
                    </td>
                    <td className="px-4 py-2 text-tradeo-muted">
                      {item.last_bar ?? "—"}
                      {item.stale && (
                        <span className="ml-2 text-[10px] uppercase text-amber-400">
                          stale
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => removeSymbol(item.symbol)}
                        disabled={busy !== ""}
                        className="text-tradeo-muted hover:text-red-400 disabled:opacity-50"
                        aria-label={`Quitar ${item.symbol}`}
                      >
                        <Trash2 className="w-4 h-4" aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card className="p-5">
        <form onSubmit={addSymbol} className="flex flex-wrap items-end gap-2">
          <div className="flex-1 min-w-[180px]">
            <label
              htmlFor="add-symbol"
              className="block text-sm font-medium text-tradeo-text"
            >
              Añadir símbolo
            </label>
            <input
              id="add-symbol"
              value={symbol}
              onChange={(event) => setSymbol(event.target.value.toUpperCase())}
              placeholder="ej. NFLX"
              className="mt-1 w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent"
            />
          </div>
          <Button type="submit" disabled={busy !== "" || !symbol.trim()}>
            <Plus className="w-4 h-4 mr-1" aria-hidden="true" />
            {busy === "add" ? "Añadiendo..." : "Añadir"}
          </Button>
        </form>
      </Card>

      {loading && (
        <p className="text-sm text-tradeo-muted" role="status">
          Cargando watchlist...
        </p>
      )}
    </div>
  );
}
