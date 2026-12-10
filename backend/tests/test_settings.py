import httpx
from sqlalchemy import text


def test_secret_encrypted_at_rest(client, db_session):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}
    client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "api_key": "sk-super-secreta-1234"})
    row = db_session.execute(text(
        "select value_enc from app_settings where key='llm.api_key'"
    )).scalar_one()
    assert "sk-super-secreta-1234" not in row
    body = client.get("/api/settings/llm", headers=auth_header).json()
    assert body["api_key_masked"].endswith("1234")
    assert "sk-super-secreta" not in str(body)


def test_settings_require_auth(client):
    assert client.get("/api/settings/llm").status_code == 401
    assert client.get("/api/settings/telegram").status_code == 401


def test_telegram_masked(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    t = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {t}"}
    put_json = {"token": "123456:ABCdef", "chat_id": "42"}
    client.put("/api/settings/telegram", headers=auth_header, json=put_json)
    body = client.get("/api/settings/telegram", headers=auth_header).json()
    assert body["chat_id"] == "42"
    assert "ABCdef" not in str(body)


def test_llm_test_endpoint_mockeado(client, monkeypatch):
    """Test POST /api/settings/llm/test with httpx mocked - no real network."""
    # First configure the LLM settings
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}
    client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "api_key": "sk-test-key"})

    # Now test the test endpoint with httpx mocked
    # Mock httpx.Client.get to return 200
    mock_resp = type(
        "MockResp",
        (),
        {
            "status_code": 200,
            "json": lambda self: {"models": [{"name": "test-model"}]},
        },
    )()

    def mock_get(self, url, headers=None, **kwargs):
        return mock_resp

    monkeypatch.setattr(httpx.Client, 'get', mock_get)

    result = client.post("/api/settings/llm/test", headers=auth_header)
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is True
    assert "detail" in body


def test_llm_test_endpoint_mockeado_error(client, monkeypatch):
    """Test POST /api/settings/llm/test with httpx mocked - error case."""
    # First configure the LLM settings
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}
    client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "api_key": "sk-test-key"})

    # Now test the test endpoint with httpx mocked to return error
    # Mock httpx.Client.get to return 404
    mock_resp = type(
        "MockResp",
        (),
        {
            "status_code": 404,
            "json": lambda self: {"error": "not found"},
        },
    )()

    def mock_get(self, url, headers=None, **kwargs):
        return mock_resp

    monkeypatch.setattr(httpx.Client, 'get', mock_get)

    result = client.post("/api/settings/llm/test", headers=auth_header)
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is False
    assert "detail" in body


def test_validacion_provider_base_url_chat_id(client):
    """Validation tests for provider, base_url, and chat_id."""
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}

    # Test invalid provider
    resp = client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "invalid_provider",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "api_key": "sk-test1234"})
    assert resp.status_code == 422

    # Test non-http base_url
    resp = client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "ollama",
        "base_url": "ftp://invalid.example.com",
        "model": "qwen2.5:7b",
        "api_key": "sk-test1234"})
    assert resp.status_code == 422

    # Test non-numeric chat_id for telegram
    resp = client.put("/api/settings/telegram", headers=auth_header, json={
        "token": "12345:ABCdef",
        "chat_id": "not-numeric"})
    assert resp.status_code == 422


def test_auditoria_sin_secretos(client, db_session):
    """Audit records should not contain secrets after PUT operations."""
    # First configure LLM and Telegram settings
    client.post("/api/auth/setup", json={"password": "secreto123"})
    login_resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = login_resp.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}

    # Put LLM settings
    client.put("/api/settings/llm", headers=auth_header, json={
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "api_key": "sk-super-secreta-1234"})

    # Put Telegram settings
    client.put("/api/settings/telegram", headers=auth_header, json={
        "token": "12345:ABCdef",
        "chat_id": "42"})

    # Check audit endpoints (with authentication)
    audit_resp = client.get("/api/audit?limit=50", headers=auth_header)
    assert audit_resp.status_code == 200
    audit_body = audit_resp.json()
    assert len(audit_body) > 0

    # Find setting-related audit entries
    setting_audits = [
        a for a in audit_body if "settings" in a.get("action", "").lower()
    ]
    assert len(setting_audits) > 0

    # Verify no secrets in audit detail
    for audit_entry in setting_audits:
        detail = audit_entry.get("detail", {})
        # Should not contain the full api_key or token
        assert "sk-super-secreta" not in str(detail)
        assert "ABCdef" not in str(detail)
        assert "api_key" not in str(detail).lower() or detail.get("api_key") is None