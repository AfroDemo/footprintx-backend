"""Keybase public identity lookup connector."""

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


class KeybaseConnector(BaseConnector):
    """Retrieves public Keybase identity proofs and linked accounts.

    Endpoint: GET https://keybase.io/_/api/1.0/user/lookup.json?username={username}
    Docs: https://keybase.io/docs/api/1.0
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="keybase-lookup",
                name="Keybase Lookup",
                platform="keybase",
                category="identity",
                description="Retrieves public identity proofs and linked social accounts.",
                supported_identifier_types=[IdentifierType.username, IdentifierType.email],
                rate_limit="Fair use",
                docs_url="https://keybase.io/docs/api/1.0",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type not in (IdentifierType.username, IdentifierType.email):
            return self._build_result(
                source=self.metadata.name,
                source_url="https://keybase.io/_/api/1.0/user/lookup.json",
                discovery_method="keybase lookup",
                discovery_status=DiscoveryStatus.error,
                error="Keybase connector supports username and email lookups only.",
            )

        now = time.monotonic()
        if self._last_request is not None:
            elapsed = now - self._last_request
            if elapsed < 1.0:
                await self._rate_limit(1.0 - elapsed)
        self._last_request = time.monotonic()

        url = (
            "https://keybase.io/_/api/1.0/user/lookup.json"
            f"?username={value}&fields=basics,profile"
        )
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="keybase lookup",
                    discovery_status=DiscoveryStatus.error,
                    error=f"Keybase API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            if data.get("status", {}).get("code") != 0:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="keybase lookup",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public Keybase identity found for this identifier.",
                    duration_ms=duration_ms,
                )

            the_user = data.get("them", [{}])[0]
            username = the_user.get("username", value)
            profile_url = f"https://keybase.io/{username}"
            basics = the_user.get("basics", {})
            full_name = basics.get("full_name")
            location = basics.get("location")

            confidence = 78
            note_parts = [
                "Public Keybase identity",
                "Identity proofs link accounts but do not prove common ownership across platforms.",
            ]
            if full_name:
                note_parts.append(f"full name: {full_name}")
            if location:
                note_parts.append(f"location: {location}")

            return self._build_result(
                username=username,
                profile_url=profile_url,
                source=self.metadata.name,
                source_url=url,
                discovery_method="keybase user lookup",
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
                discovery_method="keybase lookup",
                discovery_status=DiscoveryStatus.error,
                error=f"Keybase lookup failed: {exc}",
                duration_ms=duration_ms,
            )
