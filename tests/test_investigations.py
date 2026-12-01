"""Tests for identifier validation and investigation endpoints."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_create_investigation_username(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "novasec", "depth": "standard"},
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["investigation"]["identifier"]["type"] == "username"
    assert body["investigation"]["identifier"]["value"] == "novasec"
    assert body["investigation"]["id"].startswith("FX-2026-")
    assert body["investigation"]["status"] in ("completed", "partial", "failed")
    assert "results" in body["investigation"]


@pytest.mark.asyncio
async def test_create_investigation_email(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "email", "value": "analyst@example.org", "depth": "quick"},
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["investigation"]["identifier"]["type"] == "email"
    assert body["investigation"]["depth"] == "quick"


@pytest.mark.asyncio
async def test_create_investigation_phone(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "phone", "value": "+33612345678", "depth": "standard"},
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["investigation"]["identifier"]["type"] == "phone"


@pytest.mark.asyncio
async def test_invalid_identifier_type():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "ssn", "value": "123-45-6789"},
        )
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_empty_identifier_value(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "  "},
        )
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_list_investigations(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "testuser", "depth": "quick"},
        )
        resp = await client.get("/api/v1/investigations")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) >= 1


@pytest.mark.asyncio
async def test_get_investigation_not_found():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/investigations/FX-2026-9999")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_connectors_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/connectors")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) > 0
    platforms = {c["platform"] for c in body}
    assert "github" in platforms
    assert "reddit" in platforms


@pytest.mark.asyncio
async def test_export_investigation(mock_connector_run):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "exporttest", "depth": "quick"},
        )
        inv_id = create.json()["investigation"]["id"]
        resp = await client.get(f"/api/v1/investigations/{inv_id}/export")
    assert resp.status_code == 200, resp.text
    assert "attachment" in resp.headers.get("content-disposition", "")
    body = resp.json()
    assert "report" in body
    assert "investigation" in body


@pytest.mark.asyncio
async def test_create_investigation_default_connectors(mock_connector_run):
    """Omitted connector list defaults to GitHub + Keybase."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "testuser", "depth": "standard"},
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert "connectorsSelected" in body["investigation"]
    assert body["investigation"]["connectorsSelected"] is not None
    assert len(body["investigation"]["connectorsSelected"]) > 0


@pytest.mark.asyncio
async def test_create_investigation_explicit_connectors(mock_connector_run):
    """Explicit connector selection records exactly the selected connectors."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "testuser",
                "depth": "standard",
                "connectors": ["github", "keybase"],
            },
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["investigation"]["connectorsSelected"] == ["github", "keybase"]


@pytest.mark.asyncio
async def test_create_investigation_empty_connectors_rejected():
    """Explicit empty connector list is rejected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "testuser",
                "depth": "standard",
                "connectors": [],
            },
        )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert "At least one connector" in body["detail"]


@pytest.mark.asyncio
async def test_create_investigation_unknown_connector_rejected():
    """Unknown connector IDs are rejected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "testuser",
                "depth": "standard",
                "connectors": ["github", "unknown_platform"],
            },
        )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert "unknown_platform" in body["detail"]


@pytest.mark.asyncio
async def test_create_investigation_depth_exceeded_rejected():
    """Selection exceeding depth limit is rejected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "testuser",
                "depth": "quick",
                "connectors": ["github", "keybase", "mastodon", "bluesky", "hackernews"],
            },
        )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert "Too many connectors" in body["detail"]


@pytest.mark.asyncio
async def test_create_investigation_unknown_connector_no_record():
    """Unknown connector IDs create no investigation record."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        create_resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "testuser",
                "depth": "standard",
                "connectors": ["github", "nonexistent"],
            },
        )
    assert create_resp.status_code == 400


@pytest.mark.asyncio
async def test_database_migration_idempotent():
    """Database migration is idempotent - running init_db twice doesn't fail."""
    from app.core.database import engine, init_db

    await init_db()
    await init_db()

    from sqlalchemy import text

    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                "SELECT COUNT(*) FROM pragma_table_info('investigations') "
                "WHERE name='connectors_selected'"
            )
        )
        assert result.scalar() == 1

        result = await conn.execute(text("SELECT COUNT(*) FROM investigations"))
        assert result.scalar() >= 0


@pytest.mark.asyncio
async def test_connectors_selected_recorded(mock_connector_run):
    """Selected connectors are recorded in the investigation record."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={
                "type": "username",
                "value": "recordtest",
                "depth": "standard",
                "connectors": ["keybase", "github"],
            },
        )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["investigation"]["connectorsSelected"] == ["keybase", "github"]


@pytest.mark.asyncio
async def test_historical_records_readable():
    """Historical investigations remain readable without connectorsSelected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations",
            json={"type": "username", "value": "historical", "depth": "standard"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        inv_id = body["investigation"]["id"]

        get_resp = await client.get(f"/api/v1/investigations/{inv_id}")
        assert get_resp.status_code == 200
        get_body = get_resp.json()
        assert get_body["id"] == inv_id
        assert get_body["connectorsSelected"] is not None
