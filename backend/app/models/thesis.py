"""Persisted investment theses and their deterministic gate outcome."""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
)

from app.core.db import Base


class Thesis(Base):
    __tablename__ = "theses"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    action = Column(String(20), nullable=False)
    confidence = Column(Float, nullable=False)
    entry = Column(Float, nullable=False)
    stop = Column(Float, nullable=False)
    target = Column(Float, nullable=False)
    horizon_days = Column(Integer, nullable=False)
    thesis_text = Column(Text, nullable=False)
    evidence_json = Column(Text, nullable=False)
    risks_json = Column(Text, nullable=False)
    agent_outputs_json = Column(Text, nullable=False)
    gate_status = Column(String(20), nullable=False)
    gate_reasons_json = Column(Text, nullable=False)
    model = Column(String(100), nullable=False)
    usage_json = Column(Text, nullable=False)
    backtest_run_id = Column(Integer, nullable=True)
    backtest_metrics_json = Column(Text, nullable=True)
    as_of = Column(String(20), nullable=True)
    stale = Column(Boolean, nullable=True)
    reference_close = Column(Float, nullable=True)
    atr14 = Column(Float, nullable=True)
    context_hash = Column(String(64), nullable=True)
    created_at = Column(
        DateTime, default=lambda: datetime.now(UTC), nullable=False
    )
