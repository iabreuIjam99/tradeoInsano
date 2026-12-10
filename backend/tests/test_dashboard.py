from datetime import datetime

from apscheduler.triggers.cron import CronTrigger

from app.services.scheduler import build_scheduler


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
        "next_run_at": None,
    }


def test_run_now(client):
    auth = _auth(client)

    response = client.post("/api/scheduler/run-now", headers=auth)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "stub"
    datetime.fromisoformat(body["ran_at"])

    events = client.get("/api/audit", headers=auth).json()
    stub_events = [e for e in events if e["action"] == "cycle.stub"]
    assert len(stub_events) == 1
    assert stub_events[0]["detail"]["ran_at"] == body["ran_at"]

    summary = client.get("/api/dashboard/summary", headers=auth).json()
    assert summary["last_cycle_at"] is not None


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
