"""Unit tests for the model service layer.

Tests :func:`~inferna_server.services.model_service.get_all_models`,
:func:`~inferna_server.services.model_service.get_model`, and
:func:`~inferna_server.services.model_service.create_model`.
"""

from __future__ import annotations

from inferna_server.models.model import ModelMetadata
from inferna_server.services import model_service
from sqlalchemy.ext.asyncio import AsyncSession


class TestGetAllModels:
    """Tests for ``get_all_models``."""

    async def test_get_all_models_empty(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns empty list when no models exist."""
        models = await model_service.get_all_models(db_session)
        assert models == []

    async def test_get_all_models_returns_all(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns all registered models."""
        for name in ["b-model", "a-model"]:
            db_session.add(ModelMetadata(
                name=name,
                hf_repo_id=f"test/{name}",
                format="gguf",
                param_count=1_000_000,
                required_vram_gb=2.0,
            ))
        await db_session.commit()

        models = await model_service.get_all_models(db_session)
        assert len(models) == 2

    async def test_get_all_models_ordered_by_name(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Models are returned ordered by name."""
        for name in ["z-model", "a-model", "m-model"]:
            db_session.add(ModelMetadata(
                name=name,
                hf_repo_id=f"test/{name}",
                format="gguf",
                param_count=1_000_000,
                required_vram_gb=2.0,
            ))
        await db_session.commit()

        models = await model_service.get_all_models(db_session)
        names = [m.name for m in models]
        assert names == ["a-model", "m-model", "z-model"]


class TestGetModel:
    """Tests for ``get_model``."""

    async def test_get_model_by_id(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns the model when it exists."""
        model = ModelMetadata(
            name="find-me",
            hf_repo_id="test/find-me",
            format="gguf",
            param_count=1_000_000,
            required_vram_gb=2.0,
        )
        db_session.add(model)
        await db_session.commit()
        await db_session.refresh(model)

        found = await model_service.get_model(db_session, str(model.id))
        assert found is not None
        assert found.name == "find-me"

    async def test_get_model_not_found(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns None when the model does not exist."""
        found = await model_service.get_model(db_session, "nonexistent-id")
        assert found is None

    async def test_get_model_returns_correct_model(
        self,
        db_session: AsyncSession,
    ) -> None:
        """When multiple models exist, returns the correct one by ID."""
        model_a = ModelMetadata(
            name="model-a",
            hf_repo_id="test/a",
            format="gguf",
            param_count=1_000_000,
            required_vram_gb=2.0,
        )
        model_b = ModelMetadata(
            name="model-b",
            hf_repo_id="test/b",
            format="gguf",
            param_count=2_000_000,
            required_vram_gb=4.0,
        )
        db_session.add_all([model_a, model_b])
        await db_session.commit()
        await db_session.refresh(model_a)
        await db_session.refresh(model_b)

        found = await model_service.get_model(db_session, str(model_a.id))
        assert found is not None
        assert found.name == "model-a"


class TestCreateModel:
    """Tests for ``create_model``."""

    async def test_create_model_returns_model(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Creating a model returns the model with an id."""
        data = {
            "name": "new-model",
            "hf_repo_id": "test/new",
            "format": "gguf",
            "param_count": 1_000_000,
            "required_vram_gb": 2.0,
        }
        model = await model_service.create_model(db_session, data)
        assert model.id is not None
        assert model.name == "new-model"

    async def test_create_model_persists_to_db(
        self,
        db_session: AsyncSession,
    ) -> None:
        """A created model is persisted and retrievable."""
        data = {
            "name": "persist-test",
            "hf_repo_id": "test/persist",
            "format": "gguf",
            "param_count": 500_000_000,
            "required_vram_gb": 8.0,
        }
        created = await model_service.create_model(db_session, data)
        found = await model_service.get_model(db_session, str(created.id))
        assert found is not None
        assert found.name == "persist-test"
        assert found.param_count == 500_000_000

    async def test_create_model_with_config_json(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Model can be created with optional config_json."""
        data = {
            "name": "config-model",
            "hf_repo_id": "test/config",
            "format": "gguf",
            "param_count": 1_000_000,
            "required_vram_gb": 2.0,
            "config_json": '{"quantization": "q4_0"}',
        }
        model = await model_service.create_model(db_session, data)
        assert model.config_json is not None

    async def test_create_model_set_zero_values(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Model can be created with zero param count and VRAM."""
        data = {
            "name": "zero-model",
            "hf_repo_id": "test/zero",
            "format": "onnx",
            "param_count": 0,
            "required_vram_gb": 0.0,
        }
        model = await model_service.create_model(db_session, data)
        assert model.param_count == 0
        assert model.required_vram_gb == 0.0

    async def test_create_model_generates_id(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Created model receives a unique UUID."""
        data = {
            "name": "id-test",
            "hf_repo_id": "test/id",
            "format": "gguf",
            "param_count": 1_000_000,
            "required_vram_gb": 2.0,
        }
        model = await model_service.create_model(db_session, data)
        assert model.id is not None
        assert len(str(model.id)) > 0


class TestGetAllModelsEdgeCases:
    """Additional edge cases for get_all_models."""

    async def test_get_all_models_empty_db(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Empty database returns empty list."""
        models = await model_service.get_all_models(db_session)
        assert models == []

    async def test_get_all_models_excludes_deleted(
        self,
        db_session: AsyncSession,
    ) -> None:
        """After creating and deleting a model, it does not appear."""
        model = ModelMetadata(
            name="temp",
            hf_repo_id="test/temp",
            format="gguf",
            param_count=1,
            required_vram_gb=1.0,
        )
        db_session.add(model)
        await db_session.commit()
        await db_session.delete(model)
        await db_session.commit()

        models = await model_service.get_all_models(db_session)
        assert len(models) == 0
