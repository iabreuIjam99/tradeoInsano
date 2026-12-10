import os
import sys

# Add the app directory to path so imports work when running from backend/
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


# CORS configuration
def create_app() -> FastAPI:
    app = FastAPI(title="TradeoInsano Backend")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Local health endpoint
    @app.get("/api/health")
    def health_check():
        return {"status": "ok"}

    # Import and include auth router (health is not imported from api to avoid conflict)
    from app.api import auth
    app.include_router(auth.router, prefix="/api")

    # Create tables on startup
    @app.on_event("startup")
    def on_startup():
        from app.core import db
        db.Base.metadata.create_all(bind=db.engine)

    return app


# Module-level app for FastAPI tools that expect it at module level
app = create_app()

# Allow running: python app.py
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)