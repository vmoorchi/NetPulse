from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app import main
from app.db import database
from app.db.models import AlertRow, DeviceRow


@pytest.fixture
def client(sqlite_engine, monkeypatch, test_admin_auth):
	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine))
	monkeypatch.setattr(main, "engine", sqlite_engine)
	with TestClient(main.app) as test_client:
		yield test_client


def test_analytics_endpoint_returns_grouped_counts_and_alert_joins(
	client, sqlite_engine,
):
	with Session(sqlite_engine) as session, session.begin():
		session.add_all([
			DeviceRow(
				device_id="router-a", name="Core router", device_type="router",
				ip_address="192.0.2.1", status="online",
			),
			DeviceRow(
				device_id="router-b", name="Backup router", device_type="router",
				ip_address="192.0.2.2", status="offline",
			),
			DeviceRow(
				device_id="switch-a", name="Floor switch", device_type="switch",
				ip_address="192.0.2.3", status="offline",
			),
			DeviceRow(
				device_id="server-a", name="Quiet server", device_type="server",
				ip_address="192.0.2.4", status="online",
			),
		])
		session.add_all([
			AlertRow(
				device_id="router-a", message="First alert",
				timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
			),
			AlertRow(
				device_id="router-a", message="Latest alert",
				timestamp=datetime(2026, 1, 3, tzinfo=timezone.utc),
			),
			AlertRow(
				device_id="switch-a", message="Switch alert",
				timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc),
			),
		])

	response = client.get(
		"/analytics/devices", headers={"X-Request-ID": "analytics-test"},
	)
	assert response.status_code == 200
	assert response.headers["X-Request-ID"] == "analytics-test"
	assert response.json() == {
		"total_devices": 4,
		"online_devices": 2,
		"offline_devices": 2,
		"counts_by_device_type": [
			{"device_type": "router", "count": 2},
			{"device_type": "switch", "count": 1},
			{"device_type": "server", "count": 1},
		],
		"counts_by_status": [
			{"status": "online", "count": 2},
			{"status": "offline", "count": 2},
		],
		"total_alerts": 3,
		"alert_counts_per_device": [
			{"device_id": "router-a", "name": "Core router", "alert_count": 2},
			{"device_id": "router-b", "name": "Backup router", "alert_count": 0},
			{"device_id": "server-a", "name": "Quiet server", "alert_count": 0},
			{"device_id": "switch-a", "name": "Floor switch", "alert_count": 1},
		],
		"repeated_alert_devices": [
			{"device_id": "router-a", "name": "Core router", "alert_count": 2},
		],
		"latest_alerts": [
			{
				"alert_id": 2,
				"device_id": "router-a",
				"message": "Latest alert",
				"timestamp": "2026-01-03T00:00:00Z",
			},
			{
				"alert_id": 3,
				"device_id": "switch-a",
				"message": "Switch alert",
				"timestamp": "2026-01-02T00:00:00Z",
			},
			{
				"alert_id": 1,
				"device_id": "router-a",
				"message": "First alert",
				"timestamp": "2026-01-01T00:00:00Z",
			},
		],
	}

	with Session(sqlite_engine) as session:
		assert session.query(DeviceRow).count() == 4
		assert session.query(AlertRow).count() == 3


def test_analytics_endpoint_returns_empty_counts_for_empty_database(client):
	response = client.get("/analytics/devices")
	assert response.status_code == 200
	assert response.json() == {
		"total_devices": 0,
		"online_devices": 0,
		"offline_devices": 0,
		"counts_by_device_type": [
			{"device_type": "router", "count": 0},
			{"device_type": "switch", "count": 0},
			{"device_type": "server", "count": 0},
		],
		"counts_by_status": [
			{"status": "online", "count": 0},
			{"status": "offline", "count": 0},
		],
		"total_alerts": 0,
		"alert_counts_per_device": [],
		"repeated_alert_devices": [],
		"latest_alerts": [],
	}


def test_analytics_latest_alerts_are_limited_to_ten(client, sqlite_engine):
	with Session(sqlite_engine) as session, session.begin():
		session.add(DeviceRow(
			device_id="router-latest", name="Latest router", device_type="router",
			ip_address="192.0.2.5", status="online",
		))
		session.add_all([
			AlertRow(
				device_id="router-latest",
				message=f"Alert {number}",
				timestamp=datetime(2026, 1, number + 1, tzinfo=timezone.utc),
			)
			for number in range(12)
		])

	response = client.get("/analytics/devices")
	assert response.status_code == 200
	latest = response.json()["latest_alerts"]
	assert len(latest) == 10
	assert [alert["alert_id"] for alert in latest] == list(range(12, 2, -1))


def test_startup_adds_analytics_indexes_to_existing_tables(sqlite_engine, monkeypatch):
	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine))
	monkeypatch.setattr(main, "engine", sqlite_engine)
	with sqlite_engine.begin() as connection:
		connection.exec_driver_sql("DROP INDEX ix_alerts_device_id")
		connection.exec_driver_sql("DROP INDEX ix_alerts_timestamp_id")

	with TestClient(main.app):
		index_names = {
			index["name"] for index in inspect(sqlite_engine).get_indexes("alerts")
		}

	assert {"ix_alerts_device_id", "ix_alerts_timestamp_id"} <= index_names
