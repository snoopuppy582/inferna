"""User model for authentication and authorization."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, String

from inferna_server.models.base import AsyncBase


class User(AsyncBase):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    username = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="admin")
    created_at = Column(DateTime(timezone=True), default=datetime.now)

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
