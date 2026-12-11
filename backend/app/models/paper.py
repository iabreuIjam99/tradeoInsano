"""Paper-trading account, positions and P&L."""

from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    text,
)

from app.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class PaperAccount(Base):
    __tablename__ = "paper_account"

    id = Column(Integer, primary_key=True)
    initial_cash = Column(Float, nullable=False)
    cash = Column(Float, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    __table_args__ = (
        Index(
            "uq_paper_positions_open_symbol",
            "symbol",
            unique=True,
            sqlite_where=text("status='open'"),
        ),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), index=True, nullable=False)
    quantity = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    entry_date = Column(Date, nullable=False)
    stop = Column(Float, nullable=False)
    target = Column(Float, nullable=False)
    thesis_id = Column(Integer, nullable=False)
    signal_id = Column(Integer, nullable=True)
    status = Column(String(10), default="open")
    exit_price = Column(Float, nullable=True)
    exit_date = Column(Date, nullable=True)
    realized_pnl = Column(Float, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
