"""Dependency tests."""

from app.auth import create_access_token
from app.deps import decode_token


def test_decode_invalid_token():
    assert decode_token("not-a-jwt") is None


def test_create_token_has_sub():
    token = create_access_token("abc")
    assert decode_token(token) == "abc"
