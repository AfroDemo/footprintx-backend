"""SQLAlchemy async database engine and session management."""

from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


settings = get_settings()
engine = create_async_engine(settings.database_url, echo=False, future=True)
async_session_maker = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async SQLAlchemy session."""
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db() -> None:
    """Create all tables defined on the declarative base."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Backward-compatible migration: add connectors_selected column if missing
        await conn.run_sync(_add_connectors_selected_column)


def _add_connectors_selected_column(conn: Any) -> None:
    """Add connectors_selected column to investigations table if missing.

    Safe to run repeatedly. Historical records keep NULL (unknown) for this
    column; no retroactive values are assigned.
    """
    from sqlalchemy import inspect

    inspector = inspect(conn)
    existing = {col["name"] for col in inspector.get_columns("investigations")}
    if "connectors_selected" not in existing:
        conn.execute(
            text("ALTER TABLE investigations ADD COLUMN connectors_selected TEXT")
        )
