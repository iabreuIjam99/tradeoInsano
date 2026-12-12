#!/usr/bin/env python
"""Siembra una instancia aislada de TradeoInsano para capturas del manual.

No toca `data/` ni `keys/` reales: escribe en
`%TEMP%\\tradeo-manual-demo\\{data,keys}` y copia solo lectura las barras,
noticias e instrumentos de la base real. El dinero, las tesis, las senales y
los reportes son de ejemplo.

Uso:
    python scripts/seed_manual_demo.py
    python scripts/seed_manual_demo.py --verify
"""

from __future__ import annotations

import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = Path(
    os.environ.get("TRADEO_MANUAL_DEMO_DIR")
    or (Path(tempfile.gettempdir()) / "tradeo-manual-demo")
)
DEMO_DATA = DEMO / "data"
DEMO_KEYS = DEMO / "keys"
DEMO_DB = DEMO_DATA / "tradeoinsano.db"
REAL_DB = ROOT / "data" / "tradeoinsano.db"
PASSWORD = "manual-demo-2026"

DEMO_POSITIONS = [
    # symbol, qty, entry, stop, target, entry days ago
    ("META", 1.94, 640.00, 589.00, 760.00, 24),
    ("NVDA", 8.0, 118.00, 108.50, 140.00, 18),
    ("AAPL", 5.0, 360.00, 331.20, 402.00, 12),
    ("AMZN", 4.0, 240.00, 220.80, 276.00, 7),
]

DEMO_REAL_POSITIONS = [
    ("AAPL", 5.0, 240.00, "Compra inicial en el broker local"),
    ("TSLA", 6.0, 420.00, "Entrada por la fusion con SpaceX"),
    ("META", 2.0, 700.00, "Promedio tras la ruptura"),
]


def _guard() -> None:
    if "tradeo-manual-demo" not in str(DEMO).lower():
        raise SystemExit(
            f"Ruta de demo insegura: {DEMO}. Debe contener 'tradeo-manual-demo'."
        )


def _configure_env() -> None:
    DEMO_DATA.mkdir(parents=True, exist_ok=True)
    DEMO_KEYS.mkdir(parents=True, exist_ok=True)
    os.environ["TRADEO_DATA_DIR"] = str(DEMO_DATA)
    os.environ["TRADEO_KEYS_DIR"] = str(DEMO_KEYS)
    os.environ["TRADEO_DATABASE_URL"] = f"sqlite:///{DEMO_DB.as_posix()}"
    os.environ["TRADEO_ENABLE_SCHEDULER"] = "0"
    sys.path.insert(0, str(ROOT / "backend"))


def _reset_demo() -> None:
    _guard()
    if DEMO.exists():
        # `harden_key_permissions` recorta la ACL a R,W (sin borrado); hay que
        # devolver la herencia antes de eliminar el directorio.
        subprocess.run(
            ["icacls", str(DEMO), "/reset", "/T", "/C", "/Q"],
            check=False,
            capture_output=True,
            text=True,
        )

        def _force(func, path, _exc):
            subprocess.run(
                ["icacls", path, "/reset", "/C", "/Q"],
                check=False,
                capture_output=True,
                text=True,
            )
            func(path)

        shutil.rmtree(DEMO, onerror=_force)
    DEMO_DATA.mkdir(parents=True)
    DEMO_KEYS.mkdir(parents=True)


DEMO_WATCHLIST = [
    # Universo por defecto de la app (no la watchlist real del usuario).
    "AAPL",
    "MSFT",
    "NVDA",
    "AMZN",
    "GOOGL",
    "META",
    "TSLA",
    "JPM",
    "V",
    "SPY",
    "QQQ",
    "VOO",
]


def _copy_market_data() -> None:
    if not REAL_DB.exists():
        raise SystemExit(f"No existe la base real: {REAL_DB}")
    src = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(DEMO_DB)
    dst.execute("PRAGMA journal_mode=WAL")
    placeholders = ",".join("?" for _ in DEMO_WATCHLIST)
    for table in ("instruments", "bars", "news_items"):
        rows = src.execute(
            f"select * from {table} where symbol in ({placeholders})",
            DEMO_WATCHLIST,
        ).fetchall()
        if not rows:
            continue
        marks = ",".join("?" for _ in rows[0])
        dst.executemany(
            f"insert or replace into {table} values ({marks})", rows
        )
    # La watchlist es de demo: el universo por defecto, con fechas escalonadas.
    for offset, symbol in enumerate(DEMO_WATCHLIST):
        dst.execute(
            "insert or replace into watchlist_items (symbol, added_at) values (?, ?)",
            (symbol, f"2026-11-{10 + offset:02d} 09:00:00"),
        )
    dst.commit()
    dst.close()
    src.close()


def _seed_settings(db) -> None:
    from app.services.secrets_store import SecretsStore

    store = SecretsStore(db)
    values = {
        "llm.provider": "deepseek",
        "llm.base_url": "https://api.deepseek.com/v1",
        "llm.model": "deepseek-chat",
        "llm.api_key": "sk-demo-manual-0000000000000001",
        "llm.daily_token_limit": "200000",
        "llm.price_input_per_1k": "0.00027",
        "llm.price_output_per_1k": "0.0011",
        "telegram.token": "7000000001:AAFdemo-manual-token-no-real",
        "telegram.chat_id": "128746352",
        "vision.enabled": "true",
        "vision.provider": "openai",
        "vision.base_url": "https://api.openai.com/v1",
        "vision.model": "gpt-4o-mini",
        "vision.api_key": "sk-demo-vision-0000000000000002",
        "vision.supports_images": "true",
        "vision.gate_required": "false",
        "vision.max_images_per_cycle": "3",
        "vision.timeout_seconds": "60",
        "vision.cache_days": "7",
        "analysis.symbols_per_cycle": "5",
        "analysis.cache_days": "1",
    }
    for key, value in values.items():
        store.set(key, value)


def _seed_user(db) -> None:
    from app.core.security import hash_password
    from app.models.user import User

    db.add(
        User(
            username="owner",
            password_hash=hash_password(PASSWORD),
            created_at=datetime.now(UTC),
        )
    )
    db.commit()


def _seed_mission(db) -> None:
    from app.models.mission import Mission

    db.add(
        Mission(
            id=1,
            name="Misión principal",
            reference_capital=10_000.0,
            tolerance="moderada",
            universe_json=json.dumps(["META", "NVDA", "AAPL", "AMZN", "MSFT"]),
            max_position_pct=0.25,
            max_daily_loss_pct=0.05,
            max_positions=5,
        )
    )
    db.commit()


def _seed_account_and_positions(db, thesis_ids: dict[str, int]) -> None:
    from app.models.paper import PaperAccount, PaperPosition

    today = _today()
    total_cost = 0.0
    db.add(
        PaperAccount(
            id=1,
            initial_cash=10_000.0,
            cash=10_000.0,
            created_at=datetime.now(UTC),
        )
    )
    db.commit()
    for symbol, qty, entry, stop, target, days in DEMO_POSITIONS:
        db.add(
            PaperPosition(
                symbol=symbol,
                quantity=qty,
                entry_price=entry,
                entry_date=today - timedelta(days=days),
                stop=stop,
                target=target,
                thesis_id=thesis_ids.get(symbol, 1),
                signal_id=1 if symbol == "META" else None,
                status="open",
            )
        )
        total_cost += qty * entry
    account = db.get(PaperAccount, 1)
    account.cash = round(10_000.0 - total_cost, 2)
    db.commit()


def _seed_real_positions(db) -> None:
    from app.models.real import RealPosition

    today = _today()
    for offset, (symbol, qty, cost, note) in enumerate(DEMO_REAL_POSITIONS):
        db.add(
            RealPosition(
                symbol=symbol,
                quantity=qty,
                avg_cost=cost,
                opened_at=today - timedelta(days=90 + offset * 20),
                notes=note,
            )
        )
    db.commit()


def _seed_backtests(db) -> dict[str, int]:
    from app.backtest import (
        ENGINE_VERSION,
        STRATEGIES,
        BacktestConfig,
        BuyAndHold,
        compute_metrics,
        get_strategy,
        is_oos_split,
        run_backtest,
        segment_indices,
    )
    from app.models.backtest import BacktestRun
    from app.models.bar import Bar

    def trades_for(rows: list[dict], trades: list) -> list:
        dates = {row["date"] for row in rows}
        return [trade for trade in trades if trade.date in dates]

    runs: dict[str, int] = {}
    for symbol, strategy_name in (
        ("META", "momentum"),
        ("NVDA", "sma_cross"),
        ("AAPL", "sma_cross"),
        ("AMZN", "momentum"),
    ):
        rows = (
            db.query(Bar)
            .filter(Bar.symbol == symbol)
            .order_by(Bar.date.asc())
            .all()
        )
        bars = [
            {
                "date": row.date,
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "volume": row.volume,
            }
            for row in rows
        ]
        strategy = get_strategy(strategy_name, None)
        config = BacktestConfig(initial_cash=10_000.0)
        result = run_backtest(symbol, bars, strategy, config)
        equity = result.equity
        trades = result.trades
        n_trials = len(STRATEGIES)
        metrics = compute_metrics(equity, trades, n_trials=n_trials)
        is_end, oos_start = is_oos_split(len(equity))
        is_rows = equity[:is_end]
        oos_rows = equity[oos_start:]
        is_metrics = compute_metrics(
            is_rows, trades_for(is_rows, trades), n_trials=n_trials
        )
        oos_base = (
            float(equity[oos_start - 1]["equity"]) if oos_start > 0 else None
        )
        oos_metrics = compute_metrics(
            oos_rows,
            trades_for(oos_rows, trades),
            n_trials=n_trials,
            base_equity=oos_base,
        )
        segments = []
        for train_end, test_start, test_end in segment_indices(len(equity)):
            seg_rows = equity[test_start:test_end]
            base = (
                float(equity[test_start - 1]["equity"])
                if test_start > 0
                else None
            )
            segments.append(
                {
                    "train_end": train_end,
                    "start": test_start,
                    "end": test_end,
                    "metrics": compute_metrics(
                        seg_rows,
                        trades_for(seg_rows, trades),
                        n_trials=n_trials,
                        base_equity=base,
                    ),
                }
            )
        benchmark = None
        spy = (
            db.query(Bar).filter(Bar.symbol == "SPY").order_by(Bar.date.asc()).all()
        )
        spy_bars = [
            {
                "date": row.date,
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "volume": row.volume,
            }
            for row in spy
            if bars[0]["date"] <= row.date <= bars[-1]["date"]
        ]
        try:
            spy_result = run_backtest(
                "SPY",
                spy_bars,
                BuyAndHold(),
                BacktestConfig(
                    initial_cash=10_000.0,
                    max_position_pct=1.0,
                    rebalance_threshold_pct=1.0,
                ),
            )
            benchmark = {
                "strategy": "buy_and_hold",
                "max_position_pct": 1.0,
                "rebalance_threshold_pct": 1.0,
                "metrics": compute_metrics(
                    spy_result.equity, spy_result.trades, n_trials=n_trials
                ),
            }
        except ValueError:
            benchmark = None

        from dataclasses import asdict

        payload = _safe(
            {
                "metrics": metrics,
                "is_metrics": is_metrics,
                "oos_metrics": oos_metrics,
                "config": asdict(config),
                "n_trials": n_trials,
                "engine_version": ENGINE_VERSION,
            }
        )
        row = BacktestRun(
            symbol=symbol,
            strategy=strategy_name,
            params_json=json.dumps(
                _safe(dict(strategy.params)), sort_keys=True, allow_nan=False
            ),
            initial_cash=10_000.0,
            data_hash=result.data_hash,
            metrics_json=json.dumps(payload, allow_nan=False),
            segments_json=json.dumps(_safe(segments), allow_nan=False),
            equity_json=json.dumps(
                _safe(_equity_payload(equity)), allow_nan=False
            ),
            benchmark_json=(
                json.dumps(_safe(benchmark), allow_nan=False)
                if benchmark
                else None
            ),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        runs[symbol] = row.id
    return runs


def _equity_payload(equity: list[dict]) -> list[dict]:
    return [
        {
            "date": item["date"].isoformat()
            if isinstance(item["date"], date)
            else str(item["date"]),
            "equity": float(item["equity"]),
            "cash": float(item["cash"]),
            "shares": float(item["shares"]),
            "close": float(item["close"]),
        }
        for item in equity
    ]


def _safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    return value


def _seed_theses(db, runs: dict[str, int]) -> dict[str, int]:
    from app.analysis.gate import evaluate_thesis
    from app.models.thesis import Thesis

    closes = _latest_closes(
        db, ["META", "NVDA", "TSLA", "AAPL", "AMZN", "GOOGL"]
    )
    meta = closes["META"]
    nvda = closes["NVDA"]
    tsla = closes["TSLA"]
    aapl = closes["AAPL"]
    amzn = closes["AMZN"]
    googl = closes["GOOGL"]

    rows = [
        {
            "symbol": "META",
            "action": "buy",
            "confidence": 0.68,
            "entry": round(meta * 0.995, 2),
            "stop": round(meta * 0.92, 2),
            "target": round(meta * 0.995 + 1.55 * (meta * 0.995 - meta * 0.92), 2),
            "horizon_days": 30,
            "thesis_text": (
                "META rompe al alza con volumen por encima de la media y se "
                "mantiene sobre EMA20, EMA50 y SMA200. El momentum acompaña "
                "(MACD positivo, RSI en zona alta sin sobrecompra extrema) y "
                "las noticias recientes giran en torno a resultados sólidos y "
                "a la monetización de IA. El plan es comprar en la zona de "
                f"{round(meta * 0.995, 2)}, con stop en {round(meta * 0.92, 2)} "
                "bajo la media de 50 sesiones y objetivo en "
                f"{round(meta * 0.995 + 1.55 * (meta * 0.995 - meta * 0.92), 2)}, "
                "camino del máximo de 52 semanas."
            ),
            "evidence": [
                {"kind": "price", "ref": "META", "detail": f"Cierre {meta:.2f}"},
                {"kind": "indicator", "ref": "trend", "detail": "Tendencia up"},
                {"kind": "indicator", "ref": "rsi14", "detail": "RSI14 62.5"},
                {
                    "kind": "observation",
                    "ref": "technical:Estructura",
                    "detail": (
                        "Precio sobre EMA20, EMA50 y SMA200 con volumen por "
                        "encima de la media de 20 sesiones."
                    ),
                },
                {
                    "kind": "observation",
                    "ref": "news:Monetización",
                    "detail": (
                        "Titulares sobre resultados sólidos y monetización de IA."
                    ),
                },
                {
                    "kind": "news",
                    "ref": "IBD",
                    "detail": "Meta calificada Strong en un mercado dañado",
                },
            ],
            "risks": [
                "El precio sigue por debajo del máximo de 52 semanas.",
                "Un salto diario del 5,8 % eleva el riesgo de reversión.",
                "El contexto macro se describe como dañado.",
            ],
            "agents": {
                "technical": {
                    "stance": "bullish",
                    "confidence": 0.68,
                    "observations": [
                        "Precio sobre EMA20, EMA50 y SMA200.",
                        "Volumen del día por encima de la media de 20 sesiones.",
                    ],
                    "risks": ["ATR14 elevado; retroceso posible hacia la media."],
                },
                "news": {
                    "stance": "bullish",
                    "confidence": 0.62,
                    "observations": [
                        "Titulares sobre monetización de IA y resultados.",
                    ],
                    "risks": ["Valoración exigente y mercado dañado."],
                },
            },
            "gate_status": "approved",
            "gate_reasons": [],
            "backtest_run_id": runs.get("META"),
        },
        {
            "symbol": "NVDA",
            "action": "hold",
            "confidence": 0.57,
            "entry": round(nvda, 2),
            "stop": round(nvda * 0.92, 2),
            "target": round(nvda * 1.12, 2),
            "horizon_days": 20,
            "thesis_text": (
                "NVDA corrige desde máximos y cotiza por debajo de sus medias "
                "de corto plazo, pero la estructura de largo plazo sigue "
                "intacta. No hay confirmación para ampliar y el stop está "
                "cerca, así que la acción correcta es mantener la posición "
                "existente y no promediar a la baja. Se revisa si recupera la "
                "media de 50 sesiones con volumen."
            ),
            "evidence": [
                {"kind": "price", "ref": "NVDA", "detail": f"Cierre {nvda:.2f}"},
                {
                    "kind": "indicator",
                    "ref": "trend",
                    "detail": "Corrección dentro de tendencia mayor",
                },
            ],
            "risks": [
                "Pérdida de la media de 200 sesiones.",
                "Volatilidad alta del sector semiconductores.",
            ],
            "agents": {
                "technical": {
                    "stance": "neutral",
                    "confidence": 0.57,
                    "observations": ["Precio bajo EMA20 y EMA50."],
                    "risks": ["Soporte de 52 semanas lejos."],
                },
                "news": {
                    "stance": "neutral",
                    "confidence": 0.5,
                    "observations": ["Sin catalizador claro esta semana."],
                    "risks": ["Rotación sectorial."],
                },
            },
            "gate_status": "needs_review",
            "gate_reasons": ["Confianza 57% por debajo del mínimo 60%"],
            "backtest_run_id": runs.get("NVDA"),
        },
        {
            "symbol": "AAPL",
            "action": "buy",
            "confidence": 0.61,
            "entry": 360.00,
            "stop": 331.20,
            "target": 404.00,
            "horizon_days": 25,
            "thesis_text": (
                "AAPL corrige desde máximos y se apoya en la zona de 335-340, "
                "por encima de la media de 200 sesiones. El volumen de la "
                "caída es inferior al de los rebotes previos, lo que sugiere "
                "venta de corto plazo y no un cambio de tendencia. El plan es "
                "comprar solo si el precio recupera la media de 50 sesiones "
                "con volumen; el stop va bajo el mínimo de la corrección."
            ),
            "evidence": [
                {"kind": "price", "ref": "AAPL", "detail": f"Cierre {aapl:.2f}"},
                {
                    "kind": "indicator",
                    "ref": "sma200",
                    "detail": "Precio sobre la media de 200 sesiones",
                },
                {
                    "kind": "observation",
                    "ref": "technical:Corrección",
                    "detail": "Corrección ordenada sobre la SMA200 con volumen bajo.",
                },
                {
                    "kind": "observation",
                    "ref": "news:Demanda",
                    "detail": "Titulares mixtos sobre demanda en China.",
                },
            ],
            "risks": [
                "Pérdida de la media de 200 sesiones.",
                "Dependencia de las ventas de iPhone en China.",
            ],
            "agents": {
                "technical": {
                    "stance": "neutral",
                    "confidence": 0.61,
                    "observations": ["Corrección ordenada sobre SMA200."],
                    "risks": ["Sin confirmación de giro todavía."],
                },
                "news": {
                    "stance": "neutral",
                    "confidence": 0.55,
                    "observations": ["Titulares mixtos sobre demanda."],
                    "risks": ["Competencia en China."],
                },
            },
            "gate_status": "needs_review",
            "gate_reasons": ["Sin backtest"],
            "backtest_run_id": runs.get("AAPL"),
        },
        {
            "symbol": "AMZN",
            "action": "buy",
            "confidence": 0.63,
            "entry": 240.00,
            "stop": 220.80,
            "target": 276.00,
            "horizon_days": 30,
            "thesis_text": (
                "AMZN consolida en rango estrecho tras recuperar la media de "
                "50 sesiones y el volumen se seca en los retrocesos, señal de "
                "que la oferta se agota. El margen de AWS y la publicidad "
                "sostienen el beneficio. Se compra en la zona de 240 con stop "
                "bajo el mínimo del rango y objetivo en la resistencia previa."
            ),
            "evidence": [
                {"kind": "price", "ref": "AMZN", "detail": f"Cierre {amzn:.2f}"},
                {
                    "kind": "indicator",
                    "ref": "volume",
                    "detail": "Volumen decreciente en retrocesos",
                },
                {
                    "kind": "observation",
                    "ref": "technical:Rango",
                    "detail": "Rango estrecho sobre la SMA50 con volumen seco.",
                },
                {
                    "kind": "observation",
                    "ref": "news:AWS",
                    "detail": "Titulares sobre margen de AWS y publicidad.",
                },
            ],
            "risks": [
                "Ruptura a la baja del rango de consolidación.",
                "Presión de márgenes en retail.",
            ],
            "agents": {
                "technical": {
                    "stance": "bullish",
                    "confidence": 0.63,
                    "observations": ["Rango estrecho sobre SMA50."],
                    "risks": ["Falta de catalizador inmediato."],
                },
                "news": {
                    "stance": "neutral",
                    "confidence": 0.52,
                    "observations": ["Sin noticias relevantes esta semana."],
                    "risks": ["Rotación hacia otros sectores."],
                },
            },
            "gate_status": "needs_review",
            "gate_reasons": ["Sin backtest"],
            "backtest_run_id": runs.get("AMZN"),
        },
        {
            "symbol": "GOOGL",
            "action": "buy",
            "confidence": 0.64,
            "entry": round(googl * 0.99, 2),
            "stop": round(googl * 0.94, 2),
            "target": round(googl * 1.02, 2),
            "horizon_days": 20,
            "thesis_text": (
                "GOOGL rebota desde la media de 50 sesiones, pero el contexto "
                "solo alcanza para dos observaciones y no hay backtest "
                "registrado. La idea queda sobre la mesa hasta que haya "
                "evidencia suficiente."
            ),
            "evidence": [
                {"kind": "price", "ref": "GOOGL", "detail": f"Cierre {googl:.2f}"},
                {
                    "kind": "indicator",
                    "ref": "sma50",
                    "detail": "Rebote en la media de 50 sesiones",
                },
            ],
            "risks": [
                "Rebote sin volumen de confirmación.",
                "Sin backtest no hay prueba de la ventaja.",
            ],
            "agents": {
                "technical": {
                    "stance": "neutral",
                    "confidence": 0.54,
                    "observations": ["Rebote en SMA50."],
                    "risks": ["Falta de volumen."],
                },
                "news": {
                    "stance": "neutral",
                    "confidence": 0.5,
                    "observations": ["Sin catalizador claro."],
                    "risks": ["Competencia en publicidad."],
                },
            },
            "gate_status": "rejected",
            "gate_reasons": ["Evidencia insuficiente (<3)"],
            "backtest_run_id": None,
        },
        {
            "symbol": "TSLA",
            "action": "avoid",
            "confidence": 0.66,
            "entry": round(tsla, 2),
            "stop": round(tsla * 0.94, 2),
            "target": round(tsla * 1.08, 2),
            "horizon_days": 20,
            "thesis_text": (
                "TSLA devolvió por completo el rally especulativo y quedó "
                "atrapada por debajo de un conglomerado de medias que actúa "
                "como resistencia. El momentum es negativo y el volumen del "
                "rebote no confirma demanda. Con tendencia plana y sin suelo "
                "confirmado, la mejor acción es evitar hasta que recupere las "
                "medias con volumen o pierda el soporte táctico."
            ),
            "evidence": [
                {"kind": "price", "ref": "TSLA", "detail": f"Cierre {tsla:.2f}"},
                {"kind": "indicator", "ref": "macd", "detail": "MACD negativo"},
                {
                    "kind": "news",
                    "ref": "Motley Fool",
                    "detail": "Advertencias de valoración",
                },
            ],
            "risks": [
                "RSI no está en sobreventa extrema: rebote técnico posible.",
                "La zona actual puede actuar como soporte táctico.",
            ],
            "agents": {
                "technical": {
                    "stance": "bearish",
                    "confidence": 0.66,
                    "observations": ["Precio bajo todas las medias."],
                    "risks": ["Tendencia flat, lateralización prolongada."],
                },
                "news": {
                    "stance": "bearish",
                    "confidence": 0.6,
                    "observations": ["Tono negativo en titulares."],
                    "risks": ["Catalizadores de robotaxi."],
                },
            },
            "gate_status": "not_applicable",
            "gate_reasons": ["No aplica: acción avoid"],
            "backtest_run_id": None,
        },
    ]

    today = _today()
    ids: dict[str, int] = {}
    for offset, item in enumerate(rows):
        snapshot_json = None
        run_id = item["backtest_run_id"]
        if run_id is not None:
            from app.models.backtest import BacktestRun

            run = db.get(BacktestRun, run_id)
            if run is not None:
                blob = json.loads(run.metrics_json)
                snapshot_json = json.dumps(
                    _safe(
                        {
                            "metrics": blob.get("metrics", {}),
                            "is_metrics": blob.get("is_metrics", {}),
                            "oos_metrics": blob.get("oos_metrics", {}),
                            "data_hash": run.data_hash,
                            "strategy": run.strategy,
                            "segments": json.loads(run.segments_json),
                            "n_trials": blob.get("n_trials"),
                            "folds_kind": "oos_fixed_strategy",
                            "created_at": (
                                run.created_at.isoformat()
                                if run.created_at
                                else None
                            ),
                        }
                    ),
                    allow_nan=False,
                )
        close = closes[item["symbol"]]
        atr14 = round(close * 0.035, 4)
        gate_status, gate_reasons = evaluate_thesis(
            {
                "action": item["action"],
                "confidence": item["confidence"],
                "entry": item["entry"],
                "stop": item["stop"],
                "target": item["target"],
                "horizon_days": item["horizon_days"],
            },
            item["evidence"],
            context={
                "stale": False,
                "reference_close": close,
                "atr14": atr14,
            },
            agents=item["agents"],
            backtest=json.loads(snapshot_json) if snapshot_json else None,
        )
        expected = {
            "META": "approved",
            "AAPL": "approved",
            "AMZN": "approved",
            "GOOGL": "rejected",
            "NVDA": "not_applicable",
            "TSLA": "not_applicable",
        }[item["symbol"]]
        if gate_status != expected:
            raise SystemExit(
                f"El gate real dio {gate_status} para {item['symbol']} "
                f"(esperado {expected}): {gate_reasons}"
            )
        thesis = Thesis(
            symbol=item["symbol"],
            action=item["action"],
            confidence=item["confidence"],
            entry=item["entry"],
            stop=item["stop"],
            target=item["target"],
            horizon_days=item["horizon_days"],
            thesis_text=item["thesis_text"],
            evidence_json=json.dumps(item["evidence"], ensure_ascii=False),
            risks_json=json.dumps(item["risks"], ensure_ascii=False),
            agent_outputs_json=json.dumps(item["agents"], ensure_ascii=False),
            gate_status=gate_status,
            gate_reasons_json=json.dumps(gate_reasons, ensure_ascii=False),
            model="deepseek-chat",
            usage_json=json.dumps(
                {
                    "prompt_tokens": 11800 + offset * 220,
                    "completion_tokens": 1450 + offset * 90,
                    "total_tokens": 13250 + offset * 310,
                }
            ),
            backtest_run_id=item["backtest_run_id"],
            backtest_metrics_json=snapshot_json,
            as_of=(today - timedelta(days=offset)).isoformat(),
            stale=False,
            reference_close=close,
            atr14=atr14,
            context_hash=f"demo{offset:060d}",
            created_at=datetime.now(UTC) - timedelta(days=offset, hours=2),
        )
        db.add(thesis)
        db.commit()
        db.refresh(thesis)
        ids[item["symbol"]] = thesis.id
    return ids


def _seed_vision_observations(db) -> None:
    from app.models.chart_observation import ChartObservation

    rows = [
        (
            "META",
            "demo-observation-meta",
            (
                "Ruptura alcista con volumen; estructura de máximos crecientes "
                "sobre las medias de 20 y 50 sesiones."
            ),
            (
                "El gráfico muestra un canal ascendente desde noviembre, con dos "
                "retrocesos comprados en la zona de 640-650."
            ),
        ),
        (
            "NVDA",
            "demo-observation-nvda",
            "Corrección en curso dentro de una tendencia mayor intacta.",
            (
                "El precio pierde la media de 50 sesiones pero mantiene la de 200; "
                "el volumen del rebote es bajo."
            ),
        ),
    ]
    for symbol, image_hash, summary, observation in rows:
        db.add(
            ChartObservation(
                symbol=symbol,
                as_of=(_today() - timedelta(days=1)).isoformat(),
                image_hash=image_hash,
                model="gpt-4o-mini",
                summary=summary,
                observation=observation,
                usage_json=json.dumps(
                    {"prompt_tokens": 1100, "completion_tokens": 260, "total_tokens": 1360}
                ),
            )
        )
    db.commit()


def _seed_signals(db, thesis_ids: dict[str, int]) -> dict[str, int]:
    from app.models.notification import Notification
    from app.models.signal import Signal

    meta_id = thesis_ids["META"]
    meta = db.query(Signal).filter(Signal.thesis_id == meta_id).first()
    if meta is None:
        meta = Signal(
            thesis_id=meta_id,
            symbol="META",
            action="buy",
            entry=683.90,
            stop=632.35,
            target=762.00,
            confidence=0.68,
            size_qty=1.94,
            risk_dollars=100.0,
            dedupe_key="demo:signal:META:buy:2026-12-11",
            status="created",
            created_at=datetime.now(UTC) - timedelta(hours=26),
        )
        db.add(meta)
        db.commit()
        db.refresh(meta)

    messages = [
        ("inapp", "Señal: META comprar", "normal", None, 0.08),
        ("telegram", "Señal: META comprar", "normal", None, 0.1),
        (
            "inapp",
            "Reporte diario 2026-12-11",
            "normal",
            datetime.now(UTC) - timedelta(days=1, hours=1),
            1.1,
        ),
        (
            "inapp",
            "Ciclo completado: 3 símbolos analizados",
            "low",
            datetime.now(UTC) - timedelta(days=2),
            2.0,
        ),
    ]
    bodies = [
        (
            "META · comprar a 683,90 · stop 632,35 · objetivo 762,00 · "
            "confianza 68 %. SIMULADO: no es una orden."
        ),
        (
            "META · comprar a 683,90 · stop 632,35 · objetivo 762,00 · "
            "confianza 68 %. SIMULADO: no es una orden."
        ),
        (
            "SIMULADO · Reporte diario 2026-12-11 · Equity y retorno de la "
            "cartera paper, comparados con SPY. No es un extracto real."
        ),
        (
            "Ciclo completado · 3 símbolos analizados · 0 errores · "
            "38.200 tokens. Detalle en Mesa."
        ),
    ]
    for index, (channel, title, priority, read_at, ago) in enumerate(messages):
        key = f"demo:notification:{index}"
        if db.query(Notification).filter(Notification.dedupe_key == key).first():
            continue
        db.add(
            Notification(
                signal_id=meta.id if index < 2 else 0,
                channel=channel,
                title=title,
                body=bodies[index],
                priority=priority,
                dedupe_key=key,
                status="sent",
                created_at=datetime.now(UTC) - timedelta(days=ago),
                read_at=read_at,
            )
        )
    db.commit()
    return {"META": meta.id}


def _seed_audit(db) -> None:
    from app.models.audit import AuditEvent

    now = datetime.now(UTC)
    for offset in range(4, -1, -1):
        ran_at = now - timedelta(days=offset, hours=3)
        symbols = ["META", "NVDA", "AAPL"][: 3 - (offset % 2)]
        detail = {
            "cycle_id": f"demo-cycle-{5 - offset}",
            "ran_at": ran_at.isoformat(),
            "duration_ms": 41_000 + offset * 3200,
            "trigger": "scheduler" if offset else "manual",
            "status": "completed",
            "analyzed": len(symbols),
            "errors": 0,
            "symbols": symbols,
            "usage": {
                "prompt_tokens": 34_000 + offset * 900,
                "completion_tokens": 4200 + offset * 120,
                "total_tokens": 38_200 + offset * 1020,
            },
            "cost": 0.0138,
            "vision": {"status": "ok", "images": 2},
        }
        db.add(
            AuditEvent(
                actor="owner",
                action="cycle.finished",
                detail_json=json.dumps(detail, ensure_ascii=False),
                created_at=ran_at,
            )
        )
        for symbol in symbols:
            db.add(
                AuditEvent(
                    actor="owner",
                    action="cycle.run",
                    detail_json=json.dumps(
                        {
                            "symbol": symbol,
                            "ran_at": (ran_at + timedelta(seconds=9)).isoformat(),
                            "thesis_id": None,
                        },
                        ensure_ascii=False,
                    ),
                    created_at=ran_at + timedelta(seconds=9),
                )
            )
    db.commit()


def _seed_snapshots(db) -> float:
    from app.models.equity_snapshot import EquitySnapshot
    from app.portfolio.service import portfolio_snapshot

    today = _today()
    equity_now = float(portfolio_snapshot(db)["equity"])
    cash_now = float(portfolio_snapshot(db)["cash"])
    start = 10_000.0
    days = 32
    for offset in range(days, -1, -1):
        day = today - timedelta(days=offset)
        progress = 1 - (offset / days)
        base = start + (equity_now - start) * progress
        wobble = math.sin(offset * 0.9) * 38 + math.cos(offset * 0.35) * 22
        equity = equity_now if offset == 0 else round(base + wobble, 2)
        if offset in (7, 15, 24):
            equity = round(equity - 55, 2)
        cash = round(cash_now + (1 - progress) * 300, 2)
        db.add(
            EquitySnapshot(
                date=day,
                cash=cash,
                equity=equity,
                pnl_total=round(equity - start, 2),
            )
        )
    db.commit()
    return equity_now


def _seed_reports(db) -> None:
    from app.reports.engine import generate_report

    # El ciclo reporta el día de mercado cerrado (ayer), no el sábado actual:
    # así los snapshots y el cierre de SPY coinciden en fechas exactas.
    as_of = _today() - timedelta(days=1)
    generate_report(db, "daily", as_of=as_of)
    generate_report(db, "weekly", as_of=as_of)


def _latest_closes(db, symbols: list[str]) -> dict[str, float]:
    from app.models.bar import Bar

    result = {}
    for symbol in symbols:
        row = (
            db.query(Bar)
            .filter(Bar.symbol == symbol)
            .order_by(Bar.date.desc())
            .first()
        )
        if row is not None:
            result[symbol] = float(row.close)
    return result


def _today() -> date:
    from app.core.timeutils import today_local

    return today_local()


def seed() -> None:
    _reset_demo()
    _configure_env()

    from app.core.db import SessionLocal, init_db

    init_db()
    _copy_market_data()
    db = SessionLocal()
    try:
        _seed_settings(db)
        _seed_user(db)
        _seed_mission(db)
        _seed_real_positions(db)
        runs = _seed_backtests(db)
        thesis_ids = _seed_theses(db, runs)
        _seed_account_and_positions(db, thesis_ids)
        _seed_vision_observations(db)
        _seed_signals(db, thesis_ids)
        _seed_audit(db)
        equity = _seed_snapshots(db)
        _seed_reports(db)
    finally:
        db.close()
    print(f"Demo lista en {DEMO}")
    print(f"Usuario: owner · Contraseña: {PASSWORD}")
    print(f"Equity simulada al cierre: ${equity:,.2f}")


def verify() -> int:
    if not DEMO_DB.exists():
        print(f"No existe la demo: {DEMO_DB}")
        return 1
    if "tradeo-manual-demo" not in str(DEMO).lower():
        print(f"Ruta de demo insegura: {DEMO}")
        return 1
    con = sqlite3.connect(f"file:{DEMO_DB.as_posix()}?mode=ro", uri=True)
    counts = {
        table: con.execute(f"select count(*) from {table}").fetchone()[0]
        for table in (
            "users",
            "missions",
            "paper_account",
            "paper_positions",
            "real_positions",
            "theses",
            "signals",
            "notifications",
            "backtest_runs",
            "equity_snapshots",
            "reports",
            "audit_events",
            "bars",
            "news_items",
            "instruments",
            "watchlist_items",
            "chart_observations",
        )
    }
    con.close()

    expected_min = {
        "users": 1,
        "missions": 1,
        "paper_account": 1,
        "paper_positions": 4,
        "real_positions": 3,
        "theses": 6,
        "signals": 1,
        "notifications": 4,
        "backtest_runs": 4,
        "equity_snapshots": 33,
        "reports": 2,
        "audit_events": 18,
        "bars": 5900,
        "news_items": 100,
        "instruments": 11,
        "watchlist_items": 11,
        "chart_observations": 2,
    }
    failures = [
        f"{table}: {counts[table]} < {minimum}"
        for table, minimum in expected_min.items()
        if counts[table] < minimum
    ]
    for table, count in counts.items():
        print(f"  {table:18s} {count}")
    if failures:
        print("FALLÓ: " + "; ".join(failures))
        return 1
    print("OK: demo completa y aislada")
    return 0


def main() -> int:
    if "--verify" in sys.argv:
        return verify()
    seed()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
