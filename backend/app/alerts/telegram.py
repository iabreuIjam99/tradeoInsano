"""Minimal Telegram Bot API notifier with sanitized errors."""

from __future__ import annotations

import httpx

from app.services.secrets_store import SecretsStore


class TelegramError(Exception):
    """Raised when a Telegram send fails, without exposing the token."""


class TelegramNotifier:
    def __init__(
        self,
        token: str,
        chat_id: str,
        timeout: float = 10.0,
        client=None,
    ) -> None:
        self.token = token
        self.chat_id = str(chat_id)
        self.timeout = timeout
        self._owns_client = client is None
        self._client = (
            client
            if client is not None
            else httpx.Client(timeout=timeout)
        )

    @classmethod
    def from_settings(cls, db) -> TelegramNotifier | None:
        store = SecretsStore(db)
        token = store.get("telegram.token")
        chat_id = store.get("telegram.chat_id")
        if not token or not chat_id:
            return None
        return cls(token=token, chat_id=chat_id)

    def send(self, text: str) -> None:
        url = (
            f"https://api.telegram.org/bot{self.token}/sendMessage"
        )
        payload = {"chat_id": self.chat_id, "text": text}
        try:
            response = self._client.post(url, json=payload)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            raise TelegramError("Telegram request failed") from exc
        if response.status_code != 200:
            raise TelegramError(f"Telegram HTTP {response.status_code}")

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> TelegramNotifier:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self.close()
        return False
