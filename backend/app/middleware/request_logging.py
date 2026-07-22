import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.logging import get_logger

logger = get_logger("http")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """One structured JSON log line per request + X-Request-ID propagation."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        start = time.perf_counter()
        response = None
        try:
            response = await call_next(request)
            return response
        finally:
            latency = round(time.perf_counter() - start, 4)
            logger.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status=getattr(response, "status_code", 500),
                latency_seconds=latency,
                client=request.client.host if request.client else None,
            )
            if response is not None:
                response.headers["X-Request-ID"] = request_id
