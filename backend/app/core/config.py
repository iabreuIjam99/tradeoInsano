from pathlib import Path

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Base directory derived from this file's location (not cwd)
    _backend_dir: str = str(Path(__file__).resolve().parent.parent)

    data_dir: Path = Path(__file__).resolve().parent.parent / "data"
    keys_dir: Path = Path(__file__).resolve().parent.parent / "keys"
    # database_url preferido por env; si no viene, construimos desde data_dir
    database_url: str = os.environ.get(
        "TRADEO_DATABASE_URL",
        f"sqlite:///./{Path(__file__).resolve().parent.parent.name}/tradeoinsano.db",
    )
    jwt_expire_minutes: int = 720
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    app_tz: str = "America/Santo_Domingo"

    model_config = SettingsConfigDict(env_prefix="TRADEO_")


settings = Settings()