"""Auto-scheduler that intelligently selects the best node for deployment.

Uses a weighted scoring algorithm considering VRAM availability, current
load, and geolocation preferences.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.models.gpu import GPU
from inferna_server.models.metric import MetricSnapshot
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node
from inferna_server.scheduler.stub import InsufficientResourcesError

logger = structlog.get_logger()

_DEFAULT_NODE_TIMEOUT = 300  # 5 minutes


class AutoScheduler:
    """Intelligent node selection scheduler.

    When ``node_id`` is explicitly provided, behaves like ``SimpleScheduler``
    (manual placement with validation). When ``node_id`` is ``None``, selects
    the best available node using a weighted scoring algorithm:

    * **VRAM score** (weight 0.5) — Available VRAM / Required VRAM.
      Nodes with insufficient VRAM are ineligible.
    * **Load score** (weight 0.3) — ``1.0 - (gpu_util / 100)`` from the
      latest ``MetricSnapshot`` (falls back to GPU ``util_percent``).
    * **Geo score** (weight 0.2) — ``1.0`` for exact geolocation match,
      ``0.0`` for mismatch, ``0.5`` when no preference is given.
    """

    def __init__(self, node_timeout_seconds: int = _DEFAULT_NODE_TIMEOUT) -> None:
        self._node_timeout = node_timeout_seconds
        self._log = logger.bind(component="auto_scheduler")

    async def schedule(
        self,
        db: AsyncSession,
        model_id: str,
        node_id: str | None = None,
        engine_config: dict | None = None,
        preferred_geolocation: str | None = None,
    ) -> tuple[str, dict]:
        """Schedule a model deployment.

        Parameters
        ----------
        db:
            Database session.
        model_id:
            Primary key of the ``ModelMetadata`` row.
        node_id:
            If provided, validate and place on this node (manual mode).
            If ``None``, auto-select the best node.
        engine_config:
            Optional engine configuration overrides.
        preferred_geolocation:
            Optional geolocation hint (e.g. ``"us-east"``) for
            auto-selection scoring.

        Returns
        -------
        tuple[str, dict]
            ``(node_id, resolved_engine_config)``.

        Raises
        ------
        InsufficientResourcesError
            If the model is not found or no eligible node is available.
        """
        log = self._log.bind(model_id=model_id)

        # Fetch model metadata
        model = await db.get(ModelMetadata, model_id)
        if not model:
            raise InsufficientResourcesError(f"Model {model_id} not found")

        if node_id is not None:
            # ── Manual placement (backward-compatible) ──────────────
            return await self._manual_schedule(db, model, node_id, engine_config)

        # ── Auto-selection ─────────────────────────────────────────
        nodes = await self._get_eligible_nodes(db, model)
        if not nodes:
            raise InsufficientResourcesError(
                "No eligible nodes found for model "
                f"{model_id} (requires {model.required_vram_gb or '?'} GB VRAM)"
            )

        # Build scores for each eligible node
        scored: list[tuple[float, Node]] = []
        for node in nodes:
            score = await self._score_node(db, node, model, preferred_geolocation)
            scored.append((score, node))

        # Sort descending by score
        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best_node = scored[0]

        log.info(
            "auto_scheduler_selected",
            selected_node=str(best_node.id),
            score=round(best_score, 4),
            candidates=len(scored),
        )

        resolved_config = self._resolve_config(engine_config)
        return (str(best_node.id), resolved_config)

    async def _manual_schedule(
        self,
        db: AsyncSession,
        model: ModelMetadata,
        node_id: str,
        engine_config: dict | None = None,
    ) -> tuple[str, dict]:
        """Validate and place on a specific node (same logic as
        ``SimpleScheduler``)."""
        node = await db.get(Node, node_id)
        if not node:
            raise InsufficientResourcesError(f"Node {node_id} not found")

        if node.status == "offline":
            raise InsufficientResourcesError(f"Node {node_id} is offline")

        # VRAM check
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

        resolved_config = self._resolve_config(engine_config)
        return (node_id, resolved_config)

    async def _get_eligible_nodes(
        self,
        db: AsyncSession,
        model: ModelMetadata,
    ) -> list[Node]:
        """Return all online, recently-seen nodes with sufficient VRAM."""
        timeout_delta = datetime.now(timezone.utc) - timedelta(
            seconds=self._node_timeout
        )

        stmt = select(Node).where(
            Node.status == "online",
            Node.last_seen_at >= timeout_delta,
        )
        result = await db.execute(stmt)
        nodes = result.scalars().all()

        eligible: list[Node] = []
        for node in nodes:
            stmt_gpu = select(GPU).where(GPU.node_id == node.id)
            result_gpu = await db.execute(stmt_gpu)
            gpus = result_gpu.scalars().all()

            if model.required_vram_gb:
                if not gpus:
                    continue  # No GPUs — can't run the model
                total_vram = sum(g.vram_total_gb or 0 for g in gpus)
                used_vram = sum(g.vram_used_gb or 0 for g in gpus)
                available_vram = total_vram - used_vram
                if available_vram < model.required_vram_gb:
                    continue

            eligible.append(node)

        return eligible

    async def _score_node(
        self,
        db: AsyncSession,
        node: Node,
        model: ModelMetadata,
        preferred_geolocation: str | None = None,
    ) -> float:
        """Compute a weighted score for a node (higher = better)."""
        # ── VRAM score (weight 0.5) ──────────────────────────────
        stmt = select(GPU).where(GPU.node_id == node.id)
        result = await db.execute(stmt)
        gpus = result.scalars().all()

        if model.required_vram_gb and gpus:
            total_vram = sum(g.vram_total_gb or 0 for g in gpus)
            used_vram = sum(g.vram_used_gb or 0 for g in gpus)
            available_vram = total_vram - used_vram
            vram_score = available_vram / model.required_vram_gb
        else:
            vram_score = 1.0

        # ── Load score (weight 0.3) ──────────────────────────────
        load_score = await self._compute_load_score(db, node)

        # ── Geo score (weight 0.2) ───────────────────────────────
        geo_score = self._compute_geo_score(node, preferred_geolocation)

        total = vram_score * 0.5 + load_score * 0.3 + geo_score * 0.2
        return total

    async def _compute_load_score(self, db: AsyncSession, node: Node) -> float:
        """Compute load score from the latest metric snapshot.

        Returns a value in ``[0, 1]`` where 1 = idle, 0 = fully loaded.
        """
        # Latest MetricSnapshot for this node
        stmt = (
            select(MetricSnapshot)
            .where(MetricSnapshot.node_id == node.id)
            .order_by(MetricSnapshot.timestamp.desc())
            .limit(1)
        )
        result = await db.execute(stmt)
        snapshot = result.scalar_one_or_none()

        if snapshot is not None and snapshot.gpu_util_percent is not None:
            return 1.0 - (snapshot.gpu_util_percent / 100.0)

        # Fallback: average GPU util_percent
        stmt_gpu = select(GPU).where(GPU.node_id == node.id)
        result_gpu = await db.execute(stmt_gpu)
        gpus = result_gpu.scalars().all()

        if gpus:
            avg_util = sum(g.util_percent or 0 for g in gpus) / len(gpus)
            return 1.0 - (avg_util / 100.0)

        return 0.5  # Neutral score when no data is available

    @staticmethod
    def _compute_geo_score(
        node: Node,
        preferred_geolocation: str | None = None,
    ) -> float:
        """Geo score: 1.0 for exact match, 0.0 for mismatch, 0.5 neutral."""
        if preferred_geolocation and node.geolocation:
            return 1.0 if node.geolocation == preferred_geolocation else 0.0
        return 0.5

    @staticmethod
    def _resolve_config(engine_config: dict | None = None) -> dict:
        """Apply default engine configuration values."""
        resolved = dict(engine_config or {})
        resolved.setdefault("quantization", None)
        resolved.setdefault("tensor_parallel_size", 1)
        return resolved
