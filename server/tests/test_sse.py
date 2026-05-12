"""Tests for the SSE event bus and streaming endpoint."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from inferna_server.services.event_bus import Event, EventBus

# =========================================================================
# EventBus unit tests
# =========================================================================


class TestEventBus:
    """Direct unit tests for the ``EventBus`` pub/sub primitive."""

    async def test_subscribe_and_receive(self) -> None:
        bus = EventBus()
        sub_id = bus.subscribe()

        await bus.publish(Event(type="test.event", payload={"key": "val"}))
        event = await bus.get_event(sub_id)

        assert event.type == "test.event"
        assert event.payload == {"key": "val"}

    async def test_multiple_subscribers_receive_same_event(self) -> None:
        bus = EventBus()
        sub_a = bus.subscribe()
        sub_b = bus.subscribe()

        await bus.publish(Event(type="broadcast", payload={"n": 42}))

        ev_a = await bus.get_event(sub_a)
        ev_b = await bus.get_event(sub_b)

        assert ev_a.type == "broadcast"
        assert ev_a.payload == {"n": 42}
        assert ev_b.type == "broadcast"
        assert ev_b.payload == {"n": 42}

    async def test_unsubscribe_removes_subscriber(self) -> None:
        bus = EventBus()
        sub_id = bus.subscribe()
        assert bus.subscriber_count == 1

        bus.unsubscribe(sub_id)
        assert bus.subscriber_count == 0

        with pytest.raises(ValueError, match="Unknown subscriber"):
            await bus.get_event(sub_id)

    async def test_queue_full_drops_slow_subscriber(self) -> None:
        bus = EventBus()
        sub_id = bus.subscribe()  # maxsize=100

        # Publish 101 events — the 101st should cause the subscriber to be
        # dropped.
        for i in range(101):
            await bus.publish(Event(type="ev", payload={"i": i}))

        # The subscriber should have been dropped after the 101st publish.
        assert sub_id not in bus._subscribers

    async def test_publish_does_not_block_on_full_queue(self) -> None:
        """Even if *all* subscribers are slow, publish() should not await."""
        bus = EventBus()
        bus.subscribe()  # sub 1
        bus.subscribe()  # sub 2

        # Fill both queues + 1 extra (both will be dropped)
        for i in range(102):
            await bus.publish(Event(type="ev", payload={"i": i}))

        assert bus.subscriber_count == 0

    async def test_get_event_blocks_until_event_available(self) -> None:
        bus = EventBus()
        sub_id = bus.subscribe()

        # Schedule publish after a short delay
        async def delayed_publish() -> None:
            await asyncio.sleep(0.05)
            await bus.publish(Event(type="delayed", payload={"ok": True}))

        task = asyncio.create_task(delayed_publish())
        event = await bus.get_event(sub_id)
        await task

        assert event.type == "delayed"
        assert event.payload == {"ok": True}


# =========================================================================
# SSE endpoint integration tests
#
# NOTE: httpx's ASGITransport buffers response body chunks when the SSE
# server uses ``more_body=True`` (which is always the case for SSE), so
# it cannot be used to read streaming SSE data.  Instead we drive the ASGI
# app directly with a custom ``receive``/``send`` interface.
# =========================================================================

from inferna_server.api.sse import router as sse_router  # noqa: E402

_sse_app = FastAPI()
_sse_app.include_router(sse_router)


@pytest.fixture(autouse=True)
def _reset_bus() -> None:
    """Reset the singleton event bus before each test."""
    from inferna_server.services.event_bus import event_bus

    event_bus._subscribers.clear()


def _make_scope(path: str = "/api/v1/events") -> dict[str, Any]:
    """Build a minimal ASGI HTTP scope for the SSE endpoint."""
    return {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [
            (b"host", b"test"),
            (b"accept", b"text/event-stream"),
        ],
        "query_string": b"",
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
        "scheme": "http",
        "http_version": "1.1",
    }


class TestSseEndpoint:
    """Integration tests for ``GET /api/v1/events``."""

    async def test_returns_event_stream_content_type(self) -> None:
        """The SSE endpoint should advertise ``text/event-stream``."""
        from inferna_server.services.event_bus import event_bus

        received: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            # Disconnect immediately so the handler exits quickly.
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            received.append(message)

        await _sse_app(_make_scope(), receive, send)

        # Subscriber should be cleaned up after disconnect.
        assert event_bus.subscriber_count == 0

        # Should have received a start message with correct Content-Type.
        start_msgs = [m for m in received if m["type"] == "http.response.start"]
        assert len(start_msgs) >= 1
        headers = dict(start_msgs[0].get("headers", []))
        ct = headers.get(b"content-type", b"")
        assert b"text/event-stream" in ct, f"Expected text/event-stream, got {ct!r}"

    async def test_subscriber_cleaned_up_on_disconnect(self) -> None:
        """After client disconnects, the subscriber should be removed."""
        from inferna_server.services.event_bus import event_bus

        initial_count = event_bus.subscriber_count

        async def receive() -> dict[str, Any]:
            return {"type": "http.disconnect"}

        async def send(_message: dict[str, Any]) -> None:
            pass

        await _sse_app(_make_scope(), receive, send)

        assert event_bus.subscriber_count == initial_count

    async def test_receives_event_after_publish(self) -> None:
        """Publishing an event should deliver it to the SSE client."""
        from inferna_server.services.event_bus import event_bus

        got_init = asyncio.Event()

        received: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            # Wait until we know the init comment was sent
            await got_init.wait()
            # Publish an event from the receive side (the reader)
            await event_bus.publish(Event(
                type="node.update",
                payload={"node_id": "n1", "status": "online"},
            ))
            # Wait a bit for the event to be processed
            await asyncio.sleep(0.2)
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            received.append(message)
            # When we see the init body comment, signal the receive side
            if message.get("type") == "http.response.body":
                body = message.get("body", b"")
                if b"connected" in body:
                    got_init.set()

        await _sse_app(_make_scope(), receive, send)

        # Verify the event body was delivered
        body_bytes = b"".join(
            m.get("body", b"") for m in received
            if m.get("type") == "http.response.body" and "body" in m
        )
        assert b"node.update" in body_bytes, f"Body missing event: {body_bytes!r}"
        assert b"node_id" in body_bytes
        assert b"n1" in body_bytes

    async def test_subscriber_count_tracks_connections(self) -> None:
        """Subscriber count should increase on connect and decrease on
        disconnect."""
        from inferna_server.services.event_bus import event_bus

        assert event_bus.subscriber_count == 0

        # Connect client 1
        received_1: list[dict[str, Any]] = []

        async def receive_1() -> dict[str, Any]:
            return {"type": "http.disconnect"}

        async def send_1(msg: dict[str, Any]) -> None:
            received_1.append(msg)

        await _sse_app(_make_scope(), receive_1, send_1)

        # After disconnect, count should be 0
        assert event_bus.subscriber_count == 0

        # The subscriber was added and then cleaned up
        # Check that it was added at all:
        # (We can't check during the handler since it's synchronous from
        # the caller's perspective, but we can check that at least one
        # start message means the handler ran)
        start_msgs = [m for m in received_1 if m["type"] == "http.response.start"]
        assert len(start_msgs) >= 1


class TestEventBusEdgeCases:
    """Edge case tests for the ``EventBus``."""

    async def test_multiple_events_buffered(self) -> None:
        """Multiple events published before reading are all delivered."""
        bus = EventBus()
        sub_id = bus.subscribe()

        for i in range(5):
            await bus.publish(Event(type="ev", payload={"i": i}))

        for i in range(5):
            event = await bus.get_event(sub_id)
            assert event.payload["i"] == i

    async def test_event_with_empty_payload(self) -> None:
        """An event with an empty dict payload works."""
        bus = EventBus()
        sub_id = bus.subscribe()

        await bus.publish(Event(type="empty.payload", payload={}))
        event = await bus.get_event(sub_id)

        assert event.type == "empty.payload"
        assert event.payload == {}

    async def test_subscribe_returns_unique_ids(self) -> None:
        """Each call to subscribe() returns a unique ID."""
        bus = EventBus()
        id_a = bus.subscribe()
        id_b = bus.subscribe()
        assert id_a != id_b
        assert bus.subscriber_count == 2

    async def test_publish_to_no_subscribers(self) -> None:
        """Publishing with no subscribers does not error."""
        bus = EventBus()
        # Should not raise
        await bus.publish(Event(type="lonely", payload={}))

    async def test_unsubscribe_unknown_id(self) -> None:
        """Unsubscribing a non-existent ID does not error."""
        bus = EventBus()
        # Should not raise
        bus.unsubscribe("nonexistent-id")
        assert bus.subscriber_count == 0

    async def test_subscriber_count_increases_on_subscribe(self) -> None:
        """Subscriber count reflects active subscribers."""
        bus = EventBus()
        assert bus.subscriber_count == 0
        bus.subscribe()
        assert bus.subscriber_count == 1
        bus.subscribe()
        assert bus.subscriber_count == 2
        bus.subscribe()
        assert bus.subscriber_count == 3
