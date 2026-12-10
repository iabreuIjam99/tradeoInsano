import os

import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, engine
from app.main import create_app


@pytest.fixture(scope="module", autouse=True)
def client():
    """Provide a test client with a fresh database for the test module."""
    # Ensure fresh database state
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    
    app = create_app()
    return TestClient(app)


@pytest.fixture(autouse=True, scope="function")
def fresh_db():
    """Ensure fresh database state for each test function."""
    # Remove the database file between tests if using SQLite
    db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "tradeoinsano.db")
    db_path = os.path.abspath(db_path)
    if os.path.exists(db_path):
        os.remove(db_path)
    yield
    # Cleanup after test
    if os.path.exists(db_path):
        os.remove(db_path)