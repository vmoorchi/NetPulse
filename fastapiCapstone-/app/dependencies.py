from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.repositories.contracts import DeviceAnalyticsRepository, DeviceRepository
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService


def get_device_repository(
	session: Session = Depends(get_session, scope="function"),
) -> DeviceRepository:
	return SQLAlchemyDeviceRepository(session)


def get_device_analytics_repository(
	session: Session = Depends(get_session, scope="function"),
) -> DeviceAnalyticsRepository:
	return SQLAlchemyDeviceRepository(session)


def get_device_service(
	repository: DeviceRepository = Depends(get_device_repository),
) -> DeviceService:
	return DeviceService(repository)