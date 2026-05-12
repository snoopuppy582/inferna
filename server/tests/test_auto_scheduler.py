"""Tests for the AutoScheduler scoring algorithm and placement logic."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from inferna_server.models.gpu import GPU
from inferna_server.models.metric import MetricSnapshot
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node
from inferna_server.scheduler.auto import AutoScheduler
from inferna_server.scheduler.stub import InsufficientResourcesError
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio


# =========================================================================
# Fixtures
# =========================================================================


@pytest_asyncio.fixture
async def model(db_session: AsyncSession) -> str:
    """Insert a model that requires 14 GB VRAM."""
    m = ModelMetadata(
        name="llama-7b",
        hf_repo_id="meta-llama/Llama-2-7b",
        format="gguf",
        param_count=7_000_000_000,
        required_vram_gb=14.0,
    )
    db_session.add(m)
    await db_session.commit()
    await db_session.refresh(m)
    return str(m.id)


@pytest_asyncio.fixture
async def model_no_vram_req(db_session: AsyncSession) -> str:
    """Insert a model without a VRAM requirement."""
    m = ModelMetadata(
        name="tiny-model",
        hf_repo_id="test/tiny",
        format="gguf",
        param_count=100_000,
        required_vram_gb=None,
    )
    db_session.add(m)
    await db_session.commit()
    await db_session.refresh(m)
    return str(m.id)


async def _insert_node(
    db_session: AsyncSession,
    hostname: str,
    status: str = "online",
    geolocation: str | None = None,
    last_seen_delta: timedelta | None = None,
) -> str:
    """Helper: insert a node and return its id."""
    node = Node(
        hostname=hostname,
        ip="192.168.1.1",
        status=status,
        geolocation=geolocation,
        last_seen_at=datetime.now(timezone.utc)
        if last_seen_delta is None
        else datetime.now(timezone.utc) - last_seen_delta,
    )
    db_session.add(node)
    await db_session.commit()
    await db_session.refresh(node)
    return str(node.id)


async def _insert_gpu(
    db_session: AsyncSession,
    node_id: str,
    vram_total_gb: float = 24.0,
    vram_used_gb: float = 0.0,
    util_percent: float = 0.0,
) -> str:
    """Helper: insert a GPU record and return its id."""
    gpu = GPU(
        node_id=node_id,
        model="NVIDIA A10",
        vram_total_gb=vram_total_gb,
        vram_used_gb=vram_used_gb,
        util_percent=util_percent,
        index=0,
        uuid=f"GPU-{node_id[:8]}-{vram_total_gb}",
    )
    db_session.add(gpu)
    await db_session.commit()
    await db_session.refresh(gpu)
    return str(gpu.id)


async def _insert_metric_snapshot(
    db_session: AsyncSession,
    node_id: str,
    gpu_util_percent: float = 0.0,
) -> str:
    """Helper: insert a metric snapshot."""
    snap = MetricSnapshot(
        node_id=node_id,
        gpu_util_percent=gpu_util_percent,
        vram_used_gb=0.0,
        vram_total_gb=24.0,
        cpu_percent=0.0,
        ram_used_gb=0.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(snap)
    await db_session.commit()
    await db_session.refresh(snap)
    return str(snap.id)


# =========================================================================
# Tests — Manual placement
# =========================================================================


class TestManualPlacement:
    """AutoScheduler with explicit ``node_id`` behaves like SimpleScheduler."""

    async def test_manual_placement_works(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Explicit node_id is accepted and validated."""
        node_id = await _insert_node(db_session, "gpu-node")
        await _insert_gpu(db_session, node_id, vram_total_gb=24.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, resolved_config = await scheduler.schedule(
            db_session, model, node_id=node_id
        )

        assert resolved_node == node_id
        assert resolved_config == {"quantization": None, "tensor_parallel_size": 1}

    async def test_manual_placement_offline_node(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Explicit placement on an offline node raises."""
        node_id = await _insert_node(db_session, "offline-gpu", status="offline")

        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="offline"):
            await scheduler.schedule(db_session, model, node_id=node_id)

    async def test_manual_placement_missing_node(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Explicit placement on a non-existent node raises."""
        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="not found"):
            await scheduler.schedule(
                db_session, model, node_id="non-existent-id"
            )

    async def test_manual_placement_insufficient_vram(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Explicit placement on a node with too little VRAM raises."""
        node_id = await _insert_node(db_session, "vram-starved")
        await _insert_gpu(db_session, node_id, vram_total_gb=8.0, vram_used_gb=6.0)

        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="VRAM"):
            await scheduler.schedule(db_session, model, node_id=node_id)


# =========================================================================
# Tests — Auto-selection
# =========================================================================


class TestAutoSelection:
    """AutoScheduler auto-selects the best node when ``node_id`` is None."""

    async def test_auto_selects_node_with_most_vram(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """When one node has more VRAM, it should be selected."""
        # Node A: 24 GB total, 0 used → 24 GB available
        node_a = await _insert_node(db_session, "node-a")
        await _insert_gpu(db_session, node_a, vram_total_gb=24.0, vram_used_gb=0.0)

        # Node B: 48 GB total, 0 used → 48 GB available
        node_b = await _insert_node(db_session, "node-b")
        await _insert_gpu(db_session, node_b, vram_total_gb=48.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(db_session, model)

        assert resolved_node == node_b  # Higher VRAM

    async def test_auto_skips_offline_nodes(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Offline nodes are not eligible for auto-selection."""
        node_id = await _insert_node(db_session, "offline-node", status="offline")
        await _insert_gpu(db_session, node_id, vram_total_gb=48.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="No eligible nodes"):
            await scheduler.schedule(db_session, model)

    async def test_auto_skips_stale_nodes(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Nodes not seen recently are not eligible."""
        node_id = await _insert_node(
            db_session,
            "stale-node",
            last_seen_delta=timedelta(seconds=600),  # 10 min, past 5 min timeout
        )
        await _insert_gpu(db_session, node_id, vram_total_gb=48.0, vram_used_gb=0.0)

        scheduler = AutoScheduler(node_timeout_seconds=300)
        with pytest.raises(InsufficientResourcesError, match="No eligible nodes"):
            await scheduler.schedule(db_session, model)

    async def test_auto_skips_insufficient_vram(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Nodes without enough VRAM are skipped."""
        # Node with only 8 GB VRAM (model requires 14 GB)
        node_id = await _insert_node(db_session, "weak-node")
        await _insert_gpu(db_session, node_id, vram_total_gb=8.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="No eligible nodes"):
            await scheduler.schedule(db_session, model)

    async def test_auto_prefers_lower_load(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """With equal VRAM, the less loaded node wins."""
        # Both nodes have 48 GB VRAM total, same used
        node_a = await _insert_node(db_session, "busy-node")
        await _insert_gpu(db_session, node_a, vram_total_gb=48.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_a, gpu_util_percent=90.0)

        node_b = await _insert_node(db_session, "idle-node")
        await _insert_gpu(db_session, node_b, vram_total_gb=48.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_b, gpu_util_percent=10.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(db_session, model)

        assert resolved_node == node_b  # Lower load

    async def test_auto_raises_when_no_nodes(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Raises InsufficientResourcesError if no eligible nodes."""
        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="No eligible nodes"):
            await scheduler.schedule(db_session, model)

    async def test_auto_raises_when_model_not_found(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Raises InsufficientResourcesError if model does not exist."""
        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="not found"):
            await scheduler.schedule(db_session, "nonexistent-model-id")

    async def test_auto_prefers_geolocation_match(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Node with matching geolocation gets selected over others."""
        # Node A: us-east (same as preferred)
        node_a = await _insert_node(
            db_session, "us-east-node", geolocation="us-east"
        )
        await _insert_gpu(db_session, node_a, vram_total_gb=24.0, vram_used_gb=0.0)

        # Node B: eu-west (different geo)
        node_b = await _insert_node(
            db_session, "eu-west-node", geolocation="eu-west"
        )
        await _insert_gpu(db_session, node_b, vram_total_gb=24.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        assert resolved_node == node_a

    async def test_auto_geolocation_ignored_when_no_preference(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """When no geo preference is given, VRAM score dominates."""
        node_a = await _insert_node(
            db_session, "far-node", geolocation="ap-southeast"
        )
        await _insert_gpu(db_session, node_a, vram_total_gb=48.0, vram_used_gb=0.0)

        node_b = await _insert_node(
            db_session, "near-node", geolocation="us-east"
        )
        await _insert_gpu(db_session, node_b, vram_total_gb=24.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(db_session, model)

        # VRAM dominates: node_a has more VRAM
        assert resolved_node == node_a

    async def test_auto_skips_node_with_no_gpus(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Nodes without any GPUs are not eligible."""
        await _insert_node(db_session, "no-gpu-node")

        scheduler = AutoScheduler()
        with pytest.raises(InsufficientResourcesError, match="No eligible nodes"):
            await scheduler.schedule(db_session, model)

    async def test_auto_prefers_node_with_multiple_gpus(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """When one node has more total VRAM via multiple GPUs, it wins."""
        single = await _insert_node(db_session, "single-gpu")
        await _insert_gpu(db_session, single, vram_total_gb=16.0, vram_used_gb=0.0)

        multi = await _insert_node(db_session, "multi-gpu")
        await _insert_gpu(db_session, multi, vram_total_gb=16.0, vram_used_gb=0.0)
        await _insert_gpu(db_session, multi, vram_total_gb=8.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(db_session, model)

        assert resolved_node == multi


class TestManualPlacementWithNoVramModel:
    """Manual placement with a model that has no VRAM requirement."""

    async def test_manual_placement_no_vram_req(
        self,
        db_session: AsyncSession,
        model_no_vram_req: str,
    ) -> None:
        """A model without VRAM req can be placed on any node."""
        node_id = await _insert_node(db_session, "any-node")
        await _insert_gpu(db_session, node_id, vram_total_gb=4.0, vram_used_gb=2.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model_no_vram_req, node_id=node_id
        )

        assert resolved_node == node_id

    async def test_auto_placement_no_vram_req(
        self,
        db_session: AsyncSession,
        model_no_vram_req: str,
    ) -> None:
        """Auto-selection works with a model that has no VRAM requirement."""
        node_id = await _insert_node(db_session, "any-node-auto")
        await _insert_gpu(db_session, node_id, vram_total_gb=4.0, vram_used_gb=2.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model_no_vram_req
        )

        assert resolved_node == node_id


# =========================================================================
# Tests — Scoring formula
# =========================================================================


class TestScoreCalculation:
    """Verify the scoring formula produces correct values."""

    async def test_score_calculation(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Verify the scoring formula is correct."""
        node_id = await _insert_node(
            db_session, "scored-node", geolocation="us-east"
        )
        await _insert_gpu(db_session, node_id, vram_total_gb=24.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_id, gpu_util_percent=25.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        assert resolved_node == node_id

        # Compute expected scores manually:
        # VRAM score = 24.0 / 14.0 = 1.7143...
        # Load score = 1.0 - (25.0 / 100.0) = 0.75
        # Geo score = 1.0 (exact match)
        # Total = 1.7143 * 0.5 + 0.75 * 0.3 + 1.0 * 0.2
        #        = 0.8571 + 0.225 + 0.2 = 1.2821...
        # We cannot easily access internal score, but the node should be selected.

    async def test_score_weights_prioritize_vram(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """VRAM weight (0.5) has the highest influence."""
        # Node A: lots of VRAM, high load, mismatched geo
        node_a = await _insert_node(
            db_session, "vram-rich", geolocation="ap-southeast"
        )
        await _insert_gpu(db_session, node_a, vram_total_gb=96.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_a, gpu_util_percent=90.0)

        # Node B: less VRAM, low load, matching geo
        node_b = await _insert_node(
            db_session, "balanced", geolocation="us-east"
        )
        await _insert_gpu(db_session, node_b, vram_total_gb=28.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_b, gpu_util_percent=5.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        # VRAM score for A: 96/14 ≈ 6.86 × 0.5 = 3.43
        # Load score for A: 0.1 × 0.3 = 0.03
        # Geo score for A: 0.0 × 0.2 = 0.0
        # Total A ≈ 3.46

        # VRAM score for B: 28/14 = 2.0 × 0.5 = 1.0
        # Load score for B: 0.95 × 0.3 = 0.285
        # Geo score for B: 1.0 × 0.2 = 0.2
        # Total B ≈ 1.485

        # A should still win due to massive VRAM advantage
        assert resolved_node == node_a


    async def test_score_with_matching_and_mismatched_geo(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Geo preference breaks ties when VRAM and load are equal."""
        node_a = await _insert_node(db_session, "match", "online", "us-east")
        await _insert_gpu(db_session, node_a, vram_total_gb=24.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_a, gpu_util_percent=0.0)

        node_b = await _insert_node(db_session, "mismatch", "online", "eu-west")
        await _insert_gpu(db_session, node_b, vram_total_gb=24.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_b, gpu_util_percent=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        # Both nodes are equal on VRAM and load, geo breaks tie
        assert resolved_node == node_a


# =========================================================================
# Tests — Model with no VRAM requirement
# =========================================================================


class TestModelWithoutVramRequirement:
    """Models with ``required_vram_gb=None`` should still schedule."""

    async def test_auto_selects_node_when_no_vram_requirement(
        self,
        db_session: AsyncSession,
        model_no_vram_req: str,
    ) -> None:
        """A model without VRAM requirement can still be scheduled."""
        node_id = await _insert_node(db_session, "any-node")
        await _insert_gpu(db_session, node_id, vram_total_gb=8.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(db_session, model_no_vram_req)

        assert resolved_node == node_id

    async def test_manual_placement_no_vram_requirement(
        self,
        db_session: AsyncSession,
        model_no_vram_req: str,
    ) -> None:
        """Manual placement works for models without VRAM requirement."""
        node_id = await _insert_node(db_session, "any-node")
        await _insert_gpu(db_session, node_id, vram_total_gb=8.0, vram_used_gb=0.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model_no_vram_req, node_id=node_id
        )

        assert resolved_node == node_id


class TestScoreCalculationEdgeCases:
    """Edge cases for the scoring formula."""

    async def test_score_with_100_percent_load(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Node at 100% load gets zero load score."""
        node_a = await _insert_node(db_session, "idle", "online", "us-east")
        await _insert_gpu(db_session, node_a, vram_total_gb=48.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_a, gpu_util_percent=0.0)

        node_b = await _insert_node(db_session, "busy", "online", "us-east")
        await _insert_gpu(db_session, node_b, vram_total_gb=48.0, vram_used_gb=0.0)
        await _insert_metric_snapshot(db_session, node_b, gpu_util_percent=100.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        # Idle node should be preferred
        assert resolved_node == node_a

    async def test_score_with_no_metrics(
        self,
        db_session: AsyncSession,
        model: str,
    ) -> None:
        """Nodes without metric snapshots fall back to GPU util_percent."""
        node_a = await _insert_node(db_session, "a-node", "online", "us-east")
        await _insert_gpu(db_session, node_a, vram_total_gb=24.0, vram_used_gb=0.0, util_percent=10.0)

        node_b = await _insert_node(db_session, "b-node", "online", "us-east")
        await _insert_gpu(db_session, node_b, vram_total_gb=24.0, vram_used_gb=0.0, util_percent=90.0)

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model, preferred_geolocation="us-east"
        )

        # Should still select less loaded node
        assert resolved_node == node_a

    async def test_manual_placement_with_no_gpu_on_node(
        self,
        db_session: AsyncSession,
        model_no_vram_req: str,
    ) -> None:
        """Manual placement on a node with no GPUs works when model has no VRAM req."""
        node_id = await _insert_node(db_session, "no-gpu")

        scheduler = AutoScheduler()
        resolved_node, _ = await scheduler.schedule(
            db_session, model_no_vram_req, node_id=node_id
        )

        assert resolved_node == node_id
