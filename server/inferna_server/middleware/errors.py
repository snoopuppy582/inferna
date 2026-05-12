import traceback

import structlog
from fastapi import HTTPException
from fastapi.exception_handlers import http_exception_handler
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = structlog.get_logger()


async def global_exception_handler(request: Request, exc: Exception) -> Response:
    """Catch all unhandled exceptions and return an OpenAI-compatible error body.

    ``HTTPException`` instances are re-raised through FastAPI's default handler
    so their intended status codes and messages are preserved.
    """
    if isinstance(exc, HTTPException):
        return await http_exception_handler(request, exc)

    logger.error(
        "unhandled_exception",
        path=str(request.url.path),
        method=str(request.method),
        exc_info=traceback.format_exc(),
    )

    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "message": "Internal server error",
                "type": "server_error",
                "code": 500,
            }
        },
    )
