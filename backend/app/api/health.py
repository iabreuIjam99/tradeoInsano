from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.db import SessionLocal

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - health must report, never raise
        return JSONResponse(
            status_code=503, content={"status": "degraded"}
        )
    return {"status": "ok"}
