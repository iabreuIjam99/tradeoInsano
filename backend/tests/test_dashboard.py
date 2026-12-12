from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.exc import (
    DBAPIError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.orm import Session

from app.services.scheduler import build_scheduler, cycle_lock
from app.services.secrets_store import SecretsStore


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_dashboard_summary(client):
    auth = _auth(client)

    response = client.get("/api/dashboard/summary", headers=auth)

    assert response.status_code == 200
    assert response.json() == {
        "api": "ok",
        "llm_configured": False,
        "telegram_configured": False,
        "watchlist_count": 0,
        "last_cycle_at": None,
        "alerts_today": 0,
        "unread_alerts": 0,
        "next_run_at": None,
    }


def test_dashboard_db_outage_returns_degraded_503(client, monkeypatch):
    auth = _auth(client)

    def boom(self, *args, **kwargs):
        raise OperationalError(
            "SELECT user", {}, RuntimeError("connection refused")
        )

    # A real outage fails inside get_current_user (db.query(User)) before the
    # handler runs; the app-level DBAPIError handler must turn it into a 503.
    monkeypatch.setattr(Session, "query", boom)

    response = client.get("/api/dashboard/summary", headers=auth)

    assert response.status_code == 503
    assert response.json() == {
        "api": "degraded",
        "db": "error",
        "detail": "La base de datos no respondió.",
    }


def test_db_handler_covers_only_connection_errors(client):
    handlers = client.app.exception_handlers

    assert handlers[OperationalError] is handlers[InterfaceError]
    assert IntegrityError not in handlers
    assert DBAPIError not in handlers


def test_integrity_error_is_not_converted_to_503(client):
    def probe():
        raise IntegrityError("INSERT INTO x", {}, RuntimeError("duplicate"))

    client.app.add_api_route("/api/_db_integrity_probe", probe, methods=["GET"])

    # Not registered: the error propagates instead of becoming a fake outage.
    with pytest.raises(IntegrityError):
        client.get("/api/_db_integrity_probe")


def test_run_now(client):
    auth = _auth(client)

    response = client.post("/api/scheduler/run-now", headers=auth)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "skipped"
    assert body["reason"] == "llm_not_configured"
    datetime.fromisoformat(body["ran_at"])

    events = client.get("/api/audit", headers=auth).json()
    skipped = [e for e in events if e["action"] == "cycle.skipped"]
    assert len(skipped) == 1
    assert skipped[0]["actor"] == "owner"
    assert skipped[0]["detail"]["ran_at"] == body["ran_at"]
    assert skipped[0]["detail"]["trigger"] == "manual"

    summary = client.get("/api/dashboard/summary", headers=auth).json()
    assert summary["last_cycle_at"] is not None


def test_last_cycle_at_is_utc_aware(client):
    auth = _auth(client)
    run = client.post("/api/scheduler/run-now", headers=auth).json()

    summary = client.get("/api/dashboard/summary", headers=auth).json()
    last_cycle = datetime.fromisoformat(summary["last_cycle_at"])

    assert last_cycle.tzinfo is not None
    assert last_cycle == datetime.fromisoformat(run["ran_at"])


def test_dashboard_summary_configured(client):
    auth = _auth(client)
    client.put(
        "/api/settings/llm",
        headers=auth,
        json={
            "provider": "ollama",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b",
        },
    )
    client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": 42},
    )

    summary = client.get("/api/dashboard/summary", headers=auth).json()

    assert summary["llm_configured"] is True
    assert summary["telegram_configured"] is True


def test_run_now_does_not_move_next_run(client):
    auth = _auth(client)
    next_run = datetime(2026, 12, 11, 22, 15, tzinfo=UTC)

    class FakeScheduler:
        running = True

        def get_job(self, job_id):
            assert job_id == "daily_cycle"
            return SimpleNamespace(next_run_time=next_run)

    client.app.state.scheduler = FakeScheduler()

    before = client.get("/api/dashboard/summary", headers=auth).json()
    client.post("/api/scheduler/run-now", headers=auth)
    after = client.get("/api/dashboard/summary", headers=auth).json()

    assert before["next_run_at"] == next_run.isoformat()
    assert after["next_run_at"] == next_run.isoformat()


def test_run_now_busy_returns_409(client):
    auth = _auth(client)
    assert cycle_lock.acquire(blocking=False)
    try:
        response = client.post("/api/scheduler/run-now", headers=auth)
    finally:
        cycle_lock.release()

    assert response.status_code == 409


def test_summary_survives_partial_schema(client, monkeypatch):
    auth = _auth(client)

    def boom(self, key):
        raise SQLAlchemyError("partial schema")

    monkeypatch.setattr(SecretsStore, "get", boom)

    response = client.get("/api/dashboard/summary", headers=auth)

    assert response.status_code == 200
    assert response.json() == {
        "api": "ok",
        "llm_configured": False,
        "telegram_configured": False,
        "watchlist_count": 0,
        "last_cycle_at": None,
        "alerts_today": 0,
        "unread_alerts": 0,
        "next_run_at": None,
    }


def test_summary_requires_auth(client):
    assert client.get("/api/dashboard/summary").status_code == 401
    assert client.post("/api/scheduler/run-now").status_code == 401


def test_scheduler_cron_registration():
    scheduler = build_scheduler()

    job = scheduler.get_job("daily_cycle")

    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    fields = {field.name: str(field) for field in job.trigger.fields}
    assert fields["day_of_week"] == "mon-fri"
    assert fields["hour"] == "18"
    assert fields["minute"] == "15"
    assert str(job.trigger.timezone) == "America/Santo_Domingo"
    assert job.misfire_grace_time == 3600
    assert job.coalesce is True
