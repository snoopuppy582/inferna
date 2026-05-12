"""Deployment orchestration service.

Coordinates model placement validation (scheduler), deployment record
persistence, and gRPC command queueing for worker-side execution.
"""

import json
from datetime import datetime, timezone

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.grpc_server.server import ClusterGrpcServer
from inferna_server.models.deployment import Deployment
from inferna_server.scheduler import AutoScheduler, SimpleScheduler

logger = structlog.get_logger()


class DeploymentService:
    """High-level deployment operations used by the REST API layer."""

    def __init__(
        self,
        scheduler: SimpleScheduler | AutoScheduler,
        grpc_server: ClusterGrpcServer | None = None,
    ) -> None:
        self._scheduler = scheduler
        self._grpc_server = grpc_server
        self._log = logger.bind(component="deployment_service")

    async def create_deployment(
        self,
        db: AsyncSession,
        model_id: str,
        node_id: str | None = None,
        engine_config: dict | None = None,
    ) -> Deployment:
        """Create a new deployment, validate through the scheduler, and
        queue a ``DEPLOY_MODEL`` gRPC command for the target worker.

        Parameters
        ----------
        db:
            Database session.
        model_id:
            Model to deploy.
        node_id:
            Target node. If ``None``, auto-schedule (requires a scheduler
            that supports auto-selection, such as ``AutoScheduler``).
        engine_config:
            Optional engine configuration overrides.

        Returns
        -------
        Deployment
            The newly created deployment record (status ``"pending"``).
        """
        # Validate through scheduler (raises InsufficientResourcesError)
        resolved_node, resolved_config = await self._scheduler.schedule(
            db, model_id, node_id, engine_config
        )

        # Create deployment record
        deployment = Deployment(
            model_id=model_id,
            node_id=resolved_node,
            status="pending",
            engine_config_json=json.dumps(resolved_config),
            started_at=datetime.now(timezone.utc),
        )
        db.add(deployment)
        await db.commit()
        await db.refresh(deployment)

        self._log.info(
            "deployment_created",
            deployment_id=str(deployment.id),
            model_id=model_id,
            node_id=resolved_node,
        )

        # Queue gRPC command for the target worker
        if self._grpc_server is not None:
            # Resolve HF repo ID from model metadata
            from inferna_server.models.model import ModelMetadata

            model = await db.get(ModelMetadata, model_id)
            hf_repo_id = model.hf_repo_id if model else ""

            self._grpc_server.queue_command(
                node_id=resolved_node,
                command_type="DEPLOY_MODEL",
                payload=json.dumps(
                    {
                        "deployment_id": str(deployment.id),
                        "model_id": model_id,
                        "hf_repo_id": hf_repo_id,
                        "engine_config": resolved_config,
                    }
                ),
            )
            self._log.info("deploy_command_queued", deployment_id=str(deployment.id))

        return deployment

    async def get_deployments(self, db: AsyncSession) -> list[Deployment]:
        """Return all deployments ordered by creation time (newest first)."""
        result = await db.execute(select(Deployment).order_by(Deployment.started_at.desc()))
        return list(result.scalars().all())

    async def get_deployment(self, db: AsyncSession, deployment_id: str) -> Deployment | None:
        """Get a single deployment by its primary key."""
        return await db.get(Deployment, deployment_id)

    async def update_status(
        self,
        db: AsyncSession,
        deployment_id: str,
        status: str,
        error: str | None = None,
    ) -> None:
        """Update deployment status (typically called from a gRPC heartbeat
        handler when the worker reports a status transition)."""
        values: dict = {"status": status}
        if error is not None:
            values["error_message"] = error
        if status in ("ready", "deleted", "error"):
            values["finished_at"] = datetime.now(timezone.utc)

        stmt = update(Deployment).where(Deployment.id == deployment_id).values(**values)
        await db.execute(stmt)
        await db.commit()

        self._log.info(
            "deployment_status_updated",
            deployment_id=deployment_id,
            status=status,
        )

    async def delete_deployment(self, db: AsyncSession, deployment_id: str) -> Deployment | None:
        """Initiate undeploy for a deployment.

        Sets the status to ``"unloading"`` and queues an ``UNLOAD_MODEL``
        gRPC command for the worker.
        """
        deployment = await self.get_deployment(db, deployment_id)
        if deployment is None:
            return None

        # Queue undeploy command
        if self._grpc_server is not None:
            self._grpc_server.queue_command(
                node_id=str(deployment.node_id),
                command_type="UNLOAD_MODEL",
                payload=json.dumps({"deployment_id": deployment_id}),
            )

        deployment.status = "unloading"
        await db.commit()
        await db.refresh(deployment)

        self._log.info(
            "deployment_undeploy_initiated",
            deployment_id=deployment_id,
        )

        return deployment
