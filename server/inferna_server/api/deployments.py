from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.database import get_db
from inferna_server.scheduler.stub import (
    InsufficientResourcesError,
    SimpleScheduler,
)
from inferna_server.services.deployment_service import DeploymentService

router = APIRouter()


# ── Helpers ──────────────────────────────────────────────────────────────


async def get_grpc_server(request: Request):
    """FastAPI dependency: retrieve the gRPC server from app state."""
    return request.app.state.grpc_server


# ── Schemas ──────────────────────────────────────────────────────────────


class EngineConfig(BaseModel):
    quantization: str | None = None
    tensor_parallel_size: int = Field(default=1, ge=1)


class CreateDeploymentRequest(BaseModel):
    model_id: str
    node_id: str
    engine_config: EngineConfig | None = None


# ── Routes ───────────────────────────────────────────────────────────────


@router.post("/deployments", status_code=status.HTTP_202_ACCEPTED)
async def create_deployment(
    body: CreateDeploymentRequest,
    db: AsyncSession = Depends(get_db),
    grpc_server=Depends(get_grpc_server),
):
    """Create a new deployment request.

    Validates placement via the scheduler, persists the deployment record,
    and queues a ``DEPLOY_MODEL`` gRPC command for the target worker.
    Returns ``202 Accepted`` immediately.
    """
    scheduler = SimpleScheduler()
    service = DeploymentService(scheduler, grpc_server)

    engine_config = body.engine_config.model_dump() if body.engine_config else None

    try:
        deployment = await service.create_deployment(
            db,
            model_id=body.model_id,
            node_id=body.node_id,
            engine_config=engine_config,
        )
    except InsufficientResourcesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "id": str(deployment.id),
        "status": deployment.status,
    }


@router.get("/deployments")
async def list_deployments(db: AsyncSession = Depends(get_db)):
    """List all deployments (newest first)."""
    service = DeploymentService(SimpleScheduler())
    deployments = await service.get_deployments(db)
    return [
        {
            "id": str(d.id),
            "model_id": str(d.model_id),
            "node_id": str(d.node_id),
            "status": d.status,
            "started_at": d.started_at.isoformat() if d.started_at else None,
        }
        for d in deployments
    ]


@router.get("/deployments/{deployment_id}")
async def get_deployment(
    deployment_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get a single deployment by ID."""
    service = DeploymentService(SimpleScheduler())
    deployment = await service.get_deployment(db, deployment_id)
    if not deployment:
        raise HTTPException(status_code=404, detail="Deployment not found")

    return {
        "id": str(deployment.id),
        "model_id": str(deployment.model_id),
        "node_id": str(deployment.node_id),
        "status": deployment.status,
        "engine_config": deployment.engine_config_json,
        "error": deployment.error_message,
        "started_at": deployment.started_at.isoformat() if deployment.started_at else None,
    }


@router.delete("/deployments/{deployment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_deployment(
    deployment_id: str,
    db: AsyncSession = Depends(get_db),
    grpc_server=Depends(get_grpc_server),
):
    """Initiate undeploy for a deployment.

    Sets status to ``"unloading"`` and queues an ``UNLOAD_MODEL`` gRPC
    command for the target worker.
    """
    service = DeploymentService(SimpleScheduler(), grpc_server)
    deployment = await service.delete_deployment(db, deployment_id)
    if deployment is None:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return None
