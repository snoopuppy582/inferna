"""Simple manual placement scheduler for MVP."""

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.models.gpu import GPU
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node

logger = structlog.get_logger()


class InsufficientResourcesError(Exception):
    """Raised when a node lacks the VRAM or capacity to host a model."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class SimpleScheduler:
    """For MVP, only manual placement (``node_id`` required).

    Validates VRAM requirements and node availability before accepting
    a deployment request.
    """

    async def schedule(
        self,
        db: AsyncSession,
        model_id: str,
        node_id: str | None = None,
        engine_config: dict | None = None,
        preferred_geolocation: str | None = None,
    ) -> tuple[str, dict]:
        """Validate and schedule a model on a specific node.

        Parameters
        ----------
        db:
            Database session.
        model_id:
            Primary key of the ``ModelMetadata`` row (string UUID).
        node_id:
            Primary key of the ``Node`` row (string UUID). Must be provided
            for ``SimpleScheduler`` (does not support auto-selection).
        engine_config:
            Optional engine configuration overrides.
        preferred_geolocation:
            Ignored by ``SimpleScheduler``; accepted for signature
            compatibility with ``AutoScheduler``.

        Returns
        -------
        tuple[str, dict]
            ``(node_id, resolved_engine_config)``.

        Raises
        ------
        InsufficientResourcesError
            If the node is offline, missing, lacks sufficient VRAM, or
            ``node_id`` is ``None``.
        """
        if node_id is None:
            raise InsufficientResourcesError(
                "SimpleScheduler requires an explicit node_id"
            )

        # Fetch model metadata
        model = await db.get(ModelMetadata, model_id)
        if not model:
            raise InsufficientResourcesError(f"Model {model_id} not found")

        # Fetch node
        node = await db.get(Node, node_id)
        if not node:
            raise InsufficientResourcesError(f"Node {node_id} not found")

        if node.status == "offline":
            raise InsufficientResourcesError(f"Node {node_id} is offline")

        # Simple VRAM check: sum VRAM used across all GPUs on the node
        stmt = select(GPU).where(GPU.node_id == node_id)
        result = await db.execute(stmt)
        gpus = result.scalars().all()

        if gpus:
            total_vram = sum(g.vram_total_gb or 0 for g in gpus)
            used_vram = sum(g.vram_used_gb or 0 for g in gpus)
            available_vram = total_vram - used_vram

            if model.required_vram_gb and model.required_vram_gb > available_vram:
                raise InsufficientResourcesError(
                    f"Model requires {model.required_vram_gb} GB VRAM but only "
                    f"{available_vram:.1f} GB available on node {node_id}"
                )

        # Return config with defaults
        resolved_config = dict(engine_config or {})
        resolved_config.setdefault("quantization", None)
        resolved_config.setdefault("tensor_parallel_size", 1)

        return (node_id, resolved_config)
