"""Pytest configuration — async mode and isolated SQLite test DB."""

import asyncio
import os
import tempfile

import pytest

# Use an isolated file-based SQLite DB for tests so all sessions share one DB.
TEST_DB_PATH = os.path.join(tempfile.gettempdir(), "footprintx_test.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"



@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True, scope="session")
async def setup_db():
    """Create all tables once per test session."""
    from app.core.database import init_db

    # Remove stale test DB
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
    await init_db()
    yield
    # Cleanup
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)


@pytest.fixture(autouse=True)
async def setup_connector_manager():
    """Initialize the connector manager before each test."""
    import app.main as main_module
    from app.services.connector_manager import ConnectorManager

    main_module.connector_manager = ConnectorManager()
    yield
    if main_module.connector_manager is not None:
        await main_module.connector_manager.close()
        main_module.connector_manager = None


@pytest.fixture
def mock_connector_run():
    """Mock ConnectorManager.run to return synthetic results without HTTP calls."""
    from app.connectors.base import (
        DiscoveryStatus,
        IdentifierType,
        SourceVerificationStatus,
    )
    from app.services.connector_manager import (
        AggregatedResult,
        ConnectorManager,
        ConnectorResult,
    )

    async def _fake_run(
        self,
        identifier_type: IdentifierType,
        value: str,
        depth: str = "standard",
        enabled_only: bool = True,
        selected_connectors: list[str] | None = None,
    ) -> AggregatedResult:
        return AggregatedResult(
            results=[
                ConnectorResult(
                    platform="github",
                    username=value,
                    profile_url=f"https://github.com/{value}",
                    source="GitHub REST API",
                    source_url=f"https://api.github.com/users/{value}",
                    discovery_method="github rest api /users/{username}",
                    discovery_status=DiscoveryStatus.found,
                    source_verification_status=SourceVerificationStatus.verified,
                    identity_confidence="high",
                    confidence=90,
                    verification_status="verified",
                    note="Mock public GitHub profile",
                )
            ],
            connectors_queried=1,
            connectors_failed=0,
            total_duration_ms=500,
        )


    original = ConnectorManager.run
    ConnectorManager.run = _fake_run
    yield
    ConnectorManager.run = original
