from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.security import create_token, hash_password, verify_password
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class PasswordBody(BaseModel):
    password: str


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
def login(password_body: PasswordBody = Body(...), db: Session = Depends(get_db)):
    password = password_body.password
    user = db.query(User).filter(User.username == "owner").first()
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    access_token = create_token(user.username)
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=dict)
def me(current_user: User = Depends(get_current_user)):
    return {"username": current_user.username}
