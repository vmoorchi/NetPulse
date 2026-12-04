import asyncio
import json
import logging
import re
import uuid

import pytest
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request
from starlette.responses import Response
from structlog.contextvars import bind_contextvars, clear_contextvars, get_contextvars

from app import main
from app.db import database
from app.logging_config import device_id_fingerprint


@pytest.fixture
def application_database(sqlite_engine, monkeypatch, test_admin_auth):
	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine))
	monkeypatch.setattr(main, "engine", sqlite_engine)


async def send_request(path, headers=()):
	messages = []
	disconnected = asyncio.Event()
	delivered = False

	async def receive():
		nonlocal delivered
		if not delivered:
			delivered = True
			return {"type": "http.request", "body": b"", "more_body": False}
		await disconnected.wait()
		return {"type": "http.disconnect"}

	async def send(message):
		messages.append(message)
		if message["type"] == "http.response.body" and not message.get("more_body", False):
			disconnected.set()

	scope = {
		"type": "http",
		"asgi": {"version": "3.0", "spec_version": "2.3"},
		"http_version": "1.1",
		"method": "GET",
		"scheme": "http",
		"path": path,
		"raw_path": path.encode("ascii"),
		"query_string": b"",
		"root_path": "",
		"headers": [(b"x-request-id", value) for value in headers],
		"server": ("testserver", 80),
		"client": ("testclient", 1234),
	}
	await main.app(scope, receive, send)
	start = next(message for message in messages if message["type"] == "http.response.start")
	response_headers = dict(start["headers"])
	body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
	return start["status"], response_headers[b"x-request-id"].decode("ascii"), json.loads(body)


@pytest.mark.parametrize("value", [b"a", b"abc_X-09", b"A" * 64])
def test_valid_request_ids_are_echoed_and_logged(application_database, caplog, value):
	caplog.set_level(logging.WARNING, logger="netpulse.http")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			return await send_request("/devices/missing", [value])

	status, request_id, body = asyncio.run(run())
	assert status == 404
	assert body == {"detail": "Device 'missing' was not found"}
	assert request_id == value.decode("ascii")
	log = json.loads(next(record.getMessage() for record in caplog.records
							if record.name == "netpulse.http" and record.levelno == logging.WARNING))
	assert log["request_id"] == request_id


@pytest.mark.parametrize(
	"headers",
	[(), (b"",), (b"A" * 65,), (b"bad.value",), (b"bad value",),
	 (b"\xff",), (b"safe-id", b"second-id")],
)
def test_invalid_or_missing_ids_are_replaced(application_database, caplog, headers):
	caplog.set_level(logging.WARNING, logger="netpulse.http")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			return await send_request("/devices/missing", headers)

	status, request_id, _ = asyncio.run(run())
	assert status == 404
	assert re.fullmatch(r"[0-9a-f]{32}", request_id)
	assert uuid.UUID(hex=request_id).version == 4
	logs = [json.loads(record.getMessage()) for record in caplog.records
			if record.name == "netpulse.http" and record.levelno == logging.WARNING]
	assert len(logs) == 1
	assert logs[0]["request_id"] == request_id
	assert "bad.value" not in caplog.text
	assert "safe-id" not in caplog.text


def test_concurrent_requests_have_isolated_context(application_database, caplog):
	caplog.set_level(logging.WARNING, logger="netpulse.http")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			return await asyncio.gather(
				send_request("/devices/missing-one", [b"request-one"]),
				send_request("/devices/missing-two", [b"request-two"]),
			)

	responses = asyncio.run(run())
	assert [response[1] for response in responses] == ["request-one", "request-two"]
	logs = [json.loads(record.getMessage()) for record in caplog.records
			if record.name == "netpulse.http" and record.levelno == logging.WARNING]
	assert {(log["device_id"], log["request_id"]) for log in logs} == {
		(device_id_fingerprint("missing-one"), "request-one"),
		(device_id_fingerprint("missing-two"), "request-two"),
	}


def test_middleware_clears_context_on_success_and_exception():
	request = Request({
		"type": "http",
		"method": "GET",
		"path": "/",
		"headers": [(b"x-request-id", b"request-123")],
	})

	async def run():
		bind_contextvars(stale="secret")

		async def success(_request):
			assert get_contextvars() == {"request_id": "request-123"}
			return Response()

		response = await main.request_id_middleware(request, success)
		assert response.headers["X-Request-ID"] == "request-123"
		assert get_contextvars() == {}

		async def fail(_request):
			assert get_contextvars() == {"request_id": "request-123"}
			raise RuntimeError("request failed")

		with pytest.raises(RuntimeError, match="request failed"):
			await main.request_id_middleware(request, fail)
		assert get_contextvars() == {}

	try:
		asyncio.run(run())
	finally:
		clear_contextvars()
