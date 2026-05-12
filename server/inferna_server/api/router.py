from fastapi import APIRouter

from inferna_server.api.auth import router as auth_router
from inferna_server.api.deployments import router as deployments_router
from inferna_server.api.health import router as health_router
from inferna_server.api.models import router as models_router
from inferna_server.api.nodes import router as nodes_router
from inferna_server.api.openai import router as openai_router
from inferna_server.api.sse import router as sse_router

api_router = APIRouter()

api_router.include_router(auth_router, tags=["auth"])
api_router.include_router(health_router, tags=["health"])
api_router.include_router(nodes_router, prefix="/api/v1", tags=["nodes"])
api_router.include_router(models_router, prefix="/api/v1", tags=["models"])
api_router.include_router(deployments_router, prefix="/api/v1", tags=["deployments"])
api_router.include_router(sse_router, tags=["events"])
api_router.include_router(openai_router, tags=["openai"])
