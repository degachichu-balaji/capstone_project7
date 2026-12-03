import argparse
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import AlertRow, DeviceRow


DEMO_MARKER = "[DEMO:NETPULSE-ALERTS:v1]"
DEMO_ALERTS = (
	(
		"RTR-201",
		f"{DEMO_MARKER} Connectivity check 1",
		datetime(2026, 12, 3, 7, 0, tzinfo=timezone.utc),
	),
	(
		"RTR-201",
		f"{DEMO_MARKER} Connectivity check 2",
		datetime(2026, 12, 3, 7, 1, tzinfo=timezone.utc),
	),
	(
		"RTR-203",
		f"{DEMO_MARKER} Interface status check",
		datetime(2026, 12, 3, 7, 2, tzinfo=timezone.utc),
	),
)


def seed_demo_alerts(session: Session) -> tuple[int, int]:
	device_ids = {device_id for device_id, _, _ in DEMO_ALERTS}
	existing_devices = set(
		session.scalars(
			select(DeviceRow.device_id).where(DeviceRow.device_id.in_(device_ids))
		).all()
	)
	missing_devices = device_ids - existing_devices
	if missing_devices:
		raise ValueError(
			"Cannot seed demo alerts; required existing devices were not found: "
			+ ", ".join(sorted(missing_devices))
		)

	existing_messages = set(
		session.scalars(
			select(AlertRow.message).where(
				AlertRow.message.in_([message for _, message, _ in DEMO_ALERTS])
			)
		).all()
	)
	inserted = 0
	skipped = 0
	for device_id, message, timestamp in DEMO_ALERTS:
		if message in existing_messages:
			skipped += 1
			continue
		session.add(
			AlertRow(device_id=device_id, message=message, timestamp=timestamp)
		)
		inserted += 1
	session.flush()
	return inserted, skipped


def cleanup_demo_alerts(session: Session) -> int:
	demo_alerts = session.scalars(
		select(AlertRow).where(AlertRow.message.startswith(DEMO_MARKER))
	).all()
	for alert in demo_alerts:
		session.delete(alert)
	session.flush()
	return len(demo_alerts)


def main() -> None:
	parser = argparse.ArgumentParser(
		description="Seed or remove only the marked NetPulse demonstration alerts."
	)
	parser.add_argument("action", choices=("seed", "cleanup"))
	action = parser.parse_args().action

	with SessionLocal.begin() as session:
		if action == "seed":
			inserted, skipped = seed_demo_alerts(session)
			print(f"Inserted {inserted} demo alerts; skipped {skipped} existing demo alerts.")
		else:
			removed = cleanup_demo_alerts(session)
			print(f"Removed {removed} marked demo alerts; other alerts were preserved.")


if __name__ == "__main__":
	main()
