"""Audit service for recording setting changes."""

import json
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent


def record_audit(db: Session, actor: str, action: str, detail: dict) -> None:
    """Record an audit event. Detail should NOT contain secrets."""
    row = AuditEvent(
        actor=actor,
        action=action,
        detail_json=json.dumps(detail),
        created_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()