"""npm public maintainer lookup connector."""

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


class NpmConnector(BaseConnector):
    """Resolves public npm maintainer accounts.

    Endpoint: GET https://api.npmjs.org/users/{username}
    Docs: https://github.com/npm/registry/blob/master/docs/responses/user-metadata.md
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="npm-registry",
                name="npm Registry",
                platform="npm",
                category="developer",
                status=ConnectorStatus.degraded,
                description="Resolves public maintainer accounts and package ownership. "
                "The user metadata endpoint may be deprecated; discovery results "
                "should be treated as provisional.",
                supported_identifier_types=[IdentifierType.username],
                rate_limit="Fair use",
                docs_url="https://registry.npmjs.org/",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://api.npmjs.org/users",
                discovery_method="npm registry",
                discovery_status=DiscoveryStatus.error,
                error="npm connector only supports username lookups.",
            )

        await self._rate_limit(1.0)

        url = f"https://api.npmjs.org/users/{value}"
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="npm registry",
                    discovery_status=DiscoveryStatus.not_found,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    note="No public npm account found for this username.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="npm registry",
                    discovery_status=DiscoveryStatus.error,
                    error=f"npm registry returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            username = data.get("name", value)
            github = data.get("github")
            twitter = data.get("twitter")

            confidence = 72
            note_parts = [
                "Public npm maintainer account",
                "Username match only — does not prove account ownership or link to other profiles.",
            ]
            if github:
                note_parts.append(f"linked GitHub: {github}")
            if twitter:
                note_parts.append(f"linked Twitter: {twitter}")

            return self._build_result(
                username=username,
                profile_url=f"https://www.npmjs.com/~{username}",
                source=self.metadata.name,
                source_url=url,
                discovery_method="npm registry user metadata",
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
                discovery_method="npm registry",
                discovery_status=DiscoveryStatus.error,
                error=f"npm lookup failed: {exc}",
                duration_ms=duration_ms,
            )
