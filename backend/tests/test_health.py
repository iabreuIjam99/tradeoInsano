import app.api.health as health


def test_health_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_health_degraded_when_db_fails(client, monkeypatch):
    def broken_session():
        raise RuntimeError("db down")

    monkeypatch.setattr(health, "SessionLocal", broken_session)

    r = client.get("/api/health")

    assert r.status_code == 503
    assert r.json() == {"status": "degraded"}
