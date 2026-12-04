from datetime import datetime, timedelta, timezone
import json

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import config, main
from app.db import database
from app.db.models import UserRow
from app.security import create_access_token, hash_password


@pytest.fixture
def auth_client(sqlite_engine, monkeypatch):
	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine))
	monkeypatch.setattr(main, "engine", sqlite_engine)
	monkeypatch.setattr(
		config, "JWT_SECRET_KEY", "isolated-test-signing-secret-long-enough-for-hmac-algorithms"
	)
	main.app.dependency_overrides.clear()
	try:
		with TestClient(main.app) as client:
			yield client
	finally:
		main.app.dependency_overrides.clear()


def add_user(engine, username: str, password: str, role: str = "viewer") -> int:
	with Session(engine) as session:
		user = UserRow(
			username=username,
			hashed_password=hash_password(password),
			role=role,
		)
		session.add(user)
		session.commit()
		return user.id


def login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
	response = client.post("/auth/login", json={"username": username, "password": password})
	assert response.status_code == 200
	return {"Authorization": f"Bearer {response.json()['access_token']}"}


def signed_token(claims: dict, algorithm: str = "HS256") -> str:
	return jwt.encode(claims, config.JWT_SECRET_KEY, algorithm=algorithm)


def test_login_profile_and_route_authorization_matrix(auth_client, sqlite_engine):
	admin_id = add_user(sqlite_engine, "admin", "admin-pass", "admin")
	add_user(sqlite_engine, "viewer", "viewer-pass", "viewer")
	admin_headers = login_headers(auth_client, "admin", "admin-pass")
	viewer_headers = login_headers(auth_client, "viewer", "viewer-pass")

	profile = auth_client.get("/auth/me", headers=admin_headers)
	assert profile.status_code == 200
	assert profile.json()["id"] == admin_id
	assert profile.json()["username"] == "admin"
	assert profile.json()["role"] == "admin"
	assert profile.json()["is_active"] is True
	assert "hashed_password" not in profile.json()
	assert "password" not in profile.json()

	device = {
		"device_id": "router-auth",
		"name": "Auth router",
		"device_type": "router",
		"ip_address": "192.0.2.10",
	}
	assert auth_client.post("/devices", json=device, headers=admin_headers).status_code == 201
	assert auth_client.get("/devices", headers=viewer_headers).status_code == 200
	assert auth_client.get("/alerts", headers=viewer_headers).status_code == 200
	assert auth_client.get("/analytics/devices", headers=viewer_headers).status_code == 200
	assert auth_client.get("/devices/router-auth/probe", headers=viewer_headers).status_code == 200
	assert auth_client.post(
		"/devices", json={**device, "device_id": "viewer-write"}, headers=viewer_headers,
	).status_code == 403
	assert auth_client.patch(
		"/devices/router-auth/status", json={"status": "offline"}, headers=viewer_headers,
	).status_code == 403
	assert auth_client.patch(
		"/devices/router-auth/status", json={"status": "offline"}, headers=admin_headers,
	).status_code == 200

	with Session(sqlite_engine) as session, session.begin():
		session.scalar(select(UserRow).where(UserRow.id == admin_id)).role = "viewer"
	assert auth_client.post(
		"/devices", json={**device, "device_id": "changed-role"}, headers=admin_headers,
	).status_code == 403


@pytest.mark.parametrize("username,password", [
	("absent", "wrong-password"),
	("existing", "wrong-password"),
])
def test_invalid_login_is_generic_and_password_is_not_logged(
	auth_client, sqlite_engine, caplog, username, password,
):
	user_id = add_user(sqlite_engine, "existing", "correct-password")
	if username == "existing":
		with Session(sqlite_engine) as session, session.begin():
			session.get(UserRow, user_id).hashed_password = "not-a-valid-password-hash"

	response = auth_client.post(
		"/auth/login", json={"username": username, "password": password},
	)
	assert response.status_code == 401
	assert response.headers["WWW-Authenticate"] == "Bearer"
	assert response.json() == {"detail": "Invalid username or password"}
	assert password not in response.text
	assert password not in caplog.text


def test_login_rejects_bad_password_and_unknown_user_without_hash_failure(auth_client, sqlite_engine):
	user_id = add_user(sqlite_engine, "malformed", "some-password")
	with Session(sqlite_engine) as session, session.begin():
		session.get(UserRow, user_id).hashed_password = "{invalid"
	response = auth_client.post(
		"/auth/login", json={"username": "malformed", "password": "attempt"},
	)
	assert response.status_code == 401
	assert response.json() == {"detail": "Invalid username or password"}


def test_missing_expired_tampered_and_incomplete_tokens_are_rejected(auth_client, sqlite_engine):
	user_id = add_user(sqlite_engine, "token-user", "token-pass")
	device = {
		"device_id": "unauth-write",
		"name": "Router",
		"device_type": "router",
		"ip_address": "192.0.2.11",
	}
	assert auth_client.post("/devices", json=device).status_code == 401
	assert auth_client.patch(
		"/devices/unauth-write/status", json={"status": "offline"},
	).status_code == 401
	for path in ("/devices", "/alerts", "/analytics/devices"):
		response = auth_client.get(path)
		assert response.status_code == 401
		assert response.headers["WWW-Authenticate"] == "Bearer"
	missing = auth_client.get("/auth/me")
	assert missing.status_code == 401
	assert missing.headers["WWW-Authenticate"] == "Bearer"

	now = datetime.now(timezone.utc)
	base_claims = {
		"sub": str(user_id),
		"iat": now,
		"exp": now + timedelta(minutes=5),
	}
	valid_token = create_access_token(str(user_id))
	parts = valid_token.split(".")
	parts[2] = "A" * len(parts[2])
	invalid_tokens = ["not-a-jwt", ".".join(parts)]
	invalid_tokens.append(signed_token({**base_claims, "exp": now - timedelta(seconds=1)}))
	invalid_tokens.append(signed_token(base_claims, algorithm="HS384"))
	for required_claim in ("sub", "iat", "exp"):
		invalid_tokens.append(signed_token({key: value for key, value in base_claims.items() if key != required_claim}))

	for token in invalid_tokens:
		response = auth_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
		assert response.status_code == 401
		assert response.headers["WWW-Authenticate"] == "Bearer"
		assert response.json() == {"detail": "Invalid authentication credentials"}


def test_inactive_and_deleted_users_invalidate_existing_tokens(auth_client, sqlite_engine):
	user_id = add_user(sqlite_engine, "revoked", "revoked-pass")
	headers = {"Authorization": f"Bearer {create_access_token(str(user_id))}"}
	with Session(sqlite_engine) as session, session.begin():
		session.get(UserRow, user_id).is_active = False
	assert auth_client.get("/auth/me", headers=headers).status_code == 401

	with Session(sqlite_engine) as session, session.begin():
		user = session.get(UserRow, user_id)
		user.is_active = True
		session.delete(user)
	assert auth_client.get("/auth/me", headers=headers).status_code == 401


def test_validation_bounds_hide_input_and_cors_security_headers(auth_client, sqlite_engine):
	allowed_origin = config.CORS_ORIGINS[0]
	assert auth_client.post("/auth/login", json={"username": "missing", "password": "wrong"}).status_code == 401
	assert auth_client.get("/docs").status_code == 200
	assert auth_client.get("/redoc").status_code == 200
	assert auth_client.get("/openapi.json").status_code == 200
	response = auth_client.get("/health")
	assert response.status_code == 200
	assert response.headers["X-Content-Type-Options"] == "nosniff"
	assert response.headers["X-Frame-Options"] == "DENY"
	assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

	preflight = auth_client.options("/devices", headers={
		"Origin": allowed_origin,
		"Access-Control-Request-Method": "POST",
		"Access-Control-Request-Headers": "authorization,content-type,x-request-id",
	})
	assert preflight.status_code == 200
	assert preflight.headers["Access-Control-Allow-Origin"] == allowed_origin
	assert "authorization" in preflight.headers["Access-Control-Allow-Headers"].lower()
	assert preflight.headers["X-Content-Type-Options"] == "nosniff"
	assert preflight.headers["X-Frame-Options"] == "DENY"
	assert preflight.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
	denied = auth_client.options("/devices", headers={
		"Origin": "https://untrusted.invalid",
		"Access-Control-Request-Method": "GET",
	})
	assert "Access-Control-Allow-Origin" not in denied.headers

	long_password = "sensitive-password-value" * 50
	invalid_login = auth_client.post(
		"/auth/login", json={"username": "x", "password": long_password},
	)
	assert invalid_login.status_code == 422
	assert long_password not in invalid_login.text

	admin_id = add_user(sqlite_engine, "bounds-admin", "pass", "admin")
	headers = {"Authorization": f"Bearer {create_access_token(str(admin_id))}"}
	long_id = "x" * 129
	invalid_device = auth_client.post("/devices", headers=headers, json={
		"device_id": long_id, "name": "Router", "device_type": "router",
		"ip_address": "192.0.2.1",
	})
	assert invalid_device.status_code == 422
	assert long_id not in invalid_device.text
	assert auth_client.get("/devices", params={"search": "x" * 129}, headers=headers).status_code == 422


@pytest.mark.parametrize("origins", ["*", "https://example.invalid/path", "file://example.invalid"])
def test_cors_configuration_requires_explicit_http_origins(origins):
	with pytest.raises(ValueError, match=r"explicit HTTP\(S\) origins"):
		config._parse_cors_origins(origins)