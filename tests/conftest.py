"""Fixtures. Database tests run on SQLite, and also on PostgreSQL when TEST_POSTGRES_URL is set."""

import os
import secrets
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.access import SESSION_COOKIE
from app.config import Settings, load_settings
from app.database import build_engine
from app.encryption import configure_encryption
from app.main import create_app
from tests.helpers import migrate
from tests.world import World, add_world, open_session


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
def configured(environ: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The configuration, set in the environment of this process."""
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    return environ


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


@pytest.fixture
def api(settings: Settings, engine: Engine) -> Iterator[FastAPI]:
    """The application on a migrated database."""
    built = create_app(settings)
    yield built
    built.state.engine.dispose()


@pytest.fixture
def world(session: Session) -> World:
    """The records of two clients of one company, and those of another company."""
    return add_world(session)


@pytest.fixture
def client_of(api: FastAPI, session: Session) -> Callable[[int], TestClient]:
    """Makes an HTTP client with a session of the user, without the slow sign-in."""

    def make(user_id: int) -> TestClient:
        client = TestClient(api)
        client.cookies.set(SESSION_COOKIE, open_session(session, user_id))
        return client

    return make
