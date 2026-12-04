from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from scripts.seed_demo_alerts import (
	DEMO_ALERTS,
	cleanup_demo_alerts,
	seed_demo_alerts,
)


@pytest.fixture
def demo_devices(sqlite_engine):
	with Session(sqlite_engine) as session, session.begin():
		session.add_all([
			DeviceRow(
				device_id="router-01", name="Main router", device_type="router",
				ip_address="192.0.2.1", status="offline",
			),
			DeviceRow(
				device_id="netpulse-demo-switch-01", name="Demo switch",
				device_type="switch", ip_address="192.0.2.2", status="online",
			),
		])
	return sqlite_engine


def test_demo_alert_seed_is_idempotent_and_cleanup_preserves_existing_alerts(
	demo_devices,
):
	with Session(demo_devices) as session, session.begin():
		session.add(AlertRow(
			device_id="router-01",
			message="Existing non-demo alert",
			timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
		))

	with Session(demo_devices) as session, session.begin():
		first_ids = seed_demo_alerts(session)
	assert len(first_ids) == 3

	with Session(demo_devices) as session, session.begin():
		assert seed_demo_alerts(session) == ()

	with Session(demo_devices) as session:
		demo_rows = session.scalars(
			select(AlertRow).where(AlertRow.message.in_(
				[message for _, message in DEMO_ALERTS]
			)).order_by(AlertRow.id)
		).all()
		assert [row.id for row in demo_rows] == list(first_ids)
		assert session.scalar(select(AlertRow.message).where(
			AlertRow.message == "Existing non-demo alert"
		)) == "Existing non-demo alert"
		analytics = SQLAlchemyDeviceRepository(session).get_device_analytics()
		assert analytics.total_alerts == 4
		assert [(item.device_id, item.alert_count) for item in analytics.repeated_alert_devices] == [
			("router-01", 3),
		]
		assert [item.alert_id for item in analytics.latest_alerts[:3]] == list(
			reversed(first_ids)
		)
		assert [
			(item.device_id, item.name, item.alert_count)
			for item in analytics.alert_counts_per_device
		] == [
			("netpulse-demo-switch-01", "Demo switch", 1),
			("router-01", "Main router", 3),
		]

	with Session(demo_devices) as session, session.begin():
		assert cleanup_demo_alerts(session) == 3

	with Session(demo_devices) as session:
		alerts = session.scalars(select(AlertRow)).all()
		assert len(alerts) == 1
		assert alerts[0].message == "Existing non-demo alert"
		devices = session.scalars(select(DeviceRow).order_by(DeviceRow.device_id)).all()
		assert [(device.device_id, device.name, device.status) for device in devices] == [
			("netpulse-demo-switch-01", "Demo switch", "online"),
			("router-01", "Main router", "offline"),
		]


def test_demo_alert_seed_requires_existing_devices(sqlite_engine):
	with Session(sqlite_engine) as session, session.begin():
		with pytest.raises(ValueError, match="require existing devices"):
			seed_demo_alerts(session)
		assert session.scalars(select(AlertRow)).all() == []
