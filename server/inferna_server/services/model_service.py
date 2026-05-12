from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.models import ModelMetadata


async def get_all_models(db: AsyncSession) -> list[ModelMetadata]:
    """Return all model metadata ordered by name."""
    result = await db.execute(select(ModelMetadata).order_by(ModelMetadata.name))
    return list(result.scalars().all())


async def get_model(db: AsyncSession, model_id: str) -> ModelMetadata | None:
    """Return a single model metadata entry by its UUID."""
    result = await db.execute(select(ModelMetadata).where(ModelMetadata.id == model_id))
    return result.scalar_one_or_none()


async def create_model(db: AsyncSession, data: dict) -> ModelMetadata:
    """Register a new model metadata entry in the database."""
    model = ModelMetadata(**data)
    db.add(model)
    await db.commit()
    await db.refresh(model)
    return model
