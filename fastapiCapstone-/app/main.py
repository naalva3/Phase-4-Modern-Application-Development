import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from structlog.contextvars import bind_contextvars, clear_contextvars

import app.db.models
from app.db.database import Base, engine, get_session
from app.logging_config import configure_logging
from app.routes.alerts import router as alerts_router
from app.routes.devices import router as devices_router
from app.routes.health import router as health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
	configure_logging()
	Base.metadata.create_all(bind=engine)
	yield


app = FastAPI(
	title="Device API",
	lifespan=lifespan,
	dependencies=[Depends(get_session, scope="function")],
)


@app.middleware("http")
async def request_id_middleware(
	request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
	clear_contextvars()
	try:
		values = request.headers.getlist("X-Request-ID")
		if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", values[0]):
			request_id = values[0]
		else:
			request_id = uuid.uuid4().hex
		bind_contextvars(request_id=request_id)
		response = await call_next(request)
		response.headers["X-Request-ID"] = request_id
		return response
	finally:
		clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
	request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
	return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
	request: Request, error: DeviceNotFoundError
) -> JSONResponse:
	return JSONResponse(status_code=404, content={"detail": str(error)})


app.include_router(devices_router)
app.include_router(alerts_router)
app.include_router(health_router)
