"""Investigation business logic — creation, execution, persistence."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import DiscoveryResultORM, InvestigationORM
from app.services.connector_manager import (
    AggregatedResult,
    ConnectorManager,
    DiscoveryStatus,
    IdentifierType,
)

settings = get_settings()

_ID_PATTERN = re.compile(r"^FX-(\d{4})-(\d{4})$")

# Identifier validation patterns
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,31}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[a-zA-Z]{2,}$")
PHONE_PATTERN = re.compile(r"^\+?[0-9]{7,15}$")


def normalize_identifier(identifier_type: str, value: str) -> str:
    """Normalize an identifier value per its type."""
    trimmed = value.strip()
    if identifier_type == "username":
        return trimmed.lower()
    if identifier_type == "email":
        return trimmed.lower()
    if identifier_type == "phone":
        return re.sub(r"[\s().-]", "", trimmed)
    return trimmed


def validate_identifier(identifier_type: str, value: str) -> tuple[str, str | None]:
    """Validate an identifier.

    Returns (normalized_value, error_message). error_message is None if valid.
    """
    trimmed = value.strip()
    normalized = normalize_identifier(identifier_type, trimmed)

    if not trimmed:
        return normalized, f"Enter a {identifier_type} to investigate."

    if identifier_type == "username":
        if len(trimmed) < 2:
            return normalized, "Usernames must be at least 2 characters."
        if not USERNAME_PATTERN.match(trimmed):
            return normalized, "Use 2–32 characters: letters, numbers, dots, hyphens or underscores. Must start with a letter or number."
    elif identifier_type == "email":
        if not EMAIL_PATTERN.match(trimmed):
            return normalized, "Enter a valid email address, for example analyst@example.org."
    elif identifier_type == "phone":
        if not PHONE_PATTERN.match(normalized):
            return normalized, "Enter 7–15 digits in international format, for example +33612345678."
    else:
        return normalized, f"Unsupported identifier type: {identifier_type}"

    return normalized, None


def next_investigation_id(existing_ids: list[str]) -> str:
    """Generate the next FX-YYYY-NNNN investigation ID.

    Sequences reset each year. The frontend seed data used FX-2026-0135..0148,
    so we continue from the maximum seen for the current year.
    """
    year = datetime.now(UTC).year
    prefix = f"FX-{year}-"
    max_seq = 0
    for existing in existing_ids:
        match = _ID_PATTERN.match(existing)
        if match and int(match.group(1)) == year:
            max_seq = max(max_seq, int(match.group(2)))
    return f"{prefix}{max_seq + 1:04d}"


def _discovery_status_to_summary(status: str) -> str:
    if status == "found":
        return "found"
    if status == "not-found":
        return "not found"
    return "error"


class InvestigationService:
    """Creates investigations, runs connectors, and persists normalized results."""

    def __init__(self, session: AsyncSession, connector_manager: ConnectorManager) -> None:
        self.session = session
        self.connector_manager = connector_manager

    async def list_investigations(self) -> list[InvestigationORM]:
        result = await self.session.execute(
            select(InvestigationORM)
            .options(selectinload(InvestigationORM.results))
            .order_by(InvestigationORM.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_investigation(self, investigation_id: str) -> InvestigationORM | None:
        result = await self.session.execute(
            select(InvestigationORM)
            .options(selectinload(InvestigationORM.results))
            .where(InvestigationORM.id == investigation_id)
        )
        return result.scalar_one_or_none()

    async def create_and_run(
        self,
        *,
        identifier_type: str,
        identifier_value: str,
        identifier_normalized: str,
        depth: str,
        operator: str = "system",
        connectors: list[str] | None = None,
    ) -> InvestigationORM:
        """Create an investigation record, run connectors, and persist results."""

        existing = await self.list_investigations()
        inv_id = next_investigation_id([inv.id for inv in existing])

        # Default connector set when none are explicitly selected.
        default_connectors = ["github", "keybase"]
        effective_connectors = connectors if connectors else default_connectors

        # Validate explicit selection against depth limit.
        # Depth limits cap how many connectors can run; we never silently
        # drop explicitly selected connectors.
        depth_limits = {"quick": 3, "standard": 5, "deep": 7}
        depth_limit = depth_limits.get(depth, depth_limits["standard"])
        if connectors is not None and len(effective_connectors) > depth_limit:
            raise ValueError(
                f"Too many connectors selected ({len(effective_connectors)}). "
                f"The '{depth}' depth allows at most {depth_limit} connectors."
            )

        # Persist the selected connector set as a comma-separated string
        connectors_selected = ",".join(effective_connectors)

        investigation = InvestigationORM(
            id=inv_id,
            identifier_type=identifier_type,
            identifier_value=identifier_value,
            identifier_normalized=identifier_normalized,
            status="running",
            depth=depth,
            operator=operator,
            connectors_selected=connectors_selected,
        )
        self.session.add(investigation)
        await self.session.flush()

        try:
            aggregated: AggregatedResult = await self.connector_manager.run(
                identifier_type=IdentifierType(identifier_type),
                value=identifier_normalized,
                depth=depth,
                selected_connectors=effective_connectors,
            )
        except Exception:  # noqa: BLE001 — never leave investigation hanging
            investigation.status = "failed"
            investigation.completed_at = datetime.now(UTC)
            investigation.duration_ms = 0
            investigation.connectors_queried = 0
            investigation.connectors_failed = 0
            investigation.summary = "Investigation could not be completed. No data was retained."
            await self.session.commit()
            await self.session.refresh(investigation)
            return investigation

        # Persist results
        results_orms: list[DiscoveryResultORM] = []
        for result in aggregated.results:
            results_orms.append(
                DiscoveryResultORM(
                    investigation_id=inv_id,
                    platform=result.platform,
                    username=result.username,
                    profile_url=result.profile_url,
                    source=result.source,
                    source_url=result.source_url,
                    discovery_method=result.discovery_method,
                    match_status=result.discovery_status.value if hasattr(result.discovery_status, 'value') else result.discovery_status,
                    discovery_status=result.discovery_status.value if hasattr(result.discovery_status, 'value') else result.discovery_status,
                    source_verification_status=result.source_verification_status.value if hasattr(result.source_verification_status, 'value') else result.source_verification_status,
                    identity_confidence=result.identity_confidence.value if hasattr(result.identity_confidence, 'value') else result.identity_confidence,
                    confidence=result.confidence,
                    verification_status=result.verification_status,
                    note=result.note,
                )
            )

        self.session.add_all(results_orms)

        # Determine overall status
        if aggregated.connectors_failed == aggregated.connectors_queried and aggregated.connectors_queried > 0:
            status = "failed"
        elif aggregated.connectors_failed > 0:
            status = "completed_with_errors"
        else:
            status = "completed"

        found = sum(
            1
            for r in aggregated.results
            if (r.discovery_status.value if hasattr(r.discovery_status, 'value') else r.discovery_status)
            == DiscoveryStatus.found.value
        )
        not_found = sum(
            1
            for r in aggregated.results
            if (r.discovery_status.value if hasattr(r.discovery_status, 'value') else r.discovery_status)
            == DiscoveryStatus.not_found.value
        )
        errors = sum(
            1
            for r in aggregated.results
            if (r.discovery_status.value if hasattr(r.discovery_status, 'value') else r.discovery_status)
            == DiscoveryStatus.error.value
        )
        total = len(aggregated.results)

        if total == 0:
            summary = "No public profiles were resolved for this identifier."
        else:
            parts: list[str] = []
            if found:
                parts.append(f"{found} public profile{'s' if found > 1 else ''} discovered")
            if not_found:
                parts.append(f"{not_found} source{'s' if not_found > 1 else ''} returned no match")
            if errors:
                parts.append(f"{errors} source{'s' if errors > 1 else ''} encountered an error")
            summary = (
                f"{', '.join(parts)}. "
                "Source verification confirms profile existence only — it does not prove "
                "that multiple profiles belong to the same individual. Identity confidence "
                "is heuristic and requires manual review."
            )

        now = datetime.now(UTC)
        investigation.status = status
        investigation.completed_at = now
        investigation.duration_ms = aggregated.total_duration_ms
        investigation.connectors_queried = aggregated.connectors_queried
        investigation.connectors_failed = aggregated.connectors_failed
        investigation.summary = summary

        await self.session.commit()

        # Reload with results eagerly loaded so the Pydantic schema can
        # serialise them after the session closes.
        query_result = await self.session.execute(
            select(InvestigationORM)
            .options(selectinload(InvestigationORM.results))
            .where(InvestigationORM.id == inv_id)
        )
        investigation = query_result.scalar_one()

        return investigation
