from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint

from app.core.db import Base


class NewsItem(Base):
    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("symbol", "link", name="uq_news_symbol_link"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    title = Column(String(500), nullable=False)
    publisher = Column(String(200))
    link = Column(String(1000), nullable=False)
    published_at = Column(DateTime)
    fetched_at = Column(DateTime, default=lambda: datetime.now(UTC))
