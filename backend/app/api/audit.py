from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.audit import AuditEvent
from app.models.user import User

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("", response_model=list)
def get_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    items = db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit).all()
    
    result = []
    for item in items:
        result.append({
            "id": item.id,
            "actor": item.actor,
            "action": item.action,
            "detail": item.detail_json,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        })
    return result