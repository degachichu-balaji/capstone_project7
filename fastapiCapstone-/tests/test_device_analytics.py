import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import get_current_user
from app.db.database import Base, get_session
import app.db.models
from app.db.models import AlertRow, DeviceRow
from app.main import app


@pytest.fixture
def analytics_sessions(tmp_path: Path):
	engine = create_engine(
		f"sqlite:///{tmp_path / 'analytics.db'}",
		connect_args={"check_same_thread": False},
	)
	Base.metadata.create_all(bind=engine)
	session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
	try:
		yield session_factory
	finally:
		engine.dispose()


@pytest.fixture
def populated_analytics_sessions(analytics_sessions):
	now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
	with analytics_sessions.begin() as session:
		session.add_all(
			[
				DeviceRow(
					device_id="router-online",
					name="Online router",
					device_type="router",
					ip_address="192.0.2.1",
					status="online",
				),
				DeviceRow(
					device_id="router-offline",
					name="Offline router",
					device_type="router",
					ip_address="192.0.2.2",
					status="offline",
				),
				DeviceRow(
					device_id="switch-online",
					name="Online switch",
					device_type="switch",
					ip_address="192.0.2.3",
					status="online",
				),
				DeviceRow(
					device_id="server-offline",
					name="Offline server",
					device_type="server",
					ip_address="192.0.2.4",
					status="offline",
				),
			]
		)
		session.add_all(
			[
				AlertRow(
					device_id="router-online",
					message="Router first alert",
					timestamp=now - timedelta(hours=2),
				),
				AlertRow(
					device_id="router-online",
					message="Router latest alert",
					timestamp=now - timedelta(hours=1),
				),
				AlertRow(
					device_id="switch-online",
					message="Switch alert",
					timestamp=now - timedelta(minutes=30),
				),
			]
		)
	return analytics_sessions


def asgi_get(path: str) -> tuple[int, dict[str, str], dict[str, object]]:
	parsed_path = urlsplit(path)
	messages: list[dict] = []

	async def run_request() -> None:
		async def receive() -> dict:
			return {"type": "http.request", "body": b"", "more_body": False}

		async def send(message: dict) -> None:
			messages.append(message)

		scope = {
			"type": "http",
			"asgi": {"version": "3.0", "spec_version": "2.3"},
			"http_version": "1.1",
			"method": "GET",
			"scheme": "http",
			"path": parsed_path.path,
			"raw_path": parsed_path.path.encode(),
			"query_string": parsed_path.query.encode(),
			"headers": [(b"x-request-id", b"analytics-test-request")],
			"client": ("testclient", 50000),
			"server": ("testserver", 80),
			"root_path": "",
		}
		await app(scope, receive, send)

	asyncio.run(run_request())
	response_start = next(
		message for message in messages if message["type"] == "http.response.start"
	)
	response_body = b"".join(
		message.get("body", b"")
		for message in messages
		if message["type"] == "http.response.body"
	)
	return (
		response_start["status"],
		{key.decode().lower(): value.decode() for key, value in response_start["headers"]},
		json.loads(response_body),
	)


def use_test_sessions(monkeypatch, session_factory) -> None:
	def get_test_session():
		session = session_factory()
		try:
			yield session
			session.commit()
		except Exception:
			session.rollback()
			raise
		finally:
			session.close()

	monkeypatch.setitem(app.dependency_overrides, get_session, get_test_session)


def test_analytics_grouped_totals_and_alert_counts(
	populated_analytics_sessions,
) -> None:
	from app.repositories.sqlalchemy_analytics_repository import (
		SQLAlchemyAnalyticsRepository,
	)

	with populated_analytics_sessions() as session:
		analytics = SQLAlchemyAnalyticsRepository(session).get_device_analytics()

	assert analytics.total_devices == 4
	assert analytics.online_count == 2
	assert analytics.offline_count == 2
	assert [
		(row.device_type, row.status, row.count)
		for row in analytics.counts_by_type_and_status
	] == [
		("router", "offline", 1),
		("router", "online", 1),
		("server", "offline", 1),
		("switch", "online", 1),
	]
	assert analytics.total_alerts == 3
	assert {
		row.device_id: row.alert_count for row in analytics.alert_counts_per_device
	} == {
		"router-online": 2,
		"router-offline": 0,
		"switch-online": 1,
		"server-offline": 0,
	}


def test_analytics_repeated_alerts_and_latest_per_device(
	populated_analytics_sessions,
) -> None:
	from app.repositories.sqlalchemy_analytics_repository import (
		SQLAlchemyAnalyticsRepository,
	)

	with populated_analytics_sessions() as session:
		analytics = SQLAlchemyAnalyticsRepository(session).get_device_analytics()

	assert [(row.device_id, row.alert_count) for row in analytics.repeated_alert_devices] == [
		("router-online", 2)
	]
	assert [
		(row.device_id, row.message) for row in analytics.latest_alerts
	] == [
		("switch-online", "Switch alert"),
		("router-online", "Router latest alert"),
	]


def test_analytics_empty_database_returns_zeroes_and_empty_lists(
	analytics_sessions,
) -> None:
	from app.repositories.sqlalchemy_analytics_repository import (
		SQLAlchemyAnalyticsRepository,
	)

	with analytics_sessions() as session:
		analytics = SQLAlchemyAnalyticsRepository(session).get_device_analytics()

	assert analytics.total_devices == 0
	assert analytics.online_count == 0
	assert analytics.offline_count == 0
	assert analytics.counts_by_type_and_status == []
	assert analytics.total_alerts == 0
	assert analytics.alert_counts_per_device == []
	assert analytics.repeated_alert_devices == []
	assert analytics.latest_alerts == []


def test_analytics_endpoint_returns_json_and_request_id(
	populated_analytics_sessions, monkeypatch
) -> None:
	use_test_sessions(monkeypatch, populated_analytics_sessions)
	monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: None)
	try:
		status_code, headers, body = asgi_get("/analytics/devices")
	finally:
		monkeypatch.delitem(app.dependency_overrides, get_session)

	assert status_code == 200
	assert headers["x-request-id"] == "analytics-test-request"
	assert body["total_devices"] == 4
	assert body["total_alerts"] == 3
	assert len(body["alert_counts_per_device"]) == 4
	assert len(body["repeated_alert_devices"]) == 1
	assert len(body["latest_alerts"]) == 2
