"""Tests for the OpenAI-compatible LLM client."""

from __future__ import annotations

import httpx
import pytest

from app.llm.client import LLMClient, LLMError, LLMNotConfigured
from app.services.secrets_store import SecretsStore


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: object = None,
        json_error: Exception | None = None,
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.json_error = json_error

    def json(self):
        if self.json_error is not None:
            raise self.json_error
        return self.payload


class FakeClient:
    def __init__(self, response: FakeResponse | Exception) -> None:
        self.response = response
        self.calls: list[dict] = []
        self.closed = False

    def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def close(self) -> None:
        self.closed = True


def test_chat_success():
    fake = FakeClient(
        FakeResponse(
            payload={
                "model": "deepseek-chat",
                "choices": [{"message": {"content": "hola"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            }
        )
    )
    llm = LLMClient(
        "https://api.example.com/v1/",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    result = llm.chat(
        [{"role": "user", "content": "hola"}],
        max_tokens=123,
        temperature=0.1,
    )

    assert result.content == "hola"
    assert result.model == "deepseek-chat"
    assert result.usage == {"prompt_tokens": 3, "completion_tokens": 2}
    call = fake.calls[0]
    assert call["url"] == "https://api.example.com/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer sk-secret"
    assert call["json"] == {
        "model": "deepseek-chat",
        "messages": [{"role": "user", "content": "hola"}],
        "temperature": 0.1,
        "max_tokens": 123,
    }


def test_chat_http_error_does_not_leak_key():
    fake = FakeClient(FakeResponse(status_code=401, payload={}))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-super-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert str(exc.value) == "LLM auth"
    assert "sk-super-secret" not in str(exc.value)


def test_chat_invalid_json():
    fake = FakeClient(FakeResponse(json_error=ValueError("bad json")))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert "LLM model response" in str(exc.value)


def test_chat_empty_choices():
    fake = FakeClient(FakeResponse(payload={"choices": []}))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert "LLM model response" in str(exc.value)


def test_chat_network_error():
    fake = FakeClient(httpx.ConnectError("boom"))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert str(exc.value) == "LLM network"
    assert "sk-secret" not in str(exc.value)


def test_chat_timeout_is_categorized():
    fake = FakeClient(httpx.ReadTimeout("slow"))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert str(exc.value) == "LLM timeout"
    assert "slow" not in str(exc.value)


@pytest.mark.parametrize("status", [400, 429, 500, 503])
def test_chat_provider_errors_are_sanitized(status):
    fake = FakeClient(
        FakeResponse(status_code=status, payload={"error": "secret body"})
    )
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert str(exc.value) == "LLM model response"
    assert "secret body" not in str(exc.value)


def test_not_configured(db_session):
    with pytest.raises(LLMNotConfigured):
        LLMClient.from_settings(db_session)


def test_from_settings_ok(db_session):
    store = SecretsStore(db_session)
    store.set("llm.provider", "openai")
    store.set("llm.base_url", "https://api.deepseek.com/v1")
    store.set("llm.model", "deepseek-chat")
    store.set("llm.api_key", "sk-configured")

    llm = LLMClient.from_settings(db_session)

    assert llm.base_url == "https://api.deepseek.com/v1"
    assert llm.model == "deepseek-chat"
    assert llm.api_key == "sk-configured"


def test_owned_client_closes_but_injected_does_not(monkeypatch):
    created = []

    class FakeHttpxClient:
        def __init__(self, timeout=None):
            self.timeout = timeout
            self.closed = False
            created.append(self)

        def close(self):
            self.closed = True

    monkeypatch.setattr("app.llm.client.httpx.Client", FakeHttpxClient)

    owned = LLMClient("https://api.example.com/v1", "k", "m")
    assert created[0].timeout == 60.0
    with owned as entered:
        assert entered is owned
    assert created[0].closed is True

    injected = FakeClient(FakeResponse(payload={}))
    external = LLMClient(
        "https://api.example.com/v1", "k", "m", client=injected
    )
    external.close()
    assert injected.closed is False


def test_custom_timeout_is_forwarded(monkeypatch):
    captured = []

    class FakeHttpxClient:
        def __init__(self, timeout=None):
            captured.append(timeout)

        def close(self):
            pass

    monkeypatch.setattr("app.llm.client.httpx.Client", FakeHttpxClient)

    llm = LLMClient(
        "https://api.example.com/v1", "k", "m", timeout=12.5
    )
    llm.close()

    assert captured == [12.5]


def test_ollama_without_key_omits_authorization(db_session):
    store = SecretsStore(db_session)
    store.set("llm.provider", "ollama")
    store.set("llm.base_url", "http://127.0.0.1:11434/v1")
    store.set("llm.model", "qwen2.5:7b")

    llm = LLMClient.from_settings(db_session)
    fake = FakeClient(
        FakeResponse(
            payload={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {},
            }
        )
    )
    llm._client.close()
    llm._client = fake
    try:
        result = llm.chat([{"role": "user", "content": "hi"}])
    finally:
        llm.close()

    assert llm.api_key == ""
    assert result.content == "ok"
    assert "Authorization" not in fake.calls[0]["headers"]


def test_openai_without_key_is_not_configured(db_session):
    store = SecretsStore(db_session)
    store.set("llm.provider", "openai")
    store.set("llm.base_url", "https://api.deepseek.com/v1")
    store.set("llm.model", "deepseek-chat")

    with pytest.raises(LLMNotConfigured):
        LLMClient.from_settings(db_session)


def test_from_settings_rejects_invalid_base_url(db_session):
    store = SecretsStore(db_session)
    store.set("llm.provider", "openai")
    store.set("llm.base_url", "not a url")
    store.set("llm.model", "deepseek-chat")
    store.set("llm.api_key", "sk-configured")

    with pytest.raises(LLMNotConfigured):
        LLMClient.from_settings(db_session)


class InvalidUrlClient:
    def post(self, url, headers=None, json=None):
        raise httpx.InvalidURL("bad url")


def test_chat_invalid_url_raises_llm_error():
    llm = LLMClient(
        "not a url",
        "sk-secret",
        "deepseek-chat",
        client=InvalidUrlClient(),
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert str(exc.value) == "LLM network"
    assert "sk-secret" not in str(exc.value)


@pytest.mark.parametrize(
    "payload",
    [
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{}]},
        {"choices": ["not-a-dict"]},
        [],
        {"choices": []},
    ],
)
def test_invalid_payloads_raise_exact_llm_error(payload):
    fake = FakeClient(FakeResponse(payload=payload))
    llm = LLMClient(
        "https://api.example.com/v1",
        "sk-secret",
        "deepseek-chat",
        client=fake,
    )

    with pytest.raises(LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])

    assert type(exc.value) is LLMError
    assert "LLM model response" in str(exc.value)

