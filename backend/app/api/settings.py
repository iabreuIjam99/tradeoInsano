import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.services.audit import record_audit
from app.services.secrets_store import SecretsStore

router = APIRouter(prefix="/settings", tags=["settings"])

_VALID_PROVIDERS = {"ollama", "openai", "anthropic"}


class LLMConfigIn(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class TelegramConfigIn(BaseModel):
    token: str | None = None
    chat_id: int | str | None = None


def _get_store(db: Session) -> SecretsStore:
    return SecretsStore(db)


def _mask(value: str | None) -> str:
    """Return a masked representation: "••••" plus the last 4 chars."""
    if value and len(value) > 4:
        return "••••" + value[-4:]
    return "••••"


def _llm_configured(
    provider: str | None,
    base_url: str | None,
    model: str | None,
    api_key: str | None,
) -> bool:
    # Ollama runs locally and does not require an API key.
    if provider == "ollama":
        return bool(provider and base_url and model)
    return bool(provider and base_url and model and api_key)


@router.get("/llm", response_model=dict)
def get_llm_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    provider = store.get("llm.provider")
    base_url = store.get("llm.base_url")
    model = store.get("llm.model")
    api_key = store.get("llm.api_key")
    return {
        "provider": provider or None,
        "base_url": base_url or None,
        "model": model or None,
        "api_key_masked": _mask(api_key),
        "configured": _llm_configured(provider, base_url, model, api_key),
    }


@router.put("/llm", response_model=dict)
def put_llm_settings(
    body: LLMConfigIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if body.provider is not None and body.provider not in _VALID_PROVIDERS:
        raise HTTPException(status_code=422, detail="Invalid provider")

    if body.base_url and not body.base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="Invalid base_url")

    store = _get_store(db)
    # Partial update: only overwrite fields that were sent. Never erase a
    # stored secret when api_key is absent or empty.
    if body.provider is not None:
        store.set("llm.provider", body.provider)
    if body.base_url is not None:
        store.set("llm.base_url", body.base_url)
    if body.model is not None:
        store.set("llm.model", body.model)
    if body.api_key:
        store.set("llm.api_key", body.api_key)

    provider = store.get("llm.provider")
    base_url = store.get("llm.base_url")
    model = store.get("llm.model")
    api_key = store.get("llm.api_key")

    record_audit(
        db,
        actor=h.username,
        action="settings.llm.updated",
        detail={"provider": provider, "base_url": base_url, "model": model},
    )

    return {
        "provider": provider or None,
        "base_url": base_url or None,
        "model": model or None,
        "api_key_masked": _mask(api_key),
        "configured": _llm_configured(provider, base_url, model, api_key),
    }


@router.get("/telegram", response_model=dict)
def get_telegram_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    chat_id = store.get("telegram.chat_id")
    token = store.get("telegram.token")
    return {
        "chat_id": chat_id or None,
        "token_masked": _mask(token),
        "configured": bool(chat_id and token),
    }


@router.put("/telegram", response_model=dict)
def put_telegram_settings(
    body: TelegramConfigIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = _get_store(db)

    chat_id_str: str | None = None
    if body.chat_id is not None:
        chat_id_str = str(body.chat_id).strip()
        if chat_id_str:
            if not re.fullmatch(r"-?\d+", chat_id_str):
                raise HTTPException(status_code=422, detail="chat_id must be numeric")
            store.set("telegram.chat_id", chat_id_str)

    # Partial update: never erase a stored token when it is absent or empty.
    if body.token:
        store.set("telegram.token", body.token)

    chat_id = store.get("telegram.chat_id")
    token = store.get("telegram.token")

    record_audit(
        db,
        actor=h.username,
        action="settings.telegram.updated",
        detail={"chat_id": chat_id, "token_present": bool(token)},
    )

    return {
        "chat_id": chat_id or None,
        "token_masked": _mask(token),
        "configured": bool(chat_id and token),
    }


@router.post("/llm/test", response_model=dict)
def test_llm_connection(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    base_url = store.get("llm.base_url") or ""
    api_key = store.get("llm.api_key") or ""

    if not base_url:
        return {"ok": False, "detail": "LLM not configured"}

    headers: dict = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{base_url}/models", headers=headers)
    except httpx.HTTPError as exc:
        # Do not leak URLs with credentials or headers in the response.
        return {"ok": False, "detail": type(exc).__name__}

    if resp.status_code == 200:
        return {"ok": True, "detail": "Models retrieved successfully"}
    return {"ok": False, "detail": f"HTTP {resp.status_code}"}
