"""OpenAI-compatible API proxy.

Proxies ``/v1/chat/completions``, ``/v1/completions``, and ``/v1/models``
requests to workers running vLLM instances.  Supports streaming (SSE) and
non-streaming modes with in-memory rate limiting and OpenAI-format errors.
"""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import AsyncGenerator
from typing import Any

import httpx
import structlog
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from inferna_server.database import get_db
from inferna_server.models.deployment import Deployment
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node

# Default fallback port when deployment has no vLLM port assigned
_VLLM_DEFAULT_PORT: int = 8000

logger = structlog.get_logger()
router = APIRouter(prefix="/v1")

# =========================================================================
# Rate limiter
# =========================================================================


class RateLimiter:
    """Simple in-memory sliding-window rate limiter.

    Parameters
    ----------
    max_requests : int
        Maximum number of requests allowed within *window_seconds*.
    window_seconds : int
        Width of the sliding window in seconds.
    """

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}

    def check(self, key: str) -> bool:
        """Return *True* if the request is allowed, *False* if rate-limited."""
        now = time.monotonic()
        if key not in self._buckets:
            self._buckets[key] = deque()

        bucket = self._buckets[key]

        # Prune timestamps outside the window.
        while bucket and bucket[0] <= now - self.window_seconds:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            return False

        bucket.append(now)
        return True


# Module-level singleton (configurable via dependency override in tests).
_rate_limiter: RateLimiter = RateLimiter()


def get_rate_limiter() -> RateLimiter:
    """FastAPI dependency: returns the global rate limiter."""
    return _rate_limiter


# =========================================================================
# OpenAI request / response models
# =========================================================================


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None


class CompletionRequest(BaseModel):
    model: str
    prompt: str
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None


# =========================================================================
# Helper functions
# =========================================================================


async def find_deployment_for_model(db: AsyncSession, model_name: str) -> Deployment | None:
    """Find a ready deployment matching *model_name*.

    Queries ``Deployment`` with status ``"ready"`` joined to
    ``ModelMetadata`` (by name) and ``Node`` (for the worker IP).
    Returns ``None`` when no match is found.
    """
    stmt = (
        select(Deployment)
        .join(ModelMetadata, Deployment.model_id == ModelMetadata.id)
        .join(Node, Deployment.node_id == Node.id)
        .options(joinedload(Deployment.model), joinedload(Deployment.node))
        .where(
            ModelMetadata.name == model_name,
            Deployment.status == "ready",
        )
    )
    result = await db.execute(stmt)
    return result.unique().scalar_one_or_none()


def get_vllm_endpoint(deployment: Deployment, path: str = "/v1/chat/completions") -> str:
    """Construct the vLLM HTTP URL for *deployment*.

    Uses the worker's IP and the ``vllm_port`` stored on the deployment.
    """
    worker_ip = deployment.node.ip if deployment.node else "127.0.0.1"
    port = deployment.vllm_port or _VLLM_DEFAULT_PORT
    return f"http://{worker_ip}:{port}{path}"


async def _proxy_to_vllm(
    client: httpx.AsyncClient,
    url: str,
    body: dict[str, Any],
    request: Request,
) -> JSONResponse | None:
    """Forward a non-streaming request to the vLLM backend.

    Propagates ``X-Request-ID``.  Retries once on 5xx errors.
    Returns a ``JSONResponse`` on success, or a 503 ``JSONResponse``
    when the upstream remains unavailable after the retry.
    """
    headers = _build_proxy_headers(request)

    for attempt in range(2):  # one retry on 5xx
        response = await client.post(url, json=body, headers=headers)
        if response.status_code < 500:
            return JSONResponse(content=response.json(), status_code=response.status_code)
        if attempt == 0:
            logger.warning("vllm_5xx_retrying", url=url, status=response.status_code)
            continue
        # Second attempt still failed.
        logger.error("vllm_unavailable", url=url)
        return _openai_error_response(503, "upstream_error", "vLLM backend unavailable")

    # Unreachable — kept for type-safety.
    return _openai_error_response(503, "upstream_error", "vLLM backend unavailable")


async def _proxy_stream_to_vllm(
    client: httpx.AsyncClient,
    url: str,
    body: dict[str, Any],
    request: Request,
) -> AsyncGenerator[str, None]:
    """Proxy a streaming request, forwarding SSE chunks immediately."""
    headers = _build_proxy_headers(request)

    for attempt in range(2):
        async with client.stream("POST", url, json=body, headers=headers) as response:
            if response.status_code < 500:
                async for chunk in response.aiter_text():
                    yield chunk
                return
            if attempt == 0:
                logger.warning("vllm_5xx_retrying", url=url, status=response.status_code)
                continue
            # Second failure — yield an error SSE event and stop.
            error_body = {
                "error": {
                    "message": "vLLM backend unavailable",
                    "type": "upstream_error",
                    "code": "upstream_error",
                }
            }
            yield f"data: {json.dumps(error_body)}\n\n"
            yield "data: [DONE]\n\n"


def _build_proxy_headers(request: Request) -> dict[str, str]:
    """Build headers for the proxied request (trace propagation)."""
    headers: dict[str, str] = {
        "Content-Type": "application/json",
    }
    request_id = request.headers.get("X-Request-ID")
    if request_id:
        headers["X-Request-ID"] = request_id
    return headers


def _openai_error_response(
    status_code: int,
    error_type: str,
    message: str,
    code: str | None = None,
) -> JSONResponse:
    """Return a ``JSONResponse`` with an OpenAI-compatible error body."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "code": code or error_type,
            }
        },
    )


# =========================================================================
# Routes
# =========================================================================


@router.get("/models")
async def list_models(
    db: AsyncSession = Depends(get_db),
) -> dict:
    """List all currently deployed models in OpenAI format.

    Returns
    -------
    dict
        ``{"object": "list", "data": [...]}`` — each entry follows the
        OpenAI model object schema.
    """
    stmt = (
        select(Deployment).options(joinedload(Deployment.model)).where(Deployment.status == "ready")
    )
    result = await db.execute(stmt)
    deployments = list(result.unique().scalars().all())

    created = int(time.time())
    data = []
    for dep in deployments:
        model_name = dep.model.name if dep.model else "unknown"
        data.append(
            {
                "id": model_name,
                "object": "model",
                "created": created,
                "owned_by": "inferna",
            }
        )

    return {"object": "list", "data": data}


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    limiter: RateLimiter = Depends(get_rate_limiter),
):
    """Proxy ``POST /v1/chat/completions`` to the appropriate vLLM worker.

    Supports both streaming (``stream: true`` → SSE) and non-streaming
    modes.  Applies per-IP rate limiting.
    """
    # ── Rate limit ────────────────────────────────────────────────────
    client_ip = request.client.host if request.client else "unknown"
    if not limiter.check(client_ip):
        return _openai_error_response(429, "rate_limit", "Too many requests")

    # ── Find deployment ───────────────────────────────────────────────
    deployment = await find_deployment_for_model(db, body.model)
    if deployment is None:
        return _openai_error_response(
            404,
            "model_not_found",
            f"Model '{body.model}' is not deployed or not found",
        )

    vllm_url = get_vllm_endpoint(deployment, "/v1/chat/completions")
    vllm_body = body.model_dump(exclude_none=True)

    # ── Stream mode ───────────────────────────────────────────────────
    if body.stream:

        async def stream_generator() -> AsyncGenerator[str, None]:
            async with httpx.AsyncClient(timeout=300.0) as client:
                async for chunk in _proxy_stream_to_vllm(client, vllm_url, vllm_body, request):
                    yield chunk

        return StreamingResponse(stream_generator(), media_type="text/event-stream")

    # ── Non-stream mode ───────────────────────────────────────────────
    async with httpx.AsyncClient(timeout=300.0) as client:
        return await _proxy_to_vllm(client, vllm_url, vllm_body, request)


@router.post("/completions")
async def completions(
    body: CompletionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    limiter: RateLimiter = Depends(get_rate_limiter),
):
    """Proxy ``POST /v1/completions`` to the appropriate vLLM worker.

    Supports both streaming and non-streaming modes.
    """
    # ── Rate limit ────────────────────────────────────────────────────
    client_ip = request.client.host if request.client else "unknown"
    if not limiter.check(client_ip):
        return _openai_error_response(429, "rate_limit", "Too many requests")

    # ── Find deployment ───────────────────────────────────────────────
    deployment = await find_deployment_for_model(db, body.model)
    if deployment is None:
        return _openai_error_response(
            404,
            "model_not_found",
            f"Model '{body.model}' is not deployed or not found",
        )

    vllm_url = get_vllm_endpoint(deployment, "/v1/completions")
    vllm_body = body.model_dump(exclude_none=True)

    # ── Stream mode ───────────────────────────────────────────────────
    if body.stream:

        async def stream_generator() -> AsyncGenerator[str, None]:
            async with httpx.AsyncClient(timeout=300.0) as client:
                async for chunk in _proxy_stream_to_vllm(client, vllm_url, vllm_body, request):
                    yield chunk

        return StreamingResponse(stream_generator(), media_type="text/event-stream")

    # ── Non-stream mode ───────────────────────────────────────────────
    async with httpx.AsyncClient(timeout=300.0) as client:
        return await _proxy_to_vllm(client, vllm_url, vllm_body, request)
