"""Dashboard summary endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.audit import AuditEvent
from app.models.user import User
from app.services.scheduler import DAILY_CYCLE_JOB_ID, run_daily_cycle
from app.services.secrets_store import SecretsStore

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
scheduler_router = APIRouter(prefix="/scheduler", tags=["scheduler"])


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


@router.get("/summary", response_model=dict)
def get_summary(
    request: Request,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = SecretsStore(db)

    provider = store.get("llm.provider")
    base_url = store.get("llm.base_url")
    model = store.get("llm.model")
    api_key = store.get("llm.api_key")
    telegram_token = store.get("telegram.token")
    telegram_chat_id = store.get("telegram.chat_id")

    last_cycle = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.stub")
        .order_by(AuditEvent.id.desc())
        .first()
    )

    next_run_at: str | None = None
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None and scheduler.running:
        job = scheduler.get_job(DAILY_CYCLE_JOB_ID)
        if job is not None and job.next_run_time is not None:
            next_run_at = job.next_run_time.isoformat()

    return {
        "api": "ok",
        "llm_configured": _llm_configured(provider, base_url, model, api_key),
        "telegram_configured": bool(telegram_token and telegram_chat_id),
        "watchlist_count": 0,
        "last_cycle_at": (
            last_cycle.created_at.isoformat()
            if last_cycle is not None and last_cycle.created_at is not None
            else None
        ),
        "alerts_today": 0,
        "next_run_at": next_run_at,
    }


@scheduler_router.post("/run-now", response_model=dict)
def run_now(
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return run_daily_cycle(db)
