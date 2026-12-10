import os
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.db import engine, Base
from app.core.paths import data_dir, keys_dir

# Ensure directories exist
data_dir.mkdir(parents=True, exist_ok=True)
keys_dir.mkdir(parents=True, exist_ok=True)

# JWT key setup - use security module's function
from app.core.security import _get_jwt_key, JWT_KEY

# Pydantic models
class PasswordSetup(BaseModel):
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# Create FastAPI app
def create_app() -> FastAPI:
    app = FastAPI(title="TradeoInsano Backend", description="Autonomous investment guide backend")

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

# Allow running: python app.py
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)