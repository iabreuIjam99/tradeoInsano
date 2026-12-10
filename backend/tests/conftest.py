import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.db import engine, Base


@pytest.fixture(scope="module")
def client():
    # Create fresh database for the test module
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    
    app = create_app()
    return TestClient(app)
