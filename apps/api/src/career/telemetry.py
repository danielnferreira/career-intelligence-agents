import json
import logging


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(record.msg, separators=(",", ":"), ensure_ascii=True)


logger = logging.getLogger("career.telemetry")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def request_metric(route: str, method: str, status: int, latency_ms: float, correlation: str):
    logger.info(
        {
            "event": "http_request",
            "route": route,
            "method": method,
            "status": status,
            "latency_ms": round(latency_ms, 2),
            "correlation_id": correlation,
        }
    )
