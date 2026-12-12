"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { isSafeHttpUrl } from "@/lib/urls";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { ArrowLeft, ExternalLink, RefreshCw } from "lucide-react";

interface ChartResponse {
  symbol: string;
  asof: string;
  image_base64: string;
  image_mime: string;
  data_hash: string;
  indicators: Record<string, number | string | null>;
}

interface NewsItem {
  title: string;
  publisher: string | null;
  link: string | null;
  published_at: string | null;
}

interface NewsResponse {
  symbol: string;
  items: NewsItem[];
}

const INDICATORS: Array<[string, string]> = [
  ["sma20", "SMA 20"],
  ["sma50", "SMA 50"],
  ["sma200", "SMA 200"],
  ["ema20", "EMA 20"],
  ["ema50", "EMA 50"],
  ["rsi14", "RSI 14"],
  ["macd", "MACD"],
  ["macd_signal", "Señal MACD"],
  ["macd_hist", "Histograma"],
  ["atr14", "ATR 14"],
  ["day_change_pct", "Cambio día (%)"],
  ["high_52w", "Máx 52 sem"],
  ["low_52w", "Mín 52 sem"],
];

function formatValue(value: number | string | null): string {
  if (value === null) return "—";
  if (typeof value === "number") return value.toFixed(2);
  return value;
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("es-DO", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export default function InstrumentPage() {
  const params = useParams<{ symbol: string }>();
  const symbol = String(params.symbol ?? "").toUpperCase();
  const [chart, setChart] = useState<ChartResponse | null>(null);
  const [news, setNews] = useState<NewsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [chartData, newsData] = await Promise.all([
      api<ChartResponse>(`/api/market/instruments/${symbol}/chart`),
      api<NewsResponse>(`/api/market/instruments/${symbol}/news`),
    ]);
    setChart(chartData);
    setNews(newsData.items);
  }, [symbol]);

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

  const sync = async () => {
    setSyncing(true);
    setError("");
    try {
      await api(`/api/market/sync/${symbol}`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo sincronizar");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link
            href="/market"
            className="inline-flex items-center gap-1 text-sm text-tradeo-muted hover:text-tradeo-accent"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            Mercado
          </Link>
          <h1 className="text-xl font-semibold text-tradeo-text mt-1">
            {symbol}
          </h1>
          <p className="text-tradeo-muted">
            {chart ? `datos al ${chart.asof}` : "Cargando datos..."}
          </p>
        </div>
        <Button type="button" variant="ghost" onClick={sync} disabled={syncing}>
          <RefreshCw className="w-4 h-4 mr-1" aria-hidden="true" />
          {syncing ? "Actualizando..." : "Actualizar datos"}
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

      {loading && (
        <p className="text-sm text-tradeo-muted" role="status">
          Cargando gráfico e indicadores...
        </p>
      )}

      {chart && (
        <>
          <Card className="p-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={`data:${chart.image_mime};base64,${chart.image_base64}`}
              alt={`Gráfico diario de ${symbol}`}
              className="w-full rounded-lg"
            />
            <p className="px-2 py-1 text-[11px] text-tradeo-muted">
              hash de datos: {chart.data_hash}
            </p>
          </Card>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
            {INDICATORS.map(([key, label]) => (
              <Card key={key} className="p-3">
                <p className="text-xs text-tradeo-muted">{label}</p>
                <p className="text-sm font-medium text-tradeo-text">
                  {formatValue(chart.indicators[key])}
                </p>
              </Card>
            ))}
            <Card className="p-3">
              <p className="text-xs text-tradeo-muted">Tendencia</p>
              <p className="text-sm font-medium text-tradeo-text">
                {formatValue(chart.indicators.trend)}
              </p>
            </Card>
          </div>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-tradeo-text mb-3">
              Noticias
            </h2>
            {news.length === 0 ? (
              <p className="text-sm text-tradeo-muted">
                Sin noticias guardadas. Sincroniza para intentar traerlas.
              </p>
            ) : (
              <ul className="space-y-3">
                {news.map((item, index) => {
                  const safeLink = isSafeHttpUrl(item.link) ? item.link : null;
                  return (
                    <li key={`${item.title}-${index}`} className="text-sm">
                      {safeLink ? (
                        <a
                          href={safeLink}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-tradeo-text hover:text-tradeo-accent"
                        >
                          {item.title}
                          <ExternalLink
                            className="w-3 h-3 shrink-0"
                            aria-hidden="true"
                          />
                        </a>
                      ) : (
                        <span className="text-tradeo-text">{item.title}</span>
                      )}
                      <p className="text-xs text-tradeo-muted">
                        {item.publisher ?? "—"} · {formatDate(item.published_at)}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
