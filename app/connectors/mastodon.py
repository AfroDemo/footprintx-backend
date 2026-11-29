"""Mastodon public account lookup connector."""

from __future__ import annotations

import time

from app.connectors.base import (
    BaseConnector,
    ConnectorMetadata,
    ConnectorResult,
    ConnectorStatus,
    DiscoveryStatus,
    IdentifierType,
    IdentityConfidence,
    SourceVerificationStatus,
)
from app.core.config import get_settings

settings = get_settings()


class MastodonConnector(BaseConnector):
    """Queries public Mastodon account lookup on a federated instance.

    Endpoint: GET https://mastodon.social/api/v1/accounts/lookup?acct={username}
    Docs: https://docs.joinmastodon.org/methods/accounts/
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="mastodon-lookup",
                name="Mastodon Account Lookup",
                platform="mastodon",
                category="social",
                description="Queries public account lookup endpoints on federated instances.",
                supported_identifier_types=[IdentifierType.username],
                status=ConnectorStatus.degraded,
                rate_limit="300 req / 5 min",
                docs_url="https://docs.joinmastodon.org/methods/accounts/",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://mastodon.social/api/v1/accounts/lookup",
                discovery_method="mastodon account lookup",
                discovery_status=DiscoveryStatus.error,
                error="Mastodon connector only supports username lookups.",
            )

        now = time.monotonic()
        if self._last_request is not None:
            elapsed = now - self._last_request
            if elapsed < 2.0:
                await self._rate_limit(2.0 - elapsed)
        self._last_request = time.monotonic()

        acct = value if "@" in value else f"{value}@mastodon.social"
        url = (
            "https://mastodon.social/api/v1/accounts/lookup"
            f"?acct={acct}&limit=1"
        )
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="mastodon account lookup",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Mastodon account found for this username.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="mastodon account lookup",
                    discovery_status=DiscoveryStatus.error,
                    error=f"Mastodon API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            if not data:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="mastodon account lookup",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Mastodon account found for this username.",
                    duration_ms=duration_ms,
                )

            account = data[0]
            username = account.get("username", value)
            acct_field = account.get("acct", username)
            display_name = account.get("display_name")
            followers = account.get("followers_count", 0)
            url_profile = account.get("url")

            confidence = 60
            note_parts = [
                f"Public Mastodon account · {followers} followers",
                "Username match only — does not prove account ownership or link to other profiles.",
            ]
            if display_name:
                note_parts.append(f"display name: {display_name}")

            return self._build_result(
                username=acct_field,
                profile_url=url_profile,
                source=self.metadata.name,
                source_url=url,
                discovery_method="mastodon accounts lookup",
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
                discovery_method="mastodon account lookup",
                discovery_status=DiscoveryStatus.error,
                error=f"Mastodon lookup failed: {exc}",
                duration_ms=duration_ms,
            )
