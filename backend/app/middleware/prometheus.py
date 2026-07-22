import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.metrics import REQUEST_COUNT, REQUEST_LATENCY


def _path_template(request: Request) -> str:
    route = request.scope.get("route")
    if route is not None and getattr(route, "path", None):
        return route.path
    return "unmatched"


class PrometheusMiddleware(BaseHTTPMiddleware):
    """Low-cardinality HTTP metrics (route templates, not raw URLs)."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/metrics":
            return await call_next(request)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            labels = {
                "method": request.method,
                "path": _path_template(request),
            }
            REQUEST_LATENCY.labels(**labels).observe(elapsed)
            REQUEST_COUNT.labels(**labels, status=str(status)).inc()
