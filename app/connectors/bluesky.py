"""Bluesky AppView profile lookup connector."""

from __future__ import annotations

import time

from app.connectors.base import (
    BaseConnector,
    ConnectorMetadata,
    ConnectorResult,
    DiscoveryStatus,
    ErrorCategory,
    IdentifierType,
    IdentityConfidence,
    SourceVerificationStatus,
)
from app.core.config import get_settings

settings = get_settings()


class BlueskyConnector(BaseConnector):
    """Resolves public AT Protocol profiles via the Bluesky AppView API.

    Endpoint: GET https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={handle}
    Docs: https://docs.bsky.app/docs/api/app-bsky-actor-get-profile
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="bluesky-appview",
                name="Bluesky AppView",
                platform="bluesky",
                category="social",
                description="Resolves public AT Protocol profiles and handles.",
                supported_identifier_types=[IdentifierType.username],
                rate_limit="300 req / 5 min",
                docs_url="https://docs.bsky.app/docs/api/app-bsky-actor-get-profile",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://public.api.bsky.app",
                discovery_method="bluesky appview",
                discovery_status=DiscoveryStatus.error,
                error="Bluesky connector only supports username/handle lookups.",
            )

        await self._rate_limit(1.0)

        # Normalize handle: ensure it has a domain suffix
        actor = value if "." in value else f"{value}.bsky.social"
        url = (
            "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile"
            f"?actor={actor}"
        )
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="bluesky appview",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Bluesky profile found for this handle.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="bluesky appview",
                    discovery_status=DiscoveryStatus.error,
                    error=f"Bluesky API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            handle = data.get("handle", actor)
            did = data.get("did")
            display_name = data.get("display_name")
            followers = data.get("followers_count", 0)

            # Validate that the returned handle matches the requested actor.
            # Bluesky's AppView API may return profile data for handles that
            # don't actually exist, so we must confirm the handle matches.
            if handle != actor:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="bluesky appview",
                    discovery_status=DiscoveryStatus.error,
                    error="Bluesky returned a profile for a different handle",
                    error_category=ErrorCategory.invalid_response,
                    duration_ms=duration_ms,
                )

            confidence = 75
            note_parts = [
                f"Public Bluesky profile · {followers} followers",
                "Username/handle match only — does not prove account ownership or link to other profiles.",
            ]
            if display_name:
                note_parts.append(f"display name: {display_name}")
            if did:
                note_parts.append(f"DID: {did[:16]}…")

            return self._build_result(
                username=handle,
                profile_url=f"https://bsky.app/profile/{handle}",
                source=self.metadata.name,
                source_url=url,
                discovery_method="bluesky appview actor.getProfile",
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
                discovery_method="bluesky appview",
                discovery_status=DiscoveryStatus.error,
                error=f"Bluesky lookup failed: {exc}",
                duration_ms=duration_ms,
            )
