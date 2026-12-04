from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError

from app.config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_ALGORITHM, JWT_SECRET_KEY


password_hasher = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hasher.hash("unused-dummy-password")


def hash_password(password: str) -> str:
	return password_hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
	try:
		return password_hasher.verify(password, hashed_password)
	except (HashVerificationError, UnknownHashError, ValueError, TypeError):
		return False


def create_access_token(user_id: int) -> str:
	now = datetime.now(timezone.utc)
	return jwt.encode(
		{
			"sub": str(user_id),
			"iat": now,
			"exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
		},
		JWT_SECRET_KEY,
		algorithm=JWT_ALGORITHM,
	)


def decode_access_token(token: str) -> int:
	payload = jwt.decode(
		token,
		JWT_SECRET_KEY,
		algorithms=[JWT_ALGORITHM],
		options={"require": ["sub", "iat", "exp"]},
	)
	subject = payload["sub"]
	if not isinstance(subject, str) or len(subject) > 18 or not subject.isascii() or not subject.isdecimal():
		raise jwt.InvalidTokenError("Invalid subject")
	user_id = int(subject)
	if user_id < 1:
		raise jwt.InvalidTokenError("Invalid subject")
	return user_id