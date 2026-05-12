"""Server-Sent Events endpoint for real-time cluster updates.

Provides a ``GET /api/v1/events`` endpoint that streams ``Event`` objects
from the in-memory ``EventBus`` to connected web UI clients via the SSE
protocol.

Event types
-----------
- ``node.update``       — Node registration / status change
- ``node.metric``       — Periodic metric snapshot
- ``deployment.update`` — Deployment status transition
- ``cluster.alert``     — Cluster-level alert (e.g. node OFFLINE)
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from inferna_server.services.event_bus import event_bus

router = APIRouter()
logger = structlog.get_logger()

# How often (in seconds) to check whether the client has disconnected.
_DISCONNECT_POLL_INTERVAL = 1.0


@router.get("/api/v1/events")
async def sse_events(request: Request) -> StreamingResponse:
    """SSE endpoint — streams cluster events to the caller.

    The response is a never-ending ``text/event-stream`` that:

    * Emits received events as ``event: <type>`` / ``data: <json>`` pairs.
    * Sends a ``: ping <timestamp>`` comment every 15 s to keep the
      connection alive.
    * Cleans up the subscriber when the client disconnects.
    """
    sub_id = event_bus.subscribe()
    logger.info("sse_client_connected", subscriber_id=sub_id)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            # Send an initial comment so the client knows the connection
            # was established.
            yield f": connected as {sub_id}\n\n"

            # Tracks when we last sent a keepalive ping.
            last_ping = time.monotonic()

            while True:
                # Check for client disconnect every iteration.
                if await request.is_disconnected():
                    logger.info(
                        "sse_client_disconnected",
                        subscriber_id=sub_id,
                    )
                    break

                # Send periodic ping to keep connection alive.
                now = time.monotonic()
                if now - last_ping >= 15.0:
                    yield f": ping {int(time.time())}\n\n"
                    last_ping = now

                # Wait for an event with a short timeout so we can
                # promptly notice disconnection.
                try:
                    event = await asyncio.wait_for(
                        event_bus.get_event(sub_id),
                        timeout=_DISCONNECT_POLL_INTERVAL,
                    )
                    data = json.dumps(
                        {
                            "type": event.type,
                            "payload": event.payload,
                        }
                    )
                    yield f"event: {event.type}\ndata: {data}\n\n"
                except TimeoutError:
                    # No event yet — loop back and check disconnect / ping.
                    continue

        finally:
            event_bus.unsubscribe(sub_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
