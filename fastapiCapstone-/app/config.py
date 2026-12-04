import os
import secrets
from typing import Final
from urllib.parse import urlsplit

from dotenv import load_dotenv


load_dotenv()

JWT_SECRET_KEY: Final[str] = os.getenv("JWT_SECRET_KEY", "").strip() or secrets.token_urlsafe(64)
JWT_ALGORITHM: Final[str] = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES: Final[int] = 30


def _parse_cors_origins(value: str) -> tuple[str, ...]:
	origins = tuple(origin.strip() for origin in value.split(",") if origin.strip())
	for origin in origins:
		parsed = urlsplit(origin)
		if (
			origin == "*"
			or parsed.scheme not in {"http", "https"}
			or not parsed.netloc
			or parsed.path
			or parsed.query
			or parsed.fragment
			or parsed.username is not None
			or parsed.password is not None
		):
			raise ValueError("CORS_ORIGINS must contain explicit HTTP(S) origins only")
	return origins


CORS_ORIGINS: Final[tuple[str, ...]] = _parse_cors_origins(os.getenv(
		"CORS_ORIGINS",
		"http://localhost:5173,http://127.0.0.1:5173",
	))