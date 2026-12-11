from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    data_dir: Path = Field(default_factory=lambda: _PROJECT_ROOT / "data")
    keys_dir: Path = Field(default_factory=lambda: _PROJECT_ROOT / "keys")
    # Empty by default: derived from data_dir below unless TRADEO_DATABASE_URL
    # is provided explicitly.
    database_url: str = ""
    jwt_expire_minutes: int = 720
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    app_tz: str = "America/Santo_Domingo"
    model_config = SettingsConfigDict(env_prefix="TRADEO_")

    @model_validator(mode="after")
    def _derive_database_url(self) -> Settings:
        if not self.database_url:
            db_path = self.data_dir / "tradeoinsano.db"
            self.database_url = f"sqlite:///{db_path.as_posix()}"
        return self


settings = Settings()
