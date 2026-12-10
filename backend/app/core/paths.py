from pathlib import Path

from app.core.config import settings

_ROOT = Path(__file__).resolve().parents[3]

data_dir = settings.data_dir
keys_dir = settings.keys_dir
