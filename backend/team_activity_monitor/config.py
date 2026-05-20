"""Load settings from environment (never commit secrets)."""

import os
from dataclasses import dataclass
from typing import Union

from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_ROOT / ".env")
load_dotenv(_ROOT / ".env.local", override=True)

_CorsOrigin = Union[str, list[str]]


@dataclass
class Settings:
    jira_base_url: str
    jira_email: str
    jira_api_token: str
    bitbucket_workspace: str
    bitbucket_email: str
    bitbucket_api_token: str
    bitbucket_max_repos_scan: int
    bitbucket_commits_per_repo: int
    bitbucket_pagination_max_pages: int
    openai_api_key: str
    openai_model: str
    openai_answer_max_tokens: int
    response_cache_ttl_seconds: int
    response_cache_max_entries: int
    response_cache_db_path: str | None
    cors_origins: _CorsOrigin
    max_body_bytes: int
    app_env: str
    require_auth: bool
    allow_registration: bool
    api_rate_limit_per_minute: int


def _req(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        raise ValueError(f"Missing required environment variable: {name}")
    return v


def _int_env(name: str, default: int, *, minimum: int = 1, maximum: int = 500) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    if val < minimum:
        return minimum
    if val > maximum:
        return maximum
    return val


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def _parse_cors_origins() -> _CorsOrigin:
    """Comma-separated list, or omit for `*` (dev). Set explicit origins in production."""
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if not raw or raw == "*":
        return "*"
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        return "*"
    if len(parts) == 1:
        return parts[0]
    return parts


def load_settings() -> Settings:
    app_env = (os.getenv("APP_ENV", "production") or "production").strip().lower()
    is_production = app_env == "production"
    # Auth required by default in development and production (set REQUIRE_AUTH=false only for tests/CLI tooling).
    require_auth = _bool_env("REQUIRE_AUTH", True)
    allow_registration = _bool_env("ALLOW_REGISTRATION", not is_production)
    return Settings(
        jira_base_url=_req("JIRA_BASE_URL").rstrip("/"),
        jira_email=_req("JIRA_EMAIL"),
        jira_api_token=_req("JIRA_API_TOKEN"),
        bitbucket_workspace=_req("BITBUCKET_WORKSPACE"),
        bitbucket_email=_req("BITBUCKET_EMAIL"),
        bitbucket_api_token=_req("BITBUCKET_API_TOKEN"),
        bitbucket_max_repos_scan=_int_env("BITBUCKET_MAX_REPOS_SCAN", 40, minimum=1, maximum=500),
        bitbucket_commits_per_repo=_int_env("BITBUCKET_COMMITS_PER_REPO", 25, minimum=1, maximum=200),
        bitbucket_pagination_max_pages=_int_env("BITBUCKET_PAGINATION_MAX_PAGES", 10, minimum=1, maximum=100),
        openai_api_key=_req("OPENAI_API_KEY"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        openai_answer_max_tokens=_int_env("OPENAI_ANSWER_MAX_TOKENS", 2048, minimum=256, maximum=8192),
        response_cache_ttl_seconds=_int_env("RESPONSE_CACHE_TTL_SECONDS", 3600, minimum=0, maximum=86400),
        response_cache_max_entries=_int_env("RESPONSE_CACHE_MAX_ENTRIES", 200, minimum=0, maximum=2000),
        response_cache_db_path=(os.getenv("RESPONSE_CACHE_DB_PATH") or "").strip() or None,
        cors_origins=_parse_cors_origins(),
        max_body_bytes=_int_env("MAX_BODY_BYTES", 262_144, minimum=4_096, maximum=10_485_760),
        app_env=app_env,
        require_auth=require_auth,
        allow_registration=allow_registration,
        api_rate_limit_per_minute=_int_env("API_RATE_LIMIT_PER_MINUTE", 60, minimum=0, maximum=600),
    )

