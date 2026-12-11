import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerificationError, VerifyMismatchError

from app.core.config import settings
from app.core.crypto import harden_key_permissions

hasher = PasswordHasher()


def _get_jwt_key() -> bytes:
    env_key = os.environ.get("TRADEO_JWT_KEY")
    if env_key:
        return env_key.encode()

    keys_dir = settings.keys_dir
    keys_dir.mkdir(parents=True, exist_ok=True)
    harden_key_permissions(keys_dir, is_dir=True)
    key_path = keys_dir / "jwt.key"

    if key_path.exists():
        harden_key_permissions(key_path)
        return key_path.read_bytes()

    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(key_path, flags, 0o600)
    except FileExistsError:
        harden_key_permissions(key_path)
        return key_path.read_bytes()

    key = secrets.token_bytes(32)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    harden_key_permissions(key_path)
    return key


JWT_KEY = _get_jwt_key()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return hasher.verify(hashed, password)
    except (VerifyMismatchError, InvalidHash, VerificationError):
        return False


def create_token(subject: str) -> str:
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=settings.jwt_expire_minutes)
    to_encode = {"sub": subject, "exp": expire, "iat": now}
    return jwt.encode(to_encode, JWT_KEY, algorithm="HS256")


def decode_token(token: str) -> str:
    payload = jwt.decode(token, JWT_KEY, algorithms=["HS256"])
    return payload["sub"]
