import hashlib
import logging
import os
import traceback
from types import TracebackType
from typing import TypeAlias

import structlog
from structlog.typing import EventDict, WrappedLogger


ExceptionInfo: TypeAlias = tuple[type[BaseException], BaseException, TracebackType | None]
SENSITIVE_FIELDS = frozenset({"password", "token", "api_key", "authorization", "secret"})


def redact_sensitive_fields(
	_logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
	for key in event_dict:
		if key.lower() in SENSITIVE_FIELDS:
			event_dict[key] = "***"
	return event_dict


def safe_exception_trace(exc_info: ExceptionInfo) -> str:
	"""Render stack locations without exception messages, source lines, or locals."""
	frames = traceback.extract_tb(exc_info[2])
	return "\n".join(
		f'{os.path.basename(frame.filename)}:{frame.lineno} in {frame.name}'
		for frame in frames
	)


def configure_logging() -> None:
	structlog.configure(
		processors=[
			structlog.contextvars.merge_contextvars,
			structlog.stdlib.filter_by_level,
			structlog.stdlib.add_log_level,
			structlog.processors.TimeStamper(fmt="iso", utc=True),
			structlog.processors.ExceptionRenderer(safe_exception_trace),
			redact_sensitive_fields,
			structlog.processors.JSONRenderer(),
		],
		wrapper_class=structlog.stdlib.BoundLogger,
		logger_factory=structlog.stdlib.LoggerFactory(),
		cache_logger_on_first_use=False,
	)
	logger = logging.getLogger("netpulse")
	if logger.level == logging.NOTSET:
		logger.setLevel(logging.INFO)
	if not logger.hasHandlers():
		handler = logging.StreamHandler()
		handler.setFormatter(logging.Formatter("%(message)s"))
		logger.addHandler(handler)


def device_id_fingerprint(device_id: str) -> str:
	return hashlib.sha256(device_id.encode("utf-8", errors="surrogatepass")).hexdigest()
