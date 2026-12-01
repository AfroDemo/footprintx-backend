"""Pydantic schemas matching the frontend TypeScript contract."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.core.config import get_settings
from app.db.models import DiscoveryResultORM, InvestigationORM

settings = get_settings()

# ---------------------------------------------------------------------------
# Identifier
# ---------------------------------------------------------------------------


class IdentifierBase(BaseModel):
    type: str
    value: str
    normalized: str

    @field_validator("type")
    @classmethod
    def _validate_type(cls, v: str) -> str:
        allowed = {"username", "email", "phone"}
        if v not in allowed:
            raise ValueError(f"identifier type must be one of {sorted(allowed)}")
        return v


class Identifier(IdentifierBase):
    """Matches frontend `Identifier`."""


class IdentifierCreate(BaseModel):
    type: str
    value: str


# ---------------------------------------------------------------------------
# Discovery result
# ---------------------------------------------------------------------------


class DiscoveryResultBase(BaseModel):
    platform: str
    username: str | None = None
    profile_url: str | None = None
    source: str
    source_url: str
    discovery_method: str
    discovery_status: str
    source_verification_status: str
    identity_confidence: str
    confidence: int
    verification_status: str = "unverified"
    note: str | None = None

    @field_validator("discovery_status")
    @classmethod
    def _validate_discovery_status(cls, v: str) -> str:
        allowed = {"found", "not-found", "error"}
        if v not in allowed:
            raise ValueError(f"discovery_status must be one of {sorted(allowed)}")
        return v

    @field_validator("source_verification_status")
    @classmethod
    def _validate_source_verification_status(cls, v: str) -> str:
        allowed = {"verified", "unverified"}
        if v not in allowed:
            raise ValueError(f"source_verification_status must be one of {sorted(allowed)}")
        return v

    @field_validator("identity_confidence")
    @classmethod
    def _validate_identity_confidence(cls, v: str) -> str:
        allowed = {"low", "medium", "high"}
        if v not in allowed:
            raise ValueError(f"identity_confidence must be one of {sorted(allowed)}")
        return v

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, v: int) -> int:
        if not 0 <= v <= 100:
            raise ValueError("confidence must be between 0 and 100")
        return v


class DiscoveryResult(DiscoveryResultBase):
    id: str
    discovered_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DiscoveryResultOut(BaseModel):
    """camelCase JSON shape consumed by the frontend."""

    id: str
    platform: str
    username: str | None = None
    profileUrl: str | None = None
    source: str
    sourceUrl: str
    discoveryMethod: str
    discoveryStatus: str
    sourceVerificationStatus: str
    identityConfidence: str
    confidence: int
    lastChecked: str
    verificationStatus: str
    note: str | None = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_result(cls, result: DiscoveryResultORM) -> "DiscoveryResultOut":
        return cls(
            id=result.id,
            platform=result.platform,
            username=result.username,
            profileUrl=result.profile_url,
            source=result.source,
            sourceUrl=result.source_url,
            discoveryMethod=result.discovery_method,
            discoveryStatus=result.discovery_status,
            sourceVerificationStatus=result.source_verification_status,
            identityConfidence=result.identity_confidence,
            confidence=result.confidence,
            lastChecked=result.discovered_at.isoformat(),
            verificationStatus=result.verification_status,
            note=result.note,
        )


# ---------------------------------------------------------------------------
# Investigation
# ---------------------------------------------------------------------------


class InvestigationBase(BaseModel):
    identifier_type: str
    identifier_value: str
    identifier_normalized: str
    status: str = "running"
    depth: str = "standard"
    operator: str | None = None


class InvestigationCreate(BaseModel):
    type: str
    value: str
    depth: str = "standard"
    connectors: list[str] | None = None


class Investigation(InvestigationBase):
    id: str
    created_at: datetime
    completed_at: datetime | None = None
    duration_ms: int | None = None
    connectors_queried: int = 0
    connectors_failed: int = 0
    summary: str | None = None
    results: list[DiscoveryResult] = []

    model_config = ConfigDict(from_attributes=True)


class InvestigationOut(BaseModel):
    """camelCase JSON shape consumed by the frontend."""

    id: str
    identifier: dict
    status: str
    createdAt: str
    completedAt: str | None = None
    durationMs: int | None = None
    depth: str
    operator: str | None = None
    connectorsQueried: int
    connectorsFailed: int
    connectorsSelected: list[str] | None = None
    results: list[DiscoveryResultOut]
    summary: str | None = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm(cls, inv: InvestigationORM) -> "InvestigationOut":
        return cls(
            id=inv.id,
            identifier={
                "type": inv.identifier_type,
                "value": inv.identifier_value,
                "normalized": inv.identifier_normalized,
            },
            status=inv.status,
            createdAt=inv.created_at.isoformat(),
            completedAt=inv.completed_at.isoformat() if inv.completed_at else None,
            durationMs=inv.duration_ms,
            depth=inv.depth,
            operator=inv.operator,
            connectorsQueried=inv.connectors_queried,
            connectorsFailed=inv.connectors_failed,
            connectorsSelected=(
                inv.connectors_selected.split(",") if inv.connectors_selected else None
            ),
            results=[DiscoveryResultOut.from_orm_result(r) for r in inv.results],
            summary=inv.summary,
        )


class InvestigationListItem(BaseModel):
    id: str
    identifier: dict
    status: str
    depth: str
    connectorsQueried: int
    connectorsFailed: int
    connectorsSelected: list[str] | None = None
    resultsCount: int
    foundCount: int
    notFoundCount: int
    errorCount: int
    averageConfidence: int | None
    createdAt: str
    durationMs: int | None = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm(cls, inv: InvestigationORM) -> "InvestigationListItem":
        results = inv.results or []
        found = sum(1 for r in results if r.discovery_status == "found")
        not_found = sum(1 for r in results if r.discovery_status == "not-found")
        error = sum(1 for r in results if r.discovery_status == "error")
        found_results = [r for r in results if r.discovery_status == "found"]
        avg_confidence = (
            round(sum(r.confidence for r in found_results) / len(found_results))
            if found_results
            else None
        )
        return cls(
            id=inv.id,
            identifier={
                "type": inv.identifier_type,
                "value": inv.identifier_value,
                "normalized": inv.identifier_normalized,
            },
            status=inv.status,
            depth=inv.depth,
            connectorsQueried=inv.connectors_queried,
            connectorsFailed=inv.connectors_failed,
            connectorsSelected=(
                inv.connectors_selected.split(",") if inv.connectors_selected else None
            ),
            resultsCount=len(results),
            foundCount=found,
            notFoundCount=not_found,
            errorCount=error,
            averageConfidence=avg_confidence,
            createdAt=inv.created_at.isoformat(),
            durationMs=inv.duration_ms,
        )


# ---------------------------------------------------------------------------
# Connector
# ---------------------------------------------------------------------------


class ConnectorBase(BaseModel):
    id: str
    name: str
    platform: str
    category: str
    description: str
    status: str
    enabled: bool
    latency_ms: int | None = None
    rate_limit: str | None = None
    auth: str = "public"
    docs_url: str | None = None


class ConnectorOut(BaseModel):
    id: str
    name: str
    platform: str
    category: str
    description: str
    status: str
    enabled: bool
    latencyMs: int | None = None
    rateLimit: str | None = None
    auth: str = "public"
    docsUrl: str | None = None

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Investigation run request / response
# ---------------------------------------------------------------------------


class InvestigationRunRequest(BaseModel):
    type: str
    value: str
    depth: str = "standard"


class InvestigationRunResponse(BaseModel):
    investigation: InvestigationOut

    model_config = ConfigDict(from_attributes=True)
