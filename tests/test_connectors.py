"""Tests for connector behavior — success, failure, independence."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.connectors.base import (
    DiscoveryStatus,
    IdentifierType,
    SourceVerificationStatus,
)


class _MockHttpClient:
    """A minimal async HTTP client mock for connector tests."""

    def __init__(self, response):
        self._response = response

    async def get(self, *args, **kwargs):
        return self._response

    async def aclose(self):
        pass


def _make_github_connector_with_mock(response):
    """Build a GitHubConnector whose httpx client returns the given response."""
    from app.connectors.github import GitHubConnector

    connector = GitHubConnector()
    connector._client = _MockHttpClient(response)
    return connector


@pytest.mark.asyncio
async def test_github_connector_success():
    """GitHub connector returns a verified result for an existing user."""

    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={
        "login": "octocat",
        "html_url": "https://github.com/octocat",
        "created_at": "2011-01-25T18:44:36Z",
        "public_repos": 8,
        "name": "The Octocat",
    })

    connector = _make_github_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "octocat")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.found
    assert result.source_verification_status == SourceVerificationStatus.verified
    assert result.username == "octocat"
    assert result.profile_url == "https://github.com/octocat"
    assert result.confidence > 0


@pytest.mark.asyncio
async def test_github_connector_not_found():
    """GitHub connector returns unverified with confidence 0 for 404."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 404

    connector = _make_github_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "no_such_user_xyz123")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.not_found
    assert result.confidence == 0


@pytest.mark.asyncio
async def test_github_connector_wrong_identifier_type():
    """GitHub connector rejects non-username identifiers."""
    from app.connectors.github import GitHubConnector

    connector = GitHubConnector()
    result = await connector.search(IdentifierType.email, "user@example.org")
    await connector.close()
    assert result.error is not None
    assert result.discovery_status == DiscoveryStatus.error


@pytest.mark.asyncio
async def test_connector_independence_on_failure():
    """A failing connector must not prevent other connectors from running."""
    from app.services.connector_manager import ConnectorManager

    cm = ConnectorManager()
    cm._ensure_initialized()
    # Force all connectors to fail by patching search to raise
    for conn in cm._connectors.values():
        async def _boom(*args, **kwargs):
            raise RuntimeError("simulated failure")
        conn.search = _boom

    agg = await cm.run(IdentifierType.username, "anyuser", depth="quick")
    await cm.close()

    # Every connector was attempted; all failed due to the forced exception
    assert agg.connectors_queried > 0
    assert agg.connectors_failed == agg.connectors_queried
    # No results with actual data — every result carries an error
    assert all(r.error is not None for r in agg.results)


@pytest.mark.asyncio
async def test_connector_mixed_success_and_failure():
    """Mixed connector results: successful connectors' results are preserved
    while failed connectors are recorded accurately."""
    from app.services.connector_manager import ConnectorManager

    cm = ConnectorManager()
    cm._ensure_initialized()

    # Force some connectors to fail while others succeed
    for conn in cm._connectors.values():
        if conn.metadata.platform in ("github", "bluesky"):
            # These will succeed normally
            continue
        async def _boom(*args, **kwargs):
            raise RuntimeError("simulated failure")
        conn.search = _boom

    agg = await cm.run(IdentifierType.username, "octocat", depth="quick")
    await cm.close()

    # All connectors were attempted
    assert agg.connectors_queried > 0
    # Some failed, some succeeded
    assert agg.connectors_failed > 0
    assert agg.connectors_failed < agg.connectors_queried
    # At least one successful result was preserved
    successful_results = [r for r in agg.results if r.error is None]
    assert len(successful_results) > 0
    # All failed results carry an error
    failed_results = [r for r in agg.results if r.error is not None]
    assert len(failed_results) > 0
    # Failed count matches: queried minus successful
    assert agg.connectors_failed == agg.connectors_queried - len(successful_results)


@pytest.mark.asyncio
async def test_live_github_connector_integration():
    """Live integration test against GitHub's public API.

    This test is opt-in: set RUN_LIVE_TESTS=1 to run it. It is skipped by
    default in CI to avoid depending on external services.
    """
    import os
    if os.environ.get("RUN_LIVE_TESTS") != "1":
        pytest.skip("Live integration tests disabled. Set RUN_LIVE_TESTS=1 to enable.")

    from app.connectors.github import GitHubConnector

    connector = GitHubConnector()
    result = await connector.search(IdentifierType.username, "octocat")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.found
    assert result.source_verification_status == SourceVerificationStatus.verified
    assert result.username == "octocat"
    assert result.profile_url == "https://github.com/octocat"
    assert result.confidence > 0


def _make_hn_connector_with_mock(response):
    """Build a HackerNewsConnector whose httpx client returns the given response."""
    from app.connectors.hackernews import HackerNewsConnector

    connector = HackerNewsConnector()
    connector._client = _MockHttpClient(response)
    return connector


@pytest.mark.asyncio
async def test_hackernews_connector_success():
    """Hacker News connector returns found for valid user (200 with user data)."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={
        "username": "octocat",
        "karma": 7,
        "created_at": "2009-06-04T03:23:38Z",
    })

    connector = _make_hn_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "octocat")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.found
    assert result.source_verification_status == SourceVerificationStatus.verified
    assert result.username == "octocat"
    assert result.profile_url == "https://news.ycombinator.com/user?id=octocat"
    assert result.confidence > 0


@pytest.mark.asyncio
async def test_hackernews_connector_server_error():
    """Hacker News connector returns error for HTTP 500 (not not_found)."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 500

    connector = _make_hn_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "nonexistent")
    await connector.close()

    assert result.error is not None
    assert result.discovery_status == DiscoveryStatus.error
    assert result.error_category is not None
    assert "server" in result.error_category.value


@pytest.mark.asyncio
async def test_hackernews_connector_not_found():
    """Hacker News connector returns not_found for HTTP 404."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 404

    connector = _make_hn_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "nonexistent")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.not_found
    assert result.confidence == 0


@pytest.mark.asyncio
async def test_hackernews_connector_invalid_response():
    """Hacker News connector returns error for 200 with missing username."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={"username": None})

    connector = _make_hn_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "octocat")
    await connector.close()

    assert result.error is not None
    assert result.discovery_status == DiscoveryStatus.error


@pytest.mark.asyncio
async def test_hackernews_connector_wrong_identifier_type():
    """Hacker News connector rejects non-username identifiers."""
    from app.connectors.hackernews import HackerNewsConnector

    connector = HackerNewsConnector()
    result = await connector.search(IdentifierType.email, "user@example.org")
    await connector.close()
    assert result.error is not None
    assert result.discovery_status == DiscoveryStatus.error


@pytest.mark.asyncio
async def test_mastodon_metadata_status_operational():
    """Mastodon connector metadata status is operational (not degraded)."""
    from app.connectors.mastodon import MastodonConnector

    connector = MastodonConnector()
    assert connector.metadata.status == "operational"
    await connector.close()


@pytest.mark.asyncio
async def test_error_category_classification():
    """BaseConnector._classify_http_error maps status codes correctly."""
    from app.connectors.base import BaseConnector, ErrorCategory

    assert BaseConnector._classify_http_error(401) == ErrorCategory.auth_required
    assert BaseConnector._classify_http_error(403) == ErrorCategory.auth_forbidden
    assert BaseConnector._classify_http_error(429) == ErrorCategory.rate_limited
    assert BaseConnector._classify_http_error(500) == ErrorCategory.server_error
    assert BaseConnector._classify_http_error(400) == ErrorCategory.invalid_response
    assert BaseConnector._classify_http_error(404) == ErrorCategory.invalid_response


def _make_gravatar_connector_with_mock(response):
    """Build a GravatarConnector whose httpx client returns the given response."""
    from app.connectors.gravatar import GravatarConnector

    connector = GravatarConnector()
    connector._client = _MockHttpClient(response)
    return connector


@pytest.mark.asyncio
async def test_gravatar_connector_empty_entry():
    """Gravatar connector returns not_found when entry array is empty."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={"entry": []})

    connector = _make_gravatar_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.email, "test@example.org")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.not_found
    assert result.confidence == 0


@pytest.mark.asyncio
async def test_gravatar_connector_valid_entry():
    """Gravatar connector returns found when entry array has profile data."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={
        "entry": [{
            "preferredUsername": "testuser",
            "profileUrl": "https://gravatar.com/testuser",
            "displayName": "Test User",
        }]
    })

    connector = _make_gravatar_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.email, "test@example.org")
    await connector.close()

    assert result.error is None, result.error
    assert result.discovery_status == DiscoveryStatus.found
    assert result.source_verification_status == SourceVerificationStatus.verified
    assert result.username == "testuser"


def _make_bluesky_connector_with_mock(response):
    """Build a BlueskyConnector whose httpx client returns the given response."""
    from app.connectors.bluesky import BlueskyConnector

    connector = BlueskyConnector()
    connector._client = _MockHttpClient(response)
    return connector


@pytest.mark.asyncio
async def test_bluesky_connector_handle_mismatch():
    """Bluesky connector returns error when returned handle doesn't match request."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = MagicMock(return_value={
        "handle": "differentuser.bsky.social",
        "did": "did:plc:abc123",
    })

    connector = _make_bluesky_connector_with_mock(mock_resp)
    result = await connector.search(IdentifierType.username, "octocat")
    await connector.close()

    assert result.error is not None
    assert result.discovery_status == DiscoveryStatus.error
    assert result.error_category is not None
    assert result.error_category.value == "invalid_response"


@pytest.mark.asyncio
async def test_npm_metadata_status_degraded():
    """npm connector metadata status is degraded (endpoint unreliable)."""
    from app.connectors.npm import NpmConnector

    connector = NpmConnector()
    assert connector.metadata.status == "degraded"
    await connector.close()
