from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.config import JWT_ALGORITHM, JWT_SECRET_KEY
from app.security import create_access_token, decode_access_token, hash_password, verify_password


def test_password_hash_and_malformed_hash() -> None:
	hashed = hash_password("example password")
	assert hashed.startswith("$argon2")
	assert verify_password("example password", hashed)
	assert not verify_password("wrong password", hashed)
	assert not verify_password("example password", "malformed")


def test_token_requires_signed_unexpired_claims() -> None:
	assert decode_access_token(create_access_token(12)) == 12
	now = datetime.now(timezone.utc)
	for claims in (
		{"sub": "12", "iat": now, "exp": now - timedelta(seconds=1)},
		{"sub": "12", "exp": now + timedelta(minutes=1)},
	):
		with pytest.raises(jwt.InvalidTokenError):
			decode_access_token(jwt.encode(claims, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM))