import os
from pathlib import Path

data_dir = Path("data").resolve()
keys_dir = Path("keys").resolve()

os.makedirs(data_dir, exist_ok=True)
os.makedirs(keys_dir, exist_ok=True)
