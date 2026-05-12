"""Health check background task that monitors node liveness.

Periodically scans the database for nodes whose ``last_seen_at`` timestamp
has exceeded the configured timeout and marks them as ``offline``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inferna_server.models.node import Node
from inferna_server.services.event_bus import Event, EventBus
from inferna_server.services.event_bus import event_bus as _default_event_bus

logger = structlog.get_logger()


class HealthCheckService:
    """Background loop that checks node liveness and marks stale nodes offline.

    Typical usage::

        health = HealthCheckService(db_factory, timeout=15, interval=5)
        task = asyncio.create_task(health.run())

        # … later …
        await health.stop()
    """

    def __init__(
        self,
        db_factory: async_sessionmaker[AsyncSession],
        node_timeout_seconds: int = 15,
        check_interval_seconds: int = 5,
        event_bus: EventBus | None = None,
    ) -> None:
        self._db = db_factory
        self._timeout = node_timeout_seconds
        self._interval = check_interval_seconds
        self._running = False
        self._event_bus = event_bus or _default_event_bus
        self._log = logger.bind(
            node_timeout=node_timeout_seconds,
            check_interval=check_interval_seconds,
        )

    # ── Public API ───────────────────────────────────────────────────────

    async def run(self) -> None:
        """Background loop: check nodes and mark ``offline`` if heartbeat
        is overdue.  Runs indefinitely until :meth:`stop` is called."""
        self._running = True
        self._log.info("health_check_started")

        while self._running:
            try:
                await self._check_nodes()
            except Exception as exc:
                self._log.error("health_check_error", error=str(exc))
            await asyncio.sleep(self._interval)

        self._log.info("health_check_stopped")

    async def stop(self) -> None:
        """Signal the loop to exit on the next iteration."""
        self._running = False
        self._log.info("health_check_stopping")

    # ── Internal helpers ─────────────────────────────────────────────────

    async def _check_nodes(self) -> None:
        """Find nodes whose ``last_seen_at`` is older than the timeout
        and transition their status to ``offline``."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self._timeout)

        async with self._db() as session:
            result = await session.execute(
                select(Node).where(
                    Node.status == "online",
                    Node.last_seen_at < cutoff,
                )
            )
            stale_nodes = list(result.scalars().all())

            for node in stale_nodes:
                node.status = "offline"
                self._log.info(
                    "node_marked_offline",
                    node_id=str(node.id),
                    hostname=node.hostname,
                    last_seen=node.last_seen_at.isoformat() if node.last_seen_at else None,
                )
                await self._event_bus.publish(
                    Event(
                        type="cluster.alert",
                        payload={
                            "severity": "warning",
                            "node_id": str(node.id),
                            "hostname": node.hostname,
                            "message": f"Node {node.hostname} went OFFLINE (heartbeat timeout)",
                        },
                    )
                )

            if stale_nodes:
                await session.commit()
                self._log.info(
                    "offline_nodes_updated",
                    count=len(stale_nodes),
                )
