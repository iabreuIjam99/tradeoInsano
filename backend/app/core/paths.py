import os
from pathlib import Path

# Base directory: the backend directory (parent of app/)
# __file__ is app/core/paths.py, so we go up two levels to reach backend/
_backend_dir = Path(__file__).resolve().parent.parent

# Data and keys directories derived from repo location (not cwd)
data_dir = _backend_dir / "data"
keys_dir = _backend_dir / "keys"

# Ensure directories exist
os.makedirs(data_dir, exist_ok=True)
os.makedirs(keys_dir, exist_ok=True)