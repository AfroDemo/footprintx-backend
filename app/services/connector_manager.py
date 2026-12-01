"""Connector manager — executes enabled connectors concurrently and aggregates results."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from app.connectors import CONNECTOR_CLASSES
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

# Depth -> max number of connectors to query
DEPTH_LIMITS = {
    "quick": settings.depth_quick_limit,
    "standard": settings.depth_standard_limit,
    "deep": settings.depth_deep_limit,
}

# Connector execution order (username priority first for identifiers)
CONNECTOR_ORDER = [
    "github",
    "keybase",
    "reddit",
    "bluesky",
    "hackernews",
    "npm",
    "mastodon",
]


@dataclass
class ConnectorExecution:
    metadata: ConnectorMetadata
    result: ConnectorResult | None = None
    started_at: float | None = None
    finished_at: float | None = None


@dataclass
class AggregatedResult:
    results: list[ConnectorResult] = field(default_factory=list)
    connectors_queried: int = 0
    connectors_failed: int = 0
    total_duration_ms: int = 0


class ConnectorManager:
    """Runs enabled connectors independently and aggregates their results.

    Guarantees:
      - One connector failure never aborts the others.
      - Depth limit caps how many connectors run.
      - All I/O is asynchronous with per-request timeouts.
    """

    def __init__(self) -> None:
        self._connectors: dict[str, BaseConnector] = {}
        self._initialized = False

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        for platform, cls in CONNECTOR_CLASSES.items():
            self._connectors[platform] = cls()  # type: ignore[call-arg]
        self._initialized = True

    def list_connectors(self) -> list[ConnectorMetadata]:
        self._ensure_initialized()
        return [c.metadata for c in self._connectors.values()]

    def get_enabled(self) -> list[BaseConnector]:
        self._ensure_initialized()
        return [c for c in self._connectors.values() if c.metadata.enabled]

    async def close(self) -> None:
        for connector in self._connectors.values():
            await connector.close()

    async def run(
        self,
        identifier_type: IdentifierType,
        value: str,
        depth: str = "standard",
        enabled_only: bool = True,
        selected_connectors: list[str] | None = None,
    ) -> AggregatedResult:
        """Run applicable connectors and aggregate results.

        Connectors that don't support the identifier type are skipped.
        Results are independent — a failure in one does not affect others.

        If ``selected_connectors`` is provided, only those connectors
        (filtered by identifier-type support and the depth limit) are run.
        Otherwise, all enabled matching connectors are run up to the depth
        limit.
        """
        self._ensure_initialized()
        start = time.monotonic()

        limit = DEPTH_LIMITS.get(depth, settings.depth_standard_limit)

        # Select connectors that support this identifier type, in priority order,
        # capped by the depth limit.
        candidates: list[BaseConnector] = []
        selected_set = set(selected_connectors) if selected_connectors else None
        for platform in CONNECTOR_ORDER:
            connector = self._connectors.get(platform)
            if connector is None:
                continue
            if selected_set is not None and platform not in selected_set:
                continue
            if enabled_only and not connector.metadata.enabled:
                continue
            if identifier_type not in connector.metadata.supported_identifier_types:
                continue
            candidates.append(connector)
            if len(candidates) >= limit:
                break

        # Run all selected connectors concurrently
        tasks = [
            asyncio.create_task(self._run_one(connector, identifier_type, value))
            for connector in candidates
        ]
        executions: list[ConnectorExecution] = []
        try:
            # Enforce the overall investigation deadline. When the deadline
            # expires, cancel any still-pending connector tasks but preserve
            # results that have already returned successfully.
            await asyncio.wait_for(
                self._await_all_tasks(tasks),
                timeout=settings.connector_total_timeout,
            )
        except TimeoutError:
            for task in tasks:
                if not task.done():
                    task.cancel()
            # Wait for cancelled tasks to finish cancelling
            await asyncio.gather(*tasks, return_exceptions=True)

        # Collect results from all connectors that completed (whether or not
        # the overall deadline elapsed).
        for connector, task in zip(candidates, tasks, strict=False):
            try:
                result = task.result()
            except asyncio.CancelledError:
                result = ConnectorResult(
                    platform=connector.metadata.platform,
                    source=connector.metadata.name,
                    source_url=connector.metadata.docs_url or "",
                    discovery_method=connector.metadata.name.lower().replace(" ", "_"),
                    discovery_status=DiscoveryStatus.error,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    error="Connector timed out",
                    error_category=ErrorCategory.timeout,
                )
            except Exception:  # noqa: BLE001 — connector must never abort the run
                result = ConnectorResult(
                    platform=connector.metadata.platform,
                    source=connector.metadata.name,
                    source_url=connector.metadata.docs_url or "",
                    discovery_method=connector.metadata.name.lower().replace(" ", "_"),
                    discovery_status=DiscoveryStatus.error,
                    source_verification_status=SourceVerificationStatus.unverified,
                    identity_confidence=IdentityConfidence.low,
                    confidence=0,
                    error="Connector raised an unexpected exception",
                    error_category=ErrorCategory.network_error,
                )
            executions.append(
                ConnectorExecution(
                    metadata=connector.metadata,
                    result=result,
                )
            )

        aggregated = AggregatedResult()
        for execution in executions:
            aggregated.connectors_queried += 1
            if execution.result is None:
                aggregated.connectors_failed += 1
                continue
            if execution.result.error:
                aggregated.connectors_failed += 1
            aggregated.results.append(execution.result)

        aggregated.total_duration_ms = int((time.monotonic() - start) * 1000)
        return aggregated

    async def _await_all_tasks(
        self, tasks: list[asyncio.Task[ConnectorResult | None]]
    ) -> None:
        """Wait for all connector tasks to complete."""
        await asyncio.gather(*tasks)

    async def _run_one(
        self,
        connector: BaseConnector,
        identifier_type: IdentifierType,
        value: str,
    ) -> ConnectorResult | None:
        try:
            return await connector.search(identifier_type, value)
        except Exception:  # noqa: BLE001 — connector must never abort the run
            return ConnectorResult(
                platform=connector.metadata.platform,
                source=connector.metadata.name,
                source_url=connector.metadata.docs_url or "",
                discovery_method=connector.metadata.name.lower().replace(" ", "_"),
                discovery_status=DiscoveryStatus.error,
                source_verification_status=SourceVerificationStatus.unverified,
                identity_confidence=IdentityConfidence.low,
                confidence=0,
                error="Connector raised an unexpected exception",
                error_category=ErrorCategory.network_error,
            )
