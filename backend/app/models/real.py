"""Read-only record of the user's real holdings, used only for opinions."""

from datetime import UTC, datetime

from sqlalchemy import Column, Date, DateTime, Float, Integer, String, Text

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class RealPosition(Base):
    """A manually entered real position; the app never trades it."""

    __tablename__ = "real_positions"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, unique=True, index=True)
    quantity = Column(Float, nullable=False)
    avg_cost = Column(Float, nullable=False)
    opened_at = Column(Date, nullable=True)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )
