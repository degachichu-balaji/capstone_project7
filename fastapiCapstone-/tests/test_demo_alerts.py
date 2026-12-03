from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.db.models
from app.db.database import Base
from app.db.models import AlertRow, DeviceRow
from scripts.demo_alerts import (
	DEMO_MARKER,
	cleanup_demo_alerts,
	seed_demo_alerts,
)


def test_demo_alert_seed_is_idempotent_and_cleanup_preserves_regular_alerts(
	tmp_path,
) -> None:
	engine = create_engine(
		f"sqlite:///{tmp_path / 'demo-alerts.db'}",
		connect_args={"check_same_thread": False},
	)
	Base.metadata.create_all(bind=engine)
	session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
	try:
		with session_factory.begin() as session:
			session.add_all(
				[
					DeviceRow(
						device_id="RTR-201",
						name="Demo router one",
						device_type="router",
						ip_address="192.0.2.201",
						status="offline",
					),
					DeviceRow(
						device_id="RTR-203",
						name="Demo router two",
						device_type="router",
						ip_address="192.0.2.203",
						status="offline",
					),
				]
			)
			session.add(
				AlertRow(
					device_id="RTR-201",
					message="Existing non-demo alert",
					timestamp=datetime(2026, 12, 1, tzinfo=timezone.utc),
				)
			)

		with session_factory.begin() as session:
			assert seed_demo_alerts(session) == (3, 0)
		with session_factory.begin() as session:
			assert seed_demo_alerts(session) == (0, 3)
			alert_messages = session.scalars(
				select(AlertRow.message).order_by(AlertRow.id)
			).all()

		assert len(alert_messages) == 4
		assert sum(message.startswith(DEMO_MARKER) for message in alert_messages) == 3

		with session_factory.begin() as session:
			assert cleanup_demo_alerts(session) == 3
		with session_factory() as session:
			remaining = session.scalars(select(AlertRow.message)).all()
		assert len(remaining) == 1
		assert remaining[0] == "Existing non-demo alert"
	finally:
		engine.dispose()
