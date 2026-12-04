import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import Base, SessionLocal, engine
from app.db.models import UserRow
from app.security import hash_password


MIN_PASSWORD_LENGTH = 12


def get_demo_passwords() -> tuple[str, str]:
	admin_password = os.getenv("DEMO_ADMIN_PASSWORD")
	viewer_password = os.getenv("DEMO_VIEWER_PASSWORD")
	if admin_password is None or viewer_password is None:
		raise ValueError("Set DEMO_ADMIN_PASSWORD and DEMO_VIEWER_PASSWORD in the local .env file.")
	for setting, password in (
		("DEMO_ADMIN_PASSWORD", admin_password),
		("DEMO_VIEWER_PASSWORD", viewer_password),
	):
		if len(password) < MIN_PASSWORD_LENGTH:
			raise ValueError(f"{setting} must be at least {MIN_PASSWORD_LENGTH} characters.")
	return admin_password, viewer_password


def seed_users(
	session: Session,
	admin_password: str,
	viewer_password: str,
) -> tuple[int, int]:
	for setting, password in (
		("DEMO_ADMIN_PASSWORD", admin_password),
		("DEMO_VIEWER_PASSWORD", viewer_password),
	):
		if len(password) < MIN_PASSWORD_LENGTH:
			raise ValueError(f"{setting} must be at least {MIN_PASSWORD_LENGTH} characters.")

	inserted = 0
	skipped = 0
	for username, role, password in (
		("admin", "admin", admin_password),
		("viewer", "viewer", viewer_password),
	):
		existing = session.scalar(select(UserRow.id).where(UserRow.username == username))
		if existing is not None:
			skipped += 1
			continue
		session.add(UserRow(
			username=username,
			hashed_password=hash_password(password),
			role=role,
			is_active=True,
		))
		inserted += 1
	return inserted, skipped


def main() -> int:
	try:
		admin_password, viewer_password = get_demo_passwords()
	except ValueError as error:
		print(str(error), file=sys.stderr)
		return 1

	Base.metadata.create_all(bind=engine)
	with SessionLocal.begin() as session:
		inserted, skipped = seed_users(session, admin_password, viewer_password)
	print(f"Inserted: {inserted}; skipped: {skipped}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())