"""Tests for the Telegram notifier."""

from __future__ import annotations

import logging

import httpx
import pytest

from app.alerts.telegram import TelegramError, TelegramNotifier
from app.services.secrets_store import SecretsStore


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: object = None,
        json_error: Exception | None = None,
    ) -> None:
        self.status_code = status_code
        self.payload = payload if payload is not None else {"ok": True}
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

    def post(self, url, json=None, timeout=None):
        self.calls.append(
            {"url": url, "json": json, "timeout": timeout}
        )
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def close(self) -> None:
        self.closed = True


def test_telegram_send_success():
    fake = FakeClient(FakeResponse(200))
    notifier = TelegramNotifier(
        "secret-token", "12345", client=fake
    )

    notifier.send("hola")

    assert notifier.timeout == 10.0
    call = fake.calls[0]
    assert call["url"] == (
        "https://api.telegram.org/botsecret-token/sendMessage"
    )
    assert call["json"] == {"chat_id": "12345", "text": "hola"}
    assert call["timeout"] == 10.0


def test_telegram_http_failure_does_not_leak_token():
    fake = FakeClient(FakeResponse(500))
    notifier = TelegramNotifier(
        "secret-token", "12345", client=fake
    )

    with pytest.raises(TelegramError) as exc:
        notifier.send("hola")

    assert "Telegram HTTP 500" in str(exc.value)
    assert "secret-token" not in str(exc.value)


def test_telegram_network_failure_does_not_leak_token():
    fake = FakeClient(httpx.ConnectError("boom"))
    notifier = TelegramNotifier(
        "secret-token", "12345", client=fake
    )

    with pytest.raises(TelegramError) as exc:
        notifier.send("hola")

    assert "Telegram request failed" in str(exc.value)
    assert "secret-token" not in str(exc.value)


def test_telegram_ok_false_raises_without_body():
    fake = FakeClient(
        FakeResponse(200, {"ok": False, "description": "secret-token"})
    )
    notifier = TelegramNotifier(
        "secret-token", "12345", client=fake
    )

    with pytest.raises(TelegramError) as exc:
        notifier.send("hola")

    assert "Telegram request failed" in str(exc.value)
    assert "secret-token" not in str(exc.value)
    assert "description" not in str(exc.value)


def test_telegram_invalid_json_raises_without_token():
    fake = FakeClient(FakeResponse(json_error=ValueError("bad")))
    notifier = TelegramNotifier(
        "secret-token", "12345", client=fake
    )

    with pytest.raises(TelegramError) as exc:
        notifier.send("hola")

    assert "Telegram request failed" in str(exc.value)
    assert "secret-token" not in str(exc.value)


def test_telegram_custom_timeout_is_sent_with_request():
    fake = FakeClient(FakeResponse(200))
    notifier = TelegramNotifier(
        "token", "42", timeout=2.5, client=fake
    )

    notifier.send("hola")

    assert fake.calls[0]["timeout"] == 2.5


def test_telegram_from_settings_none_without_config(db_session):
    assert TelegramNotifier.from_settings(db_session) is None


def test_telegram_from_settings_requires_token_and_chat(db_session):
    store = SecretsStore(db_session)
    store.set("telegram.token", "token")
    assert TelegramNotifier.from_settings(db_session) is None

    store.set("telegram.chat_id", "42")
    notifier = TelegramNotifier.from_settings(db_session)
    assert notifier is not None
    assert notifier.token == "token"
    assert notifier.chat_id == "42"


def test_httpx_info_logs_do_not_expose_token(caplog):
    caplog.set_level(logging.INFO)
    logging.getLogger("httpx").info(
        "POST https://api.telegram.org/botsecret-token/sendMessage"
    )

    assert "secret-token" not in caplog.text


def test_telegram_close_only_owned_client(monkeypatch):
    created = []

    class FakeHttpxClient:
        def __init__(self, timeout=None):
            self.timeout = timeout
            self.closed = False
            created.append(self)

        def close(self):
            self.closed = True

    monkeypatch.setattr("app.alerts.telegram.httpx.Client", FakeHttpxClient)

    owned = TelegramNotifier("token", "42")
    owned.close()
    assert created[0].closed is True

    injected = FakeClient(FakeResponse(200))
    external = TelegramNotifier("token", "42", client=injected)
    external.close()
    assert injected.closed is False
