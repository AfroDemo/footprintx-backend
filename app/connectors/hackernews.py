"""Hacker News public user lookup via Algolia search API."""

from __future__ import annotations

import time

from app.connectors.base import (
    BaseConnector,
    ConnectorMetadata,
    ConnectorResult,
    DiscoveryStatus,
    IdentifierType,
    IdentityConfidence,
    SourceVerificationStatus,
)
from app.core.config import get_settings

settings = get_settings()


class HackerNewsConnector(BaseConnector):
    """Searches Hacker News public user records via the Algolia API.

    Endpoint: GET https://hn.algolia.com/api/v1/search?query={username}&type=user
    Docs: https://hn.algolia.com/api
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="hackernews-algolia",
                name="Hacker News (Algolia)",
                platform="hackernews",
                category="forum",
                description="Searches public user records and submission metadata.",
                supported_identifier_types=[IdentifierType.username],
                rate_limit="10k req/h",
                docs_url="https://hn.algolia.com/api",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://hn.algolia.com/api",
                discovery_method="hacker news algolia",
                discovery_status=DiscoveryStatus.error,
                error="Hacker News connector only supports username lookups.",
            )

        await self._rate_limit(0.6)

        url = (
            "https://hn.algolia.com/api/v1/search"
            f"?query={value}&type=user&hitsPerPage=5"
        )
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="hacker news algolia",
                    discovery_status=DiscoveryStatus.error,
                    error=f"Hacker News API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            hits = data.get("hits", [])
            if not hits:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="hacker news algolia",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Hacker News account found for this username.",
                    duration_ms=duration_ms,
                )

            hit = hits[0]
            username = hit.get("username", value)
            created_at = hit.get("created_at")
            karma = hit.get("karma", 0)

            confidence = 70
            note_parts = [
                f"Public Hacker News account · {karma} karma",
                "Username match only — does not prove account ownership or link to other profiles.",
            ]
            if created_at:
                note_parts.append(f"account created {created_at[:10]}")

            return self._build_result(
                username=username,
                profile_url=f"https://news.ycombinator.com/user?id={username}",
                source=self.metadata.name,
                source_url=url,
                discovery_method="hacker news algolia search type=user",
                discovery_status=DiscoveryStatus.found,
                source_verification_status=SourceVerificationStatus.verified,
                identity_confidence=self._confidence_to_identity(confidence),
                confidence=confidence,
                verification_status="verified",
                note=" · ".join(note_parts),
                duration_ms=duration_ms,
            )
        except Exception as exc:  # noqa: BLE001
            duration_ms = int((time.monotonic() - start) * 1000)
            return self._build_result(
                source=self.metadata.name,
                source_url=url,
                discovery_method="hacker news algolia",
                discovery_status=DiscoveryStatus.error,
                error=f"Hacker News lookup failed: {exc}",
                duration_ms=duration_ms,
            )
