import argparse
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal, engine
from app.db.models import AlertRow, DeviceRow


DEMO_ALERTS = (
	(
		"router-01",
		"[NETPULSE-DEMO-ALERT:router-01:01] Demonstration latency threshold exceeded.",
	),
	(
		"router-01",
		"[NETPULSE-DEMO-ALERT:router-01:02] Demonstration packet loss detected.",
	),
	(
		"netpulse-demo-switch-01",
		"[NETPULSE-DEMO-ALERT:switch-01:01] Demonstration interface warning.",
	),
)


def seed_demo_alerts(session: Session) -> tuple[int, ...]:
	device_ids = {device_id for device_id, _ in DEMO_ALERTS}
	existing_devices = set(session.scalars(
		select(DeviceRow.device_id).where(DeviceRow.device_id.in_(device_ids))
	))
	missing_devices = device_ids - existing_devices
	if missing_devices:
		raise ValueError(
			"Demo alerts require existing devices: " + ", ".join(sorted(missing_devices))
		)

	inserted_ids: list[int] = []
	for device_id, message in DEMO_ALERTS:
		existing_alert = session.scalar(
			select(AlertRow.id).where(
				AlertRow.device_id == device_id,
				AlertRow.message == message,
			)
		)
		if existing_alert is not None:
			continue
		alert = AlertRow(
			device_id=device_id,
			message=message,
			timestamp=datetime.now(timezone.utc),
		)
		session.add(alert)
		session.flush()
		inserted_ids.append(alert.id)
	return tuple(inserted_ids)


def cleanup_demo_alerts(session: Session) -> int:
	rows = session.scalars(
		select(AlertRow).where(
			AlertRow.message.in_([message for _, message in DEMO_ALERTS])
		)
	).all()
	for alert in rows:
		session.delete(alert)
	return len(rows)


def main() -> None:
	parser = argparse.ArgumentParser(description="Seed or remove marked NetPulse demo alerts.")
	parser.add_argument(
		"--cleanup",
		action="store_true",
		help="remove only alerts created by this demo seeder",
	)
	args = parser.parse_args()

	with SessionLocal.begin() as session:
		if args.cleanup:
			removed = cleanup_demo_alerts(session)
			print(f"Removed {removed} marked demo alerts.")
		else:
			inserted_ids = seed_demo_alerts(session)
			if inserted_ids:
				print("Inserted demo alert IDs: " + ", ".join(map(str, inserted_ids)))
			else:
				print("Demo alerts already exist; no alerts inserted.")


if __name__ == "__main__":
	main()
