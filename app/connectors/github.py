"""GitHub public user lookup connector."""

from __future__ import annotations

import time

from app.connectors.base import (
    BaseConnector,
    ConnectorMetadata,
    ConnectorResult,
    IdentifierType,
    MatchStatus,
)
from app.core.config import get_settings

settings = get_settings()


class GitHubConnector(BaseConnector):
    """Queries the GitHub REST API for a public user profile.

    Endpoint: GET https://api.github.com/users/{username}
    Docs: https://docs.github.com/en/rest/users/users
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="github-users",
                name="GitHub REST API",
                platform="github",
                category="developer",
                description="Resolves public user profiles, account age and public repository counts.",
                supported_identifier_types=[IdentifierType.username],
                rate_limit="60 req/h unauthenticated",
                docs_url="https://docs.github.com/en/rest/users/users",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.username:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://api.github.com/users",
                discovery_method="github rest api",
                error="GitHub connector only supports username lookups.",
            )

        # Simple rate limit: 60 req/h => min 6s between requests
        await self._rate_limit(6.0)

        url = f"https://api.github.com/users/{value}"
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="github rest api",
                    match_status=MatchStatus.unverified,
                    confidence=0,
                    note="No public GitHub account found for this username.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="github rest api",
                    error=f"GitHub API returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            login = data.get("login", value)
            html_url = data.get("html_url")
            created_at = data.get("created_at")
            public_repos = data.get("public_repos", 0)

            # Confidence heuristics
            confidence = 85
            note_parts = [f"Public GitHub account · {public_repos} public repositories"]
            if created_at:
                note_parts.append(f"account created {created_at[:10]}")
            if data.get("name"):
                note_parts.append(f"display name: {data['name']}")

            return self._build_result(
                username=login,
                profile_url=html_url,
                source=self.metadata.name,
                source_url=url,
                discovery_method="github rest api /users/{username}",
                match_status=MatchStatus.verified,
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
                discovery_method="github rest api",
                error=f"GitHub lookup failed: {exc}",
                duration_ms=duration_ms,
            )
