"""Tests for the F4 daily cycle integration."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.llm.client import LLMError, LLMResult
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.notification import Notification
from app.models.paper import PaperPosition
from app.models.signal import Signal
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.portfolio.service import mark_and_close, open_position
from app.services.scheduler import run_daily_cycle
from app.services.secrets_store import SecretsStore

TECHNICAL = {
    "stance": "bullish",
    "confidence": 0.7,
    "observations": ["SMA20 > SMA50", "RSI14 en 62"],
    "risks": ["Volatilidad intradía"],
}
NEWS = {
    "stance": "neutral",
    "confidence": 0.6,
    "observations": ["Titular positivo", "Sin sorpresas macro"],
    "risks": ["Evento de tipos"],
}
SYNTHESIS = {
    "action": "buy",
    "confidence": 0.7,
    "entry": 100.0,
    "stop": 95.0,
    "target": 110.0,
    "horizon_days": 30,
    "thesis": "Ruptura con volumen.",
    "risks": ["Stop ajustado"],
}
METRICS = {
    "total_return": 0.12,
    "sharpe": 1.1,
    "max_drawdown": 0.08,
    "n_trades": 12,
}


class CycleFakeLLM:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def chat(self, messages):
        text = " ".join(
            str(item.get("content", "")) for item in messages
        )
        symbol = "AAPL" if "AAPL" in text else "MSFT"
        if symbol == "MSFT":
            raise LLMError("MSFT failed")
        count = self.counts.get(symbol, 0)
        self.counts[symbol] = count + 1
        system = str(messages[0].get("content", ""))
        if "analista técnico" in system:
            payload = TECHNICAL
        elif "analista de noticias" in system:
            payload = NEWS
        else:
            payload = SYNTHESIS
        return LLMResult(
            content=json.dumps(payload),
            model="fake-model",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)

    def close(self) -> None:
        pass


def add_backtest(db, symbol: str) -> None:
    blob = {
        "metrics": METRICS,
        "is_metrics": METRICS,
        "oos_metrics": METRICS,
        "config": {},
        "n_trials": 4,
        "engine_version": "2",
    }
    db.add(
        BacktestRun(
            symbol=symbol,
            strategy="sma_cross",
            params_json="{}",
            initial_cash=10_000.0,
            data_hash=(symbol * 32)[:64],
            metrics_json=json.dumps(blob),
            segments_json=json.dumps(
                [
                    {
                        "train_end": 90,
                        "start": 95,
                        "end": 120,
                        "metrics": METRICS,
                    },
                    {
                        "train_end": 120,
                        "start": 125,
                        "end": 150,
                        "metrics": METRICS,
                    },
                    {
                        "train_end": 150,
                        "start": 155,
                        "end": 180,
                        "metrics": METRICS,
                    },
                ]
            ),
            equity_json="[]",
        )
    )


def seed_symbol(db, symbol: str) -> None:
    db.add(Instrument(symbol=symbol, name=symbol, sector="Technology"))
    start = date.today() - timedelta(days=119)
    for index in range(120):
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=100.0,
                high=101.0,
                low=99.0,
                close=100.0,
                volume=1_000_000 + index,
            )
        )
    db.add(WatchlistItem(symbol=symbol))
    add_backtest(db, symbol)
    db.commit()


def test_cycle_closes_stop_and_prevents_duplicate_signal(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    seed_symbol(db_session, "AAPL")
    seed_symbol(db_session, "MSFT")
    opened = open_position(
        db_session,
        symbol="AAPL",
        entry=100.0,
        stop=99.0,
        target=120.0,
        thesis_id=99,
    )
    assert opened is not None
    bar = (
        db_session.query(Bar)
        .filter(Bar.symbol == "AAPL", Bar.date == date.today())
        .one()
    )
    bar.open = 98.0
    bar.high = 98.0
    bar.low = 98.0
    bar.close = 98.0
    db_session.commit()

    fake = CycleFakeLLM()
    notifier = FakeNotifier()
    summary = run_daily_cycle(
        db_session, llm=fake, notifier=notifier
    )

    assert summary["status"] == "completed"
    assert summary["analyzed"] == 1
    assert summary["errors"] == 1
    closed = db_session.get(PaperPosition, opened.id)
    assert closed is not None
    assert closed.status == "closed"
    assert closed.exit_price == 98.0
    assert closed.realized_pnl == -50.0
    assert db_session.query(Signal).count() == 1
    assert db_session.query(Notification).count() >= 1
    assert notifier.sent

    audits = client.get("/api/audit", headers=_auth(client)).json()
    cycle_rows = [row for row in audits if row["action"] == "cycle.run"]
    assert len(cycle_rows) == 2
    assert any(row["detail"].get("signal_id") for row in cycle_rows)
    assert any(row["detail"].get("error") for row in cycle_rows)

    open_positions = (
        db_session.query(PaperPosition)
        .filter(
            PaperPosition.symbol == "AAPL",
            PaperPosition.status == "open",
        )
        .all()
    )
    assert open_positions
    mark_and_close(db_session, {"AAPL": 110.0})
    assert (
        db_session.query(PaperPosition)
        .filter(
            PaperPosition.symbol == "AAPL",
            PaperPosition.status == "open",
        )
        .count()
        == 0
    )

    # This test is about a second real analysis (not the Task 11 cache).
    SecretsStore(db_session).set("analysis.cache_days", "0")
    again = run_daily_cycle(
        db_session, llm=fake, notifier=notifier
    )
    assert again["status"] == "completed"
    assert db_session.query(Signal).count() == 1
    assert db_session.query(Thesis).count() == 2


def test_cycle_reports_positions_without_price(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.services.scheduler.sync_watchlist", lambda db: []
    )
    opened = open_position(
        db_session,
        symbol="ZZZ",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )
    assert opened is not None

    summary = run_daily_cycle(db_session)

    assert summary["status"] == "skipped"
    assert summary["price_errors"] == ["ZZZ"]


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
