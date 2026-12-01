import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import database
from app.db.models import AlertRow, DeviceRow
from app.models import DeviceCreate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService


@pytest.fixture
def engine(sqlite_engine, monkeypatch):
	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine))
	return sqlite_engine


def register_device() -> None:
	unit_of_work = database.get_session()
	session = next(unit_of_work)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	service.register(DeviceCreate(
		device_id="router-01",
		name="Main router",
		device_type="router",
		ip_address="192.0.2.1",
	))
	with pytest.raises(StopIteration):
		next(unit_of_work)


def test_status_and_alert_are_committed_together(engine):
	register_device()
	unit_of_work = database.get_session()
	session = next(unit_of_work)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	assert service.update_status("router-01", "offline").status == "offline"
	with pytest.raises(StopIteration):
		next(unit_of_work)

	with Session(engine) as verify:
		assert verify.get(DeviceRow, "router-01").status == "offline"
		alerts = verify.scalars(select(AlertRow)).all()
		assert len(alerts) == 1
		assert alerts[0].device_id == "router-01"
		assert alerts[0].message == "Device router-01 went offline."


def test_status_and_alert_are_rolled_back_together_after_flush(engine):
	register_device()
	unit_of_work = database.get_session()
	session = next(unit_of_work)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	assert service.update_status("router-01", "offline").status == "offline"
	session.flush()
	assert session.get(DeviceRow, "router-01").status == "offline"
	assert len(session.scalars(select(AlertRow)).all()) == 1

	with pytest.raises(RuntimeError, match="injected failure"):
		unit_of_work.throw(RuntimeError("injected failure"))

	with Session(engine) as verify:
		assert verify.get(DeviceRow, "router-01").status == "online"
		assert verify.scalars(select(AlertRow)).all() == []


def test_database_failure_rolls_back_status_and_alert(engine):
	register_device()
	unit_of_work = database.get_session()
	session = next(unit_of_work)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	service.update_status("router-01", "offline")
	session.add(AlertRow(device_id="router-01", message=None, timestamp=None))

	with pytest.raises(IntegrityError):
		next(unit_of_work)

	with Session(engine) as verify:
		assert verify.get(DeviceRow, "router-01").status == "online"
		assert verify.scalars(select(AlertRow)).all() == []
