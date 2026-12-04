import asyncio
import json
import logging
from io import StringIO
from types import SimpleNamespace

import pytest
import structlog
from structlog.testing import capture_logs

from app.logging_config import _UvicornAccessFilter, redact_sensitive_fields
from app.main import (
	device_already_exists_handler,
	device_not_found_handler,
	request_id_middleware,
)
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


def test_json_logging_redacts_sensitive_exact_fields() -> None:
	output = StringIO()
	logger = structlog.wrap_logger(
		structlog.PrintLogger(file=output),
		processors=[redact_sensitive_fields, structlog.processors.JSONRenderer()],
	)

	logger.info(
		"redaction_demo",
		token="DEMO-DO-NOT-USE",
		ToKeN="DEMO-CASE-INSENSITIVE",
		access_token="DEMO-ACCESS-TOKEN",
		hashed_password="DEMO-PASSWORD-HASH",
		device_id="RTRTEST",
	)
	logged_event = json.loads(output.getvalue())

	assert logged_event["token"] == "***"
	assert logged_event["ToKeN"] == "***"
	assert logged_event["access_token"] == "***"
	assert logged_event["hashed_password"] == "***"
	assert logged_event["device_id"] == "RTRTEST"
	assert logged_event["event"] == "redaction_demo"


def test_uvicorn_access_filter_removes_query_string() -> None:
	record = logging.LogRecord(
		"uvicorn.access",
		20,
		"server.py",
		1,
		'%s - "%s %s HTTP/%s" %d',
		("127.0.0.1", "GET", "/devices/router-01?token=private", "1.1", 404),
		None,
	)

	assert _UvicornAccessFilter().filter(record)
	assert record.args[2] == "/devices/router-01"
	assert "private" not in record.getMessage()


@pytest.mark.parametrize(
	("handler", "error", "status_code", "error_type"),
	[
		(device_not_found_handler, DeviceNotFoundError("missing-01"), 404, "DeviceNotFoundError"),
		(device_already_exists_handler, DeviceAlreadyExistsError("duplicate-01"), 409, "DeviceAlreadyExistsError"),
	],
)
def test_domain_error_handler_logs_one_safe_warning(
	handler, error, status_code: int, error_type: str
) -> None:
	with capture_logs() as events:
		response = asyncio.run(handler(None, error))

	assert response.status_code == status_code
	assert len(events) == 1
	assert events[0]["event"] == "domain_error"
	assert events[0]["error_type"] == error_type
	assert events[0]["device_id"] == error.device_id


def test_middleware_logs_completion_and_sanitized_unexpected_error() -> None:
	request = SimpleNamespace(
		headers={"X-Request-ID": "middleware-test-01"},
		method="GET",
		scope={"route": SimpleNamespace(path="/devices/{device_id}")},
		url=SimpleNamespace(path="/devices/private-id"),
	)

	async def fail_request(_request):
		assert structlog.contextvars.get_contextvars()["request_id"] == "middleware-test-01"
		raise RuntimeError("credential=do-not-log-this-secret")

	with capture_logs() as events:
		with pytest.raises(RuntimeError):
			asyncio.run(request_id_middleware(request, fail_request))

	assert [event["event"] for event in events] == ["request_failed", "request_completed"]
	failed_event, completed_event = events
	assert failed_event["error_type"] == "RuntimeError"
	assert failed_event["stack_trace"]
	assert "do-not-log-this-secret" not in repr(events)
	assert completed_event["method"] == "GET"
	assert completed_event["path"] == "/devices/{device_id}"
	assert completed_event["status_code"] == 500
	assert completed_event["duration_ms"] >= 0
	assert structlog.contextvars.get_contextvars() == {}