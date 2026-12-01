import hashlib
import logging

import structlog


def configure_logging() -> None:
	structlog.configure(
		processors=[
			structlog.contextvars.merge_contextvars,
			structlog.stdlib.filter_by_level,
			structlog.stdlib.add_log_level,
			structlog.processors.TimeStamper(fmt="iso", utc=True),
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
