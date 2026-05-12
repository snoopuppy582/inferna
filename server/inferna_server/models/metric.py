from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import relationship

from inferna_server.models.base import AsyncBase


class MetricSnapshot(AsyncBase):
    __tablename__ = "metric_snapshots"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    node_id = Column(String(36), ForeignKey("nodes.id"), nullable=False)
    gpu_util_percent = Column(Float)
    vram_used_gb = Column(Float)
    vram_total_gb = Column(Float)
    cpu_percent = Column(Float)
    ram_used_gb = Column(Float)
    timestamp = Column(DateTime(timezone=True), default=datetime.now)

    node = relationship("Node")

    def __repr__(self) -> str:
        return f"<MetricSnapshot node={self.node_id} at {self.timestamp}>"
