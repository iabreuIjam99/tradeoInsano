import os
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="function", autouse=True)
def client(monkeypatch):
    """Provide a test client with a temporary isolated database.
    
    Sets TRADEO_DATABASE_URL env var to a test DB path before importing app.
    Never touches the real data/tradeoinsano.db.
    Uses function scope with lifespan context manager.
    """
    # Path for test DB: project/data/test-tradeoinsano.db
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root
    tmp_db = os.path.join(base, "data", "test-tradeoinsano.db")
    tmp_db = os.path.abspath(tmp_db)
    
    # Set env var BEFORE importing app so settings pick it up
    os.environ["TRADEO_DATABASE_URL"] = f"sqlite:///./{tmp_db}"
    
    # Import app after env var is set so settings pick it up
    from app.main import create_app
    app = create_app()
    
    with TestClient(app) as test_client:
        yield test_client
    
    # Cleanup: remove test DB file if it exists
    if os.path.exists(tmp_db):
        try:
            os.remove(tmp_db)
        except PermissionError:
            pass


@pytest.fixture(autouse=True, scope="function")
def fresh_table():
    """Ensure database tables are fresh for each test function by dropping and recreating."""
    from app.core.db import Base, engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)