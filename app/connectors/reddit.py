"""Reddit public profile lookup connector."""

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


class RedditConnector(BaseConnector):
    """Queries Reddit's public JSON about endpoint for a user profile.

    Endpoint: GET https://www.reddit.com/user/{username}/about.json
    Docs: https://www.reddit.com/dev/api/
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="reddit-public",
                name="Reddit Public JSON",
                platform="reddit",
                category="forum",
                description="Looks up public profile metadata and account creation dates.",
                supported_identifier_types=[IdentifierType.username],
                rate_limit="Rate-limited by UA",
                docs_url="https://www.reddit.com/dev/api/",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://www.reddit.com/user",
                discovery_method="reddit public json",
                discovery_status=DiscoveryStatus.error,
                error="Reddit connector only supports username lookups.",
            )

        await self._rate_limit(2.0)

        url = f"https://www.reddit.com/user/{value}/about.json"
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="reddit public json",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Reddit account found for this username.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="reddit public json",
                    discovery_status=DiscoveryStatus.error,
                    error=f"Reddit API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            kind = data.get("kind")
            if kind != "t2":
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="reddit public json",
                    discovery_status=DiscoveryStatus.error,
                    error="Reddit response did not contain a user record",
                    duration_ms=duration_ms,
                )

            user_data = data.get("data", {})
            name = user_data.get("name", value)
            created_utc = user_data.get("created_utc")
            comment_karma = user_data.get("comment_karma", 0)
            link_karma = user_data.get("link_karma", 0)

            confidence = 80
            note_parts = [
                f"Public Reddit account · {comment_karma + link_karma} karma",
                "Username match only — does not prove account ownership or link to other profiles.",
            ]
            if created_utc:
                note_parts.append(f"account created {created_utc}")

            return self._build_result(
                username=name,
                profile_url=f"https://www.reddit.com/user/{name}",
                source=self.metadata.name,
                source_url=url,
                discovery_method="reddit public json /user/{username}/about.json",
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
                discovery_method="reddit public json",
                discovery_status=DiscoveryStatus.error,
                error=f"Reddit lookup failed: {exc}",
                duration_ms=duration_ms,
            )
