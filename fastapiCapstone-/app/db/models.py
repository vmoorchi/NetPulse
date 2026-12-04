from datetime import datetime, timezone
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, TypeDecorator
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeEngine

from app.db.database import Base


class AlertTimestamp(TypeDecorator[datetime]):
	impl = DateTime(timezone=True)
	cache_ok = True

	def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
		# SQLite's native datetime adapter discards timezone offsets.
		if dialect.name == "sqlite":
			return dialect.type_descriptor(String())
		return dialect.type_descriptor(DateTime(timezone=True))

	def process_bind_param(
		self, value: datetime | None, dialect: Dialect
	) -> str | datetime | None:
		if value is not None and dialect.name == "sqlite":
			return value.isoformat()
		return value

	def process_result_value(
		self, value: str | datetime | None, dialect: Dialect
	) -> datetime | None:
		if isinstance(value, str) and dialect.name == "sqlite":
			return datetime.fromisoformat(value)
		if isinstance(value, str):
			raise TypeError("Expected a datetime from the database")
		return value


class DeviceRow(Base):
	__tablename__ = "devices"

	device_id: Mapped[str] = mapped_column(String, primary_key=True)
	name: Mapped[str] = mapped_column(String)
	device_type: Mapped[str] = mapped_column(String)
	ip_address: Mapped[str] = mapped_column(String)
	status: Mapped[str] = mapped_column(String)


class AlertRow(Base):
	__tablename__ = "alerts"
	__table_args__ = (
		Index("ix_alerts_device_id", "device_id"),
		Index("ix_alerts_timestamp_id", "timestamp", "id"),
	)

	id: Mapped[int] = mapped_column(primary_key=True)
	device_id: Mapped[str] = mapped_column(String)
	message: Mapped[str] = mapped_column(String)
	timestamp: Mapped[datetime] = mapped_column(AlertTimestamp())


class UserRow(Base):
	__tablename__ = "users"
	__table_args__ = (
		CheckConstraint("role IN ('admin', 'viewer')", name="ck_users_role"),
	)

	id: Mapped[int] = mapped_column(primary_key=True)
	username: Mapped[str] = mapped_column(String, unique=True, index=True)
	hashed_password: Mapped[str] = mapped_column(String)
	role: Mapped[str] = mapped_column(String(16))
	is_active: Mapped[bool] = mapped_column(default=True)
	created_at: Mapped[datetime] = mapped_column(
		AlertTimestamp(), default=lambda: datetime.now(timezone.utc)
	)
