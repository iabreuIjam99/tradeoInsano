"""Tests for the F4 portfolio, signals, alerts and analysis integration."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.api.analysis import get_llm, get_notifier
from app.core.config import settings
from app.llm.client import LLMResult
from app.models.backtest import BacktestRun
from app.models.bar import Bar
from app.models.instrument import Instrument
from app.models.news import NewsItem
from app.models.notification import Notification
from app.models.signal import Signal
from app.portfolio.service import get_account, open_position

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
    "thesis": "Ruptura con volumen y soporte en la media de 50.",
    "risks": ["Stop ajustado"],
}
METRICS = {
    "total_return": 0.12,
    "sharpe": 1.1,
    "max_drawdown": 0.08,
    "n_trades": 12,
}


def auth_headers(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    token = client.post(
        "/api/auth/login", json={"password": "secreto123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed_market(db, symbol: str = "AAPL", days: int = 120) -> None:
    db.add(Instrument(symbol=symbol, name=symbol, sector="Technology"))
    start = date.today() - timedelta(days=days - 1)
    for index in range(days):
        close = 100.0
        db.add(
            Bar(
                symbol=symbol,
                date=start + timedelta(days=index),
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=1_000_000 + index,
            )
        )
    for index in range(3):
        db.add(
            NewsItem(
                symbol=symbol,
                title=f"News {index}",
                publisher="Wire",
                link=f"https://example.com/{symbol}/{index}",
                published_at=datetime.now(UTC) - timedelta(days=index),
            )
        )
    db.commit()


def add_backtest(db, symbol: str = "AAPL") -> BacktestRun:
    blob = {
        "metrics": METRICS,
        "is_metrics": METRICS,
        "oos_metrics": METRICS,
        "config": {},
        "n_trials": 4,
        "engine_version": "2",
    }
    row = BacktestRun(
        symbol=symbol,
        strategy="sma_cross",
        params_json="{}",
        initial_cash=10_000.0,
        data_hash="b" * 64,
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
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


class FakeLLM:
    def __init__(self, synthesis: dict | None = None) -> None:
        self.responses = [TECHNICAL, NEWS, synthesis or SYNTHESIS]
        self.calls = 0

    def chat(self, messages):
        payload = self.responses[self.calls]
        self.calls += 1
        return LLMResult(
            content=json.dumps(payload),
            model="fake-model",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )

    def close(self) -> None:
        pass


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.closed = False

    def send(self, text: str) -> None:
        self.sent.append(text)

    def close(self) -> None:
        self.closed = True


def test_requires_auth(client):
    assert client.get("/api/portfolio").status_code == 401
    assert (
        client.post(
            "/api/portfolio/reset", json={"initial_cash": 5000}
        ).status_code
        == 401
    )
    assert client.get("/api/signals").status_code == 401
    assert client.get("/api/alerts").status_code == 401
    assert client.post("/api/alerts/1/read").status_code == 401
    assert client.post("/api/alerts/read-all").status_code == 401
    assert client.get("/api/alerts/settings").status_code == 401
    assert (
        client.put(
            "/api/alerts/settings",
            json={"enabled": True, "max_per_day": 3, "cooldown_days": 3},
        ).status_code
        == 401
    )


def test_portfolio_empty_reset_and_snapshot(client, db):
    headers = auth_headers(client)

    empty = client.get("/api/portfolio", headers=headers)
    assert empty.status_code == 200
    body = empty.json()
    assert body["simulated"] is True
    assert body["account"] == {"initial_cash": 10_000.0, "cash": 10_000.0}
    assert body["equity"] == 10_000.0
    assert body["positions"] == []

    reset = client.post(
        "/api/portfolio/reset",
        headers=headers,
        json={"initial_cash": 5_000},
    )
    assert reset.status_code == 200
    assert reset.json()["account"] == {
        "initial_cash": 5_000.0,
        "cash": 5_000.0,
    }
    assert client.post(
        "/api/portfolio/reset",
        headers=headers,
        json={"initial_cash": 0},
    ).status_code == 422
    assert client.post(
        "/api/portfolio/reset",
        headers=headers,
        json={"initial_cash": True},
    ).status_code == 422

    audits = client.get("/api/audit", headers=headers).json()
    reset_event = next(
        item for item in audits if item["action"] == "portfolio.reset"
    )
    assert reset_event["detail"] == {"initial_cash": 5_000.0}

    open_position(
        db,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
        entry_date=date(2025, 1, 2),
    )
    db.add(
        Bar(
            symbol="AAPL",
            date=date(2025, 1, 3),
            open=110.0,
            high=111.0,
            low=109.0,
            close=110.0,
            volume=1_000,
        )
    )
    db.commit()

    with_position = client.get("/api/portfolio", headers=headers).json()
    account = get_account(db)
    position = with_position["positions"][0]
    assert with_position["account"]["cash"] == account.cash
    assert position["symbol"] == "AAPL"
    assert position["current_price"] == 110.0
    assert position["price_available"] is True
    assert position["price_as_of"] == "2025-01-03"
    assert position["stale"] is True
    assert position["unrealized_pnl"] == 50.0
    assert position["status"] == "open"
    assert with_position["unrealized_pnl"] == 50.0


def test_portfolio_missing_price_exposes_null_current_price(client, db):
    headers = auth_headers(client)
    client.post(
        "/api/portfolio/reset",
        headers=headers,
        json={"initial_cash": 5_000},
    )
    open_position(
        db,
        symbol="AAPL",
        entry=100.0,
        stop=90.0,
        target=120.0,
        thesis_id=1,
    )

    body = client.get("/api/portfolio", headers=headers).json()

    position = body["positions"][0]
    assert position["current_price"] is None
    assert position["price_available"] is False
    assert position["price_as_of"] is None
    assert position["stale"] is True
    assert position["market_value"] == 500.0
    assert body["equity"] == 5_000.0


def test_signals_list(client, db):
    headers = auth_headers(client)
    for symbol in ("AAPL", "MSFT"):
        db.add(
            Signal(
                thesis_id=1,
                symbol=symbol,
                action="buy",
                entry=100.0,
                stop=90.0,
                target=120.0,
                confidence=0.7,
                size_qty=10.0,
                risk_dollars=100.0,
                dedupe_key=f"{symbol}:buy:2025-01-02",
                status="created",
            )
        )
    db.commit()

    response = client.get("/api/signals", headers=headers)

    assert response.status_code == 200
    signals = response.json()["signals"]
    assert len(signals) == 2
    assert signals[0]["id"] > signals[1]["id"]
    assert set(signals[0]) >= {
        "id",
        "thesis_id",
        "symbol",
        "action",
        "entry",
        "stop",
        "target",
        "confidence",
        "size_qty",
        "risk_dollars",
        "dedupe_key",
        "status",
        "created_at",
    }


def test_alerts_list_read_and_settings(client, db):
    headers = auth_headers(client)
    now = datetime.now(UTC)
    first = Notification(
        signal_id=1,
        channel="inapp",
        title="one",
        body="a",
        priority="high",
        dedupe_key="inapp:one",
        status="sent",
        created_at=now,
    )
    second = Notification(
        signal_id=2,
        channel="telegram",
        title="two",
        body="b",
        priority="high",
        dedupe_key="telegram:two",
        status="sent",
        created_at=now,
    )
    db.add_all([first, second])
    db.commit()
    db.refresh(first)
    db.refresh(second)

    listing = client.get("/api/alerts", headers=headers)
    assert listing.status_code == 200
    notifications = listing.json()["notifications"]
    assert len(notifications) == 2
    assert notifications[0]["id"] == second.id

    assert client.post(
        f"/api/alerts/{first.id}/read", headers=headers
    ).json() == {"ok": True}
    assert client.post(
        "/api/alerts/999/read", headers=headers
    ).status_code == 404

    read_all = client.post("/api/alerts/read-all", headers=headers)
    assert read_all.json() == {"updated": 1}

    settings = client.get("/api/alerts/settings", headers=headers)
    assert settings.status_code == 200
    assert settings.json()["analysis_enabled"] is True
    assert settings.json()["signals_enabled"] is True
    updated = client.put(
        "/api/alerts/settings",
        headers=headers,
        json={
            "enabled": False,
            "max_per_day": 1,
            "cooldown_days": 7,
            "analysis_enabled": False,
            "signals_enabled": False,
        },
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "enabled": False,
        "max_per_day": 1,
        "cooldown_days": 7,
        "analysis_enabled": False,
        "signals_enabled": False,
    }
    assert client.put(
        "/api/alerts/settings",
        headers=headers,
        json={"max_per_day": -1},
    ).status_code == 422
    assert client.put(
        "/api/alerts/settings",
        headers=headers,
        json={},
    ).status_code == 422
    assert client.put(
        "/api/alerts/settings",
        headers=headers,
        json={"typo": 1},
    ).status_code == 422


def test_dashboard_alert_counts(client, db):
    headers = auth_headers(client)
    tz = ZoneInfo(settings.app_tz)
    local_today = datetime.now(tz).date()

    def local_utc(day_offset: int, hour: int, minute: int = 0):
        local = datetime.combine(
            local_today + timedelta(days=day_offset),
            time(hour, minute),
            tzinfo=tz,
        )
        return local.astimezone(UTC).replace(tzinfo=None)

    db.add_all(
        [
            Notification(
                signal_id=1,
                channel="telegram",
                title="yesterday",
                body="a",
                dedupe_key="telegram:yesterday",
                created_at=local_utc(-1, 23, 59),
            ),
            Notification(
                signal_id=2,
                channel="inapp",
                title="today-unread",
                body="b",
                dedupe_key="inapp:today",
                read_at=None,
                created_at=local_utc(0, 12),
            ),
            Notification(
                signal_id=3,
                channel="inapp",
                title="today-read",
                body="c",
                dedupe_key="inapp:today-read",
                read_at=local_utc(0, 13),
                created_at=local_utc(0, 13),
            ),
            Notification(
                signal_id=4,
                channel="telegram",
                title="tomorrow",
                body="d",
                dedupe_key="telegram:tomorrow",
                created_at=local_utc(1, 0, 1),
            ),
        ]
    )
    db.commit()

    summary = client.get("/api/dashboard/summary", headers=headers).json()

    assert summary["alerts_today"] == 2
    assert summary["unread_alerts"] == 1


def test_analysis_processes_signal_and_notifications(client, db):
    headers = auth_headers(client)
    seed_market(db)
    backtest = add_backtest(db)
    fake = FakeLLM()
    notifier = FakeNotifier()
    client.app.dependency_overrides[get_llm] = lambda: fake
    client.app.dependency_overrides[get_notifier] = lambda: notifier

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": backtest.id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] == "approved"
    assert body["signal"] is not None
    assert body["position"] is not None
    channels = {
        item["channel"]: item for item in body["notifications"]
    }
    assert channels["inapp"]["status"] == "sent"
    assert channels["telegram"]["status"] == "sent"
    assert len(notifier.sent) == 1

    audit = client.get("/api/audit", headers=headers).json()
    run = next(item for item in audit if item["action"] == "analysis.run")
    assert run["detail"]["signal_id"] == body["signal"]["id"]


def test_analysis_without_notifier_only_inapp(client, db):
    headers = auth_headers(client)
    seed_market(db)
    backtest = add_backtest(db)
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm] = lambda: fake
    client.app.dependency_overrides[get_notifier] = lambda: None

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": backtest.id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["signal"] is not None
    assert body["position"] is not None
    assert len(body["notifications"]) == 1
    assert body["notifications"][0]["channel"] == "inapp"
    assert body["notifications"][0]["status"] == "sent"
    assert not any(
        item["channel"] == "telegram"
        for item in body["notifications"]
    )
    assert db.query(Notification).count() == 1


def test_get_notifier_closes_in_finally(db, monkeypatch):
    fake = FakeNotifier()
    monkeypatch.setattr(
        "app.api.analysis.TelegramNotifier.from_settings",
        lambda db: fake,
    )

    generator = get_notifier(db)
    assert next(generator) is fake
    with pytest.raises(StopIteration):
        next(generator)
    assert fake.closed is True


def test_analysis_not_approved_has_no_signal(client, db):
    headers = auth_headers(client)
    seed_market(db)
    backtest = add_backtest(db)
    fake = FakeLLM(
        synthesis=dict(
            SYNTHESIS, action="hold", entry=0.0, stop=0.0, target=0.0
        )
    )
    client.app.dependency_overrides[get_llm] = lambda: fake
    client.app.dependency_overrides[get_notifier] = lambda: None

    response = client.post(
        "/api/analysis/run",
        headers=headers,
        json={"symbol": "AAPL", "backtest_run_id": backtest.id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["gate_status"] == "not_applicable"
    assert body["signal"] is None
    assert body["position"] is None
    assert body["notifications"] == []
