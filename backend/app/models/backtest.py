"""Persisted backtest runs."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Float, Integer, String, Text

from app.core.db import Base


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    strategy = Column(String(50), nullable=False)
    params_json = Column(Text, nullable=False)
    initial_cash = Column(Float, nullable=False)
    data_hash = Column(String(64), nullable=False, index=True)
    metrics_json = Column(Text, nullable=False)
    segments_json = Column(Text, nullable=False)
    equity_json = Column(Text, nullable=False)
    benchmark_json = Column(Text, nullable=True)
    created_at = Column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
