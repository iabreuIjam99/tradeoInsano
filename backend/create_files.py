import os

backend = r"D:\PROYECT\TradeoInsano\backend"

# Create __init__.py files
init_paths = [
    os.path.join(backend, "app", "__init__.py"),
    os.path.join(backend, "app", "core", "__init__.py"),
    os.path.join(backend, "app", "api", "__init__.py"),
    os.path.join(backend, "app", "models", "__init__.py"),
    os.path.join(backend, "tests", "__init__.py"),
]

for path in init_paths:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        pass  # empty file

# Create config.py
config_path = os.path.join(backend, "app", "core", "config.py")
with open(config_path, "w") as f:
    f.write('''from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    data_dir: str
    keys_dir: str
    database_url: str = "sqlite:///./data/tradeoinsano.db"
    jwt_expire_minutes: int = 720
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    app_tz: str = "America/Santo_Domingo"

    model_config = SettingsConfigDict(env_prefix="TRADEO_")


settings = Settings()
''')

# Create db.py
db_path = os.path.join(backend, "app", "core", "db.py")
with open(db_path, "w") as f:
    f.write('''from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

engine = create_engine(
    "sqlite:///./data/tradeoinsano.db",
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
''')

# Create security.py
sec_path = os.path.join(backend, "app", "core", "security.py")
with open(sec_path, "w") as f:
    f.write('''from argon2 import PasswordHasher
import jwt
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

hasher = PasswordHasher()

def _get_jwt_key():
    key = os.environ.get("TRADEO_JWT_KEY")
    if key:
        return key.encode()
    import secrets
    key = secrets.token_bytes(32)
    keys_dir = Path("keys")
    keys_dir.mkdir(parents=True, exist_ok=True)
    key_path = keys_dir / "jwt.key"
    key_path.write_bytes(key)
    os.chmod(key_path, 0o600)
    return key

JWT_KEY = _get_jwt_key()


def hash_password(password: str) -> str:
    return hasher.hash(password).decode()


def verify_password(password: str, hashed: str) -> bool:
    return hasher.verify(hashed, password)


def create_token(subject: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=720)
    to_encode = {"sub": subject, "exp": expire, "iat": now}
    return jwt.encode(to_encode, JWT_KEY, algorithm="HS256")


def decode_token(token: str) -> str:
    payload = jwt.decode(token, JWT_KEY, algorithms=["HS256"])
    return payload["sub"]
''')

# Create paths.py
paths_path = os.path.join(backend, "app", "core", "paths.py")
with open(paths_path, "w") as f:
    f.write('''import os
from pathlib import Path

data_dir = Path("data").resolve()
keys_dir = Path("keys").resolve()

os.makedirs(data_dir, exist_ok=True)
os.makedirs(keys_dir, exist_ok=True)
''')

# Create health.py in api
health_path = os.path.join(backend, "app", "api", "health.py")
with open(health_path, "w") as f:
    f.write('''from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])

@router.get("")
def health():
    return {"status": "ok"}
''')

# Create auth.py in api
auth_path = os.path.join(backend, "app", "api", "auth.py")
with open(auth_path, "w") as f:
    f.write('''from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal, Base
from app.core.security import hash_password, verify_password, create_token, decode_token
from app.core.paths import data_dir, keys_dir
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])

# Check if user exists
def get_user(db: Session, username: str = "owner"):
    from app.models.user import User
    return db.query(User).filter(User.username == username).first()

# Setup endpoint
@router.post("/setup", response_model=TokenResponse, status_code=201)
def setup(password: str = ... , db: Session = Depends(get_db_from_main)):
    from fastapi import FastAPI
    user = get_user(db, "owner")
    if user:
        raise HTTPException(status_code=409, detail="User already exists")
    hashed = hash_password(password)
    user = User(username="owner", password_hash=hashed, created_at=datetime.now())
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_token(user.username)
    return {"access_token": token, "token_type": "bearer"}

# Login endpoint
@router.post("/login", response_model=TokenResponse)
def login(password: str, db: Session = Depends(get_db_from_main)):
    user = get_user(db, "owner")
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_token(user.username)
    return {"access_token": token, "token_type": "bearer"}

# Me endpoint
@router.get("/me", response_model=dict)
def me(token: str = Depends(auto_error), db: Session = Depends(get_db_from_main)):
    username = decode_token(token)
    user = get_user(db, username)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return {"username": user.username}
''')

print("All files created successfully!")
