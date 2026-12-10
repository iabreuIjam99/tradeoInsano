from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    data_dir: Path = Field(default_factory=lambda: _PROJECT_ROOT / "data")
    keys_dir: Path = Field(default_factory=lambda: _PROJECT_ROOT / "keys")
    database_url: str = Field(
        default_factory=lambda: (
            f"sqlite:///{(_PROJECT_ROOT / 'data' / 'tradeoinsano.db').as_posix()}"
        )
    )
    jwt_expire_minutes: int = 720
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    app_tz: str = "America/Santo_Domingo"
    model_config = SettingsConfigDict(env_prefix="TRADEO_")


settings = Settings()