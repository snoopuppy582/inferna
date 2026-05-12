"""Scheduler module for model placement decisions."""

from inferna_server.scheduler.stub import InsufficientResourcesError, SimpleScheduler

__all__ = [
    "InsufficientResourcesError",
    "SimpleScheduler",
]
