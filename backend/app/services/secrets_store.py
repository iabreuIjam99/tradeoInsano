"""Secrets store backed by the app_settings table."""

from datetime import UTC, datetime  # noqa: E402

from sqlalchemy.orm import Session

from app.core.crypto import decrypt, encrypt
from app.models.app_setting import AppSetting


class SecretsStore:
    def __init__(self, db: Session):
        self.db = db

    def get(self, key: str) -> str | None:
        row = self.db.get(AppSetting, key)
        if not row:
            return None
        return decrypt(row.value_enc)

    def set(self, key: str, value: str) -> None:
        encrypted = encrypt(value)
        row = self.db.get(AppSetting, key)
        if row:
            row.value_enc = encrypted
            row.updated_at = datetime.now(UTC)
        else:
            row = AppSetting(key=key, value_enc=encrypted)
            self.db.add(row)
        self.db.commit()

    def delete(self, key: str) -> None:
        self.db.delete(AppSetting)
        self.db.commit()