"""Singleton mission: the product-level sizing and risk profile."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Float, Integer, String, Text

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Mission(Base):
    """The user's mission; ``id`` is always 1 (one local user)."""

    __tablename__ = "missions"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False, default="Misión principal")
    reference_capital = Column(Float, nullable=False)
    tolerance = Column(String(20), nullable=False, default="moderada")
    universe_json = Column(Text, nullable=False, default="[]")
    max_position_pct = Column(Float, nullable=False)
    max_daily_loss_pct = Column(Float, nullable=False)
    max_positions = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )
