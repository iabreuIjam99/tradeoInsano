import sys
import os

# Add the app directory to path so imports work when running from backend/
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

def create_app() -> FastAPI:
    app = FastAPI(title="TradeoInsano Backend")

    # CORS solo para los orígenes del frontend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Ruta de health check
    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    # Import routers
    from app.core import db
    from app.api import health, auth

    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")

    # Create tables on startup
    @app.on_event("startup")
    def on_startup():
        db.Base.metadata.create_all(bind=db.engine)

    return app

# Allow running: python app.py
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
