import base64
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from twiggy.config import MigrationSettings, Settings, database_url

EXAMPLE = Path(__file__).parents[3] / ".env.example"
REQUIRED = {
    "DATABASE_URL": "postgresql://u:db-password@localhost/twiggy",
    "TWIGGY_ENV": "production",
    "REDIS_URL": "redis://localhost:6379/0",
    "SESSION_SECRET": base64.b64encode(b"s" * 64).decode(),
    "TWIGGY_FIELD_KEY": base64.b64encode(b"k" * 32).decode(),
    "EVAL_SERVICE_SECRET": "e" * 32,
    "PROXY_SECRET": "p" * 32,
    "ALLOWED_ORIGINS": "https://a.example, https://b.example",
    "GEMINI_API_KEY": "gemini",
    "GROQ_API_KEY": "groq",
}


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    known = {name.upper() for name in Settings.model_fields}
    for name in [n for n in os.environ if n.upper() in known]:
        monkeypatch.delenv(name)
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)


def test_reads_the_environment_and_applies_defaults() -> None:
    settings = Settings()
    assert settings.allowed_origins == ("https://a.example", "https://b.example")
    assert settings.voice_confirm_phrases == ("confirm", "yes", "place order", "haan", "order kar")
    assert settings.llm_paid is False
    assert (settings.llm_daily_cap_gemini, settings.llm_daily_cap_groq) == (1500, 90)
    assert (settings.llm_rate_limit_gemini_rpm, settings.llm_rate_limit_groq_rpm) == (12, 8)
    assert settings.llm_eval_pinned is None
    assert settings.llm_primary == settings.llm_critic == "gemini-3.5-flash-lite"
    assert settings.log_level == "info"


@pytest.mark.parametrize("name", [n for n in REQUIRED if n != "PROXY_SECRET"])
@pytest.mark.parametrize("blank", [True, False])
def test_missing_or_blank_required_variable_is_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, blank: bool
) -> None:
    if blank:
        monkeypatch.setenv(name, "")
    else:
        monkeypatch.delenv(name)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings()


@pytest.mark.parametrize(
    "name", ["SESSION_SECRET", "TWIGGY_FIELD_KEY", "EVAL_SERVICE_SECRET", "PROXY_SECRET"]
)
@pytest.mark.parametrize("stage", ["preview", "production"])
def test_short_secret_is_rejected_when_deployed(
    monkeypatch: pytest.MonkeyPatch, stage: str, name: str
) -> None:
    monkeypatch.setenv("TWIGGY_ENV", stage)
    monkeypatch.setenv(name, "dG9vLXNob3J0")
    with pytest.raises(ValidationError, match=name) as caught:
        Settings()
    assert "dG9vLXNob3J0" not in str(caught.value)


def test_proxy_secret_is_optional_only_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROXY_SECRET")
    with pytest.raises(ValidationError, match="PROXY_SECRET"):
        Settings()
    monkeypatch.setenv("TWIGGY_ENV", "local")
    assert Settings().proxy_secret is None


def test_local_skips_only_the_length_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWIGGY_ENV", "local")
    monkeypatch.setenv("SESSION_SECRET", "short")
    Settings()
    monkeypatch.setenv("GROUP_MAX_PARTICIPANTS", "11")
    with pytest.raises(ValidationError, match="group_max_participants"):
        Settings()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TWIGGY_ENV", "prod"),
        ("ALLOWED_ORIGINS", "*"),
        ("ALLOWED_ORIGINS", "https://a.example/"),
        ("ALLOWED_ORIGINS", ","),
        ("VOICE_CONFIRM_PHRASES", " , "),
        ("LLM_DAILY_WARN_RATIO", "80"),
        # Evals must never use up Groq's daily limit.
        ("LLM_EVAL_PINNED", "openai/gpt-oss-120b"),
        ("LOG_LEVEL", "loud"),
        ("OTEL_EXPORTER_OTLP_ENDPOINT", "api.honeycomb.io"),
    ],
)
def test_bad_value_is_rejected(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings()


@pytest.mark.parametrize("stage", ["local", "production"])
def test_preview_suffix_is_refused_outside_preview(
    monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    monkeypatch.setenv("PREVIEW_ORIGIN_SUFFIX", "-myteam.vercel.app")
    monkeypatch.setenv("TWIGGY_ENV", "preview")
    assert Settings().preview_origin_suffix == "-myteam.vercel.app"
    monkeypatch.setenv("TWIGGY_ENV", stage)
    with pytest.raises(ValidationError, match="PREVIEW_ORIGIN_SUFFIX"):
        Settings()


@pytest.mark.parametrize(
    "suffix", [".vercel.app", "vercel.app", "-myteam", "*.vercel.app", "-a.vercel.app/x", ".app"]
)
def test_loose_preview_suffix_is_refused(monkeypatch: pytest.MonkeyPatch, suffix: str) -> None:
    monkeypatch.setenv("TWIGGY_ENV", "preview")
    monkeypatch.setenv("PREVIEW_ORIGIN_SUFFIX", suffix)
    with pytest.raises(ValidationError, match="preview_origin_suffix"):
        Settings()


def test_secrets_are_hidden_when_printed() -> None:
    shown = repr(Settings())
    for name in ("SESSION_SECRET", "TWIGGY_FIELD_KEY", "EVAL_SERVICE_SECRET", "PROXY_SECRET"):
        assert REQUIRED[name] not in shown
    assert "db-password" not in shown


def test_example_file_parses_and_lists_every_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED:
        monkeypatch.delenv(name)
    settings = Settings(_env_file=EXAMPLE)
    assert settings.twiggy_env == "local"
    assert settings.openrouter_api_key is None
    lines = EXAMPLE.read_text("utf-8").splitlines()
    names = {line.split("=")[0] for line in lines if "=" in line and not line.startswith("#")}
    backend = {name for name in names if not name.startswith("NEXT_PUBLIC_")}
    known = Settings.model_fields.keys() | MigrationSettings.model_fields.keys()
    assert backend == {name.upper() for name in known}


def test_the_api_settings_do_not_hold_the_owner_login() -> None:
    assert "migration_database_url" not in Settings.model_fields


def test_database_url_needs_no_other_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED.keys() - {"DATABASE_URL"}:
        monkeypatch.delenv(name)
    assert database_url() == REQUIRED["DATABASE_URL"]


def test_exporter_headers_are_split(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().otlp_headers() == {}
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "X-Honeycomb-Team=a%20b=, other=1")
    assert Settings().otlp_headers() == {"x-honeycomb-team": "a b=", "other": "1"}


@pytest.mark.parametrize("value", ["just-the-api-key", "=just-the-api-key", "team="])
def test_malformed_exporter_headers_are_rejected_unseen(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", value)
    with pytest.raises(ValidationError, match="OTEL_EXPORTER_OTLP_HEADERS") as caught:
        Settings()
    assert "just-the-api-key" not in str(caught.value)
