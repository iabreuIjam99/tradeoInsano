from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


class Settings(BaseSettings):
    data_dir: str = str(Path("data").resolve())
    keys_dir: str = str(Path("keys").resolve())
    database_url: str = "sqlite:///./data/tradeoinsano.db"
    jwt_expire_minutes: int = 720
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    app_tz: str = "America/Santo_Domingo"

    model_config = SettingsConfigDict(env_prefix="TRADEO_")


settings = Settings()
