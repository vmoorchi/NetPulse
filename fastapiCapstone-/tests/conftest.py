from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from app import main
from app.auth import get_current_user
from app.db.database import Base
from app.db.models import AlertRow, DeviceRow


@pytest.fixture
def sqlite_engine(tmp_path: Path) -> Iterator[Engine]:
	engine = create_engine(
		URL.create("sqlite", database=str(tmp_path / "test.sqlite")),
		connect_args={"check_same_thread": False},
	)
	try:
		Base.metadata.create_all(bind=engine, tables=[DeviceRow.__table__, AlertRow.__table__])
		yield engine
	finally:
		engine.dispose()


@pytest.fixture
def test_admin_auth():
	previous = main.app.dependency_overrides.get(get_current_user)
	main.app.dependency_overrides[get_current_user] = lambda: type(
		"TestAdmin", (), {"id": 1, "username": "test-admin", "role": "admin", "is_active": True}
	)()
	try:
		yield
	finally:
		if previous is None:
			main.app.dependency_overrides.pop(get_current_user, None)
		else:
			main.app.dependency_overrides[get_current_user] = previous
