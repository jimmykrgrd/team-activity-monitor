"""Pytest configuration and shared fixtures."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("JIRA_BASE_URL", "https://example.atlassian.net")
os.environ.setdefault("JIRA_EMAIL", "bot@example.com")
os.environ.setdefault("JIRA_API_TOKEN", "token")
os.environ.setdefault("BITBUCKET_WORKSPACE", "workspace")
os.environ.setdefault("BITBUCKET_EMAIL", "bot@example.com")
os.environ.setdefault("BITBUCKET_API_TOKEN", "token")
os.environ.setdefault("OPENAI_API_KEY", "token")
os.environ.setdefault("OPENAI_MODEL", "gpt-4o-mini")
os.environ.setdefault("JWT_SECRET", "test-secret-key-for-pytest")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("REQUIRE_AUTH", "false")
os.environ.setdefault("ALLOW_REGISTRATION", "true")


@pytest.fixture(autouse=True)
def isolated_response_cache(monkeypatch, tmp_path):
    """Avoid cross-test pollution from persistent SQLite response cache."""
    monkeypatch.setenv("RESPONSE_CACHE_DB_PATH", str(tmp_path / "response_cache.db"))


@pytest.fixture()
def client(monkeypatch):
    import app.database as db_mod
    import app.main as main_mod
    import app.models  # noqa: F401 — register ORM models
    from app.database import Base

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TestingSessionLocal)
    main_mod.reset_question_service()

    app = main_mod.create_fastapi_app()
    app.dependency_overrides[db_mod.get_db] = override_get_db

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_headers(client):
    email = "testuser@example.com"
    password = "password123"
    client.post("/api/auth/register", json={"email": email, "password": password})
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
