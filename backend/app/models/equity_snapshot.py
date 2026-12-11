"""Daily equity snapshots for reporting."""

from datetime import UTC, datetime

from sqlalchemy import Column, Date, DateTime, Float, Integer

from app.core.db import Base


class EquitySnapshot(Base):
    __tablename__ = "equity_snapshots"

    id = Column(Integer, primary_key=True)
    date = Column(Date, unique=True, nullable=False, index=True)
    cash = Column(Float, nullable=False)
    equity = Column(Float, nullable=False)
    pnl_total = Column(Float, nullable=False)
    created_at = Column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
