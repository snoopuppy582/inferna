from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from inferna_server.models.base import AsyncBase


class Deployment(AsyncBase):
    __tablename__ = "deployments"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    model_id = Column(String(36), ForeignKey("model_metadata.id"), nullable=False)
    node_id = Column(String(36), ForeignKey("nodes.id"), nullable=False)
    status = Column(String(20), default="pending")
    engine_config_json = Column(Text)
    vllm_port = Column(Integer)
    error_message = Column(Text)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))

    model = relationship("ModelMetadata")
    node = relationship("Node")

    def __repr__(self) -> str:
        return f"<Deployment model={self.model_id} node={self.node_id} ({self.status})>"
