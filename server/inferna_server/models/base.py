from sqlalchemy.orm import DeclarativeBase


class AsyncBase(DeclarativeBase):
    """SQLAlchemy 2.0 declarative base for all ORM models.

    Every model in ``inferna_server.models`` inherits from this class,
    ensuring all ``metadata`` is centrally tracked for schema creation
    and migrations.
    """
