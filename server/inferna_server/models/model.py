from datetime import datetime
from uuid import uuid4

from sqlalchemy import BigInteger, Column, DateTime, Float, String, Text

from inferna_server.models.base import AsyncBase


class ModelMetadata(AsyncBase):
    __tablename__ = "model_metadata"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(255))
    hf_repo_id = Column(String(255))
    format = Column(String(50))
    param_count = Column(BigInteger)
    required_vram_gb = Column(Float)
    config_json = Column(Text)
    created_at = Column(DateTime(timezone=True), default=datetime.now)

    def __repr__(self) -> str:
        return f"<ModelMetadata {self.name}>"
