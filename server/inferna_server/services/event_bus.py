"""In-memory event bus for pub/sub to SSE clients.

Provides a singleton ``EventBus`` that lets producers publish typed events and
consumers receive them via ``asyncio.Queue``. Used by the SSE streaming endpoint
to push real-time cluster state changes to connected web UI clients.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import structlog

logger = structlog.get_logger()


@dataclass
class Event:
    """A single event to be published on the bus.

    Parameters
    ----------
    type:
        Event type identifier, e.g. ``"node.update"``, ``"cluster.alert"``.
    payload:
        Arbitrary JSON-serialisable data associated with the event.
    """

    type: str
    payload: dict[str, Any]


class EventBus:
    """Simple pub/sub event bus.

    Each subscriber gets an independent ``asyncio.Queue``.  Producers call
    :meth:`publish` and the event is fanned-out to every active subscriber.

    Subscribers that fall behind (queue full) are silently dropped.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, asyncio.Queue[Event]] = {}
        self._log = logger.bind(component="event_bus")

    # ── Public API ─────────────────────────────────────────────────────────

    def subscribe(self) -> str:
        """Register a new subscriber and return its unique identifier."""
        sub_id = str(uuid4())
        self._subscribers[sub_id] = asyncio.Queue(maxsize=100)
        self._log.debug("subscriber_added", subscriber_id=sub_id, total=len(self._subscribers))
        return sub_id

    def unsubscribe(self, subscriber_id: str) -> None:
        """Remove a subscriber (e.g. on SSE client disconnect)."""
        self._subscribers.pop(subscriber_id, None)
        self._log.debug(
            "subscriber_removed",
            subscriber_id=subscriber_id,
            total=len(self._subscribers),
        )

    async def publish(self, event: Event) -> None:
        """Publish an *event* to every active subscriber.

        Subscribers whose queue is full are evicted to avoid blocking the
        publisher.
        """
        self._log.debug("publishing_event", event_type=event.type)
        dead_subs: list[str] = []
        for sub_id, queue in self._subscribers.items():
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                dead_subs.append(sub_id)

        for sub_id in dead_subs:
            self.unsubscribe(sub_id)
            self._log.warning(
                "subscriber_dropped",
                subscriber_id=sub_id,
                reason="queue_full",
            )

    async def get_event(self, subscriber_id: str) -> Event:
        """Wait for and return the next event for *subscriber_id*.

        Raises
        ------
        ValueError
            If *subscriber_id* is unknown.
        """
        queue = self._subscribers.get(subscriber_id)
        if queue is None:
            raise ValueError(f"Unknown subscriber: {subscriber_id}")
        return await queue.get()

    @property
    def subscriber_count(self) -> int:
        """Number of currently connected subscribers."""
        return len(self._subscribers)


# Module-level singleton — imported by ``sse.py``, ``health_service.py``,
# ``grpc_server/server.py`` and ``api/nodes.py`` to publish / consume events.
event_bus = EventBus()
