from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, String

from app.core.db import Base


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"

    symbol = Column(String(20), primary_key=True)
    added_at = Column(DateTime, default=lambda: datetime.now(UTC))
