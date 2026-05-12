"""Unit tests for the node service layer.

Tests :func:`~inferna_server.services.node_service.get_all_nodes`,
:func:`~inferna_server.services.node_service.get_node`, and
:func:`~inferna_server.services.node_service.get_node_metrics`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from inferna_server.models.metric import MetricSnapshot
from inferna_server.models.node import Node
from inferna_server.services import node_service
from sqlalchemy.ext.asyncio import AsyncSession


class TestGetAllNodes:
    """Tests for ``get_all_nodes``."""

    async def test_get_all_nodes_empty(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns empty list when no nodes exist."""
        nodes = await node_service.get_all_nodes(db_session)
        assert nodes == []

    async def test_get_all_nodes_returns_all(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns all registered nodes."""
        for hostname in ["node-a", "node-b"]:
            db_session.add(Node(
                hostname=hostname,
                status="online",
                last_seen_at=datetime.now(timezone.utc),
            ))
        await db_session.commit()

        nodes = await node_service.get_all_nodes(db_session)
        assert len(nodes) == 2

    async def test_get_all_nodes_ordered_by_hostname(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Nodes are returned ordered by hostname."""
        for name in ["z-node", "a-node", "m-node"]:
            db_session.add(Node(
                hostname=name,
                status="online",
                last_seen_at=datetime.now(timezone.utc),
            ))
        await db_session.commit()

        nodes = await node_service.get_all_nodes(db_session)
        names = [n.hostname for n in nodes]
        assert names == ["a-node", "m-node", "z-node"]


class TestGetNode:
    """Tests for ``get_node``."""

    async def test_get_node_by_id(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns the node when it exists."""
        node = Node(
            hostname="find-node",
            ip="10.0.0.1",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        found = await node_service.get_node(db_session, str(node.id))
        assert found is not None
        assert found.hostname == "find-node"
        assert found.status == "online"

    async def test_get_node_not_found(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns None when the node does not exist."""
        found = await node_service.get_node(db_session, "nonexistent-id")
        assert found is None

    async def test_get_node_returns_correct_attributes(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Node response includes expected attributes."""
        node = Node(
            hostname="gpu-node",
            ip="10.0.0.5",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        found = await node_service.get_node(db_session, str(node.id))
        assert found is not None
        assert found.hostname == "gpu-node"
        assert found.ip == "10.0.0.5"
        assert found.status == "online"


class TestGetNodeMetrics:
    """Tests for ``get_node_metrics``."""

    async def test_get_metrics_empty(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns empty list when no metrics exist."""
        node = Node(
            hostname="metrics-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        metrics = await node_service.get_node_metrics(db_session, str(node.id))
        assert metrics == []

    async def test_get_metrics_with_data(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns stored metric snapshots."""
        node = Node(
            hostname="data-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        now = datetime.now(timezone.utc)
        for i in range(3):
            db_session.add(MetricSnapshot(
                node_id=node.id,
                gpu_util_percent=float(50 + i * 10),
                vram_used_gb=16.0,
                vram_total_gb=80.0,
                timestamp=now - timedelta(hours=i),
            ))
        await db_session.commit()

        metrics = await node_service.get_node_metrics(db_session, str(node.id))
        assert len(metrics) == 3

    async def test_get_metrics_respects_limit(
        self,
        db_session: AsyncSession,
    ) -> None:
        """The limit parameter controls how many metrics are returned."""
        node = Node(
            hostname="limit-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        now = datetime.now(timezone.utc)
        for i in range(5):
            db_session.add(MetricSnapshot(
                node_id=node.id,
                gpu_util_percent=float(i),
                vram_used_gb=8.0,
                vram_total_gb=80.0,
                timestamp=now - timedelta(hours=i),
            ))
        await db_session.commit()

        metrics = await node_service.get_node_metrics(
            db_session, str(node.id), limit=2
        )
        assert len(metrics) == 2

    async def test_get_metrics_nonexistent_node(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns empty list for non-existent node."""
        metrics = await node_service.get_node_metrics(
            db_session, "nonexistent-id"
        )
        assert metrics == []

    async def test_get_metrics_ordered_newest_first(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Metrics are returned newest-first by timestamp."""
        node = Node(
            hostname="ordered-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        now = datetime.now(timezone.utc)
        for i in range(3):
            db_session.add(MetricSnapshot(
                node_id=node.id,
                gpu_util_percent=float(10 * (i + 1)),
                vram_used_gb=8.0,
                vram_total_gb=80.0,
                timestamp=now - timedelta(hours=i),
            ))
        await db_session.commit()

        metrics = await node_service.get_node_metrics(db_session, str(node.id))
        assert len(metrics) == 3
        timestamps = [m.timestamp for m in metrics]
        assert timestamps == sorted(timestamps, reverse=True)


class TestGetNodeEdgeCases:
    """Edge cases for get_node."""

    async def test_get_node_with_nonexistent_id(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns None for non-existent node ID."""
        found = await node_service.get_node(db_session, "00000000-0000-0000-0000-000000000000")
        assert found is None

    async def test_get_node_with_multiple_nodes(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Returns correct node when multiple exist."""
        node_a = Node(
            hostname="alpha",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        node_b = Node(
            hostname="beta",
            status="offline",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add_all([node_a, node_b])
        await db_session.commit()
        await db_session.refresh(node_a)
        await db_session.refresh(node_b)

        found = await node_service.get_node(db_session, str(node_a.id))
        assert found is not None
        assert found.hostname == "alpha"

        found = await node_service.get_node(db_session, str(node_b.id))
        assert found is not None
        assert found.hostname == "beta"
        assert found.status == "offline"


class TestGetNodeMetricsEdgeCases:
    """Edge cases for get_node_metrics."""

    async def test_get_metrics_max_limit(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Limit parameter caps the number of returned metrics."""
        node = Node(
            hostname="max-limit-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        now = datetime.now(timezone.utc)
        for i in range(10):
            db_session.add(MetricSnapshot(
                node_id=node.id,
                gpu_util_percent=float(i),
                vram_used_gb=8.0,
                vram_total_gb=80.0,
                timestamp=now - timedelta(hours=i),
            ))
        await db_session.commit()

        metrics = await node_service.get_node_metrics(
            db_session, str(node.id), limit=3
        )
        assert len(metrics) == 3

    async def test_get_metrics_high_limit(
        self,
        db_session: AsyncSession,
    ) -> None:
        """High limit returns all available metrics."""
        node = Node(
            hostname="high-limit-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        now = datetime.now(timezone.utc)
        for i in range(5):
            db_session.add(MetricSnapshot(
                node_id=node.id,
                gpu_util_percent=float(i),
                vram_used_gb=8.0,
                vram_total_gb=80.0,
                timestamp=now - timedelta(hours=i),
            ))
        await db_session.commit()

        metrics = await node_service.get_node_metrics(
            db_session, str(node.id), limit=1000
        )
        assert len(metrics) == 5
