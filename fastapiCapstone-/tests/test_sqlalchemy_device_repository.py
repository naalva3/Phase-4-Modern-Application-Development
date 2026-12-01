from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import AlertResponse, DeviceCreate, DeviceResponse, StatusUpdate
from app.repositories.contracts import DeviceRepository
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceService


def make_device(device_id: str = "router-01") -> DeviceResponse:
	return DeviceResponse(
		device_id=device_id,
		name="Main router",
		device_type="router",
		ip_address="192.168.1.10",
		status="online",
	)


def test_repository_contract_and_rollback(sqlite_engine):
	engine = sqlite_engine
	with Session(engine) as session:
		repository: DeviceRepository = SQLAlchemyDeviceRepository(session)
		device = make_device()
		returned = repository.add_device(device)
		returned.name = "Changed copy"
		assert repository.get_device(device.device_id) == device
		assert repository.list_devices() == [device]
		assert repository.get_device("missing") is None
		assert repository.update_status("missing", "offline") is None
		assert repository.update_status(device.device_id, StatusUpdate(status="offline")).status == "offline"
		assert repository.update_status(device.device_id, "online").status == "online"
		with pytest.raises(ValidationError):
			repository.update_status(device.device_id, "invalid")
		assert repository.get_device(device.device_id).status == "online"
		session.rollback()

	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		assert repository.list_devices() == []
		assert repository.list_alerts() == []


@pytest.mark.parametrize(
	"timestamp",
	[
		datetime(2026, 1, 2, 3, 4, 5),
		datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
		datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=5, minutes=30))),
	],
)
def test_alerts_and_devices_persist_across_sessions(sqlite_engine, timestamp):
	engine = sqlite_engine
	alert = AlertResponse(device_id="router-01", message="Offline", timestamp=timestamp)
	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		repository.add_device(make_device())
		assert repository.save_alert(alert) == alert
		assert repository.list_alerts() == [alert]
		session.commit()

	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		assert repository.list_devices() == [make_device()]
		persisted_alert = repository.list_alerts()[0]
		assert persisted_alert == alert
		assert persisted_alert.timestamp.isoformat() == timestamp.isoformat()


def test_service_status_transitions_and_transaction_rollback(sqlite_engine):
	engine = sqlite_engine
	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		service = DeviceService(repository)
		device = DeviceCreate(
			device_id="router-01",
			name="Main router",
			device_type="router",
			ip_address="192.168.1.10",
		)
		service.register(device)
		with pytest.raises(DeviceAlreadyExistsError):
			service.register(device)
		service.update_status(device.device_id, "offline")
		service.update_status(device.device_id, "offline")
		assert len(repository.list_alerts()) == 1
		assert repository.list_alerts()[0].timestamp.utcoffset() == timedelta(0)
		session.commit()

	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		service = DeviceService(repository)
		assert service.get_device("router-01").status == "offline"
		assert repository.list_alerts()[0].timestamp.utcoffset() == timedelta(0)
		service.update_status("router-01", "online")
		service.update_status("router-01", "offline")
		assert len(repository.list_alerts()) == 2
		session.rollback()

	with Session(engine) as session:
		repository = SQLAlchemyDeviceRepository(session)
		assert repository.get_device("router-01").status == "offline"
		assert len(repository.list_alerts()) == 1


def test_reads_existing_sqlite_datetime_values(sqlite_engine):
	engine = sqlite_engine
	with engine.begin() as connection:
		connection.execute(
			text(
				"INSERT INTO alerts (device_id, message, timestamp) "
				"VALUES (:device_id, :message, :timestamp)"
			),
			{"device_id": "router-01", "message": "Offline", "timestamp": "2026-01-02 03:04:05.000000"},
		)

	with Session(engine) as session:
		alerts = SQLAlchemyDeviceRepository(session).list_alerts()
		assert alerts[0].timestamp == datetime(2026, 1, 2, 3, 4, 5)
