"""Settings read from the environment. Nothing else in the app reads it directly."""

import base64
import binascii
import re
from typing import Annotated, Literal, Self
from urllib.parse import unquote

from pydantic import (
    BeforeValidator,
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _parts(value: str) -> list[str]:
    return [part for raw in value.split(",") if (part := raw.strip())]


def _split(value: object) -> object:
    return _parts(value) if isinstance(value, str) else value


def _lower(value: object) -> object:
    return value.lower() if isinstance(value, str) else value


# An exact origin: no wildcard, path or trailing slash, because browsers compare it literally.
Origin = Annotated[str, StringConstraints(pattern=re.compile(r"^https?://[^/\s*]+$"))]
# At least three labels, so a whole shared host such as .vercel.app cannot be allowed.
OriginSuffix = Annotated[
    str, StringConstraints(pattern=re.compile(r"^[.-][a-z0-9-]+(\.[a-z0-9-]+){2,}$"))
]
CommaTuple = (NoDecode, BeforeValidator(_split), Field(min_length=1))
LogLevel = Literal["debug", "info", "warning", "error", "critical"]


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_ignore_empty=True, extra="ignore", frozen=True, hide_input_in_errors=True
    )


class DatabaseSettings(EnvSettings):
    """The limited login, which row-level security applies to."""

    database_url: SecretStr


class MigrationSettings(EnvSettings):
    """The table owner's login, for migrations and the seed.

    Kept out of `Settings`, so the API never holds a login that skips row-level security.
    """

    migration_database_url: SecretStr


class Settings(DatabaseSettings):
    """Everything the API needs."""

    # No default: a deployment that forgot it would otherwise count as local.
    twiggy_env: Literal["local", "preview", "production"]
    redis_url: SecretStr
    session_secret: SecretStr
    twiggy_field_key: SecretStr
    eval_service_secret: SecretStr
    # Without it, every visitor behind the proxy would share one rate limit.
    proxy_secret: SecretStr | None = None
    allowed_origins: Annotated[tuple[Origin, ...], *CommaTuple]
    preview_origin_suffix: OriginSuffix | None = None

    gemini_api_key: SecretStr
    groq_api_key: SecretStr
    openrouter_api_key: SecretStr | None = None
    llm_primary: str = "gemini-3.5-flash-lite"
    llm_fallback: str = "openai/gpt-oss-120b"
    llm_critic: str = "gemini-3.5-flash-lite"
    llm_tertiary: str | None = None
    # For the eval runner only. Always this model and no failover, so that evals cannot use up
    # Groq's small daily limit.
    llm_eval_pinned: Annotated[str, Field(pattern=r"^gemini-")] | None = None
    llm_rate_limit_gemini_rpm: int = Field(default=12, ge=1)
    llm_rate_limit_groq_rpm: int = Field(default=8, ge=1)
    llm_daily_cap_gemini: int = Field(default=1500, ge=1)
    llm_daily_cap_groq: int = Field(default=90, ge=1)
    llm_daily_warn_ratio: float = Field(default=0.8, gt=0, le=1)
    llm_paid: bool = False
    # Memories hold vectors of this model. With another one, they all have to be made again.
    llm_embedding: str = "gemini-embedding-2"
    llm_daily_cap_embedding: int = Field(default=1000, ge=1)

    # How long a simulated order stays in each status.
    order_step_seconds: float = Field(default=30, gt=0, le=3600)

    voice_enabled: bool = True
    voice_stt_fallback: bool = True
    voice_stt_model: str = "whisper-large-v3-turbo"
    voice_daily_cap_stt: int = Field(default=1000, ge=1)
    voice_confirm_phrases: Annotated[tuple[str, ...], *CommaTuple] = (
        "confirm",
        "yes",
        "place order",
        "haan",
        "order kar",
    )
    groups_enabled: bool = True
    group_max_participants: int = Field(default=10, ge=2, le=10)
    group_share_ttl_minutes: int = Field(default=90, ge=1)

    otel_exporter_otlp_endpoint: Annotated[str, Field(pattern=r"^https?://\S+$")] | None = None
    otel_exporter_otlp_headers: SecretStr | None = None
    log_level: Annotated[LogLevel, BeforeValidator(_lower)] = "info"

    def otlp_headers(self) -> dict[str, str]:
        """Split `name=value,name=value`, where values may be percent-encoded."""
        raw = self.otel_exporter_otlp_headers
        pairs = [part.partition("=") for part in _parts(raw.get_secret_value())] if raw else []
        return {name.strip().lower(): unquote(value).strip() for name, _, value in pairs}

    @model_validator(mode="after")
    def _check_otlp_headers(self) -> Self:
        if not all(name and value for name, value in self.otlp_headers().items()):
            raise ValueError("OTEL_EXPORTER_OTLP_HEADERS must look like name=value,name=value")
        return self

    @model_validator(mode="after")
    def _check_preview_suffix(self) -> Self:
        # Anyone can register a name with this ending on a shared host, so never in production.
        if self.preview_origin_suffix and self.twiggy_env != "preview":
            raise ValueError("PREVIEW_ORIGIN_SUFFIX is only allowed with TWIGGY_ENV=preview")
        return self

    @model_validator(mode="after")
    def _check_secret_lengths(self) -> Self:
        if self.twiggy_env == "local":
            return self
        problems = []
        for name, size in (("session_secret", 64), ("twiggy_field_key", 32)):
            try:
                found = len(base64.b64decode(getattr(self, name).get_secret_value(), validate=True))
            except (binascii.Error, ValueError):
                found = -1
            if found != size:
                problems.append(f"{name.upper()} must be {size} bytes in base64")
        if len(self.eval_service_secret.get_secret_value()) < 32:
            problems.append("EVAL_SERVICE_SECRET must be at least 32 characters")
        if self.proxy_secret is None or len(self.proxy_secret.get_secret_value()) < 32:
            problems.append("PROXY_SECRET must be at least 32 characters")
        if problems:
            raise ValueError("; ".join(problems))
        return self


def database_url() -> str:
    """Return DATABASE_URL, or fail with a message that says what is missing."""
    try:
        return DatabaseSettings().database_url.get_secret_value()
    except ValidationError as exc:
        raise RuntimeError("DATABASE_URL is not set") from exc


def migration_database_url() -> str:
    """Return MIGRATION_DATABASE_URL. Never falls back to the limited login."""
    try:
        return MigrationSettings().migration_database_url.get_secret_value()
    except ValidationError as exc:
        raise RuntimeError("MIGRATION_DATABASE_URL is not set") from exc
