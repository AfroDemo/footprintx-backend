"""Gravatar public profile lookup by email hash."""

from __future__ import annotations

import hashlib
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


class GravatarConnector(BaseConnector):
    """Checks whether an email hash resolves to a public Gravatar profile.

    Endpoint: GET https://gravatar.com/{md5(email)}.json
    Docs: https://docs.gravatar.com/
    """

    def __init__(self) -> None:
        super().__init__(
            ConnectorMetadata(
                id="gravatar-hash",
                name="Gravatar Profile Lookup",
                platform="gravatar",
                category="email",
                description="Checks whether an email hash resolves to a public Gravatar profile.",
                supported_identifier_types=[IdentifierType.email],
                rate_limit="Fair use",
                docs_url="https://docs.gravatar.com/",
            )
        )

    async def search(self, identifier_type: IdentifierType, value: str) -> ConnectorResult:
        if identifier_type != IdentifierType.email:
            return self._build_result(
                source=self.metadata.name,
                source_url="https://gravatar.com",
                discovery_method="gravatar hash",
                error="Gravatar connector only supports email lookups.",
            )

        await self._rate_limit(1.0)

        email_hash = hashlib.md5(value.strip().lower().encode("utf-8")).hexdigest()
        url = f"https://gravatar.com/{email_hash}.json"
        start = time.monotonic()
        try:
            resp = await self.client.get(url)
            duration_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code == 404:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="gravatar hash",
                    match_status=MatchStatus.unverified,
                    confidence=0,
                    note="No public Gravatar profile found for this email address.",
                    duration_ms=duration_ms,
                )
            if resp.status_code != 200:
                return self._build_result(
                    source=self.metadata.name,
                    source_url=url,
                    discovery_method="gravatar hash",
                    error=f"Gravatar returned HTTP {resp.status_code}",
                    duration_ms=duration_ms,
                )

            data = resp.json()
            entry = (data.get("entry") or [{}])[0]
            username = entry.get("preferredUsername") or value.split("@")[0]
            profile_url = entry.get("profileUrl") or f"https://gravatar.com/{email_hash}"
            display_name = entry.get("displayName")
            about_me = entry.get("aboutMe")

            confidence = 88
            note_parts = ["Public Gravatar profile resolves from the email hash"]
            if display_name:
                note_parts.append(f"display name: {display_name}")
            if about_me:
                note_parts.append(f"bio: {about_me[:80]}…")

            return self._build_result(
                username=username,
                profile_url=profile_url,
                source=self.metadata.name,
                source_url=url,
                discovery_method="gravatar profile lookup by email hash",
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
                discovery_method="gravatar hash",
                error=f"Gravatar lookup failed: {exc}",
                duration_ms=duration_ms,
            )
