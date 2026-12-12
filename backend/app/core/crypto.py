"""Fernet-based encryption for secrets at rest.

Key is stored at <keys_dir>/secret.key (created if missing, permissions 0600).
Env var TRADEO_SECRET_KEY overrides the path.
"""
import logging
import os
import subprocess
from pathlib import Path

from cryptography.fernet import Fernet

from app.core.config import settings

logger = logging.getLogger(__name__)


def harden_key_permissions(path: Path, *, is_dir: bool = False) -> None:
    """Best-effort Windows ACL hardening for a key file or keys directory."""
    if os.name != "nt":
        return
    username = os.environ.get("USERNAME")
    if not username:
        logger.warning("Could not harden key permissions: USERNAME missing")
        return
    grant = f"{username}:"
    if is_dir:
        grant += "(OI)(CI)"
    grant += "(R,W)"
    try:
        completed = subprocess.run(
            [
                "icacls",
                str(path),
                "/inheritance:r",
                "/grant:r",
                grant,
            ],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        logger.warning("Could not harden key permissions for %s", path)
        return
    returncode = getattr(completed, "returncode", 0)
    if returncode != 0:
        logger.warning(
            "icacls could not harden key permissions for %s (rc=%s)",
            path,
            returncode,
        )


def _get_key() -> bytes:
    """Return the Fernet key bytes, creating one if necessary."""
    # Allow explicit override
    env_key = os.environ.get("TRADEO_SECRET_KEY")
    if env_key:
        return env_key.encode()

    keys_dir = settings.keys_dir
    keys_dir.mkdir(parents=True, exist_ok=True)
    harden_key_permissions(keys_dir, is_dir=True)
    key_path = keys_dir / "secret.key"

    if key_path.exists():
        harden_key_permissions(key_path)
        return key_path.read_bytes()

    # Create with O_EXCL to avoid race; mode 0600
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(key_path, flags, 0o600)
    except FileExistsError:
        harden_key_permissions(key_path)
        return key_path.read_bytes()

    key = Fernet.generate_key()
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    harden_key_permissions(key_path)
    return key


_cipher = None


def _get_cipher() -> Fernet:
    global _cipher
    if _cipher is None:
        _cipher = Fernet(_get_key())
    return _cipher


def encrypt(plain: str) -> str:
    """Encrypt a plain string, return Fernet token as string."""
    return _get_cipher().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    """Decrypt a Fernet token back to plain string."""
    return _get_cipher().decrypt(token.encode()).decode()