"""Tests for the Nodes REST API endpoints.

Covers ``GET /api/v1/nodes``, ``GET /api/v1/nodes/{node_id}``, and
``GET /api/v1/nodes/{node_id}/metrics``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from httpx import AsyncClient
from inferna_server.models.metric import MetricSnapshot
from inferna_server.models.node import Node
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from httpx import AsyncClient


class TestListNodes:
    """Tests for ``GET /api/v1/nodes``."""

    async def test_list_nodes_empty(self, async_client: AsyncClient) -> None:
        """When no nodes exist, return an empty list."""
        resp = await async_client.get("/api/v1/nodes")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_nodes_with_data(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """When nodes exist, return them as a list."""
        node = Node(
            hostname="alpha-node",
            ip="10.0.0.1",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()

        resp = await async_client.get("/api/v1/nodes")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 1
        assert body[0]["hostname"] == "alpha-node"
        assert body[0]["status"] == "online"

    async def test_list_nodes_ordered_by_hostname(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Nodes should be returned in alphabetical hostname order."""
        for name in ["z-node", "a-node", "m-node"]:
            db_session.add(
                Node(
                    hostname=name,
                    status="online",
                    last_seen_at=datetime.now(timezone.utc),
                )
            )
        await db_session.commit()

        resp = await async_client.get("/api/v1/nodes")
        body = resp.json()
        hostnames = [n["hostname"] for n in body]
        assert hostnames == ["a-node", "m-node", "z-node"]


class TestGetNode:
    """Tests for ``GET /api/v1/nodes/{node_id}``."""

    async def test_get_node_found(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Returns the node when it exists."""
        node = Node(
            hostname="found-node",
            ip="10.0.0.2",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        resp = await async_client.get(f"/api/v1/nodes/{node.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["hostname"] == "found-node"
        assert body["status"] == "online"
        assert body["id"] == node.id

    async def test_get_node_not_found(self, async_client: AsyncClient) -> None:
        """Returns 404 when the node does not exist."""
        resp = await async_client.get("/api/v1/nodes/nonexistent-id")
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Node not found"


class TestGetNodeMetrics:
    """Tests for ``GET /api/v1/nodes/{node_id}/metrics``."""

    async def test_get_metrics_empty(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Returns an empty list when no metrics exist for the node."""
        node = Node(
            hostname="metrics-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        resp = await async_client.get(f"/api/v1/nodes/{node.id}/metrics")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_get_metrics_with_data(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Returns stored metric snapshots for a node."""
        node = Node(
            hostname="data-node",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        from datetime import timedelta

        now = datetime.now(timezone.utc)
        for i in range(3):
            db_session.add(
                MetricSnapshot(
                    node_id=node.id,
                    gpu_util_percent=float(50 + i * 10),
                    vram_used_gb=16.0,
                    vram_total_gb=80.0,
                    timestamp=now - timedelta(hours=i),  # staggered
                )
            )
        await db_session.commit()

        resp = await async_client.get(f"/api/v1/nodes/{node.id}/metrics")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 3
        # Most recent first (ordered by timestamp desc)
        assert body[0]["gpu_util_percent"] == 50.0

    async def test_get_metrics_nonexistent_node(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Returns 404 for a non-existent node."""
        resp = await async_client.get(
            "/api/v1/nodes/nonexistent-id/metrics"
        )
        assert resp.status_code == 404

    async def test_get_metrics_respects_limit(
        self,
        async_client: AsyncClient,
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

        from datetime import timedelta

        now = datetime.now(timezone.utc)
        for i in range(5):
            db_session.add(
                MetricSnapshot(
                    node_id=node.id,
                    gpu_util_percent=float(50 + i * 10),
                    vram_used_gb=16.0,
                    vram_total_gb=80.0,
                    timestamp=now - timedelta(hours=i),
                )
            )
        await db_session.commit()

        resp = await async_client.get(
            f"/api/v1/nodes/{node.id}/metrics?limit=2"
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 2

    async def test_get_metrics_ordered_newest_first(
        self,
        async_client: AsyncClient,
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

        from datetime import timedelta

        now = datetime.now(timezone.utc)
        for i in range(3):
            db_session.add(
                MetricSnapshot(
                    node_id=node.id,
                    gpu_util_percent=float(10 * (i + 1)),
                    vram_used_gb=8.0,
                    vram_total_gb=80.0,
                    timestamp=now - timedelta(hours=i),
                )
            )
        await db_session.commit()

        resp = await async_client.get(f"/api/v1/nodes/{node.id}/metrics")
        body = resp.json()
        assert len(body) == 3
        # Most recent first (i=0 is newest, i=2 is oldest)
        timestamps = [m["timestamp"] for m in body]
        assert timestamps == sorted(timestamps, reverse=True)


class TestGetNodeResponseShape:
    """Verify the node response contains expected fields."""

    async def test_get_node_includes_expected_keys(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Node response has the expected set of keys."""
        node = Node(
            hostname="shape-node",
            ip="10.0.0.5",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        resp = await async_client.get(f"/api/v1/nodes/{node.id}")
        assert resp.status_code == 200
        body = resp.json()
        # Core keys every node should have
        expected = {"id", "hostname", "ip", "status", "geolocation",
                    "labels_json", "last_seen_at", "registered_at"}
        assert set(body.keys()) == expected

    async def test_node_response_includes_id_and_status(
        self,
        async_client: AsyncClient,
        db_session: AsyncSession,
    ) -> None:
        """Node response has id and status fields."""
        node = Node(
            hostname="check-fields",
            status="online",
            last_seen_at=datetime.now(timezone.utc),
        )
        db_session.add(node)
        await db_session.commit()
        await db_session.refresh(node)

        resp = await async_client.get(f"/api/v1/nodes/{node.id}")
        body = resp.json()
        assert body["id"] == node.id
        assert body["hostname"] == "check-fields"
        assert body["status"] == "online"
