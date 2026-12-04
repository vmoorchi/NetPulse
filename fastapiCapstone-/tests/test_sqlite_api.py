import asyncio
import json
import logging

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app import main
from app.db import database
from app.db.database import get_session
from app.dependencies import get_device_repository, get_device_service
from app.logging_config import device_id_fingerprint
from app.repositories.contracts import DeviceRepository
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService


@pytest.fixture
def api_database(sqlite_engine, monkeypatch, test_admin_auth):
	events = []

	class TrackedSession(Session):
		def __init__(self, *args, **kwargs):
			super().__init__(*args, **kwargs)
			events.append("open")

		def commit(self):
			events.append("commit")
			super().commit()

		def rollback(self):
			events.append("rollback")
			super().rollback()

		def close(self):
			events.append("close")
			super().close()

	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine, class_=TrackedSession))
	monkeypatch.setattr(main, "engine", sqlite_engine)
	return events


async def request(method, path, body=None, events=None, request_id=None, query_string=b""):
	messages = []
	payload = b"" if body is None else json.dumps(body).encode()

	async def receive():
		return {"type": "http.request", "body": payload, "more_body": False}

	async def send(message):
		if message["type"] == "http.response.start" and events is not None:
			events.append(f"response:{message['status']}")
		messages.append(message)

	scope = {
		"type": "http",
		"asgi": {"version": "3.0", "spec_version": "2.3"},
		"http_version": "1.1",
		"method": method,
		"scheme": "http",
		"path": path,
		"raw_path": path.encode(),
		"query_string": query_string,
		"root_path": "",
		"headers": [(b"content-type", b"application/json")],
		"server": ("testserver", 80),
		"client": ("testclient", 1234),
	}
	if request_id is not None:
		scope["headers"].append((b"x-request-id", request_id.encode("ascii")))
	await main.app(scope, receive, send)
	status = next(message["status"] for message in messages if message["type"] == "http.response.start")
	content = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
	return status, json.loads(content) if content else None


def test_sqlite_endpoints_and_persistence(api_database):
	async def run():
		device = {
			"device_id": "router-01",
			"name": "Main router",
			"device_type": "router",
			"ip_address": "192.168.1.10",
		}
		async with main.app.router.lifespan_context(main.app):
			status, created = await request("POST", "/devices", device, api_database)
			assert status == 201
			assert created == {**device, "status": "online"}
			assert api_database == ["open", "commit", "close", "response:201"]
			api_database.clear()
			assert (await request("GET", "/devices/router-01")) == (200, created)
			assert (await request("GET", "/devices")) == (200, [created])

			assert (await request("POST", "/devices", device))[0] == 409
			assert (await request("POST", "/devices", {**device, "device_id": "invalid", "ip_address": "::1"}))[0] == 422
			assert (await request("GET", "/devices/missing"))[0] == 404
			assert (await request("PATCH", "/devices/missing/status", {"status": "offline"}))[0] == 404
			assert (await request("PATCH", "/devices/router-01/status", {"status": "invalid"}))[0] == 422
			assert (await request("GET", "/alerts"))[1] == []
			offline_device = {**device, "device_id": "switch-01", "device_type": "switch", "status": "offline"}
			assert (await request("POST", "/devices", offline_device))[0] == 201
			assert (await request("GET", "/alerts"))[1] == []
			status, updated = await request("PATCH", "/devices/router-01/status", {"status": "offline"})
			assert status == 200
			assert updated == {**created, "status": "offline"}
			assert (await request("PATCH", "/devices/router-01/status", {"status": "offline"}))[0] == 200
			alerts = (await request("GET", "/alerts"))[1]
			assert len(alerts) == 1
			assert alerts[0]["device_id"] == "router-01"
			assert alerts[0]["message"] == "Device router-01 went offline."
			assert alerts[0]["timestamp"].endswith("Z")
			assert (await request("GET", "/devices/summary")) == (200, {
				"total_devices": 2,
				"online_count": 0,
				"offline_count": 2,
				"device_types": ["router", "switch"],
			})
			assert (await request("GET", "/devices/router-01/probe"))[1] == {
				"device_id": "router-01", "reachable": True, "simulated": True,
			}
			assert (await request("GET", "/devices/missing/probe"))[0] == 404
			assert len((await request("GET", "/alerts"))[1]) == 1

		async with main.app.router.lifespan_context(main.app):
			assert (await request("GET", "/devices/router-01"))[1]["status"] == "offline"
			assert len((await request("GET", "/devices"))[1]) == 2
			assert len((await request("GET", "/alerts"))[1]) == 1

	asyncio.run(run())


def test_shared_function_scoped_dependency_cache(api_database):
	original_routes = main.app.router.routes[:]

	@main.app.get("/test-dependency-sharing")
	def check_shared(
		repository: DeviceRepository = Depends(get_device_repository),
		service: DeviceService = Depends(get_device_service),
		session: Session = Depends(get_session, scope="function"),
	):
		return {
			"same_repository": service._repository is repository,
			"same_session": repository._session is session,
		}

	try:
		async def run():
			async with main.app.router.lifespan_context(main.app):
				return await request("GET", "/test-dependency-sharing", events=api_database)

		status, result = asyncio.run(run())
		assert status == 200
		assert result == {"same_repository": True, "same_session": True}
		assert api_database == ["open", "commit", "close", "response:200"]
	finally:
		main.app.router.routes[:] = original_routes


def test_failed_response_rolls_back_device_and_alert(api_database):
	original_routes = main.app.router.routes[:]

	@main.app.get("/test-rollback")
	def fail_after_update(
		service: DeviceService = Depends(get_device_service),
	):
		service.update_status("router-01", "offline")
		raise RuntimeError("request failed")

	try:
		async def run():
			async with main.app.router.lifespan_context(main.app):
				assert (await request("POST", "/devices", {
					"device_id": "router-01", "name": "Router",
					"device_type": "router", "ip_address": "192.0.2.1",
				}))[0] == 201
				api_database.clear()
				with pytest.raises(RuntimeError, match="request failed"):
					await request("GET", "/test-rollback", events=api_database)
				assert api_database == ["open", "rollback", "close", "response:500"]
				assert (await request("GET", "/devices/router-01"))[1]["status"] == "online"
				assert (await request("GET", "/alerts"))[1] == []

		asyncio.run(run())
	finally:
		main.app.router.routes[:] = original_routes


def test_http_logging_preserves_registration_and_missing_responses(api_database, caplog):
	caplog.set_level(logging.INFO, logger="netpulse")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			created = await request("POST", "/devices", {
				"device_id": "router-01", "name": "Sensitive name",
				"device_type": "router", "ip_address": "192.0.2.1",
			})
			missing = await request("GET", "/devices/missing")
			return created, missing

	created, missing = asyncio.run(run())
	assert created[0] == 201
	assert created[1]["device_id"] == "router-01"
	assert missing == (404, {"detail": "Device 'missing' was not found"})
	logged = [json.loads(record.getMessage()) for record in caplog.records
			if record.name.startswith("netpulse.")
			and json.loads(record.getMessage())["event"] != "request_completed"]
	assert [(event["event"], event["level"], event["device_id"]) for event in logged] == [
		("device_registration_requested", "info", device_id_fingerprint("router-01")),
		("device_registered", "info", device_id_fingerprint("router-01")),
		("device_error", "warning", device_id_fingerprint("missing")),
	]
	assert logged[0]["request_id"] == logged[1]["request_id"]
	assert set(logged[2]) == {"event", "level", "timestamp", "device_id", "request_id", "error_type"}
	assert logged[2]["error_type"] == "DeviceNotFoundError"
	assert "Sensitive name" not in caplog.text


def test_workflow_events_are_correlated_and_match_transitions(api_database, caplog):
	caplog.set_level(logging.INFO, logger="netpulse")
	device = {
		"device_id": "router-01",
		"name": "Private device name",
		"device_type": "router",
		"ip_address": "192.0.2.1",
	}

	async def run():
		async with main.app.router.lifespan_context(main.app):
			assert (await request("POST", "/devices", device, request_id="create-1"))[0] == 201
			assert (await request("POST", "/devices", device, request_id="duplicate-1"))[0] == 409
			assert (await request("POST", "/devices", {**device, "ip_address": "::1"},
								request_id="invalid-1"))[0] == 422
			assert (await request("PATCH", "/devices/router-01/status", {"status": "offline"},
								request_id="offline-1"))[0] == 200
			assert (await request("PATCH", "/devices/router-01/status", {"status": "offline"},
								request_id="repeat-1"))[0] == 200
			assert (await request("PATCH", "/devices/router-01/status", {"status": "online"},
								request_id="online-1"))[0] == 200
			assert (await request("PATCH", "/devices/missing/status", {"status": "offline"},
								request_id="missing-1"))[0] == 404
			assert len((await request("GET", "/alerts"))[1]) == 1

	asyncio.run(run())
	completions = [json.loads(record.getMessage()) for record in caplog.records
				   if record.name == "netpulse.http"
				   and json.loads(record.getMessage())["event"] == "request_completed"]
	assert [(item["request_id"], item["status_code"]) for item in completions[:-1]] == [
		("create-1", 201), ("duplicate-1", 409), ("invalid-1", 422),
		("offline-1", 200), ("repeat-1", 200), ("online-1", 200), ("missing-1", 404),
	]
	assert completions[-1]["path"] == "/alerts"
	logged = [json.loads(record.getMessage()) for record in caplog.records
			if record.name.startswith("netpulse.")
			and json.loads(record.getMessage())["event"] != "request_completed"]
	assert [(item["event"], item["request_id"]) for item in logged] == [
		("device_registration_requested", "create-1"),
		("device_registered", "create-1"),
		("device_registration_requested", "duplicate-1"),
		("device_error", "duplicate-1"),
		("device_status_changed", "offline-1"),
		("offline_alert_created", "offline-1"),
		("device_status_changed", "online-1"),
		("device_error", "missing-1"),
	]
	assert (logged[4]["previous_status"], logged[4]["status"]) == ("online", "offline")
	assert (logged[6]["previous_status"], logged[6]["status"]) == ("offline", "online")
	assert [item["error_type"] for item in logged if item["event"] == "device_error"] == [
		"DeviceAlreadyExistsError", "DeviceNotFoundError",
	]
	assert all(item["device_id"] == device_id_fingerprint(
		"missing" if item["request_id"] == "missing-1" else "router-01"
	) for item in logged)
	assert "Private device name" not in caplog.text


def test_alert_write_failure_rolls_back_without_alert_created_event(api_database, caplog, monkeypatch):
	caplog.set_level(logging.INFO, logger="netpulse")
	original_save_alert = SQLAlchemyDeviceRepository.save_alert

	def fail_after_staging_alert(repository, alert):
		original_save_alert(repository, alert)
		raise RuntimeError("injected alert write failure")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			device = {
				"device_id": "router-01",
				"name": "Router",
				"device_type": "router",
				"ip_address": "192.0.2.1",
			}
			assert (await request("POST", "/devices", device))[0] == 201
			caplog.clear()
			api_database.clear()
			with monkeypatch.context() as patch:
				patch.setattr(SQLAlchemyDeviceRepository, "save_alert", fail_after_staging_alert)
				with pytest.raises(RuntimeError, match="injected alert write failure"):
					await request("PATCH", "/devices/router-01/status", {"status": "offline"},
								request_id="failed-1")
			assert api_database == ["open", "rollback", "close"]
			assert (await request("GET", "/devices/router-01"))[1]["status"] == "online"
			assert (await request("GET", "/alerts"))[1] == []

	asyncio.run(run())
	logged = [json.loads(record.getMessage()) for record in caplog.records
			if record.name.startswith("netpulse.")
			and json.loads(record.getMessage())["event"] == "device_status_changed"]
	assert [(item["event"], item["request_id"]) for item in logged] == [
		("device_status_changed", "failed-1"),
	]


def test_request_completion_timing_paths_and_errors(api_database, caplog):
	caplog.set_level(logging.INFO, logger="netpulse")
	original_routes = main.app.router.routes[:]

	@main.app.get("/test-timing/{item_id}")
	async def timed_route(item_id: str):
		await asyncio.sleep(0.02)
		return {"item_id": item_id}

	@main.app.get("/test-error")
	async def failing_route():
		raise RuntimeError("password=secret database://user:password@host/token")

	try:
		async def run():
			async with main.app.router.lifespan_context(main.app):
				assert (await request(
					"GET", "/test-timing/private-id", request_id="timed-1",
					query_string=b"token=secret-query",
				))[0] == 200
				assert (await request("GET", "/does-not-exist", request_id="unmatched-1"))[0] == 404
				assert (await request("GET", "/devices/missing", request_id="missing-1"))[0] == 404
				with pytest.raises(RuntimeError, match="password=secret"):
					await request("GET", "/test-error", request_id="error-1")

		asyncio.run(run())
	finally:
		main.app.router.routes[:] = original_routes

	logged = [json.loads(record.getMessage()) for record in caplog.records
			if record.name.startswith("netpulse.")]
	completed = [item for item in logged if item["event"] == "request_completed"]
	assert [(item["request_id"], item["path"], item["status_code"]) for item in completed] == [
		("timed-1", "/test-timing/{item_id}", 200),
		("unmatched-1", "/does-not-exist", 404),
		("missing-1", "/devices/{device_id}", 404),
		("error-1", "/test-error", 500),
	]
	assert all(item["method"] == "GET" and item["level"] == "info" for item in completed)
	assert all(isinstance(item["duration_ms"], (int, float)) and item["duration_ms"] >= 0
			   for item in completed)
	assert completed[0]["duration_ms"] >= 15
	failures = [item for item in logged if item["event"] == "request_failed"]
	assert len(failures) == 1
	assert failures[0]["level"] == "error"
	assert failures[0]["request_id"] == "error-1"
	assert failures[0]["error_type"] == "RuntimeError"
	assert "failing_route" in failures[0]["exception"]
	assert "secret" not in caplog.text
	assert "database://" not in caplog.text
	assert "private-id" not in caplog.text
