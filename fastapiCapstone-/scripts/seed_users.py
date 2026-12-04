from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import Base, SessionLocal, engine
from app.db.models import UserRow
from app.security import hash_password


ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
MIN_PASSWORD_LENGTH = 12


def validate_password(password: str | None, variable: str) -> str:
	if not password or len(password) < MIN_PASSWORD_LENGTH or password.startswith("replace-with-"):
		raise ValueError(f"Set {variable} in the local .env to a non-placeholder password of at least {MIN_PASSWORD_LENGTH} characters.")
	return password


def load_passwords(path: Path = ENV_PATH) -> tuple[str, str]:
	values = dotenv_values(path)
	return (
		validate_password(values.get("DEMO_ADMIN_PASSWORD"), "DEMO_ADMIN_PASSWORD"),
		validate_password(values.get("DEMO_VIEWER_PASSWORD"), "DEMO_VIEWER_PASSWORD"),
	)


def seed_users(session: Session, admin_password: str, viewer_password: str) -> tuple[int, int]:
	admin_password = validate_password(admin_password, "DEMO_ADMIN_PASSWORD")
	viewer_password = validate_password(viewer_password, "DEMO_VIEWER_PASSWORD")
	inserted = 0
	skipped = 0
	for username, role, password in (
		("admin", "admin", admin_password),
		("viewer", "viewer", viewer_password),
	):
		if session.scalar(select(UserRow.id).where(UserRow.username == username)) is not None:
			skipped += 1
			continue
		session.add(UserRow(username=username, hashed_password=hash_password(password), role=role, is_active=True))
		inserted += 1
	session.flush()
	return inserted, skipped


def main() -> None:
	try:
		admin_password, viewer_password = load_passwords()
	except ValueError as error:
		raise SystemExit(str(error)) from None
	Base.metadata.create_all(bind=engine)
	with SessionLocal.begin() as session:
		inserted, skipped = seed_users(session, admin_password, viewer_password)
	print(f"Inserted {inserted} users; skipped {skipped} existing users.")


if __name__ == "__main__":
	main()