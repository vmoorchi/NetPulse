import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars

import app.db.models
from app.config import CORS_ORIGINS
from app.db.database import Base, engine, get_session
from app.db.models import AlertRow
from app.logging_config import configure_logging, device_id_fingerprint
from app.routes.analytics import router as analytics_router
from app.routes.alerts import router as alerts_router
from app.routes.auth import router as auth_router
from app.routes.devices import router as devices_router
from app.routes.health import router as health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


logger = structlog.get_logger("netpulse.http")


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
	configure_logging()
	Base.metadata.create_all(bind=engine)
	for index in AlertRow.__table__.indexes:
		index.create(bind=engine, checkfirst=True)
	yield


app = FastAPI(
	title="Device API",
	lifespan=lifespan,
	dependencies=[Depends(get_session, scope="function")],
)
app.add_middleware(
	CORSMiddleware,
	allow_origins=list(CORS_ORIGINS),
	allow_credentials=False,
	allow_methods=["GET", "POST", "PATCH"],
	allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(
	request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
	clear_contextvars()
	started = time.perf_counter()
	try:
		values = request.headers.getlist("X-Request-ID")
		if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", values[0]):
			request_id = values[0]
		else:
			request_id = uuid.uuid4().hex
		bind_contextvars(request_id=request_id)
		status_code = 500
		try:
			response = await call_next(request)
			status_code = response.status_code
		except Exception as error:
			# stdlib logger.exception would append a second, unsanitized traceback.
			logger.error("request_failed", error_type=type(error).__name__, exc_info=True)
			raise
		finally:
			route = request.scope.get("route")
			path = getattr(route, "path", None) or request.url.path
			logger.info(
				"request_completed",
				method=request.method,
				path=path,
				status_code=status_code,
				duration_ms=(time.perf_counter() - started) * 1000,
			)
		response.headers["X-Request-ID"] = request_id
		response.headers["X-Content-Type-Options"] = "nosniff"
		response.headers["X-Frame-Options"] = "DENY"
		response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
		return response
	finally:
		clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
	request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
	logger.warning(
		"device_error",
		error_type=type(error).__name__,
		device_id=device_id_fingerprint(error.device_id),
	)
	return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
	request: Request, error: DeviceNotFoundError
) -> JSONResponse:
	logger.warning(
		"device_error",
		error_type=type(error).__name__,
		device_id=device_id_fingerprint(error.device_id),
	)
	return JSONResponse(status_code=404, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def request_validation_handler(
	request: Request, error: RequestValidationError
) -> JSONResponse:
	validation_errors = error.errors()
	for validation_error in validation_errors:
		validation_error.pop("input", None)
	return JSONResponse(
		status_code=422,
		content={"detail": jsonable_encoder(validation_errors)},
	)


app.include_router(auth_router)
app.include_router(devices_router)
app.include_router(alerts_router)
app.include_router(analytics_router)
app.include_router(health_router)
