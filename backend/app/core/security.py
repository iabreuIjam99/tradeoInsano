import os
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHash, VerificationError

from app.core.config import settings

hasher = PasswordHasher()


def _get_jwt_key():
    key = os.environ.get("TRADEO_JWT_KEY")
    if key:
        return key.encode()
    keys_dir = settings.keys_dir
    keys_dir.mkdir(parents=True, exist_ok=True)
    key_path = keys_dir / "jwt.key"
    if key_path.exists():
        return key_path.read_bytes()
    import secrets
    key = secrets.token_bytes(32)
    key_path.write_bytes(key)
    os.chmod(key_path, 0o600)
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