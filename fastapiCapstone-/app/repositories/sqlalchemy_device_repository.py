from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import (
	AlertResponse,
	AnalyticsAlert,
	DeviceAlertCount,
	DeviceAnalytics,
	DeviceResponse,
	DeviceStatus,
	DeviceStatusCount,
	DeviceType,
	DeviceTypeCount,
	StatusUpdate,
)


DEVICE_TYPES: tuple[DeviceType, ...] = ("router", "switch", "server")
DEVICE_STATUSES: tuple[DeviceStatus, ...] = ("online", "offline")
LATEST_ALERT_LIMIT = 10


class SQLAlchemyDeviceRepository:
	def __init__(self, session: Session) -> None:
		self._session = session

	def add_device(self, device: DeviceResponse) -> DeviceResponse:
		self._session.add(DeviceRow(
			device_id=device.device_id,
			name=device.name,
			device_type=device.device_type,
			ip_address=str(device.ip_address),
			status=device.status,
		))
		return device.model_copy(deep=True)

	def list_devices(self) -> list[DeviceResponse]:
		rows = self._session.scalars(select(DeviceRow)).all()
		return [DeviceResponse.model_validate(row, from_attributes=True) for row in rows]

	def get_device(self, device_id: str) -> DeviceResponse | None:
		row = self._session.scalar(
			select(DeviceRow).where(DeviceRow.device_id == device_id)
		)
		if row is None:
			return None
		return DeviceResponse.model_validate(row, from_attributes=True)

	def update_status(
		self, device_id: str, status: DeviceStatus | StatusUpdate
	) -> DeviceResponse | None:
		row = self._session.scalar(
			select(DeviceRow).where(DeviceRow.device_id == device_id)
		)
		if row is None:
			return None
		row.status = (
			status.status if isinstance(status, StatusUpdate)
			else StatusUpdate(status=status).status
		)
		return DeviceResponse.model_validate(row, from_attributes=True)

	def save_alert(self, alert: AlertResponse) -> AlertResponse:
		self._session.add(AlertRow(
			device_id=alert.device_id,
			message=alert.message,
			timestamp=alert.timestamp,
		))
		return alert.model_copy(deep=True)

	def list_alerts(self) -> list[AlertResponse]:
		rows = self._session.scalars(select(AlertRow).order_by(AlertRow.id)).all()
		return [AlertResponse.model_validate(row, from_attributes=True) for row in rows]

	def get_device_analytics(self) -> DeviceAnalytics:
		device_totals = self._session.execute(
			select(
				func.count(DeviceRow.device_id),
				func.sum(case((DeviceRow.status == "online", 1), else_=0)),
				func.sum(case((DeviceRow.status == "offline", 1), else_=0)),
			)
		).one()

		dimension_counts = self._session.execute(
			select(
				DeviceRow.device_type,
				DeviceRow.status,
				func.count(DeviceRow.device_id),
			)
			.where(and_(
				or_(*(DeviceRow.status == status for status in DEVICE_STATUSES)),
				or_(*(DeviceRow.device_type == device_type for device_type in DEVICE_TYPES)),
			))
			.group_by(DeviceRow.device_type, DeviceRow.status)
		).all()
		type_counts = {device_type: 0 for device_type in DEVICE_TYPES}
		status_counts = {status: 0 for status in DEVICE_STATUSES}
		for device_type, status, count in dimension_counts:
			type_counts[device_type] += count
			status_counts[status] += count

		alert_count = self._session.scalar(select(func.count(AlertRow.id)))
		alert_counts = self._session.execute(
			select(
				DeviceRow.device_id,
				DeviceRow.name,
				func.count(AlertRow.id).label("alert_count"),
			)
			.select_from(DeviceRow)
			.outerjoin(AlertRow, AlertRow.device_id == DeviceRow.device_id)
			.group_by(DeviceRow.device_id, DeviceRow.name)
			.order_by(DeviceRow.device_id)
		).all()

		repeated_count = func.count(AlertRow.id)
		repeated_alerts = self._session.execute(
			select(
				DeviceRow.device_id,
				DeviceRow.name,
				repeated_count.label("alert_count"),
			)
			.select_from(DeviceRow)
			.join(AlertRow, AlertRow.device_id == DeviceRow.device_id)
			.group_by(DeviceRow.device_id, DeviceRow.name)
			.having(repeated_count > 1)
			.order_by(repeated_count.desc(), DeviceRow.device_id)
		).all()

		latest_alert_ids = (
			select(AlertRow.id.label("alert_id"))
			.order_by(AlertRow.timestamp.desc(), AlertRow.id.desc())
			.limit(LATEST_ALERT_LIMIT)
			.subquery()
		)
		latest_alert_rows = self._session.execute(
			select(
				AlertRow.id,
				AlertRow.device_id,
				AlertRow.message,
				AlertRow.timestamp,
			)
			.join(latest_alert_ids, AlertRow.id == latest_alert_ids.c.alert_id)
			.order_by(AlertRow.timestamp.desc(), AlertRow.id.desc())
		).all()

		return DeviceAnalytics(
			total_devices=device_totals[0],
			online_devices=device_totals[1] or 0,
			offline_devices=device_totals[2] or 0,
			counts_by_device_type=[
				DeviceTypeCount(device_type=device_type, count=type_counts.get(device_type, 0))
				for device_type in DEVICE_TYPES
			],
			counts_by_status=[
				DeviceStatusCount(status=status, count=status_counts.get(status, 0))
				for status in DEVICE_STATUSES
			],
			total_alerts=alert_count or 0,
			alert_counts_per_device=[
				DeviceAlertCount(device_id=row.device_id, name=row.name, alert_count=row.alert_count)
				for row in alert_counts
			],
			repeated_alert_devices=[
				DeviceAlertCount(device_id=row.device_id, name=row.name, alert_count=row.alert_count)
				for row in repeated_alerts
			],
			latest_alerts=[
				AnalyticsAlert(
					alert_id=row.id,
					device_id=row.device_id,
					message=row.message,
					timestamp=row.timestamp,
				)
				for row in latest_alert_rows
			],
		)
