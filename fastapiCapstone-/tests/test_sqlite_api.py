import asyncio
import json
import logging

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app import main
from app.db import database
from app.db.database import get_session
from app.dependencies import get_device_repository, get_device_service
from app.logging_config import device_id_fingerprint
from app.repositories.contracts import DeviceRepository
from app.services.device_service import DeviceService


@pytest.fixture
def api_database(sqlite_engine, monkeypatch):
	events = []

	class TrackedSession(Session):
		def __init__(self, *args, **kwargs):
			super().__init__(*args, **kwargs)
			events.append("open")

		def commit(self):
			events.append("commit")
			super().commit()

		def rollback(self):
			events.append("rollback")
			super().rollback()

		def close(self):
			events.append("close")
			super().close()

	monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=sqlite_engine, class_=TrackedSession))
	monkeypatch.setattr(main, "engine", sqlite_engine)
	return events


async def request(method, path, body=None, events=None):
	messages = []
	payload = b"" if body is None else json.dumps(body).encode()

	async def receive():
		return {"type": "http.request", "body": payload, "more_body": False}

	async def send(message):
		if message["type"] == "http.response.start" and events is not None:
			events.append(f"response:{message['status']}")
		messages.append(message)

	scope = {
		"type": "http",
		"asgi": {"version": "3.0", "spec_version": "2.3"},
		"http_version": "1.1",
		"method": method,
		"scheme": "http",
		"path": path,
		"raw_path": path.encode(),
		"query_string": b"",
		"root_path": "",
		"headers": [(b"content-type", b"application/json")],
		"server": ("testserver", 80),
		"client": ("testclient", 1234),
	}
	await main.app(scope, receive, send)
	status = next(message["status"] for message in messages if message["type"] == "http.response.start")
	content = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
	return status, json.loads(content) if content else None


def test_sqlite_endpoints_and_persistence(api_database):
	async def run():
		device = {
			"device_id": "router-01",
			"name": "Main router",
			"device_type": "router",
			"ip_address": "192.168.1.10",
		}
		async with main.app.router.lifespan_context(main.app):
			status, created = await request("POST", "/devices", device, api_database)
			assert status == 201
			assert created == {**device, "status": "online"}
			assert api_database == ["open", "commit", "close", "response:201"]
			api_database.clear()
			assert (await request("GET", "/devices/router-01")) == (200, created)
			assert (await request("GET", "/devices")) == (200, [created])

			assert (await request("POST", "/devices", device))[0] == 409
			assert (await request("POST", "/devices", {**device, "device_id": "invalid", "ip_address": "::1"}))[0] == 422
			assert (await request("GET", "/devices/missing"))[0] == 404
			assert (await request("PATCH", "/devices/missing/status", {"status": "offline"}))[0] == 404
			assert (await request("PATCH", "/devices/router-01/status", {"status": "invalid"}))[0] == 422
			assert (await request("GET", "/alerts"))[1] == []
			offline_device = {**device, "device_id": "switch-01", "device_type": "switch", "status": "offline"}
			assert (await request("POST", "/devices", offline_device))[0] == 201
			assert (await request("GET", "/alerts"))[1] == []
			status, updated = await request("PATCH", "/devices/router-01/status", {"status": "offline"})
			assert status == 200
			assert updated == {**created, "status": "offline"}
			assert (await request("PATCH", "/devices/router-01/status", {"status": "offline"}))[0] == 200
			alerts = (await request("GET", "/alerts"))[1]
			assert len(alerts) == 1
			assert alerts[0]["device_id"] == "router-01"
			assert alerts[0]["message"] == "Device router-01 went offline."
			assert alerts[0]["timestamp"].endswith("Z")
			assert (await request("GET", "/devices/summary")) == (200, {
				"total_devices": 2,
				"online_count": 0,
				"offline_count": 2,
				"device_types": ["router", "switch"],
			})
			assert (await request("GET", "/devices/router-01/probe"))[1] == {
				"device_id": "router-01", "reachable": True, "simulated": True,
			}
			assert (await request("GET", "/devices/missing/probe"))[0] == 404
			assert len((await request("GET", "/alerts"))[1]) == 1

		async with main.app.router.lifespan_context(main.app):
			assert (await request("GET", "/devices/router-01"))[1]["status"] == "offline"
			assert len((await request("GET", "/devices"))[1]) == 2
			assert len((await request("GET", "/alerts"))[1]) == 1

	asyncio.run(run())


def test_shared_function_scoped_dependency_cache(api_database):
	original_routes = main.app.router.routes[:]

	@main.app.get("/test-dependency-sharing")
	def check_shared(
		repository: DeviceRepository = Depends(get_device_repository),
		service: DeviceService = Depends(get_device_service),
		session: Session = Depends(get_session, scope="function"),
	):
		return {
			"same_repository": service._repository is repository,
			"same_session": repository._session is session,
		}

	try:
		async def run():
			async with main.app.router.lifespan_context(main.app):
				return await request("GET", "/test-dependency-sharing", events=api_database)

		status, result = asyncio.run(run())
		assert status == 200
		assert result == {"same_repository": True, "same_session": True}
		assert api_database == ["open", "commit", "close", "response:200"]
	finally:
		main.app.router.routes[:] = original_routes


def test_failed_response_rolls_back_device_and_alert(api_database):
	original_routes = main.app.router.routes[:]

	@main.app.get("/test-rollback")
	def fail_after_update(
		service: DeviceService = Depends(get_device_service),
	):
		service.update_status("router-01", "offline")
		raise RuntimeError("request failed")

	try:
		async def run():
			async with main.app.router.lifespan_context(main.app):
				assert (await request("POST", "/devices", {
					"device_id": "router-01", "name": "Router",
					"device_type": "router", "ip_address": "192.0.2.1",
				}))[0] == 201
				api_database.clear()
				with pytest.raises(RuntimeError, match="request failed"):
					await request("GET", "/test-rollback", events=api_database)
				assert api_database == ["open", "rollback", "close", "response:500"]
				assert (await request("GET", "/devices/router-01"))[1]["status"] == "online"
				assert (await request("GET", "/alerts"))[1] == []

		asyncio.run(run())
	finally:
		main.app.router.routes[:] = original_routes


def test_http_logging_preserves_registration_and_missing_responses(api_database, caplog):
	caplog.set_level(logging.INFO, logger="netpulse.device_service")

	async def run():
		async with main.app.router.lifespan_context(main.app):
			created = await request("POST", "/devices", {
				"device_id": "router-01", "name": "Sensitive name",
				"device_type": "router", "ip_address": "192.0.2.1",
			})
			missing = await request("GET", "/devices/missing")
			return created, missing

	created, missing = asyncio.run(run())
	assert created[0] == 201
	assert created[1]["device_id"] == "router-01"
	assert missing == (404, {"detail": "Device 'missing' was not found"})
	logged = [json.loads(record.getMessage()) for record in caplog.records
			if record.name == "netpulse.device_service"]
	assert [(event["event"], event["level"], event["device_id"]) for event in logged] == [
		("device_registered", "info", device_id_fingerprint("router-01")),
		("device_not_found", "warning", device_id_fingerprint("missing")),
	]
	assert all(set(event) == {"event", "level", "timestamp", "device_id", "request_id"} for event in logged)
	assert "Sensitive name" not in caplog.text
