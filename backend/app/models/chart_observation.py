"""Cached chart-vision observations keyed by the rendered image hash."""

from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from app.core.db import Base


class ChartObservation(Base):
    """One vision reading of a chart image; reused while the cache is fresh."""

    __tablename__ = "chart_observations"
    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "as_of",
            "image_hash",
            name="uq_chart_observations_symbol_date_hash",
        ),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    as_of = Column(String(20), nullable=False, index=True)
    image_hash = Column(String(64), nullable=False, index=True)
    model = Column(String(100), nullable=False, default="")
    summary = Column(Text, nullable=False, default="")
    observation = Column(Text, nullable=False, default="")
    usage_json = Column(Text, nullable=False, default="{}")
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )
