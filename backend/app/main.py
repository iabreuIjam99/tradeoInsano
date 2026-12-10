from app.core.config import settings
from app.core.db import engine, Base, get_db
from app.core.security import create_token, decode_token, verify_password, hash_password
from app.core.paths import data_dir, keys_dir
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional
import os
import jwt


# Ensure directories exist
data_dir.mkdir(parents=True, exist_ok=True)
keys_dir.mkdir(parents=True, exist_ok=True)

# JWT key setup
def _get_jwt_key():
    key = os.environ.get("TRADEO_JWT_KEY")
    if key:
        return key.encode()
    import secrets
    key = secrets.token_bytes(32)
    key_path = keys_dir / "jwt.key"
    key_path.write_bytes(key)
    os.chmod(key_path, 0o600)
    return key

JWT_KEY = _get_jwt_key()


# Pydantic models
class PasswordSetup(BaseModel):
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# Create FastAPI app
def create_app() -> FastAPI:
    app = FastAPI(
        title="TradeoInsano Backend",
        description="Autonomous investment guide backend",
    )

    # CORS configuration
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Import and include routers
    from app.api import health, auth
    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")

    # Create database tables on startup
    @app.on_event("startup")
    def on_startup():
        Base.metadata.create_all(bind=engine)

    return app


# Module-level app for convenience
app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
