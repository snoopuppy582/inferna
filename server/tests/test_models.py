"""Tests for the Model Metadata REST API endpoints.

Covers ``GET /api/v1/models`` and ``POST /api/v1/models``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from inferna_server.models.model import ModelMetadata
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from httpx import AsyncClient


# =========================================================================
# Helpers
# =========================================================================

_VALID_MODEL = {
    "name": "llama-7b",
    "hf_repo_id": "meta-llama/Llama-2-7b",
    "format": "gguf",
    "param_count": 7_000_000_000,
    "required_vram_gb": 14.0,
}


# =========================================================================
# Tests — Register Model (POST)
# =========================================================================


class TestRegisterModel:
    """Tests for ``POST /api/v1/models``."""

    async def test_register_model_success(
        self,
        async_client: AsyncClient,
    ) -> None:
        """A valid model registration returns 201."""
        resp = await async_client.post("/api/v1/models", json=_VALID_MODEL)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["name"] == "llama-7b"
        assert body["hf_repo_id"] == "meta-llama/Llama-2-7b"
        assert body["format"] == "gguf"
        assert body["param_count"] == 7_000_000_000
        assert body["required_vram_gb"] == 14.0
        assert "id" in body

    async def test_register_model_missing_name(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Missing name field returns 422."""
        payload = {k: v for k, v in _VALID_MODEL.items() if k != "name"}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_missing_hf_repo_id(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Missing hf_repo_id field returns 422."""
        payload = {k: v for k, v in _VALID_MODEL.items() if k != "hf_repo_id"}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_missing_format(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Missing format field returns 422."""
        payload = {k: v for k, v in _VALID_MODEL.items() if k != "format"}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_missing_param_count(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Missing param_count field returns 422."""
        payload = {k: v for k, v in _VALID_MODEL.items() if k != "param_count"}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_missing_required_vram(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Missing required_vram_gb field returns 422."""
        payload = {k: v for k, v in _VALID_MODEL.items() if k != "required_vram_gb"}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_negative_param_count(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Negative param_count (ge=0 violation) returns 422."""
        payload = {**_VALID_MODEL, "param_count": -1}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_negative_vram(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Negative required_vram_gb (ge=0 violation) returns 422."""
        payload = {**_VALID_MODEL, "required_vram_gb": -1.0}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 422

    async def test_register_model_with_config_json(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Optional config_json field is accepted."""
        payload = {**_VALID_MODEL, "config_json": '{"quantization": "q4_0"}'}
        resp = await async_client.post("/api/v1/models", json=payload)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body.get("config_json") is not None

    async def test_register_model_sets_created_at(
        self,
        async_client: AsyncClient,
    ) -> None:
        """A registered model has a created_at timestamp."""
        resp = await async_client.post("/api/v1/models", json=_VALID_MODEL)
        assert resp.status_code == 201
        assert resp.json().get("created_at") is not None


# =========================================================================
# Tests — List Models (GET)
# =========================================================================


class TestListModels:
    """Tests for ``GET /api/v1/models``."""

    async def test_list_models_empty(
        self,
        async_client: AsyncClient,
    ) -> None:
        """When no models exist, return an empty list."""
        resp = await async_client.get("/api/v1/models")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_models_after_creation(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """After registering models, list returns them ordered by name."""
        for name in ["z-model", "a-model"]:
            db_session.add(
                ModelMetadata(
                    name=name,
                    hf_repo_id=f"test/{name}",
                    format="gguf",
                    param_count=1_000_000,
                    required_vram_gb=2.0,
                )
            )
        await db_session.commit()

        resp = await async_client.get("/api/v1/models")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 2
        names = [m["name"] for m in body]
        assert names == ["a-model", "z-model"]

    async def test_list_models_response_shape(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Each model in the list has all expected keys."""
        model = ModelMetadata(
            name="shape-test",
            hf_repo_id="test/shape",
            format="gguf",
            param_count=1_000_000,
            required_vram_gb=2.0,
        )
        db_session.add(model)
        await db_session.commit()

        resp = await async_client.get("/api/v1/models")
        body = resp.json()
        assert len(body) == 1
        item = body[0]
        expected_keys = {"id", "name", "hf_repo_id", "format", "param_count",
                         "required_vram_gb", "config_json", "created_at"}
        assert set(item.keys()) == expected_keys

    async def test_list_models_empty_empty_db(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Double-check that empty DB returns empty list."""
        resp = await async_client.get("/api/v1/models")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_register_model_empty_name_string(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Empty string name is accepted (Pydantic str allows empty)."""
        payload = {**_VALID_MODEL, "name": ""}
        resp = await async_client.post("/api/v1/models", json=payload)
        # Empty string is technically a valid str, so should succeed
        assert resp.status_code == 201
