"""Responses of the liveness and readiness checks."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from seeband_core import __version__ as CORE_VERSION


class HealthResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"status": "ok", "version": "1.0.0", "core_version": CORE_VERSION}]
        }
    )

    status: Literal["ok"]
    version: str
    commit: str | None = Field(
        default=None,
        description=(
            "The commit the API was built from, with -dirty for uncommitted changes, or null if "
            "unknown. For provenance."
        ),
    )
    core_version: str = Field(
        default=CORE_VERSION, description="Core software version for provenance, not certification."
    )


class ReadyResponse(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"status": "ready"}]})

    status: Literal["ready"]
