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

    def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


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

    assert "LLM HTTP 401" in str(exc.value)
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

    assert "Invalid LLM response" in str(exc.value)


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

    assert "Invalid LLM response" in str(exc.value)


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

    assert "LLM request failed" in str(exc.value)
    assert "sk-secret" not in str(exc.value)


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
