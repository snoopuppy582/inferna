from uuid import uuid4

from sqlalchemy import Column, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from inferna_server.models.base import AsyncBase


class GPU(AsyncBase):
    __tablename__ = "gpus"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    node_id = Column(String(36), ForeignKey("nodes.id"), nullable=False)
    model = Column(String(255))
    vram_total_gb = Column(Float)
    vram_used_gb = Column(Float, default=0)
    util_percent = Column(Float, default=0)
    temperature = Column(Float)
    uuid = Column(String(255), unique=True)
    index = Column(Integer)

    node = relationship("Node", back_populates="gpus")

    def __repr__(self) -> str:
        return f"<GPU {self.model} (uuid={self.uuid})>"
