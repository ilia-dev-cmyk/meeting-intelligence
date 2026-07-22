from datetime import timedelta

import pytest
from jose import jwt as jose_jwt

from app.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)


def test_password_hash_roundtrip():
    hashed = hash_password("secret123")
    assert hashed != "secret123"
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)


def test_verify_password_garbage_hash():
    assert not verify_password("x", "not-a-bcrypt-hash")


def test_access_token_roundtrip():
    settings = get_settings()
    token = create_access_token("11111111-1111-1111-1111-111111111111", "admin", settings)
    payload = decode_access_token(token, settings)
    assert payload["role"] == "admin"
    assert payload["type"] == "access"


def test_expired_token_rejected():
    settings = get_settings()
    token = create_access_token("u", "user", settings, expires_delta=timedelta(hours=-1))
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings)


def test_garbage_token_rejected():
    with pytest.raises(UnauthorizedError):
        decode_access_token("not.a.token", get_settings())


def test_wrong_token_type_rejected():
    settings = get_settings()
    forged = jose_jwt.encode(
        {"sub": "x", "type": "refresh"}, settings.secret_key, algorithm=settings.jwt_algorithm
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(forged, settings)


def test_refresh_token_hash_is_deterministic():
    token = generate_refresh_token()
    assert len(token) >= 40
    assert hash_refresh_token(token) == hash_refresh_token(token)
    assert hash_refresh_token(token) != token
