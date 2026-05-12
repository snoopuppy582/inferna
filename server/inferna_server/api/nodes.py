from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.database import get_db
from inferna_server.services import node_service

router = APIRouter()


@router.get("/nodes")
async def list_nodes(db: AsyncSession = Depends(get_db)):
    """List all registered GPU nodes."""
    nodes = await node_service.get_all_nodes(db)
    return nodes


@router.get("/nodes/{node_id}")
async def get_node(node_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single node with its GPU details."""
    node = await node_service.get_node(db, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")
    return node


@router.get("/nodes/{node_id}/metrics")
async def get_node_metrics(
    node_id: str,
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    """Get recent metric snapshots for a node."""
    node = await node_service.get_node(db, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")

    metrics = await node_service.get_node_metrics(db, node_id, limit=limit)
    return metrics
