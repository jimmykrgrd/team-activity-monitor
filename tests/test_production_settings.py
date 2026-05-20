"""Production-oriented configuration guards."""

import os

import pytest

from team_activity_monitor.config import load_settings


def test_production_rejects_wildcard_cors(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        from app.main import create_fastapi_app

        create_fastapi_app()


def test_production_requires_strong_jwt(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        from app.auth import get_jwt_secret

        get_jwt_secret()


def test_auth_required_by_default(monkeypatch):
    monkeypatch.delenv("REQUIRE_AUTH", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    s = load_settings()
    assert s.require_auth is True


def test_development_allows_registration(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("REQUIRE_AUTH", "true")
    s = load_settings()
    assert s.allow_registration is True
