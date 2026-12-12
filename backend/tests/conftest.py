import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TMP = Path(tempfile.mkdtemp(prefix="tradeo-test-"))
os.environ["TRADEO_DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["TRADEO_DATA_DIR"] = str(_TMP / "data")
os.environ["TRADEO_KEYS_DIR"] = str(_TMP / "keys")
os.environ["TRADEO_ENABLE_SCHEDULER"] = "0"

from app.api.auth import reset_login_rate_limit  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def client():
    reset_login_rate_limit()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def db(client):
    from app.core.db import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
