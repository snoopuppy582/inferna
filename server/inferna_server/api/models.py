from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.database import get_db
from inferna_server.services import model_service

router = APIRouter()


class ModelCreateRequest(BaseModel):
    name: str
    hf_repo_id: str
    format: str
    param_count: int = Field(ge=0)
    required_vram_gb: float = Field(ge=0)
    config_json: str | None = None


class ModelResponse(BaseModel):
    id: str
    name: str
    hf_repo_id: str
    format: str
    param_count: int
    required_vram_gb: float
    config_json: str | None
    created_at: str

    model_config = {"from_attributes": True}


@router.get("/models")
async def list_models(db: AsyncSession = Depends(get_db)):
    """List all registered model metadata."""
    models = await model_service.get_all_models(db)
    return models


@router.post("/models", status_code=status.HTTP_201_CREATED)
async def register_model(
    body: ModelCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a new model metadata entry."""
    model = await model_service.create_model(db, body.model_dump())
    return model
