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


class MatchStatus(str, Enum):
    verified = "verified"
    possible = "possible"
    unverified = "unverified"


class IdentifierType(str, Enum):
    username = "username"
    email = "email"
    phone = "phone"


@dataclass
class ConnectorResult:
    """Normalized output from a single connector."""

    platform: str
    username: str | None = None
    profile_url: str | None = None
    source: str = ""
    source_url: str = ""
    discovery_method: str = ""
    match_status: MatchStatus = MatchStatus.unverified
    confidence: int = 0
    verification_status: str = "unverified"
    note: str | None = None
    error: str | None = None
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
        match_status: MatchStatus = MatchStatus.unverified,
        confidence: int = 0,
        verification_status: str = "unverified",
        note: str | None = None,
        error: str | None = None,
        duration_ms: int | None = None,
    ) -> ConnectorResult:
        return ConnectorResult(
            platform=self.metadata.platform,
            username=username,
            profile_url=profile_url,
            source=source,
            source_url=source_url,
            discovery_method=discovery_method,
            match_status=match_status,
            confidence=confidence,
            verification_status=verification_status,
            note=note,
            error=error,
            duration_ms=duration_ms,
        )

    def _confidence_to_status(self, confidence: int) -> MatchStatus:
        if confidence >= 78:
            return MatchStatus.verified
        if confidence >= 45:
            return MatchStatus.possible
        return MatchStatus.unverified
