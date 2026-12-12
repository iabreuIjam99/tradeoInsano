import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.services.audit import record_audit
from app.services.secrets_store import SecretsStore
from app.services.settings_status import llm_configured
from app.vision.service import get_vision_settings

router = APIRouter(prefix="/settings", tags=["settings"])

_VALID_PROVIDERS = {"ollama", "openai", "deepseek"}


class LLMConfigIn(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False


class LLMTestIn(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class TelegramConfigIn(BaseModel):
    token: str | None = None
    chat_id: int | str | None = None
    clear_token: bool = False


class VisionConfigIn(BaseModel):
    enabled: bool | None = None
    provider: str | None = Field(default=None, max_length=40)
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    max_images_per_cycle: int | None = Field(
        default=None, ge=1, le=10
    )
    timeout_seconds: int | None = Field(default=None, ge=5, le=180)
    supports_images: bool | None = None
    gate_required: bool | None = None
    cache_days: int | None = Field(default=None, ge=0, le=30)


def _get_store(db: Session) -> SecretsStore:
    return SecretsStore(db)


def _mask(value: str | None) -> str:
    """Return a masked representation: "••••" plus the last 4 chars."""
    if value and len(value) > 4:
        return "••••" + value[-4:]
    return "••••"


def _validate_base_url(value: str) -> None:
    """Reject malformed URLs before they reach httpx (which would 500)."""
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid base_url") from exc

    if parts.scheme not in ("http", "https"):
        raise HTTPException(status_code=422, detail="Invalid base_url")
    if not parts.hostname:
        raise HTTPException(status_code=422, detail="Invalid base_url")
    if parts.username is not None or parts.password is not None:
        raise HTTPException(status_code=422, detail="Invalid base_url")
    try:
        _ = parts.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid base_url") from exc


def _llm_response(store: SecretsStore) -> dict:
    provider = store.get("llm.provider")
    base_url = store.get("llm.base_url")
    model = store.get("llm.model")
    api_key = store.get("llm.api_key")
    return {
        "provider": provider or None,
        "base_url": base_url or None,
        "model": model or None,
        "api_key_masked": _mask(api_key),
        "api_key_set": bool(api_key),
        "configured": llm_configured(provider, base_url, model, api_key),
    }


def _telegram_response(store: SecretsStore) -> dict:
    chat_id = store.get("telegram.chat_id")
    token = store.get("telegram.token")
    return {
        "chat_id": chat_id or None,
        "token_masked": _mask(token),
        "token_set": bool(token),
        "configured": bool(chat_id and token),
    }


def _vision_response(store: SecretsStore) -> dict:
    """Return non-secret vision settings plus a masked key indicator."""
    settings = get_vision_settings(store.db)
    api_key = settings["api_key"]
    return {
        "enabled": settings["enabled"],
        "provider": settings["provider"],
        "base_url": settings["base_url"],
        "model": settings["model"],
        "max_images_per_cycle": settings["max_images_per_cycle"],
        "timeout_seconds": settings["timeout_seconds"],
        "supports_images": settings["supports_images"],
        "gate_required": settings["gate_required"],
        "cache_days": settings["cache_days"],
        "api_key_masked": _mask(api_key),
        "api_key_set": bool(api_key),
        "configured": settings["configured"],
    }


@router.get("/llm", response_model=dict)
def get_llm_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return _llm_response(_get_store(db))


@router.put("/llm", response_model=dict)
def put_llm_settings(
    body: LLMConfigIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = _get_store(db)

    if body.provider is not None:
        provider = body.provider.strip()
        if provider and provider not in _VALID_PROVIDERS:
            raise HTTPException(status_code=422, detail="Invalid provider")
        if provider:
            store.set("llm.provider", provider)
        else:
            store.delete("llm.provider")

    if body.base_url is not None:
        base_url = body.base_url.strip()
        if base_url:
            _validate_base_url(base_url)
            store.set("llm.base_url", base_url)
        else:
            store.delete("llm.base_url")

    if body.model is not None:
        model = body.model.strip()
        if model:
            store.set("llm.model", model)
        else:
            store.delete("llm.model")

    if body.clear_api_key:
        store.delete("llm.api_key")
    elif body.api_key and body.api_key.strip():
        store.set("llm.api_key", body.api_key.strip())

    result = _llm_response(store)
    record_audit(
        db,
        actor=h.username,
        action="settings.llm.updated",
        detail={
            "provider": result["provider"],
            "base_url": result["base_url"],
            "model": result["model"],
        },
    )
    return result


@router.get("/telegram", response_model=dict)
def get_telegram_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return _telegram_response(_get_store(db))


@router.put("/telegram", response_model=dict)
def put_telegram_settings(
    body: TelegramConfigIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = _get_store(db)

    if body.chat_id is not None:
        chat_id_str = str(body.chat_id).strip()
        if chat_id_str:
            if not re.fullmatch(r"-?\d+", chat_id_str):
                raise HTTPException(status_code=422, detail="chat_id must be numeric")
            store.set("telegram.chat_id", chat_id_str)
        else:
            store.delete("telegram.chat_id")

    if body.clear_token:
        store.delete("telegram.token")
    elif body.token and body.token.strip():
        store.set("telegram.token", body.token.strip())

    result = _telegram_response(store)
    record_audit(
        db,
        actor=h.username,
        action="settings.telegram.updated",
        detail={
            "chat_id": result["chat_id"],
            "token_present": bool(store.get("telegram.token")),
        },
    )
    return result


@router.get("/vision", response_model=dict)
def get_vision_config(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return _vision_response(_get_store(db))


@router.put("/vision", response_model=dict)
def put_vision_config(
    body: VisionConfigIn,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = _get_store(db)

    if body.provider is not None:
        provider = body.provider.strip()
        if provider:
            store.set("vision.provider", provider)
        else:
            store.delete("vision.provider")

    if body.base_url is not None:
        base_url = body.base_url.strip()
        if base_url:
            _validate_base_url(base_url)
            store.set("vision.base_url", base_url)
        else:
            store.delete("vision.base_url")

    if body.model is not None:
        model = body.model.strip()
        if model:
            store.set("vision.model", model)
        else:
            store.delete("vision.model")

    if body.clear_api_key:
        store.delete("vision.api_key")
    elif body.api_key and body.api_key.strip():
        store.set("vision.api_key", body.api_key.strip())

    for name in ("enabled", "supports_images", "gate_required"):
        value = getattr(body, name)
        if value is not None:
            store.set(f"vision.{name}", "1" if value else "0")

    for name in (
        "max_images_per_cycle",
        "timeout_seconds",
        "cache_days",
    ):
        value = getattr(body, name)
        if value is not None:
            store.set(f"vision.{name}", str(value))

    result = _vision_response(store)
    record_audit(
        db,
        actor=h.username,
        action="settings.vision.updated",
        detail={
            "enabled": result["enabled"],
            "provider": result["provider"],
            "base_url": result["base_url"],
            "model": result["model"],
            "supports_images": result["supports_images"],
            "gate_required": result["gate_required"],
            "max_images_per_cycle": result["max_images_per_cycle"],
            "timeout_seconds": result["timeout_seconds"],
            "cache_days": result["cache_days"],
            "api_key_present": result["api_key_set"],
        },
    )
    return result


def _pick(body_value: str | None, stored: str | None) -> str:
    if body_value is not None:
        return body_value.strip()
    return (stored or "").strip()


@router.post("/llm/test", response_model=dict)
def test_llm_connection(
    body: LLMTestIn | None = Body(default=None),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Probe the LLM endpoint.

    An optional body lets the UI test the values currently in the form without
    persisting them. Fields missing from the body fall back to stored values.
    """
    store = _get_store(db)
    base_url = _pick(body.base_url if body else None, store.get("llm.base_url"))
    api_key = _pick(body.api_key if body else None, store.get("llm.api_key"))
    if body is not None and not api_key:
        api_key = store.get("llm.api_key") or ""

    if not base_url:
        return {"ok": False, "detail": "LLM not configured"}

    try:
        _validate_base_url(base_url)
    except HTTPException:
        return {"ok": False, "detail": "Invalid base_url"}

    headers: dict = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{base_url}/models", headers=headers)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        # Do not leak URLs with credentials or headers in the response.
        return {"ok": False, "detail": type(exc).__name__}

    if resp.status_code == 200:
        return {"ok": True, "detail": "Models retrieved successfully"}
    return {"ok": False, "detail": f"HTTP {resp.status_code}"}


def _extract_models(payload: object) -> list[str]:
    """Normalize OpenAI-compatible (`data[].id`) and Ollama (`models[].name`)."""
    items: list = []
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            items = payload["data"]
        elif isinstance(payload.get("models"), list):
            items = payload["models"]
    model_ids: list[str] = []
    for item in items:
        if isinstance(item, dict):
            value = item.get("id") or item.get("name") or item.get("model")
            if isinstance(value, str) and value:
                model_ids.append(value)
        elif isinstance(item, str) and item:
            model_ids.append(item)
    return sorted(set(model_ids))


@router.post("/llm/models", response_model=dict)
def list_llm_models(
    body: LLMTestIn | None = Body(default=None),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """List models for the form values (or the stored config if none).

    Never persists anything and never returns the API key.
    """
    store = _get_store(db)
    base_url = _pick(body.base_url if body else None, store.get("llm.base_url"))
    api_key = _pick(body.api_key if body else None, store.get("llm.api_key"))
    if body is not None and not api_key:
        api_key = store.get("llm.api_key") or ""

    if not base_url:
        return {"ok": False, "models": [], "detail": "LLM not configured"}

    try:
        _validate_base_url(base_url)
    except HTTPException:
        return {"ok": False, "models": [], "detail": "Invalid base_url"}

    headers: dict = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"{base_url}/models", headers=headers)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        return {"ok": False, "models": [], "detail": type(exc).__name__}

    if resp.status_code != 200:
        return {"ok": False, "models": [], "detail": f"HTTP {resp.status_code}"}

    try:
        payload = resp.json()
    except ValueError:
        return {"ok": False, "models": [], "detail": "Invalid JSON"}

    models = _extract_models(payload)
    return {"ok": True, "models": models, "detail": ""}
