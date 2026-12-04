from contextlib import asynccontextmanager
import time
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog
import structlog.contextvars

from app.db.database import Base, engine
from app.config import CORS_ORIGINS
from app.logging_config import (
	choose_request_id,
	configure_logging,
	safe_device_id,
)
from app.routes.analytics import router as analytics_router
from app.routes.alerts import router as alerts_router
from app.routes.auth import router as auth_router
from app.routes.devices import router as devices_router
from app.routes.health import router as health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
	configure_logging()
	from app.db import models  # noqa: F401

	Base.metadata.create_all(bind=engine)
	yield


app = FastAPI(title="Device API", lifespan=lifespan)
app.add_middleware(
	CORSMiddleware,
	allow_origins=CORS_ORIGINS,
	allow_credentials=False,
	allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
	allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


def add_security_headers(response):
	response.headers["X-Content-Type-Options"] = "nosniff"
	response.headers["X-Frame-Options"] = "DENY"
	response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
	return response


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
	structlog.contextvars.clear_contextvars()
	started_at = time.perf_counter()
	request_id = choose_request_id(request.headers.get("X-Request-ID"))
	structlog.contextvars.bind_contextvars(request_id=request_id)
	status_code = 500
	try:
		response = await call_next(request)
		status_code = response.status_code
		response.headers["X-Request-ID"] = request_id
		return add_security_headers(response)
	except Exception as error:
		logger.exception(
			"request_failed",
			error_type=type(error).__name__,
			stack_trace=[
				{
					"file": traceback_frame.filename.rsplit("/", 1)[-1],
					"line": traceback_frame.lineno,
					"function": traceback_frame.name,
				}
				for traceback_frame in traceback.extract_tb(error.__traceback__)
			],
			exc_info=False,
		)
		raise
	finally:
		route = request.scope.get("route")
		path = getattr(route, "path", request.url.path)
		logger.info(
			"request_completed",
			method=request.method,
			path=path,
			status_code=status_code,
			duration_ms=round((time.perf_counter() - started_at) * 1000, 3),
		)
		structlog.contextvars.clear_contextvars()


@app.middleware("http")
async def handle_unexpected_errors(request: Request, call_next):
	try:
		return await call_next(request)
	except Exception:
		return add_security_headers(
			JSONResponse(status_code=500, content={"detail": "Internal server error"})
		)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError) -> JSONResponse:
	return JSONResponse(status_code=422, content={"detail": "Invalid request"})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
	return add_security_headers(JSONResponse(status_code=500, content={"detail": "Internal server error"}))


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
	request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
	logger.warning(
		"domain_error",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
	request: Request, error: DeviceNotFoundError
) -> JSONResponse:
	logger.warning(
		"domain_error",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=404, content={"detail": str(error)})


app.include_router(devices_router)
app.include_router(alerts_router)
app.include_router(health_router)
app.include_router(analytics_router)
app.include_router(auth_router)
