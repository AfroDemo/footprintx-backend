"""Abstract base class and shared result types for discovery connectors."""

from __future__ import annotations

import abc
import asyncio
import time
from dataclasses import dataclass
from enum import Enum

import httpx

from app.core.config import get_settings

settings = get_settings()


class ConnectorStatus(str, Enum):
    operational = "operational"
    degraded = "degraded"
    offline = "offline"


class DiscoveryStatus(str, Enum):
    found = "found"
    not_found = "not-found"
    error = "error"


class SourceVerificationStatus(str, Enum):
    verified = "verified"
    unverified = "unverified"


class IdentityConfidence(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class IdentifierType(str, Enum):
    username = "username"
    email = "email"
    phone = "phone"


class ErrorCategory(str, Enum):
    """Internal diagnostic category for connector failures.

    These categories are for administrator-facing diagnostics only and must
    never be exposed in public investigation results or exported reports.
    """

    auth_required = "auth_required"
    auth_forbidden = "auth_forbidden"
    rate_limited = "rate_limited"
    server_error = "server_error"
    network_error = "network_error"
    timeout = "timeout"
    invalid_response = "invalid_response"
    parse_error = "parse_error"


@dataclass
class ConnectorResult:
    """Normalized output from a single connector.

    Three independent dimensions:
      * discovery_status — did the source return a profile?
      * source_verification_status — did the source confirm the profile exists?
      * identity_confidence — heuristic estimate that profiles belong to the same
        person. This is NEVER proof of common identity.
    """

    platform: str
    username: str | None = None
    profile_url: str | None = None
    source: str = ""
    source_url: str = ""
    discovery_method: str = ""
    discovery_status: DiscoveryStatus = DiscoveryStatus.not_found
    source_verification_status: SourceVerificationStatus = SourceVerificationStatus.unverified
    identity_confidence: IdentityConfidence = IdentityConfidence.low
    confidence: int = 0
    verification_status: str = "unverified"
    note: str | None = None
    error: str | None = None
    error_category: ErrorCategory | None = None
    duration_ms: int | None = None


@dataclass
class ConnectorMetadata:
    id: str
    name: str
    platform: str
    category: str
    description: str
    supported_identifier_types: list[IdentifierType]
    status: ConnectorStatus = ConnectorStatus.operational
    enabled: bool = True
    rate_limit: str | None = None
    auth: str = "public"
    docs_url: str | None = None


class BaseConnector(abc.ABC):
    """Every discovery connector implements this interface.

    Connectors are independently replaceable. A failure in one connector
    (network error, non-200 response, parse error) is captured as a
    ConnectorResult with `error` set and must not terminate the investigation.
    """

    def __init__(self, metadata: ConnectorMetadata) -> None:
        self.metadata = metadata
        self._client: httpx.AsyncClient | None = None
        self._last_request: float | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(settings.connector_request_timeout),
                headers={"User-Agent": "FootprintX/0.1.0 (osint aggregation; contact: admin@footprintx.local)"},
            )
        return self._client

    async def _rate_limit(self, min_interval_seconds: float) -> None:
        """Async rate limiter — ensures min_interval_seconds between calls.

        Uses asyncio.sleep so the event loop is not blocked, preserving
        concurrent execution across connectors.
        """
        now = time.monotonic()
        last = getattr(self, "_last_request", None)
        if last is not None:
            elapsed = now - last
            if elapsed < min_interval_seconds:
                await asyncio.sleep(min_interval_seconds - elapsed)
        self._last_request = time.monotonic()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @abc.abstractmethod
    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        """Run the connector against the given identifier.

        Must return a ConnectorResult. On any failure, return a result with
        `error` populated and `match_status` = unverified — never raise.
        """
        raise NotImplementedError

    def _build_result(
        self,
        *,
        username: str | None = None,
        profile_url: str | None = None,
        source: str,
        source_url: str,
        discovery_method: str,
        discovery_status: DiscoveryStatus = DiscoveryStatus.not_found,
        source_verification_status: SourceVerificationStatus = SourceVerificationStatus.unverified,
        identity_confidence: IdentityConfidence = IdentityConfidence.low,
        confidence: int = 0,
        verification_status: str = "unverified",
        note: str | None = None,
        error: str | None = None,
        error_category: ErrorCategory | None = None,
        duration_ms: int | None = None,
    ) -> ConnectorResult:
        return ConnectorResult(
            platform=self.metadata.platform,
            username=username,
            profile_url=profile_url,
            source=source,
            source_url=source_url,
            discovery_method=discovery_method,
            discovery_status=discovery_status,
            source_verification_status=source_verification_status,
            identity_confidence=identity_confidence,
            confidence=confidence,
            verification_status=verification_status,
            note=note,
            error=error,
            error_category=error_category,
            duration_ms=duration_ms,
        )

    def _confidence_to_identity(self, confidence: int) -> IdentityConfidence:
        if confidence >= 78:
            return IdentityConfidence.high
        if confidence >= 45:
            return IdentityConfidence.medium
        return IdentityConfidence.low

    @staticmethod
    def _classify_http_error(status_code: int) -> ErrorCategory:
        """Classify an HTTP status code into an internal error category.

        This is for administrator-facing diagnostics only. The public API
        continues to expose only discovery_status (found/not-found/error).
        """
        if status_code == 401:
            return ErrorCategory.auth_required
        if status_code == 403:
            return ErrorCategory.auth_forbidden
        if status_code == 429:
            return ErrorCategory.rate_limited
        if 500 <= status_code < 600:
            return ErrorCategory.server_error
        if 400 <= status_code < 500:
            return ErrorCategory.invalid_response
        return ErrorCategory.server_error
