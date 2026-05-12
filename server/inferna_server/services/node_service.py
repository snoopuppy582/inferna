from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.models import MetricSnapshot, Node


async def get_all_nodes(db: AsyncSession) -> list[Node]:
    """Return all registered nodes ordered by hostname."""
    result = await db.execute(select(Node).order_by(Node.hostname))
    return list(result.scalars().all())


async def get_node(db: AsyncSession, node_id: str) -> Node | None:
    """Return a single node by its UUID (as string)."""
    result = await db.execute(select(Node).where(Node.id == node_id))
    return result.scalar_one_or_none()


async def get_node_metrics(
    db: AsyncSession,
    node_id: str,
    limit: int = 100,
) -> list[MetricSnapshot]:
    """Return the most recent ``limit`` metric snapshots for a node."""
    result = await db.execute(
        select(MetricSnapshot)
        .where(MetricSnapshot.node_id == node_id)
        .order_by(MetricSnapshot.timestamp.desc())
        .limit(limit)
    )
    return list(result.scalars().all())
