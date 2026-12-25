"""Health and status."""

from typing import Literal

from twiggy_schemas.common import Model

type ComponentState = Literal["ok", "down"]


class LlmHealth(Model):
    primary: ComponentState
    fallback: ComponentState


class HealthResponse(Model):
    """Inferred: the values other than "ok", and nesting the two language model states."""

    status: Literal["ok", "degraded"]
    version: str
    db: ComponentState
    redis: ComponentState
    llm: LlmHealth | None = None


class StatusResponse(Model):
    """What the web app needs to show a banner.

    Inferred: every field.
    """

    status: Literal["ok", "degraded"]
    message: str | None
