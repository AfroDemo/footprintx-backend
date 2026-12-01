"""API v1 — investigation and connector endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import get_settings
from app.schemas.connector import ConnectorOut
from app.schemas.investigation import (
    InvestigationCreate,
    InvestigationListItem,
    InvestigationOut,
    InvestigationRunResponse,
)
from app.services.connector_manager import ConnectorManager
from app.services.investigation_service import (
    InvestigationService,
    validate_identifier,
)

settings = get_settings()

router = APIRouter()


def get_connector_manager() -> ConnectorManager:
    from app.main import connector_manager as _cm

    if _cm is None:
        raise RuntimeError("Connector manager not initialized")
    return _cm


def _utc_now() -> datetime:
    return datetime.now(UTC)


@router.post("/investigations", response_model=InvestigationRunResponse, status_code=201)
async def create_investigation(
    payload: InvestigationCreate,
    session: AsyncSession = Depends(get_session),
    cm: ConnectorManager = Depends(get_connector_manager),
) -> InvestigationRunResponse:
    """Create and run a new investigation.

    Runs enabled discovery connectors concurrently, normalizes results, and
    persists everything to SQLite. One connector failure does not abort the
    investigation.
    """
    # Validate the identifier before creating the investigation record
    normalized, validation_error = validate_identifier(payload.type, payload.value)
    if validation_error is not None:
        raise HTTPException(status_code=400, detail=validation_error)

    # Validate connector selection
    connectors = payload.connectors
    if connectors is not None:
        if len(connectors) == 0:
            raise HTTPException(
                status_code=400,
                detail="At least one connector must be selected.",
            )
        available = {c.metadata.platform for c in cm.get_enabled()}
        unknown = [c for c in connectors if c not in available]
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown connector(s): {', '.join(unknown)}",
            )

    service = InvestigationService(session, cm)
    try:
        investigation = await service.create_and_run(
            identifier_type=payload.type,
            identifier_value=payload.value.strip(),
            identifier_normalized=normalized,
            depth=payload.depth,
            connectors=connectors,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return InvestigationRunResponse(investigation=InvestigationOut.from_orm(investigation))


@router.get("/investigations", response_model=list[InvestigationListItem])
async def list_investigations(
    session: AsyncSession = Depends(get_session),
) -> list[InvestigationListItem]:
    """List all investigations, newest first."""
    service = InvestigationService(session, get_connector_manager())
    investigations = await service.list_investigations()
    return [InvestigationListItem.from_orm(inv) for inv in investigations]


@router.get("/investigations/{investigation_id}", response_model=InvestigationOut)
async def get_investigation(
    investigation_id: str = Path(..., description="Investigation ID, e.g. FX-2026-0148"),
    session: AsyncSession = Depends(get_session),
) -> InvestigationOut:
    """Get a single investigation by ID."""
    service = InvestigationService(session, get_connector_manager())
    investigation = await service.get_investigation(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return InvestigationOut.from_orm(investigation)


@router.get("/investigations/{investigation_id}/results")
async def get_investigation_results(
    investigation_id: str = Path(..., description="Investigation ID"),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Get normalized discovery results for an investigation."""
    service = InvestigationService(session, get_connector_manager())
    investigation = await service.get_investigation(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return {
        "investigation_id": investigation.id,
        "identifier": {
            "type": investigation.identifier_type,
            "value": investigation.identifier_value,
            "normalized": investigation.identifier_normalized,
        },
        "results": [
            {
                "id": r.id,
                "platform": r.platform,
                "username": r.username,
                "profileUrl": r.profile_url,
                "source": r.source,
                "sourceUrl": r.source_url,
                "discoveryMethod": r.discovery_method,
                "discoveryStatus": r.discovery_status,
                "sourceVerificationStatus": r.source_verification_status,
                "identityConfidence": r.identity_confidence,
                "confidence": r.confidence,
                "lastChecked": r.discovered_at.isoformat(),
                "verificationStatus": r.verification_status,
                "note": r.note,
            }
            for r in investigation.results
        ],
    }


@router.get("/investigations/{investigation_id}/export")
async def export_investigation(
    investigation_id: str = Path(..., description="Investigation ID"),
    session: AsyncSession = Depends(get_session),
) -> JSONResponse:
    """Export an investigation as a JSON report."""
    service = InvestigationService(session, get_connector_manager())
    investigation = await service.get_investigation(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found")

    report = {
        "report": {
            "generatedAt": _utc_now().isoformat(),
            "generator": "FootprintX v0.1.0 (FastAPI backend)",
            "schemaVersion": "1.0",
            "classification": "LOCAL DEVELOPMENT — PUBLIC SOURCES ONLY",
            "disclaimer": (
                "A matching username does not establish that accounts belong "
                "to the same individual. All results require manual verification."
            ),
        },
        "investigation": InvestigationOut.from_orm(investigation).model_dump(),
    }
    return JSONResponse(
        content=report,
        headers={
            "Content-Disposition": f'attachment; filename="{investigation_id}-report.json"'
        },
    )


@router.get("/connectors", response_model=list[ConnectorOut])
async def list_connectors(
    cm: ConnectorManager = Depends(get_connector_manager),
) -> list[ConnectorOut]:
    """List all discovery connectors with their current status."""
    return [ConnectorOut.model_validate(m) for m in cm.list_connectors()]
