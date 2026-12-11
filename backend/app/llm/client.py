"""OpenAI-compatible chat client with sanitized error messages."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.services.secrets_store import SecretsStore
from app.services.settings_status import llm_configured


class LLMError(Exception):
    """Base error for LLM transport, HTTP and response failures."""


class LLMNotConfigured(LLMError):
    """Raised when the stored LLM settings are incomplete."""


@dataclass
class LLMResult:
    content: str
    model: str
    usage: dict


def _valid_base_url(value: str) -> bool:
    try:
        url = httpx.URL(value)
    except (httpx.InvalidURL, ValueError):
        return False
    return url.scheme in ("http", "https") and bool(url.host)


class LLMClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
        client=None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self._owns_client = client is None
        self._client = (
            client
            if client is not None
            else httpx.Client(timeout=timeout)
        )

    def close(self) -> None:
        """Close the internally created client; injected clients are owned by
        the caller and are left open."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> LLMClient:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self.close()
        return False

    @classmethod
    def from_settings(cls, db) -> LLMClient:
        """Build a client from stored settings.

        Callers should use it as a context manager:
        ``with LLMClient.from_settings(db) as llm: ...`` so the internal
        ``httpx.Client`` is closed.
        """
        store = SecretsStore(db)
        provider = store.get("llm.provider")
        base_url = store.get("llm.base_url")
        model = store.get("llm.model")
        api_key = store.get("llm.api_key")
        if not llm_configured(provider, base_url, model, api_key):
            raise LLMNotConfigured("LLM is not configured")
        if not _valid_base_url(base_url or ""):
            raise LLMNotConfigured("LLM is not configured")
        return cls(
            base_url=base_url or "",
            api_key=api_key or "",
            model=model or "",
        )

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 800,
        temperature: float = 0.2,
    ) -> LLMResult:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            response = self._client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise LLMError("LLM timeout") from exc
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            raise LLMError("LLM network") from exc

        if response.status_code != 200:
            if response.status_code in (401, 403):
                raise LLMError("LLM auth")
            # Never include the provider body; the status alone is enough.
            raise LLMError("LLM model response")

        try:
            data = response.json()
        except (TypeError, ValueError) as exc:
            raise LLMError("LLM model response") from exc
        if not isinstance(data, dict):
            raise LLMError("LLM model response")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("LLM model response")
        first = choices[0]
        if not isinstance(first, dict):
            raise LLMError("LLM model response")
        message = first.get("message")
        if not isinstance(message, dict):
            raise LLMError("LLM model response")
        content = message.get("content")
        if not isinstance(content, str) or not content:
            raise LLMError("LLM model response")

        usage = data.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        model = data.get("model")
        if not isinstance(model, str) or not model:
            model = self.model
        return LLMResult(content=content, model=model, usage=usage)
