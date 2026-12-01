import hashlib
import logging


def configure_logging() -> None:
	logger = logging.getLogger("netpulse")
	if logger.level == logging.NOTSET:
		logger.setLevel(logging.INFO)
	if not logger.hasHandlers():
		handler = logging.StreamHandler()
		handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
		logger.addHandler(handler)


def device_id_fingerprint(device_id: str) -> str:
	return hashlib.sha256(device_id.encode("utf-8", errors="surrogatepass")).hexdigest()
