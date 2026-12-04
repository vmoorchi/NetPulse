from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import config, main
from app.db import database
from app.db.database import Base
from app.db.models import AlertRow, DeviceRow, UserRow
from app.security import verify_password
from scripts.seed_users import get_demo_passwords, seed_users


ADMIN_PASSWORD = "isolated-admin-password-2026"
VIEWER_PASSWORD = "isolated-viewer-password-2026"


def test_seed_is_idempotent_and_preserves_existing_device_alert_and_users(sqlite_engine):
	engine = sqlite_engine
	Base.metadata.create_all(bind=engine)
	with Session(engine) as session, session.begin():
		session.add(DeviceRow(
			device_id="preserved-device", name="Keep device", device_type="router",
			ip_address="192.0.2.40", status="offline",
		))
		session.add(AlertRow(
			device_id="preserved-device", message="Keep alert",
			timestamp=datetime(2026, 12, 4, tzinfo=timezone.utc),
		))

	with Session(engine) as session, session.begin():
		assert seed_users(session, ADMIN_PASSWORD, VIEWER_PASSWORD) == (2, 0)
	with Session(engine) as session, session.begin():
		assert seed_users(session, "different-admin-password", "different-viewer-password") == (0, 2)

	with Session(engine) as session:
		admin = session.scalar(select(UserRow).where(UserRow.username == "admin"))
		viewer = session.scalar(select(UserRow).where(UserRow.username == "viewer"))
		assert admin.is_active is True and admin.role == "admin"
		assert viewer.is_active is True and viewer.role == "viewer"
		assert verify_password(ADMIN_PASSWORD, admin.hashed_password)
		assert verify_password(VIEWER_PASSWORD, viewer.hashed_password)
		assert not verify_password("different-admin-password", admin.hashed_password)
		assert session.scalars(select(DeviceRow)).all() == [session.get(DeviceRow, "preserved-device")]
		assert [(row.device_id, row.message) for row in session.scalars(select(AlertRow))] == [
			("preserved-device", "Keep alert"),
		]
		assert not verify_password("different-viewer-password", viewer.hashed_password)


def test_seeded_users_login_profiles_and_authorized_writes(sqlite_engine, monkeypatch):
	engine = sqlite_engine
	Base.metadata.create_all(bind=engine)
	with Session(engine) as session, session.begin():
		assert seed_users(session, ADMIN_PASSWORD, VIEWER_PASSWORD) == (2, 0)

	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
	monkeypatch.setattr(main, "engine", engine)
	monkeypatch.setattr(config, "JWT_SECRET_KEY", "isolated-seed-test-signing-secret-for-hs256")
	main.app.dependency_overrides.clear()
	try:
		with TestClient(main.app) as client:
			def authenticate(username: str, password: str) -> dict[str, str]:
				response = client.post("/auth/login", json={
					"username": username,
					"password": password,
				})
				assert response.status_code == 200
				return {"Authorization": f"Bearer {response.json()['access_token']}"}

			admin_headers = authenticate("admin", ADMIN_PASSWORD)
			viewer_headers = authenticate("viewer", VIEWER_PASSWORD)
			for headers, username, role in (
				(admin_headers, "admin", "admin"),
				(viewer_headers, "viewer", "viewer"),
			):
				profile = client.get("/auth/me", headers=headers)
				assert profile.status_code == 200
				assert (profile.json()["username"], profile.json()["role"]) == (username, role)
				assert "hashed_password" not in profile.json()

			assert client.get("/devices").status_code == 401
			assert client.get("/devices", headers={"Authorization": "Bearer invalid"}).status_code == 401
			device = {
				"device_id": "seeded-admin-device",
				"name": "Seeded admin device",
				"device_type": "router",
				"ip_address": "192.0.2.41",
			}
			assert client.post("/devices", json=device, headers=viewer_headers).status_code == 403
			assert client.patch(
				"/devices/seeded-admin-device/status",
				json={"status": "offline"},
				headers=viewer_headers,
			).status_code == 403
			assert client.post("/devices", json=device, headers=admin_headers).status_code == 201
			assert client.patch(
				"/devices/seeded-admin-device/status",
				json={"status": "offline"},
				headers=admin_headers,
			).status_code == 200
	finally:
		main.app.dependency_overrides.clear()


def test_password_settings_are_required_and_errors_do_not_echo_password(monkeypatch, capsys):
	monkeypatch.delenv("DEMO_ADMIN_PASSWORD", raising=False)
	monkeypatch.setenv("DEMO_VIEWER_PASSWORD", "viewer-secret-never-print")
	with pytest.raises(ValueError) as error:
		get_demo_passwords()
	assert "DEMO_ADMIN_PASSWORD" in str(error.value)
	assert "viewer-secret-never-print" not in str(error.value)

	monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "short")
	monkeypatch.setenv("DEMO_VIEWER_PASSWORD", "viewer-secret-never-print")
	with pytest.raises(ValueError) as error:
		get_demo_passwords()
	assert "at least 12 characters" in str(error.value)
	assert "short" not in str(error.value)
	assert capsys.readouterr().out == ""