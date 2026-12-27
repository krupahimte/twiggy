import pytest

from twiggy.config import database_url, migration_database_url
from twiggy.db.session import async_url
from twiggy.domain.ids import uuid7


def test_hosted_url_is_translated_for_asyncpg() -> None:
    url = async_url("postgresql://u:p@host/db?sslmode=require&channel_binding=require")
    assert (
        url.render_as_string(hide_password=False) == "postgresql+asyncpg://u:p@host/db?ssl=require"
    )


def test_missing_database_url_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        database_url()


def test_migrations_never_fall_back_to_the_app_login(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@localhost/twiggy")
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="MIGRATION_DATABASE_URL is not set"):
        migration_database_url()


def test_uuid7_has_the_right_version_and_carries_the_time() -> None:
    first, second = uuid7(), uuid7()
    assert first.version == 7
    assert first.variant == "specified in RFC 4122"
    assert first.int >> 80 <= second.int >> 80
