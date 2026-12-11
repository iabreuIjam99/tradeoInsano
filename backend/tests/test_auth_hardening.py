from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.security import JWT_KEY, _get_jwt_key


def _token(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    response = client.post("/api/auth/login", json={"password": "secreto123"})
    return response.json()["access_token"]


def test_token_invalido_returns_401(client):
    response = client.get(
        "/api/auth/me", headers={"Authorization": "Bearer basura"}
    )
    assert response.status_code == 401


def test_token_expirado_returns_401(client):
    _token(client)
    expired = jwt.encode(
        {"sub": "owner", "exp": datetime.now(UTC) - timedelta(minutes=1)},
        JWT_KEY,
        algorithm="HS256",
    )
    response = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert response.status_code == 401


def test_setup_race_returns_409(client, monkeypatch):
    client.post("/api/auth/setup", json={"password": "secreto123"})

    # Simulate the race: the user exists in the DB, but the previous lookup
    # does not see it, so the conflict can only come from the commit.
    monkeypatch.setattr("sqlalchemy.orm.Query.first", lambda self: None)

    called: list[bool] = []

    def boom(self):
        called.append(True)
        raise IntegrityError("insert", {}, Exception("duplicate"))

    monkeypatch.setattr("sqlalchemy.orm.Session.commit", boom)
    r = client.post("/api/auth/setup", json={"password": "secreto123"})
    assert r.status_code == 409
    assert r.json()["detail"] == "User already exists"
    assert called == [True]


def test_token_without_sub_returns_401(client):
    _token(client)
    token = jwt.encode(
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        JWT_KEY,
        algorithm="HS256",
    )
    response = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_jwt_key_persiste(tmp_path, monkeypatch):
    monkeypatch.delenv("TRADEO_JWT_KEY", raising=False)
    monkeypatch.setattr(settings, "keys_dir", tmp_path)
    first = _get_jwt_key()
    second = _get_jwt_key()
    assert first == second
    assert (tmp_path / "jwt.key").exists()


def test_db_de_tests_aislada():
    assert Path(settings.database_url.replace("sqlite:///", "")).name == "test.db"
    assert settings.data_dir.is_absolute()


def test_sqlite_wal():
    from app.core.db import engine

    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar().lower() == "wal"
