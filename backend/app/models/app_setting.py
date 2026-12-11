from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, String, Text

from app.core.db import Base


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(255), primary_key=True, nullable=False)
    value_enc = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))