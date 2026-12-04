from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse


def create_users_table(engine):
	Base.metadata.create_all(bind=engine, tables=[UserRow.__table__])


def test_username_is_unique_and_indexed(sqlite_engine):
	engine = sqlite_engine
	create_users_table(engine)

	indexes = inspect(engine).get_indexes("users")
	assert any(
		index["column_names"] == ["username"] and index["unique"]
		for index in indexes
	)

	with Session(engine) as session:
		session.add_all([
			UserRow(username="operator", hashed_password="hash-one", role="admin"),
			UserRow(username="operator", hashed_password="hash-two", role="viewer"),
		])
		with pytest.raises(IntegrityError):
			session.commit()


def test_user_role_constraint_and_utc_created_at(sqlite_engine):
	engine = sqlite_engine
	create_users_table(engine)

	with Session(engine) as session:
		session.add(UserRow(username="invalid-role", hashed_password="hash", role="owner"))
		with pytest.raises(IntegrityError):
			session.commit()
		session.rollback()

	with Session(engine) as session:
		user = UserRow(username="operator", hashed_password="hash", role="viewer")
		session.add(user)
		session.commit()
		session.refresh(user)
		assert user.is_active is True
		assert user.created_at.utcoffset() == datetime.now(timezone.utc).utcoffset()


def test_auth_schemas_do_not_expose_password_hash():
	login = LoginRequest(username=" operator ", password="plaintext-input")
	assert login.username == "operator"
	assert login.password == "plaintext-input"

	user = UserResponse.model_validate({
		"id": 1,
		"username": "operator",
		"hashed_password": "must-not-be-returned",
		"role": "admin",
		"is_active": True,
		"created_at": datetime(2026, 12, 4, tzinfo=timezone.utc),
	})
	assert "hashed_password" not in user.model_dump()
	assert TokenResponse(access_token="example-token").model_dump() == {
		"access_token": "example-token",
		"token_type": "bearer",
	}
	with pytest.raises(ValidationError):
		LoginRequest(username="  ", password="password")