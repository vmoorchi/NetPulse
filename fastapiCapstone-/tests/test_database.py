import asyncio
from datetime import datetime, timezone

import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import database
from app.db.database import Base, get_session
from app.db.models import AlertRow, DeviceRow
from app import main


@pytest.fixture
def database_setup(tmp_path, monkeypatch):
	engine = create_engine(
		f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
		connect_args={"check_same_thread": False},
	)
	events = []

	class TrackedSession(Session):
		def commit(self):
			events.append("commit")
			super().commit()

		def rollback(self):
			events.append("rollback")
			super().rollback()

		def close(self):
			events.append("close")
			super().close()

	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine, class_=TrackedSession))
	monkeypatch.setattr(main, "engine", engine)
	yield engine, events
	engine.dispose()


async def request(app, path, events):
	messages = []

	async def receive():
		return {"type": "http.request", "body": b"", "more_body": False}

	async def send(message):
		if message["type"] == "http.response.start":
			events.append(f"response:{message['status']}")
		messages.append(message)

	scope = {
		"type": "http",
		"asgi": {"version": "3.0", "spec_version": "2.3"},
		"http_version": "1.1",
		"method": "GET",
		"scheme": "http",
		"path": path,
		"raw_path": path.encode(),
		"query_string": b"",
		"root_path": "",
		"headers": [],
		"server": ("testserver", 80),
		"client": ("testclient", 1234),
	}
	await app(scope, receive, send)
	return messages


def test_startup_creates_tables_and_scoped_session_finishes_before_response(database_setup):
	engine, events = database_setup

	async def run():
		async with main.app.router.lifespan_context(main.app):
			assert set(inspect(engine).get_table_names()) == {"devices", "alerts", "users"}
			await request(main.app, "/health", events)

	asyncio.run(run())
	assert events == ["commit", "close", "response:200"]
	assert set(inspect(engine).get_columns("devices")[i]["name"] for i in range(5)) == {
		"device_id", "name", "device_type", "ip_address", "status",
	}
	assert {column["name"] for column in inspect(engine).get_columns("alerts")} == {
		"id", "device_id", "message", "timestamp",
	}


def test_session_commits_and_rolls_back_before_response(database_setup):
	engine, events = database_setup
	Base.metadata.create_all(bind=engine)
	test_app = FastAPI()

	@test_app.get("/write")
	def write(session: Session = Depends(get_session, scope="function")):
		session.add(DeviceRow(
			device_id="router-01",
			name="Router",
			device_type="router",
			ip_address="192.0.2.1",
			status="online",
		))
		session.add(AlertRow(
			device_id="router-01",
			message="Device router-01 went offline.",
			timestamp=datetime.now(timezone.utc),
		))
		return {"ok": True}

	@test_app.get("/error")
	def error(session: Session = Depends(get_session, scope="function")):
		session.add(DeviceRow(
			device_id="rolled-back",
			name="Router",
			device_type="router",
			ip_address="192.0.2.2",
			status="online",
		))
		session.flush()
		raise ValueError("route failed")

	asyncio.run(request(test_app, "/write", events))
	assert events == ["commit", "close", "response:200"]
	with Session(engine) as session:
		assert session.get(DeviceRow, "router-01") is not None
		assert len(session.scalars(select(AlertRow)).all()) == 1

	events.clear()
	with pytest.raises(IntegrityError):
		asyncio.run(request(test_app, "/write", events))
	assert events == ["commit", "rollback", "close", "response:500"]

	events.clear()
	with pytest.raises(ValueError, match="route failed"):
		asyncio.run(request(test_app, "/error", events))
	assert events == ["rollback", "close", "response:500"]
	with Session(engine) as session:
		assert session.get(DeviceRow, "rolled-back") is None
