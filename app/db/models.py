"""SQLAlchemy ORM models for investigations and discovery results."""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class InvestigationORM(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    identifier_type: Mapped[str] = mapped_column(String, nullable=False)
    identifier_value: Mapped[str] = mapped_column(String, nullable=False)
    identifier_normalized: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="running")
    depth: Mapped[str] = mapped_column(String, nullable=False, default="standard")
    operator: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    connectors_queried: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connectors_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connectors_selected: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    results: Mapped[list["DiscoveryResultORM"]] = relationship(
        "DiscoveryResultORM",
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="DiscoveryResultORM.confidence.desc()",
    )


class DiscoveryResultORM(Base):
    __tablename__ = "discovery_results"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String, nullable=False)
    username: Mapped[str | None] = mapped_column(String, nullable=True)
    profile_url: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_url: Mapped[str] = mapped_column(String, nullable=False)
    discovery_method: Mapped[str] = mapped_column(String, nullable=False)
    match_status: Mapped[str] = mapped_column(String, nullable=False)
    discovery_status: Mapped[str] = mapped_column(String, nullable=False, default="not-found")
    source_verification_status: Mapped[str] = mapped_column(
        String, nullable=False, default="unverified"
    )
    identity_confidence: Mapped[str] = mapped_column(
        String, nullable=False, default="low"
    )
    confidence: Mapped[int] = mapped_column(Integer, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    verification_status: Mapped[str] = mapped_column(
        String, nullable=False, default="unverified"
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    investigation: Mapped["InvestigationORM"] = relationship(
        "InvestigationORM", back_populates="results"
    )
