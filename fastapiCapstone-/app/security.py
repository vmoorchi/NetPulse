from datetime import datetime, timedelta, timezone
import secrets
from typing import Any

import jwt
from pwdlib import PasswordHash

from app import config


_password_hash = PasswordHash.recommended()
_dummy_password_hash = _password_hash.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
	return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
	try:
		return _password_hash.verify(password, hashed_password)
	except Exception:
		return False


def verify_password_or_dummy(password: str, hashed_password: str | None) -> bool:
	if hashed_password is None:
		_password_hash.verify(password, _dummy_password_hash)
		return False
	try:
		return _password_hash.verify(password, hashed_password)
	except Exception:
		_password_hash.verify(password, _dummy_password_hash)
		return False


def create_access_token(subject: str) -> str:
	now = datetime.now(timezone.utc)
	return jwt.encode(
		{
			"sub": subject,
			"iat": now,
			"exp": now + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES),
		},
		config.JWT_SECRET_KEY,
		algorithm=config.JWT_ALGORITHM,
	)


def decode_access_token(token: str) -> dict[str, Any]:
	claims = jwt.decode(
		token,
		config.JWT_SECRET_KEY,
		algorithms=[config.JWT_ALGORITHM],
		options={"require": ["sub", "iat", "exp"]},
	)
	if not isinstance(claims.get("sub"), str) or not claims["sub"]:
		raise jwt.InvalidTokenError("Invalid subject")
	return claims