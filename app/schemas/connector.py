"""Connector Pydantic schemas."""


from pydantic import BaseModel, ConfigDict


class ConnectorOut(BaseModel):
    id: str
    name: str
    platform: str
    category: str
    description: str
    status: str
    enabled: bool
    latencyMs: int | None = None
    rateLimit: str | None = None
    auth: str = "public"
    docsUrl: str | None = None

    model_config = ConfigDict(from_attributes=True)
