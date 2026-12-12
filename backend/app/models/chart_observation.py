"""Cached chart-vision observations keyed by the rendered image hash."""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Integer, String, Text

from app.core.db import Base


class ChartObservation(Base):
    """One vision reading of a chart image; reused while the cache is fresh."""

    __tablename__ = "chart_observations"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    as_of = Column(String(20), nullable=False)
    image_hash = Column(String(64), nullable=False, unique=True, index=True)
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
