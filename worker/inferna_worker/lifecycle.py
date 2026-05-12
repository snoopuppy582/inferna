from __future__ import annotations

from enum import Enum

from structlog.stdlib import BoundLogger


class WorkerState(Enum):
    INIT = "init"
    CONNECTING = "connecting"
    REGISTERED = "registered"
    RUNNING = "running"
    SHUTTING_DOWN = "shutting_down"
    STOPPED = "stopped"


class WorkerLifecycle:
    """Tracks the worker's finite state machine and provides a hook for
    graceful shutdown coordination."""

    def __init__(self, logger: BoundLogger) -> None:
        self.state = WorkerState.INIT
        self.logger = logger
        self._node_id: str | None = None

    @property
    def node_id(self) -> str | None:
        return self._node_id

    @node_id.setter
    def node_id(self, value: str) -> None:
        self._node_id = value
        self.logger = self.logger.bind(node_id=value)

    def transition(self, new_state: WorkerState) -> None:
        self.logger.info(
            "state_transition",
            from_state=self.state.value,
            to_state=new_state.value,
        )
        self.state = new_state

    async def shutdown(self) -> None:
        self.transition(WorkerState.SHUTTING_DOWN)
        self.logger.info("worker_shutting_down")
        self.transition(WorkerState.STOPPED)
        self.logger.info("worker_stopped")
