from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import AlertRow, DeviceRow, UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse


@pytest.fixture
def engine(tmp_path):
	test_engine = create_engine(f"sqlite:///{tmp_path / 'users.db'}")
	Base.metadata.create_all(test_engine)
	yield test_engine
	test_engine.dispose()


def test_username_is_unique_and_indexed(engine) -> None:
	with Session(engine) as session:
		session.add(UserRow(username="alex", hashed_password="hash-one", role="admin"))
		session.commit()
		session.add(UserRow(username="alex", hashed_password="hash-two", role="viewer"))
		with pytest.raises(IntegrityError):
			session.commit()
		indexes = inspect(engine).get_indexes("users")
		assert any(index["unique"] and index["column_names"] == ["username"] for index in indexes)


@pytest.mark.parametrize("role", ["admin", "viewer"])
def test_user_defaults_and_roles(engine, role) -> None:
	with Session(engine) as session:
		user = UserRow(username=role, hashed_password="not-a-real-hash", role=role)
		session.add(user)
		session.commit()
		session.refresh(user)
		assert user.is_active is True
		assert user.created_at.tzinfo == timezone.utc
		assert user.created_at <= datetime.now(timezone.utc)


def test_invalid_role_is_rejected_by_database(engine) -> None:
	with Session(engine) as session:
		session.add(UserRow(username="alex", hashed_password="hash", role="other"))
		with pytest.raises(IntegrityError):
			session.commit()


def test_created_at_is_normalized_to_utc(engine) -> None:
	local_time = datetime(2026, 1, 2, 12, 0, tzinfo=timezone(timedelta(hours=3)))
	with Session(engine) as session:
		user = UserRow(username="alex", hashed_password="hash", role="viewer", created_at=local_time)
		session.add(user)
		session.commit()
		session.refresh(user)
		assert user.created_at == datetime(2026, 1, 2, 9, 0, tzinfo=timezone.utc)


def test_public_schemas_do_not_expose_password_hashes(engine) -> None:
	with Session(engine) as session:
		user = UserRow(username="alex", hashed_password="private-hash", role="viewer")
		session.add(user)
		session.commit()
		response = UserResponse.model_validate(user)
		assert "hashed_password" not in response.model_dump()
		assert "private-hash" not in response.model_dump_json()
		assert "hashed_password" not in UserResponse.model_json_schema()["properties"]
		with pytest.raises(ValidationError):
			UserResponse.model_validate({**response.model_dump(), "role": "other"})
	login = LoginRequest(username="alex", password="private-password")
	assert "private-password" not in repr(login)
	assert "private-password" not in login.model_dump_json()
	assert TokenResponse(access_token="example").model_dump() == {
		"access_token": "example", "token_type": "bearer"
	}
	assert "hashed_password" not in TokenResponse.model_json_schema()["properties"]


def test_create_all_preserves_existing_device_and_alert(tmp_path) -> None:
	test_engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
	DeviceRow.__table__.create(test_engine)
	AlertRow.__table__.create(test_engine)
	with Session(test_engine) as session:
		session.add(DeviceRow(device_id="existing", name="Router", device_type="router", ip_address="192.0.2.1", status="offline"))
		session.add(AlertRow(device_id="existing", message="Offline", timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)))
		session.commit()
	Base.metadata.create_all(test_engine)
	with Session(test_engine) as session:
		assert session.get(DeviceRow, "existing").name == "Router"
		assert session.scalar(select(AlertRow)).message == "Offline"
		assert session.scalars(select(UserRow)).all() == []
	test_engine.dispose()