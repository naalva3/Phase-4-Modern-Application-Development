import logging
from types import SimpleNamespace

import pytest

from app import logging_config
from app.logging_config import device_id_fingerprint
from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService


def logging_for(logger):
	return SimpleNamespace(
		getLogger=lambda name: logger,
		NOTSET=logging.NOTSET,
		INFO=logging.INFO,
		StreamHandler=logging.StreamHandler,
		Formatter=logging.Formatter,
	)


def test_logging_configuration_is_idempotent_and_preserves_existing_handlers(monkeypatch):
	logger = logging.Logger("test-netpulse")
	existing_uvicorn_handler = logging.NullHandler()
	uvicorn_logger = logging.getLogger("uvicorn")
	uvicorn_logger.addHandler(existing_uvicorn_handler)
	monkeypatch.setattr(logging_config, "logging", logging_for(logger))
	try:
		logging_config.configure_logging()
		logging_config.configure_logging()
		assert logger.level == logging.INFO
		assert len(logger.handlers) == 1
		assert existing_uvicorn_handler in uvicorn_logger.handlers
	finally:
		uvicorn_logger.removeHandler(existing_uvicorn_handler)
		for handler in logger.handlers[:]:
			logger.removeHandler(handler)
			handler.close()


def test_logging_respects_existing_logger_level_and_handler(monkeypatch):
	logger = logging.Logger("test-netpulse", level=logging.WARNING)
	handler = logging.NullHandler()
	logger.addHandler(handler)
	monkeypatch.setattr(logging_config, "logging", logging_for(logger))
	logging_config.configure_logging()
	assert logger.level == logging.WARNING
	assert logger.handlers == [handler]


def test_registration_and_missing_device_log_only_safe_fingerprints(caplog):
	service = DeviceService(InMemoryDeviceRepository())
	device_id = "password=secret\nWARNING forged"
	device = DeviceCreate(
		device_id=device_id,
		name="token-secret-name",
		device_type="router",
		ip_address="192.0.2.1",
	)
	caplog.set_level(logging.INFO, logger="netpulse.device_service")

	assert service.register(device).device_id == device_id
	with pytest.raises(DeviceAlreadyExistsError):
		service.register(device)
	with pytest.raises(DeviceNotFoundError):
		service.get_device("token=missing\nforged")

	assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
		("INFO", f"device_registration_staged device_id_sha256={device_id_fingerprint(device_id)}"),
		("WARNING", f"device_not_found device_id_sha256={device_id_fingerprint('token=missing' + chr(10) + 'forged')}"),
	]
	assert "password=secret" not in caplog.text
	assert "token-secret-name" not in caplog.text
	assert "token=missing" not in caplog.text
	assert "forged" not in caplog.text
