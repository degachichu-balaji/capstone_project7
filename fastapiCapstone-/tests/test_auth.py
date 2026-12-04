from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from structlog.testing import capture_logs

from app.config import JWT_ALGORITHM, JWT_SECRET_KEY
from app.db.database import Base, get_session
from app.db.models import DeviceRow, UserRow
from app.main import app
from app.security import create_access_token, hash_password


@pytest.fixture
def api(tmp_path, monkeypatch):
	engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}", connect_args={"check_same_thread": False})
	Base.metadata.create_all(engine)
	sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False)
	password_hash = hash_password("correct-password")
	with sessions.begin() as session:
		session.add_all([
			UserRow(username="admin", hashed_password=password_hash, role="admin"),
			UserRow(username="viewer", hashed_password=password_hash, role="viewer"),
			UserRow(username="inactive", hashed_password=password_hash, role="viewer", is_active=False),
			UserRow(username="malformed", hashed_password="not-a-hash", role="viewer"),
			DeviceRow(device_id="existing", name="Existing", device_type="router", ip_address="192.0.2.1", status="online"),
		])

	def test_session():
		with sessions() as session:
			try:
				yield session
				session.commit()
			except Exception:
				session.rollback()
				raise

	monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
	client = TestClient(app, raise_server_exceptions=False)
	yield client, sessions
	client.close()
	engine.dispose()


def login(client, username="admin", password="correct-password"):
	return client.post("/auth/login", json={"username": username, "password": password})


def auth_header(client, username="admin"):
	response = login(client, username)
	assert response.status_code == 200
	return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_and_safe_profile(api) -> None:
	client, _ = api
	response = login(client)
	assert response.status_code == 200
	assert set(response.json()) == {"access_token", "token_type"}
	assert response.json()["token_type"] == "bearer"
	profile = client.get("/auth/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"})
	assert profile.status_code == 200
	assert set(profile.json()) == {"id", "username", "role", "is_active", "created_at"}
	assert profile.json()["role"] == "admin"
	assert "password" not in profile.text


@pytest.mark.parametrize("username,password", [
	("admin", "wrong-password"), ("unknown", "correct-password"),
	("inactive", "correct-password"), ("malformed", "correct-password"),
])
def test_invalid_login_is_generic_and_safe(api, username, password) -> None:
	client, _ = api
	with capture_logs() as events:
		response = login(client, username, password)
	assert response.status_code == 401
	assert response.headers["www-authenticate"] == "Bearer"
	assert response.json() == {"detail": "Could not validate credentials"}
	assert password not in response.text
	assert password not in repr(events)


def test_unknown_user_verifies_dummy_hash(api, monkeypatch) -> None:
	from app.routes import auth as auth_routes
	client, _ = api
	calls = []
	monkeypatch.setattr(auth_routes, "verify_password", lambda password, hashed: calls.append(hashed) or False)
	assert login(client, "unknown").status_code == 401
	assert calls == [auth_routes.DUMMY_PASSWORD_HASH]


def test_login_username_is_not_interpreted_as_sql(api) -> None:
	client, _ = api
	response = login(client, "admin' OR '1'='1", "correct-password")
	assert response.status_code == 401
	assert response.json() == {"detail": "Could not validate credentials"}


@pytest.mark.parametrize("kind", ["missing", "malformed", "expired", "tampered", "missing-claim", "wrong-algorithm", "bad-subject"])
def test_invalid_tokens_are_rejected(api, kind) -> None:
	client, _ = api
	now = datetime.now(timezone.utc)
	claims = {"sub": "1", "iat": now, "exp": now + timedelta(minutes=5)}
	if kind == "expired":
		claims["exp"] = now - timedelta(seconds=1)
	if kind == "missing-claim":
		del claims["iat"]
	if kind == "bad-subject":
		claims["sub"] = "9" * 100
	if kind == "wrong-algorithm":
		token = jwt.encode(claims, JWT_SECRET_KEY, algorithm="HS384")
	elif kind == "tampered":
		token = jwt.encode(claims, "different-signing-key-with-at-least-32-characters", algorithm=JWT_ALGORITHM)
	elif kind == "malformed":
		token = "not-a-token"
	else:
		token = jwt.encode(claims, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
	headers = {} if kind == "missing" else {"Authorization": f"Bearer {token}"}
	response = client.get("/auth/me", headers=headers)
	assert response.status_code == 401
	assert response.headers["www-authenticate"] == "Bearer"
	assert response.json() == {"detail": "Could not validate credentials"}


@pytest.mark.parametrize("change", ["inactive", "deleted"])
def test_existing_token_rejected_after_user_removed_or_disabled(api, change) -> None:
	client, sessions = api
	headers = auth_header(client, "viewer")
	with sessions.begin() as session:
		user = session.scalar(select(UserRow).where(UserRow.username == "viewer"))
		if change == "inactive":
			user.is_active = False
		else:
			session.delete(user)
	response = client.get("/auth/me", headers=headers)
	assert response.status_code == 401
	assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/devices", "/devices/summary", "/devices/existing", "/devices/existing/probe", "/alerts", "/analytics/devices"])
def test_viewer_can_read_data_but_anonymous_cannot(api, path) -> None:
	client, _ = api
	assert client.get(path).status_code == 401
	assert client.get(path, headers=auth_header(client, "viewer")).status_code == 200


def test_admin_writes_and_viewer_denied_with_current_role(api) -> None:
	client, sessions = api
	admin = auth_header(client)
	viewer = auth_header(client, "viewer")
	device = {"device_id": "new", "name": "New", "device_type": "router", "ip_address": "192.0.2.2"}
	assert client.post("/devices", json=device).status_code == 401
	assert client.patch("/devices/existing/status", json={"status": "offline"}).status_code == 401
	assert client.post("/devices", json=device, headers=viewer).status_code == 403
	assert client.patch("/devices/existing/status", json={"status": "offline"}, headers=viewer).status_code == 403
	assert client.post("/devices", json=device, headers=admin).status_code == 201
	assert client.patch("/devices/existing/status", json={"status": "offline"}, headers=admin).status_code == 200
	with sessions.begin() as session:
		session.scalar(select(UserRow).where(UserRow.username == "admin")).role = "viewer"
	assert client.patch("/devices/existing/status", json={"status": "online"}, headers=admin).status_code == 403


@pytest.mark.parametrize("field,value", [("device_id", " "), ("device_id", "x" * 65), ("name", " "), ("name", "x" * 129)])
def test_device_validation_is_server_side(api, field, value) -> None:
	client, _ = api
	device = {"device_id": "new", "name": "New", "device_type": "router", "ip_address": "192.0.2.2"}
	device[field] = value
	response = client.post("/devices", json=device, headers=auth_header(client))
	assert response.status_code == 422
	assert response.json() == {"detail": "Invalid request"}


def test_validation_never_echoes_password_and_public_routes_work(api) -> None:
	client, _ = api
	secret = "password-in-invalid-request"
	with capture_logs() as events:
		response = client.post("/auth/login", json={"username": 123, "password": secret})
	assert response.status_code == 422
	assert secret not in response.text
	assert secret not in repr(events)
	for path in ("/health", "/docs", "/openapi.json"):
		assert client.get(path).status_code == 200


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_cors_and_security_headers(api, origin) -> None:
	client, _ = api
	preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
	allowed = client.options("/devices", headers={**preflight, "Origin": origin})
	assert allowed.status_code == 200
	assert allowed.headers["access-control-allow-origin"] == origin
	denied = client.options("/devices", headers={**preflight, "Origin": "https://untrusted.example"})
	assert denied.status_code == 400
	assert "access-control-allow-origin" not in denied.headers
	bad_method = client.options("/devices", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"})
	assert bad_method.status_code == 400
	for response in (allowed, denied, client.get("/health"), client.get("/devices")):
		assert response.headers["x-content-type-options"] == "nosniff"
		assert response.headers["x-frame-options"] == "DENY"
		assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_unexpected_error_is_generic_and_has_security_headers(api, monkeypatch) -> None:
	from app.dependencies import get_device_service
	client, _ = api
	headers = auth_header(client)
	def fail_service():
		raise RuntimeError("private-error-detail")
	monkeypatch.setitem(app.dependency_overrides, get_device_service, fail_service)
	strict_client = TestClient(app)
	with capture_logs() as events:
		response = strict_client.get("/devices", headers=headers)
	strict_client.close()
	assert response.status_code == 500
	assert response.json() == {"detail": "Internal server error"}
	assert "private-error-detail" not in response.text
	assert "private-error-detail" not in repr(events)
	assert response.headers["x-content-type-options"] == "nosniff"
	assert response.headers["x-frame-options"] == "DENY"
	assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"