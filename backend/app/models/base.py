"""Shared SQLAlchemy DeclarativeBase to break circular imports between database and ORM models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
