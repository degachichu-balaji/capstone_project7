from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import Base, get_session
from app.db.models import AlertRow, DeviceRow, UserRow
from app.main import app
from app.security import hash_password, verify_password
from scripts.seed_users import load_passwords, seed_users


def test_seed_users_is_idempotent_and_preserves_devices_and_alerts(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'seed-users.db'}")
	Base.metadata.create_all(engine)
	with Session(engine) as session:
		session.add(DeviceRow(device_id="existing", name="Existing", device_type="router", ip_address="192.0.2.1", status="offline"))
		session.add(AlertRow(device_id="existing", message="Existing alert", timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)))
		session.commit()
		assert seed_users(session, "test-admin-password", "test-viewer-password") == (2, 0)
		session.commit()
		users = session.scalars(select(UserRow).order_by(UserRow.username)).all()
		assert [(user.username, user.role, user.is_active) for user in users] == [("admin", "admin", True), ("viewer", "viewer", True)]
		assert verify_password("test-admin-password", users[0].hashed_password)
		assert verify_password("test-viewer-password", users[1].hashed_password)
		original_hashes = [user.hashed_password for user in users]
		assert seed_users(session, "different-admin-password", "different-viewer-password") == (0, 2)
		session.commit()
		assert [user.hashed_password for user in users] == original_hashes
		assert session.get(DeviceRow, "existing").status == "offline"
		assert session.scalar(select(AlertRow)).message == "Existing alert"
	engine.dispose()


def test_existing_user_is_not_overwritten(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'existing-user.db'}")
	Base.metadata.create_all(engine)
	original_hash = hash_password("existing-password")
	with Session(engine) as session:
		session.add(UserRow(username="admin", hashed_password=original_hash, role="viewer", is_active=False))
		session.commit()
		assert seed_users(session, "test-admin-password", "test-viewer-password") == (1, 1)
		session.commit()
		user = session.scalar(select(UserRow).where(UserRow.username == "admin"))
		assert (user.hashed_password, user.role, user.is_active) == (original_hash, "viewer", False)
	engine.dispose()


@pytest.mark.parametrize("password", [None, "short", "replace-with-a-placeholder"])
def test_missing_short_and_placeholder_passwords_are_rejected(tmp_path, password) -> None:
	path = tmp_path / ".env"
	path.write_text(f"DEMO_ADMIN_PASSWORD={password or ''}\nDEMO_VIEWER_PASSWORD=valid-test-password\n")
	with pytest.raises(ValueError, match="DEMO_ADMIN_PASSWORD") as error:
		load_passwords(path)
	assert not password or password not in str(error.value)


def test_invalid_password_does_not_add_any_user(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'invalid.db'}")
	Base.metadata.create_all(engine)
	with Session(engine) as session:
		with pytest.raises(ValueError, match="DEMO_VIEWER_PASSWORD"):
			seed_users(session, "valid-test-password", "short")
		assert session.scalars(select(UserRow)).all() == []
	engine.dispose()


def test_seeded_accounts_and_permissions_in_isolated_database(tmp_path, monkeypatch) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'seed-auth.db'}", connect_args={"check_same_thread": False})
	Base.metadata.create_all(engine)
	with Session(engine) as session:
		session.add(DeviceRow(device_id="existing", name="Original", device_type="router", ip_address="192.0.2.1", status="online"))
		session.add(AlertRow(device_id="existing", message="Original alert", timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)))
		assert seed_users(session, "test-admin-password", "test-viewer-password") == (2, 0)
		session.commit()
		assert seed_users(session, "test-admin-password", "test-viewer-password") == (0, 2)
		session.commit()

	def test_session():
		with Session(engine) as session:
			try:
				yield session
				session.commit()
			except Exception:
				session.rollback()
				raise

	monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
	client = TestClient(app)
	headers = {}
	for username in ("admin", "viewer"):
		response = client.post("/auth/login", json={"username": username, "password": f"test-{username}-password"})
		assert response.status_code == 200
		headers[username] = {"Authorization": f"Bearer {response.json()['access_token']}"}
		profile = client.get("/auth/me", headers=headers[username])
		assert profile.status_code == 200
		assert profile.json()["username"] == profile.json()["role"] == username
		assert "password" not in profile.text
	assert client.get("/auth/me").status_code == 401
	assert client.get("/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
	device = {"device_id": "new", "name": "New", "device_type": "router", "ip_address": "192.0.2.2"}
	assert client.post("/devices", headers=headers["viewer"], json=device).status_code == 403
	assert client.patch("/devices/existing/status", headers=headers["viewer"], json={"status": "offline"}).status_code == 403
	assert client.post("/devices", headers=headers["admin"], json=device).status_code == 201
	assert client.patch("/devices/existing/status", headers=headers["admin"], json={"status": "offline"}).status_code == 200
	with Session(engine) as session:
		assert len(session.scalars(select(UserRow)).all()) == 2
		assert session.get(DeviceRow, "existing").name == "Original"
		assert "Original alert" in [alert.message for alert in session.scalars(select(AlertRow)).all()]
	client.close()
	engine.dispose()