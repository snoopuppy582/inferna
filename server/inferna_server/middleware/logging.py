import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware that logs every request with a unique ``trace_id``.

    The ``trace_id`` is attached to the structlog context and returned
    as the ``X-Trace-ID`` response header.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        trace_id: str = uuid.uuid4().hex[:12]
        start: float = time.monotonic()

        with structlog.contextvars.bound_contextvars(trace_id=trace_id):
            response: Response = await call_next(request)
            duration_ms: int = int((time.monotonic() - start) * 1000)

            structlog.get_logger().info(
                "request",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=duration_ms,
                trace_id=trace_id,
            )

        response.headers["X-Trace-ID"] = trace_id
        return response
