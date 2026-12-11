import threading
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.security import create_token, hash_password, verify_password
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])

# In-process sliding-window limiter for failed logins. A single backend process
# serves the app in Fase 0, so a process-local map is enough.
_LOGIN_MAX_FAILURES = 5
_LOGIN_WINDOW_SECONDS = 60

_login_failures: dict[str, list[float]] = {}
_login_failures_lock = threading.Lock()


def reset_login_rate_limit() -> None:
    """Clear the limiter state (used by tests)."""
    with _login_failures_lock:
        _login_failures.clear()


def _prune_failures(client_id: str, now: float) -> list[float]:
    attempts = [
        stamp
        for stamp in _login_failures.get(client_id, [])
        if now - stamp < _LOGIN_WINDOW_SECONDS
    ]
    if attempts:
        _login_failures[client_id] = attempts
    else:
        _login_failures.pop(client_id, None)
    return attempts


def _retry_after_seconds(client_id: str) -> int | None:
    now = time.monotonic()
    with _login_failures_lock:
        attempts = _prune_failures(client_id, now)
        if len(attempts) >= _LOGIN_MAX_FAILURES:
            elapsed = now - attempts[0]
            return max(1, int(_LOGIN_WINDOW_SECONDS - elapsed) + 1)
    return None


def _record_failure(client_id: str) -> None:
    now = time.monotonic()
    with _login_failures_lock:
        _login_failures.setdefault(client_id, []).append(now)


def _clear_failures(client_id: str) -> None:
    with _login_failures_lock:
        _login_failures.pop(client_id, None)


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class PasswordBody(BaseModel):
    password: str


@router.get("/status", response_model=dict)
def auth_status(db: Session = Depends(get_db)) -> dict:
    """Public probe used by the login page to choose setup or login."""
    configured = db.query(User).filter(User.username == "owner").first() is not None
    return {"configured": configured}


@router.post("/setup", status_code=201)
def setup(password_body: PasswordBody = Body(...), db: Session = Depends(get_db)):
    password = password_body.password
    existing_user = db.query(User).filter(User.username == "owner").first()
    if existing_user:
        raise HTTPException(status_code=409, detail="User already exists")
    if len(password) < 8:
        raise HTTPException(
            status_code=422, detail="Password must be at least 8 characters"
        )
    hashed = hash_password(password)
    user = User(username="owner", password_hash=hashed, created_at=datetime.now(UTC))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="User already exists") from None
    db.refresh(user)
    token = create_token(user.username)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login", status_code=200)
def login(
    request: Request,
    password_body: PasswordBody = Body(...),
    db: Session = Depends(get_db),
):
    password = password_body.password
    client_id = _client_id(request)

    retry_after = _retry_after_seconds(client_id)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.username == "owner").first()
    if not user or not verify_password(password, user.password_hash):
        _record_failure(client_id)
        raise HTTPException(status_code=401, detail="Invalid credentials")

    _clear_failures(client_id)
    access_token = create_token(user.username)
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=dict)
def me(current_user: User = Depends(get_current_user)):
    return {"username": current_user.username}
