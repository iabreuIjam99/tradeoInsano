import os
import sys

backend = r"D:\PROYECT\TradeoInsano\backend"

# Add backend to path
sys.path.insert(0, backend)

# Create directory structure
dirs = [
    os.path.join(backend, "app", "core"),
    os.path.join(backend, "app", "api"),
    os.path.join(backend, "app", "models"),
    os.path.join(backend, "data"),
    os.path.join(backend, "keys"),
]

for d in dirs:
    os.makedirs(d, exist_ok=True)

# 1. app/__init__.py
with open(os.path.join(backend, "app", "__init__.py"), "w") as f:
    f.write("")

# 2. app/core/__init__.py
with open(os.path.join(backend, "app", "core", "__init__.py"), "w") as f:
    f.write("")

# 3. app/api/__init__.py
with open(os.path.join(backend, "app", "api", "__init__.py"), "w") as f:
    f.write("")

# 4. app/models/__init__.py
with open(os.path.join(backend, "app", "models", "__init__.py"), "w") as f:
    f.write("")

# 5. app/core/config.py
with open(os.path.join(backend, "app", "core", "config.py"), "w") as f:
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

# 6. app/core/db.py
with open(os.path.join(backend, "app", "core", "db.py"), "w") as f:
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

# 7. app/core/security.py
with open(os.path.join(backend, "app", "core", "security.py"), "w") as f:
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

# 8. app/core/paths.py
with open(os.path.join(backend, "app", "core", "paths.py"), "w") as f:
    f.write('''import os
from pathlib import Path

data_dir = Path("data").resolve()
keys_dir = Path("keys").resolve()

os.makedirs(data_dir, exist_ok=True)
os.makedirs(keys_dir, exist_ok=True)
''')

# 9. app/models/user.py
with open(os.path.join(backend, "app", "models", "user.py"), "w") as f:
    f.write('''from datetime import datetime, timezone

from sqlalchemy import Column, Integer, String, DateTime
from app.core.db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
''')

# 10. app/api/health.py
with open(os.path.join(backend, "app", "api", "health.py"), "w") as f:
    f.write('''from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])

@router.get("")
def health():
    return {"status": "ok"}
''')

# 11. app/api/auth.py
with open(os.path.join(backend, "app", "api", "auth.py"), "w") as f:
    f.write('''from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password, verify_password, create_token
from app.core.paths import data_dir, keys_dir
from app.models.user import User
from fastapi.security import OAuth2PasswordBearer

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

data_dir.mkdir(parents=True, exist_ok=True)
keys_dir.mkdir(parents=True, exist_ok=True)


def get_db():
    from app.core.db import SessionLocal
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_user(db: Session, username: str):
    return db.query(User).filter(User.username == username).first()


@router.post("/setup", response_model=dict, status_code=201)
def setup(password: str, db=Depends(get_db)):
    user = get_user(db, "owner")
    if user:
        raise HTTPException(status_code=409, detail="User already exists")
    hashed = hash_password(password)
    user = User(username="owner", password_hash=hashed, created_at=datetime.now(timezone.utc))
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_token(user.username)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login", response_model=dict)
def login(password: str, db=Depends(get_db), token_detail=Depends(oauth2_scheme)):
    user = get_user(db, "owner")
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    access_token = create_token(user.username)
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=dict)
def me(token: str = Depends(oauth2_scheme), db=Depends(get_db)):
    username = decode_token(token)
    user = get_user(db, username)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return {"username": user.username}
''')

print("All files created successfully!")
print(f"Backend directory: {backend}")
