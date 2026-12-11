from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, String

from app.core.db import Base


class Instrument(Base):
    __tablename__ = "instruments"

    symbol = Column(String(20), primary_key=True)
    name = Column(String(200))
    sector = Column(String(80))
    exchange = Column(String(80))
    currency = Column(String(10), default="USD")
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))
