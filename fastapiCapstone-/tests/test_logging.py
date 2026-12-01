import json
import logging
from datetime import datetime
from types import SimpleNamespace

import pytest
import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars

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


def test_existing_root_handler_receives_one_json_event(monkeypatch):
	class CollectHandler(logging.Handler):
		def __init__(self):
			super().__init__()
			self.messages = []

		def emit(self, record):
			self.messages.append(self.format(record))

	parent = logging.Logger("test-root")
	handler = CollectHandler()
	parent.addHandler(handler)
	logger = logging.Logger("test-netpulse")
	logger.parent = parent
	monkeypatch.setattr(logging_config, "logging", logging_for(logger))
	original_config = structlog.get_config()
	try:
		logging_config.configure_logging()
		logging_config.configure_logging()
		assert logger.handlers == []
		structlog.wrap_logger(logger).info("device_registered", device_id="fingerprint")
		assert len(handler.messages) == 1
		assert json.loads(handler.messages[0])["event"] == "device_registered"
	finally:
		structlog.configure(**original_config)
		parent.removeHandler(handler)
		handler.close()


def test_registration_and_missing_device_log_only_safe_fingerprints(caplog):
	logging_config.configure_logging()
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

	events = [json.loads(record.getMessage()) for record in caplog.records]
	assert len(events) == 1
	assert [(event["event"], event["level"], event["device_id"]) for event in events] == [
		("device_registered", "info", device_id_fingerprint(device_id)),
	]
	for event in events:
		assert set(event) == {"event", "level", "timestamp", "device_id"}
		assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
	assert "password=secret" not in caplog.text
	assert "token-secret-name" not in caplog.text
	assert "token=missing" not in caplog.text
	assert "forged" not in caplog.text


def test_json_output_is_single_line_per_event_with_context(monkeypatch, capsys):
	logger = logging.Logger("test-netpulse")
	monkeypatch.setattr(logging_config, "logging", logging_for(logger))
	original_config = structlog.get_config()
	try:
		logging_config.configure_logging()
		logging_config.configure_logging()
		assert len(logger.handlers) == 1
		bind_contextvars(request_id="request-123")
		logger_for_test = structlog.wrap_logger(logger)
		logger_for_test.info("device_registered", device_id="fingerprint")
		lines = capsys.readouterr().err.splitlines()
		assert len(lines) == 1
		event = json.loads(lines[0])
		assert event["event"] == "device_registered"
		assert event["level"] == "info"
		assert event["device_id"] == "fingerprint"
		assert event["request_id"] == "request-123"
		assert datetime.fromisoformat(event["timestamp"]).tzinfo is not None
	finally:
		clear_contextvars()
		structlog.configure(**original_config)
		for handler in logger.handlers[:]:
			logger.removeHandler(handler)
			handler.close()


def test_sensitive_fields_are_redacted_in_json_output(monkeypatch, capsys):
	logger = logging.Logger("test-netpulse")
	monkeypatch.setattr(logging_config, "logging", logging_for(logger))
	original_config = structlog.get_config()
	try:
		logging_config.configure_logging()
		bind_contextvars(AuThOrIzAtIoN="DEMO-CONTEXT")
		structlog.wrap_logger(logger).info(
			"redaction_demo",
			token="DEMO-DO-NOT-USE",
			device_id="RTR-TEST",
			Password="DEMO-PASSWORD",
			API_KEY="DEMO-KEY",
			SeCrEt="DEMO-SECRET",
			token_hint="safe-value",
		)
		lines = capsys.readouterr().err.splitlines()
		assert len(lines) == 1
		event = json.loads(lines[0])
		for key in ("token", "Password", "API_KEY", "AuThOrIzAtIoN", "SeCrEt"):
			assert event[key] == "***"
		assert event["device_id"] == "RTR-TEST"
		assert event["token_hint"] == "safe-value"
		assert event["event"] == "redaction_demo"
		assert "DEMO-" not in lines[0]
	finally:
		clear_contextvars()
		structlog.configure(**original_config)
		for handler in logger.handlers[:]:
			logger.removeHandler(handler)
			handler.close()
