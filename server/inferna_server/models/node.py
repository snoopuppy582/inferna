from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, String, Text
from sqlalchemy.orm import relationship

from inferna_server.models.base import AsyncBase


class Node(AsyncBase):
    __tablename__ = "nodes"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    hostname = Column(String(255), nullable=False)
    ip = Column(String(45))
    geolocation = Column(String(255))
    status = Column(String(20), default="online")
    labels_json = Column(Text)
    last_seen_at = Column(DateTime(timezone=True))
    registered_at = Column(DateTime(timezone=True), default=datetime.now)

    gpus = relationship("GPU", back_populates="node")

    def __repr__(self) -> str:
        return f"<Node {self.hostname} ({self.status})>"
