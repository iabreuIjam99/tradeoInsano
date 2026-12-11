import json
from types import SimpleNamespace

import httpx
import pytest

from app.core.crypto import decrypt
from app.models.app_setting import AppSetting
from app.services.secrets_store import SecretsStore


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _configure_llm(client, auth: dict, api_key: str = "sk-test-key") -> None:
    client.put(
        "/api/settings/llm",
        headers=auth,
        json={
            "provider": "ollama",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b",
            "api_key": api_key,
        },
    )


def _install_fake_client(
    monkeypatch, *, status_code: int = 200, exc=None, json_data=None
) -> dict:
    captured: dict = {}

    class FakeClient:
        def __init__(self, timeout=None):
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            captured["url"] = url
            captured["headers"] = headers
            if exc is not None:
                raise exc
            return SimpleNamespace(
                status_code=status_code, json=lambda: json_data
            )

    monkeypatch.setattr(httpx, "Client", FakeClient)
    return captured


def test_secret_encrypted_at_rest(client, db_session):
    auth = _auth(client)
    _configure_llm(client, auth, api_key="sk-super-secreta-1234")

    row = db_session.get(AppSetting, "llm.api_key")
    assert row is not None
    assert "sk-super-secreta-1234" not in row.value_enc
    assert row.value_enc.startswith("gAAAAA")
    assert decrypt(row.value_enc) == "sk-super-secreta-1234"

    body = client.get("/api/settings/llm", headers=auth).json()
    assert body["api_key_masked"].endswith("1234")
    assert "sk-super-secreta" not in str(body)


def test_settings_require_auth(client):
    assert client.get("/api/settings/llm").status_code == 401
    assert client.get("/api/settings/telegram").status_code == 401
    resp = client.put("/api/settings/llm", json={"provider": "ollama"})
    assert resp.status_code == 401
    assert client.put("/api/settings/telegram", json={}).status_code == 401
    assert client.get("/api/audit").status_code == 401


def test_telegram_masked(client):
    auth = _auth(client)
    client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "123456:ABCdef", "chat_id": "42"},
    )
    body = client.get("/api/settings/telegram", headers=auth).json()
    assert body["chat_id"] == "42"
    assert body["token_masked"] == "••••Cdef"
    assert "ABCdef" not in str(body)


def test_short_secret_masked_fully(client):
    auth = _auth(client)
    _configure_llm(client, auth, api_key="abc")
    body = client.get("/api/settings/llm", headers=auth).json()
    assert body["api_key_masked"] == "••••"


def test_llm_test_endpoint_mockeado(client, monkeypatch):
    auth = _auth(client)
    _configure_llm(client, auth, api_key="sk-test-key")
    captured = _install_fake_client(monkeypatch, status_code=200)

    result = client.post("/api/settings/llm/test", headers=auth)

    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is True
    assert "detail" in body
    assert captured["url"].endswith("/models")
    assert captured["headers"]["Authorization"] == "Bearer sk-test-key"
    assert captured["timeout"] == 5.0


def test_llm_test_endpoint_mockeado_error(client, monkeypatch):
    auth = _auth(client)
    _configure_llm(client, auth)
    _install_fake_client(monkeypatch, status_code=404)

    result = client.post("/api/settings/llm/test", headers=auth)

    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is False
    assert body["detail"] == "HTTP 404"


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (httpx.TimeoutException("timeout"), "TimeoutException"),
        (httpx.ConnectError("connect"), "ConnectError"),
    ],
)
def test_llm_test_http_errors_are_soft(client, monkeypatch, exc, expected):
    auth = _auth(client)
    _configure_llm(client, auth)
    _install_fake_client(monkeypatch, exc=exc)

    result = client.post("/api/settings/llm/test", headers=auth)

    assert result.status_code == 200
    assert result.json() == {"ok": False, "detail": expected}


def test_llm_test_without_config_returns_ok_false(client):
    auth = _auth(client)

    result = client.post("/api/settings/llm/test", headers=auth)

    assert result.status_code == 200
    assert result.json() == {"ok": False, "detail": "LLM not configured"}


def test_validacion_provider_base_url_chat_id(client):
    auth = _auth(client)

    for provider in ("invalid_provider", "anthropic"):
        resp = client.put(
            "/api/settings/llm",
            headers=auth,
            json={"provider": provider, "base_url": "http://x/v1"},
        )
        assert resp.status_code == 422

    resp = client.put(
        "/api/settings/llm",
        headers=auth,
        json={"provider": "ollama", "base_url": "ftp://invalid.example.com"},
    )
    assert resp.status_code == 422

    resp = client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": "not-numeric"},
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("chat_id", [42, -1001234567890])
def test_chat_id_accepts_ints_and_negatives(client, chat_id):
    auth = _auth(client)

    resp = client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": chat_id},
    )

    assert resp.status_code == 200
    assert resp.json()["chat_id"] == str(chat_id)
    body = client.get("/api/settings/telegram", headers=auth).json()
    assert body["chat_id"] == str(chat_id)


def test_partial_put_keeps_llm_secret(client):
    auth = _auth(client)
    _configure_llm(client, auth, api_key="sk-super-secreta-1234")

    resp = client.put(
        "/api/settings/llm", headers=auth, json={"model": "otro-modelo"}
    )
    assert resp.status_code == 200

    # Also an explicit empty value must not erase the stored secret.
    client.put("/api/settings/llm", headers=auth, json={"api_key": ""})

    body = client.get("/api/settings/llm", headers=auth).json()
    assert body["model"] == "otro-modelo"
    assert body["configured"] is True
    assert body["api_key_masked"] == "••••1234"


def test_partial_put_keeps_telegram_token(client):
    auth = _auth(client)
    client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": "42"},
    )

    resp = client.put(
        "/api/settings/telegram", headers=auth, json={"chat_id": "43"}
    )
    assert resp.status_code == 200

    body = client.get("/api/settings/telegram", headers=auth).json()
    assert body["chat_id"] == "43"
    assert body["configured"] is True
    assert "ABCdef" not in str(body)


def test_corrupt_ciphertext_does_not_500(client, db_session):
    auth = _auth(client)
    db_session.add(AppSetting(key="llm.api_key", value_enc="not-a-fernet-token"))
    db_session.commit()

    resp = client.get("/api/settings/llm", headers=auth)

    assert resp.status_code == 200
    assert resp.json()["configured"] is False


def test_secrets_store_delete(client, db_session):
    store = SecretsStore(db_session)
    store.set("some.key", "some-value")
    assert store.get("some.key") == "some-value"

    store.delete("some.key")

    assert store.get("some.key") is None


def test_auditoria_sin_secretos(client):
    auth = _auth(client)
    _configure_llm(client, auth, api_key="sk-super-secreta-1234")
    client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": 42},
    )

    audit_resp = client.get("/api/audit?limit=50", headers=auth)
    assert audit_resp.status_code == 200
    audit_body = audit_resp.json()
    assert len(audit_body) > 0

    assert "sk-super-secreta" not in json.dumps(audit_body)
    assert "ABCdef" not in json.dumps(audit_body)

    # created_at is serialized with an explicit UTC offset, like last_cycle_at.
    assert all(
        event["created_at"] is None or event["created_at"].endswith("+00:00")
        for event in audit_body
    )

    llm = next(a for a in audit_body if a["action"] == "settings.llm.updated")
    assert llm["detail"] == {
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    }

    telegram = next(
        a for a in audit_body if a["action"] == "settings.telegram.updated"
    )
    assert telegram["detail"] == {"chat_id": "42", "token_present": True}


@pytest.mark.parametrize(
    "base_url",
    [
        "http://foo:bar:99999",
        "http://[::1",
        "http://user:pass@host",
    ],
)
def test_put_llm_rejects_malformed_base_url(client, base_url):
    auth = _auth(client)

    resp = client.put(
        "/api/settings/llm",
        headers=auth,
        json={"provider": "openai", "base_url": base_url},
    )

    assert resp.status_code == 422


@pytest.mark.parametrize(
    "base_url",
    [
        "http://foo:bar:99999",
        "http://[::1",
        "http://user:pass@host",
    ],
)
def test_llm_test_with_malformed_url_never_500(client, base_url):
    auth = _auth(client)

    resp = client.post(
        "/api/settings/llm/test",
        headers=auth,
        json={"provider": "openai", "base_url": base_url, "model": "m"},
    )

    assert resp.status_code == 200
    assert resp.json()["ok"] is False


def test_llm_test_uses_body_without_persisting(client, monkeypatch):
    auth = _auth(client)
    captured = _install_fake_client(monkeypatch, status_code=200)

    resp = client.post(
        "/api/settings/llm/test",
        headers=auth,
        json={
            "provider": "openai",
            "base_url": "http://form.example/v1",
            "model": "form-model",
            "api_key": "sk-from-form",
        },
    )

    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert captured["url"] == "http://form.example/v1/models"
    assert captured["headers"]["Authorization"] == "Bearer sk-from-form"

    stored = client.get("/api/settings/llm", headers=auth).json()
    assert stored["base_url"] is None
    assert stored["configured"] is False


def test_llm_test_body_error_is_soft(client, monkeypatch):
    auth = _auth(client)
    _install_fake_client(monkeypatch, status_code=503)

    resp = client.post(
        "/api/settings/llm/test",
        headers=auth,
        json={"base_url": "http://form.example/v1"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"ok": False, "detail": "HTTP 503"}


def test_empty_values_clear_non_secret_fields(client):
    auth = _auth(client)
    _configure_llm(client, auth)

    resp = client.put(
        "/api/settings/llm",
        headers=auth,
        json={"provider": "", "base_url": "", "model": ""},
    )
    assert resp.status_code == 200

    body = client.get("/api/settings/llm", headers=auth).json()
    assert body["provider"] is None
    assert body["base_url"] is None
    assert body["model"] is None
    assert body["configured"] is False


def test_clear_flags_delete_secrets(client):
    auth = _auth(client)
    client.put(
        "/api/settings/llm",
        headers=auth,
        json={
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "model": "gpt-x",
            "api_key": "sk-super-secreta-1234",
        },
    )
    client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"token": "12345:ABCdef", "chat_id": "42"},
    )

    resp = client.put(
        "/api/settings/llm", headers=auth, json={"clear_api_key": True}
    )
    assert resp.status_code == 200
    assert resp.json()["api_key_masked"] == "••••"
    assert resp.json()["configured"] is False

    resp = client.put(
        "/api/settings/telegram",
        headers=auth,
        json={"chat_id": "", "clear_token": True},
    )
    assert resp.status_code == 200
    body = client.get("/api/settings/telegram", headers=auth).json()
    assert body["chat_id"] is None
    assert body["token_masked"] == "••••"
    assert body["configured"] is False


def test_deepseek_provider_accepted(client):
    auth = _auth(client)

    resp = client.put(
        "/api/settings/llm",
        headers=auth,
        json={
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat",
            "api_key": "sk-deepseek-test",
        },
    )

    assert resp.status_code == 200
    assert resp.json()["provider"] == "deepseek"
    assert resp.json()["configured"] is True


def test_models_endpoint_openai_compatible(client, monkeypatch):
    auth = _auth(client)
    captured = _install_fake_client(
        monkeypatch,
        json_data={
            "object": "list",
            "data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}],
        },
    )

    resp = client.post(
        "/api/settings/llm/models",
        headers=auth,
        json={
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-deepseek-test",
        },
    )

    body = resp.json()
    assert resp.status_code == 200
    assert body["ok"] is True
    assert body["models"] == ["deepseek-chat", "deepseek-reasoner"]
    assert captured["url"] == "https://api.deepseek.com/v1/models"
    assert captured["headers"]["Authorization"] == "Bearer sk-deepseek-test"
    assert captured["timeout"] == 10.0


def test_models_endpoint_ollama(client, monkeypatch):
    auth = _auth(client)
    _install_fake_client(
        monkeypatch,
        json_data={"models": [{"name": "qwen2.5:7b"}, {"name": "llama3.1:8b"}]},
    )

    resp = client.post(
        "/api/settings/llm/models",
        headers=auth,
        json={"base_url": "http://127.0.0.1:11434/v1"},
    )

    assert resp.json()["models"] == ["llama3.1:8b", "qwen2.5:7b"]


def test_models_endpoint_invalid_url_is_soft(client):
    auth = _auth(client)

    resp = client.post(
        "/api/settings/llm/models",
        headers=auth,
        json={"base_url": "ftp://bad"},
    )

    body = resp.json()
    assert resp.status_code == 200
    assert body["ok"] is False
    assert body["models"] == []


def test_models_endpoint_unreachable_is_soft(client, monkeypatch):
    auth = _auth(client)
    _install_fake_client(monkeypatch, exc=httpx.ConnectError("boom"))

    resp = client.post(
        "/api/settings/llm/models",
        headers=auth,
        json={"base_url": "http://127.0.0.1:59999/v1"},
    )

    body = resp.json()
    assert resp.status_code == 200
    assert body["ok"] is False
    assert body["models"] == []


def test_models_endpoint_requires_auth(client):
    assert client.post("/api/settings/llm/models", json={}).status_code == 401
