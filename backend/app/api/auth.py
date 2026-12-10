from datetime import datetime

from argon2.exceptions import VerifyMismatchError

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.paths import data_dir, keys_dir
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

data_dir.mkdir(parents=True, exist_ok=True)
keys_dir.mkdir(parents=True, exist_ok=True)


class PasswordBody(BaseModel):
    password: str


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_user(db, username: str):
    return db.query(User).filter(User.username == username).first()


@router.post("/setup", status_code=201)
def setup(password_body: PasswordBody = Body(...), db: Session = Depends(get_db)):
    password = password_body.password
    # Check for existing user FIRST, before password validation
    existing_user = get_user(db, "owner")
    if existing_user:
        raise HTTPException(status_code=409, detail="User already exists")
    # Then validate password length manually
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters")
    hashed = hash_password(password)
    user = User(username="owner", password_hash=hashed, created_at=datetime.now())
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_token(user.username)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/login", status_code=200)
def login(password_body: PasswordBody = Body(...), db: Session = Depends(get_db)):
    password = password_body.password
    user = get_user(db, "owner")
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    access_token = create_token(user.username)
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=dict)
def me(request: Request, db=Depends(get_db)):
    # Extract token from Authorization header
    auth_header = request.headers.get("Authorization", "")
    token = None
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer "):]
    if not token:
        raise HTTPException(status_code=401, detail="Missing token")
    try:
        username = decode_token(token)
    except VerifyMismatchError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = get_user(db, username)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return {"username": user.username}