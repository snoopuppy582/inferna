"""Tests for the OpenAI-compatible API proxy.

Covers ``GET /v1/models``, ``POST /v1/chat/completions`` (streaming and
non-streaming), ``POST /v1/completions``, unknown-model errors, worker
failure with retry, and rate-limit enforcement.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.api.openai import get_rate_limiter
from inferna_server.api.openai import RateLimiter
from inferna_server.api.openai import router as openai_router
from inferna_server.models.base import AsyncBase
from inferna_server.models.deployment import Deployment
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node

# =========================================================================
# Fixtures
# =========================================================================


@pytest_asyncio.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    """In-memory SQLite engine with all tables created."""
    eng = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db_session(engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Provide a fresh database session."""
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def seed_data(db_session: AsyncSession) -> dict[str, str]:
    """Insert a model, a node, and one ready (+ one pending) deployment."""
    model = ModelMetadata(
        name="llama-7b",
        hf_repo_id="meta-llama/Llama-2-7b",
        format="gguf",
        param_count=7_000_000_000,
        required_vram_gb=14.0,
    )
    db_session.add(model)
    await db_session.flush()
    model_id = str(model.id)

    node = Node(
        hostname="gpu-node-01",
        ip="192.168.1.10",
        status="online",
    )
    db_session.add(node)
    await db_session.flush()
    node_id = str(node.id)

    # Ready deployment — should appear in /v1/models
    dep_ready = Deployment(
        model_id=model_id,
        node_id=node_id,
        status="ready",
        vllm_port=8000,
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(dep_ready)

    # Pending deployment — should be filtered out
    dep_pending = Deployment(
        model_id=model_id,
        node_id=node_id,
        status="pending",
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(dep_pending)

    await db_session.commit()
    return {"model_id": model_id, "node_id": node_id}


@pytest_asyncio.fixture
async def app(
    engine: AsyncEngine,
    seed_data: dict[str, str],
) -> FastAPI:
    """Build a FastAPI app with the OpenAI router wired to the test DB.

    Uses a permissive rate limiter so normal tests are not throttled.
    Individual test methods can override ``get_rate_limiter`` for
    rate-limit scenarios.
    """
    from inferna_server.database import async_session as _orig_async_session
    from inferna_server.database import get_db as _orig_get_db

    import inferna_server.database as db_mod

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    db_mod.async_session = factory

    async def _get_db_override() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    # Permissive rate-limiter for tests
    _permissive_limiter = RateLimiter(max_requests=9999, window_seconds=1)

    async def _get_limiter_override() -> RateLimiter:
        return _permissive_limiter

    application = FastAPI()
    application.include_router(openai_router)
    application.dependency_overrides[_orig_get_db] = _get_db_override
    application.dependency_overrides[get_rate_limiter] = _get_limiter_override

    yield application

    db_mod.async_session = _orig_async_session
    application.dependency_overrides.clear()


# =========================================================================
# Helpers
# =========================================================================


def _mock_vllm_response(status_code: int = 200, json_body: dict | None = None) -> MagicMock:
    """Create a ``MagicMock`` that behaves like a synchronous ``httpx.Response``."""
    mock = MagicMock()
    mock.status_code = status_code
    if json_body is not None:
        mock.json.return_value = json_body
    # httpx.Response.aiter_text is needed for streaming tests
    mock.aiter_text = MagicMock()
    return mock


async def _async_gen(items: list[str]) -> AsyncGenerator[str, None]:
    """Turn a list of strings into an async generator."""
    for item in items:
        yield item


# =========================================================================
# GET /v1/models
# =========================================================================


class TestListModels:
    async def test_returns_openai_format(self, app: FastAPI) -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/v1/models")

        assert response.status_code == 200
        body = response.json()
        assert body["object"] == "list"
        assert len(body["data"]) == 1

        entry = body["data"][0]
        assert entry["id"] == "llama-7b"
        assert entry["object"] == "model"
        assert entry["owned_by"] == "inferna"
        assert isinstance(entry["created"], int)

    async def test_no_models_returns_empty_list(self, engine: AsyncEngine) -> None:
        """App with no seed data → empty data array."""
        from inferna_server.database import get_db as _orig_get_db

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async def _db_override() -> AsyncGenerator[AsyncSession, None]:
            async with factory() as session:
                yield session

        application = FastAPI()
        application.include_router(openai_router)
        application.dependency_overrides[_orig_get_db] = _db_override

        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/v1/models")

        assert response.status_code == 200
        assert response.json() == {"object": "list", "data": []}


# =========================================================================
# POST /v1/chat/completions
# =========================================================================


class TestChatCompletions:
    async def test_non_streaming(self, app: FastAPI) -> None:
        vllm_body = {
            "id": "chatcmpl-abc",
            "object": "chat.completion",
            "created": 1715000000,
            "model": "llama-7b",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "Hello!"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        mock_resp = _mock_vllm_response(200, vllm_body)

        with patch("inferna_server.api.openai.httpx.AsyncClient") as mock_cls:
            mock_client = MagicMock()
            mock_client.post = AsyncMock(return_value=mock_resp)
            mock_cls.return_value.__aenter__.return_value = mock_client

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "llama-7b",
                        "messages": [{"role": "user", "content": "Hi"}],
                    },
                )

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == "chatcmpl-abc"
        assert body["choices"][0]["message"]["content"] == "Hello!"

        # Verify proxy sent the right payload to vLLM
        mock_client.post.assert_called_once()
        call_json = mock_client.post.call_args.kwargs["json"]
        assert call_json["model"] == "llama-7b"
        assert call_json["messages"] == [{"role": "user", "content": "Hi"}]

    async def test_streaming(self, app: FastAPI) -> None:
        sse_chunks = [
            'data: {"choices":[{"delta":{"role":"assistant"},"index":0}]}\n\n',
            'data: {"choices":[{"delta":{"content":"Hello"},"index":0}]}\n\n',
            'data: {"choices":[{"delta":{"content":"!"},"index":0}]}\n\n',
            'data: {"choices":[{"delta":{},"finish_reason":"stop","index":0}]}\n\n',
            "data: [DONE]\n\n",
        ]

        with patch("inferna_server.api.openai.httpx.AsyncClient") as mock_cls:
            mock_client = MagicMock()
            mock_client.post = AsyncMock()
            mock_cls.return_value.__aenter__.return_value = mock_client

            mock_stream_resp = MagicMock()
            mock_stream_resp.status_code = 200
            mock_stream_resp.aiter_text.return_value = _async_gen(sse_chunks)

            mock_ctx = MagicMock()
            mock_ctx.__aenter__.return_value = mock_stream_resp
            mock_client.stream = MagicMock(return_value=mock_ctx)

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "llama-7b",
                        "messages": [{"role": "user", "content": "Hi"}],
                        "stream": True,
                    },
                )

        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")

        text = response.text
        assert 'data: {"choices":[{"delta":{"role":"assistant"},"index":0}]}' in text
        assert 'data: {"choices":[{"delta":{"content":"Hello"},"index":0}]}' in text
        assert "data: [DONE]" in text

        # Must use streaming API — not regular post
        mock_client.stream.assert_called_once()
        mock_client.post.assert_not_called()


# =========================================================================
# POST /v1/completions
# =========================================================================


class TestCompletions:
    async def test_non_streaming(self, app: FastAPI) -> None:
        vllm_body = {
            "id": "cmpl-xyz",
            "object": "text_completion",
            "created": 1715000000,
            "model": "llama-7b",
            "choices": [{"index": 0, "text": "Once upon a time", "finish_reason": "stop"}],
        }
        mock_resp = _mock_vllm_response(200, vllm_body)

        with patch("inferna_server.api.openai.httpx.AsyncClient") as mock_cls:
            mock_client = MagicMock()
            mock_client.post = AsyncMock(return_value=mock_resp)
            mock_cls.return_value.__aenter__.return_value = mock_client

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/v1/completions",
                    json={
                        "model": "llama-7b",
                        "prompt": "Tell me a story",
                    },
                )

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == "cmpl-xyz"
        assert body["choices"][0]["text"] == "Once upon a time"


# =========================================================================
# Error scenarios
# =========================================================================


class TestErrors:
    async def test_unknown_model_returns_404(self, app: FastAPI) -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "nonexistent",
                    "messages": [{"role": "user", "content": "Hi"}],
                },
            )

        assert response.status_code == 404
        body = response.json()
        assert "error" in body
        assert body["error"]["type"] == "model_not_found"
        assert "nonexistent" in body["error"]["message"]

    async def test_worker_error_retries_once_then_503(self, app: FastAPI) -> None:
        with patch("inferna_server.api.openai.httpx.AsyncClient") as mock_cls:
            mock_client = MagicMock()
            mock_client.post = AsyncMock(return_value=_mock_vllm_response(502, {"error": "upstream down"}))
            mock_cls.return_value.__aenter__.return_value = mock_client

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "llama-7b",
                        "messages": [{"role": "user", "content": "Hi"}],
                    },
                )

        assert response.status_code == 503
        body = response.json()
        assert "error" in body
        assert body["error"]["type"] == "upstream_error"

        # Retry: exactly 2 calls
        assert mock_client.post.call_count == 2


# =========================================================================
# Rate limiting
# =========================================================================


class TestRateLimiting:
    async def test_rate_limit_exceeded_returns_429(self, app: FastAPI) -> None:
        # Replace the permissive limiter with a strict one for this test
        strict_limiter = RateLimiter(max_requests=0, window_seconds=1)

        async def _strict_limiter() -> RateLimiter:
            return strict_limiter

        app.dependency_overrides[get_rate_limiter] = _strict_limiter

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "llama-7b",
                    "messages": [{"role": "user", "content": "Hi"}],
                },
            )

        assert response.status_code == 429
        body = response.json()
        assert "error" in body
        assert body["error"]["type"] == "rate_limit"
        assert "Too many requests" in body["error"]["message"]
