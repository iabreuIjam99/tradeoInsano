"""Paper signals generated from approved theses."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Float, Integer, String

from app.core.db import Base


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True)
    thesis_id = Column(Integer, nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    action = Column(String(20), nullable=False)
    entry = Column(Float, nullable=False)
    stop = Column(Float, nullable=False)
    target = Column(Float, nullable=False)
    confidence = Column(Float, nullable=False)
    size_qty = Column(Float, nullable=False)
    risk_dollars = Column(Float, nullable=False)
    dedupe_key = Column(String(255), unique=True, nullable=False)
    status = Column(String(20), default="created")
    created_at = Column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
