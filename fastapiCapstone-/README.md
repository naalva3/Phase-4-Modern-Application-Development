# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, the repository stores data in SQLite, and the events module creates alerts when a device goes offline.

On startup, the app creates a local SQLite database (`netpulse.db`) and its tables if needed. Devices and alerts persist across restarts. The database is relative to the working directory used to start the application. Each request uses a session whose dependency commits on success and rolls back on failure.

Application logging defaults to INFO and uses named `netpulse` loggers with one JSON object per event. Registration emits a `device_registered` event when the write is staged, before the request transaction commits; missing devices emit a `device_not_found` warning. The `device_id` field contains a SHA-256 fingerprint, not the raw ID, and request bodies are not logged by these events.

Every request receives an `X-Request-ID` response header, also included as `request_id` in application logs. A single client-supplied ID is accepted only if it is 1–64 ASCII letters, digits, underscores or hyphens; otherwise a new UUID is generated.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

Start the development server from the project root:

```bash
python -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json).

Uvicorn is the ASGI server and FastAPI provides the ASGI application. ASGI supports asynchronous endpoints, such as the simulated probe, unlike the older synchronous WSGI interface. In this small lab, the async probe currently performs a synchronous SQLAlchemy lookup on the event loop, which can block it; for production, move that lookup to a sync route or worker thread, or use an async database driver.

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

Demonstrate create, read, update, and delete with a separate temporary SQLite database:

```bash
python -m examples.sqlite_crud_demo
```

The demo deletes only its temporary sample device; there is no public delete endpoint.

## Endpoints

- `POST /devices` registers a device and returns `201`.
- `GET /devices` lists registered devices.
- `GET /devices/summary` returns device totals, status counts, and sorted unique device types.
- `GET /devices/{device_id}` retrieves a device.
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

## Tests

Run the service tests from the project root:

```bash
python -m pytest -q
```
