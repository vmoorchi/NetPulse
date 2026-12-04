import io
import json
import logging
import re
import uuid
from collections.abc import Iterator
from datetime import datetime

import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import main
from app.db.database import get_session
from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


@pytest.fixture
def log_stream() -> Iterator[io.StringIO]:
	with io.StringIO() as stream:
		yield stream


@pytest.fixture
def client(sqlite_engine, monkeypatch, log_stream, test_admin_auth) -> Iterator[TestClient]:
	test_sessions = sessionmaker(bind=sqlite_engine)
	monkeypatch.setattr(main, "engine", sqlite_engine)
	netpulse_logger = logging.getLogger("netpulse")
	handler = logging.StreamHandler(log_stream)
	handler.setFormatter(logging.Formatter("%(message)s"))
	monkeypatch.setattr(netpulse_logger, "handlers", [handler])
	monkeypatch.setattr(netpulse_logger, "level", logging.INFO)
	monkeypatch.setattr(netpulse_logger, "propagate", False)
	original_logging_config = structlog.get_config()

	def override_get_session() -> Iterator[Session]:
		session = test_sessions()
		try:
			yield session
			session.commit()
		except BaseException:
			session.rollback()
			raise
		finally:
			session.close()

	main.app.dependency_overrides[get_session] = override_get_session
	try:
		with TestClient(main.app) as test_client:
			yield test_client
	finally:
		main.app.dependency_overrides.clear()
		structlog.configure(**original_logging_config)
		handler.close()


@pytest.mark.parametrize(
	"header,expected",
	[(None, None), ("request_123", "request_123"), ("invalid.id", None)],
)
def test_request_id_and_rendered_json(client, log_stream, header, expected):
	headers = {} if header is None else {"X-Request-ID": header}
	response = client.get("/health", headers=headers)
	assert response.status_code == 200
	request_id = response.headers["X-Request-ID"]
	if expected is None:
		assert re.fullmatch(r"[0-9a-f]{32}", request_id)
		assert uuid.UUID(hex=request_id).version == 4
	else:
		assert request_id == expected

	output = log_stream.getvalue()
	events = [json.loads(line) for line in output.splitlines()]
	assert len(events) == 1
	event = events[0]
	assert event["event"] == "request_completed"
	assert event["level"] == "info"
	assert event["request_id"] == request_id
	assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
	assert event["status_code"] == 200
	if header == "invalid.id":
		assert header not in output


def test_redaction_in_rendered_json_with_client_logging(client, log_stream):
	structlog.get_logger("netpulse.test").info(
		"redaction_demo", token="DEMO-DO-NOT-USE", device_id="RTR-TEST"
	)
	output = log_stream.getvalue()
	event = json.loads(output)
	assert event["token"] == "***"
	assert event["device_id"] == "RTR-TEST"
	assert "DEMO-DO-NOT-USE" not in output


def test_device_alert_persists_and_errors_keep_their_contract(client, sqlite_engine):
	device = {
		"device_id": "router-01",
		"name": "Router",
		"device_type": "router",
		"ip_address": "192.0.2.1",
	}
	created = client.post(
		"/devices", json=device, headers={"X-Request-ID": "register-router"},
	)
	assert created.status_code == 201
	assert created.headers["X-Request-ID"] == "register-router"
	assert created.json() == {**device, "status": "online"}
	with Session(sqlite_engine) as session:
		stored = session.get(DeviceRow, "router-01")
		assert (stored.name, stored.device_type, stored.ip_address, stored.status) == (
			"Router", "router", "192.0.2.1", "online",
		)
	duplicate = client.post("/devices", json=device)
	assert duplicate.status_code == 409
	assert duplicate.json() == {"detail": "Device 'router-01' already exists"}
	missing = client.get("/devices/missing")
	assert missing.status_code == 404
	assert missing.json() == {"detail": "Device 'missing' was not found"}

	for _ in range(2):
		response = client.patch("/devices/router-01/status", json={"status": "offline"})
		assert response.status_code == 200
		assert response.json() == {**device, "status": "offline"}

	alerts = client.get("/alerts")
	assert alerts.status_code == 200
	assert len(alerts.json()) == 1
	assert alerts.json()[0]["device_id"] == "router-01"
	assert alerts.json()[0]["message"] == "Device router-01 went offline."
	with Session(sqlite_engine) as session:
		assert session.get(DeviceRow, "router-01").status == "offline"
		assert len(session.scalars(select(AlertRow)).all()) == 1


def test_testclient_override_rolls_back_failed_alert(client, sqlite_engine, monkeypatch):
	assert client.post("/devices", json={
		"device_id": "router-01", "name": "Router",
		"device_type": "router", "ip_address": "192.0.2.1",
	}).status_code == 201
	save_alert = SQLAlchemyDeviceRepository.save_alert

	def fail_after_staging(repository, alert):
		save_alert(repository, alert)
		raise RuntimeError("test failure")

	monkeypatch.setattr(SQLAlchemyDeviceRepository, "save_alert", fail_after_staging)
	with pytest.raises(RuntimeError, match="test failure"):
		client.patch("/devices/router-01/status", json={"status": "offline"})
	with Session(sqlite_engine) as session:
		assert session.get(DeviceRow, "router-01").status == "online"
		assert session.scalars(select(AlertRow)).all() == []


@pytest.mark.parametrize(
	"field,value",
	[
		("name", ""),
		("name", " \t "),
		("device_type", "modem"),
		("ip_address", "not-an-ip"),
		("ip_address", "::1"),
	],
)
def test_device_registration_rejects_invalid_fields(client, field, value):
	device = {
		"device_id": "router-invalid",
		"name": "Router",
		"device_type": "router",
		"ip_address": "192.0.2.1",
	}
	response = client.post(
		"/devices", json={**device, field: value},
		headers={"X-Request-ID": "invalid-registration"},
	)
	assert response.status_code == 422
	assert response.headers["X-Request-ID"] == "invalid-registration"
	assert response.json()["detail"]
	assert any(error["loc"] == ["body", field] for error in response.json()["detail"])
