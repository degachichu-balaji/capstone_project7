import logging
import re
import uuid
from urllib.parse import urlsplit

import structlog


_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_SAFE_DEVICE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}\Z")
_SENSITIVE_FIELD_NAMES = {
	"password", "hashed_password", "token", "access_token", "refresh_token",
	"api_key", "authorization", "secret",
}
_configured = False


class _UvicornAccessFilter(logging.Filter):
	def filter(self, record: logging.LogRecord) -> bool:
		if isinstance(record.args, tuple) and len(record.args) >= 3:
			request_target = record.args[2]
			if isinstance(request_target, str):
				args = list(record.args)
				args[2] = urlsplit(request_target).path
				record.args = tuple(args)
		return True


def redact_sensitive_fields(logger, method_name, event_dict):
	return {
		key: "***" if isinstance(key, str) and key.casefold() in _SENSITIVE_FIELD_NAMES else value
		for key, value in event_dict.items()
	}


def configure_logging() -> None:
	global _configured
	if _configured:
		return

	processors = [
		structlog.contextvars.merge_contextvars,
		structlog.processors.add_log_level,
		structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
	]
	structlog.configure(
		processors=[*processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
		logger_factory=structlog.stdlib.LoggerFactory(),
		wrapper_class=structlog.stdlib.BoundLogger,
		cache_logger_on_first_use=True,
	)

	formatter = structlog.stdlib.ProcessorFormatter(
		foreign_pre_chain=processors,
		processors=[
			structlog.stdlib.ProcessorFormatter.remove_processors_meta,
			redact_sensitive_fields,
			structlog.processors.JSONRenderer(),
		],
	)
	app_logger = logging.getLogger("app")
	app_logger.setLevel(logging.INFO)
	app_logger.propagate = False
	if not any(getattr(handler, "_netpulse_json_handler", False) for handler in app_logger.handlers):
		handler = logging.StreamHandler()
		handler.setFormatter(formatter)
		handler._netpulse_json_handler = True
		app_logger.addHandler(handler)
		access_logger = logging.getLogger("uvicorn.access")
		if not any(getattr(item, "_netpulse_access_filter", False) for item in access_logger.filters):
			access_filter = _UvicornAccessFilter()
			access_filter._netpulse_access_filter = True
			access_logger.addFilter(access_filter)
	logging.getLogger().setLevel(logging.INFO)
	_configured = True


def choose_request_id(candidate: str | None) -> str:
	if candidate is not None and _REQUEST_ID_PATTERN.fullmatch(candidate):
		return candidate
	return uuid.uuid4().hex


def safe_device_id(device_id: str) -> str:
	if _SAFE_DEVICE_ID_PATTERN.fullmatch(device_id):
		return device_id
	return "[redacted]"