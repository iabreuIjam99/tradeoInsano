"""In-app and Telegram notifications for paper signals."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Integer, String, Text

from app.core.db import Base


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)
    signal_id = Column(Integer, nullable=False, index=True)
    channel = Column(String(20), nullable=False)
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    priority = Column(String(20), default="normal")
    dedupe_key = Column(String(255), unique=True, nullable=False)
    status = Column(String(20), default="sent")
    created_at = Column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
    read_at = Column(DateTime, nullable=True)
