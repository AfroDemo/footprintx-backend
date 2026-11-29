"""FastAPI application — routes, CORS, and lifespan management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import get_session  # noqa: F401  (re-exported for docs)
from app.api.v1.investigations import router as v1_router
from app.core.config import get_settings
from app.core.database import engine, init_db
from app.services.connector_manager import ConnectorManager

settings = get_settings()

connector_manager: ConnectorManager | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global connector_manager
    # Startup
    await init_db()
    connector_manager = ConnectorManager()
    try:
        yield
    finally:
        # Shutdown
        if connector_manager is not None:
            await connector_manager.close()
        await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(v1_router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}
