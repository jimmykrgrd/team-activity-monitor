"""Auth module unit tests."""

from app.auth import create_access_token, decode_token, hash_password, verify_password


def test_password_hash_roundtrip():
    hashed = hash_password("password123")
    assert verify_password("password123", hashed)
    assert not verify_password("wrong", hashed)


def test_jwt_roundtrip():
    token = create_access_token("user-123")
    assert decode_token(token) == "user-123"
    assert decode_token("invalid") is None
