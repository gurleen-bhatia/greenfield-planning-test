"""Fixtures. Database tests run on SQLite, and also on PostgreSQL when TEST_POSTGRES_URL is set."""

import os
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import Settings, load_settings
from app.database import build_engine
from app.encryption import configure_encryption
from tests.helpers import migrate


@pytest.fixture(params=["sqlite", "postgresql"])
def database_url(request: pytest.FixtureRequest, tmp_path: Path) -> str:
    """The URL of an empty database."""
    if request.param == "sqlite":
        return f"sqlite:///{(tmp_path / 'avo.db').as_posix()}"
    url = os.environ.get("TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not set")
    _empty_postgres(url)
    return url


def _empty_postgres(url: str) -> None:
    if not (make_url(url).database or "").endswith("_test"):
        pytest.fail("TEST_POSTGRES_URL must name a database ending in _test: its data is deleted")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    engine.dispose()


@pytest.fixture
def environ(database_url: str) -> dict[str, str]:
    """A complete configuration, with new keys for each test."""
    return {
        "DATABASE_URL": database_url,
        "FIELD_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "FIELD_LOOKUP_KEY": secrets.token_hex(32),
        "APP_ENV": "test",
        "BUILD_SHA": "abc123",
    }


@pytest.fixture
def settings(environ: dict[str, str]) -> Settings:
    loaded = load_settings(environ)
    configure_encryption(loaded)
    return loaded


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """An engine on a migrated database."""
    built = build_engine(settings)
    migrate(built)
    yield built
    built.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as opened:
        yield opened
