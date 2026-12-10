import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.services.audit import record_audit
from app.services.secrets_store import SecretsStore

router = APIRouter(prefix="/settings", tags=["settings"])


def _get_store(db: Session) -> SecretsStore:
    return SecretsStore(db)


@router.get("/llm", response_model=dict)
def get_llm_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    provider = store.get("llm.provider")
    base_url = store.get("llm.base_url")
    model = store.get("llm.model")
    api_key = store.get("llm.api_key")
    configured = bool(provider and base_url and model and api_key)
    # Masked: "••••" + last 4, or "••••" if len <= 4
    if api_key and len(api_key) > 4:
        masked = "••••" + api_key[-4:]
    else:
        masked = "••••"
    return {
        "provider": provider or None,
        "base_url": base_url or None,
        "model": model or None,
        "api_key_masked": masked,
        "configured": configured,
    }


@router.put("/llm", response_model=dict)
def put_llm_settings(
    body: dict = Body(...),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    provider = body.get("provider")
    base_url = body.get("base_url")
    model = body.get("model")
    api_key = body.get("api_key")

    if provider not in {"ollama", "openai", "anthropic"}:
        raise HTTPException(status_code=422, detail="Invalid provider")

    if base_url and not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="Invalid base_url")

    store = _get_store(db)
    if api_key is not None:
        store.set("llm.api_key", str(api_key))
    else:
        store.set("llm.api_key", "")
    store.set("llm.provider", str(provider) if provider else "")
    store.set("llm.base_url", str(base_url) if base_url else "")
    store.set("llm.model", str(model) if model else "")

    # Audit: record without the secret
    detail = {
        "provider": provider,
        "base_url": base_url,
        "model": model,
    }
    record_audit(db, actor=h.username, action="settings.llm.updated", detail=detail)

    # Return masked response
    api_key_val = store.get("llm.api_key")
    if api_key_val and len(api_key_val) > 4:
        masked = "••••" + api_key_val[-4:]
    else:
        masked = "••••"
    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key_masked": masked,
        "configured": bool(api_key_val and provider and base_url and model),
    }


@router.get("/telegram", response_model=dict)
def get_telegram_settings(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    chat_id = store.get("telegram.chat_id")
    token = store.get("telegram.token")
    # Masked: "••••" + last 4, or "••••" if len <= 4
    if token and len(token) > 4:
        masked = "••••" + token[-4:]
    else:
        masked = "••••"
    configured = bool(chat_id and token)
    return {
        "chat_id": chat_id or None,
        "token_masked": masked,
        "configured": configured,
    }


@router.put("/telegram", response_model=dict)
def put_telegram_settings(
    body: dict = Body(...),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    token = body.get("token")
    chat_id = body.get("chat_id")

    if chat_id and not chat_id.isdigit():
        raise HTTPException(status_code=422, detail="chat_id must be numeric")

    store = _get_store(db)
    store.set("telegram.token", str(token) if token else "")
    store.set("telegram.chat_id", str(chat_id) if chat_id else "")

    # Audit: record without the secret
    record_audit(
        db,
        actor=h.username,
        action="settings.telegram.updated",
        detail={"chat_id": chat_id, "token_present": bool(token)},
    )

    token_val = store.get("telegram.token")
    if token_val and len(token_val) > 4:
        masked = "••••" + token_val[-4:]
    else:
        masked = "••••"
    return {
        "chat_id": chat_id or None,
        "token_masked": masked,
        "configured": bool(chat_id and token_val),
    }


@router.post("/llm/test", response_model=dict)
def test_llm_connection(
    h: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    store = _get_store(db)
    base_url = store.get("llm.base_url") or ""
    api_key = store.get("llm.api_key") or ""

    if not base_url:
        raise HTTPException(status_code=422, detail="LLM not configured")

    headers: dict = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    with httpx.Client(timeout=5.0) as client:
        resp = client.get(f"{base_url}/models", headers=headers)
    if resp.status_code == 200:
        return {"ok": True, "detail": "Models retrieved successfully"}
    else:
        return {"ok": False, "detail": f"HTTP {resp.status_code}"}