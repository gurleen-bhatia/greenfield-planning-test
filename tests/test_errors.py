"""The answer to a failure that nothing in the application expects."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.access import SESSION_COOKIE
from app.config import load_settings
from app.main import create_app
from tests.world import World, open_session


def get(api: FastAPI, path: str, token: str, *, raises: bool) -> Response:
    """Send a request. With `raises`, the exception that reaches the server is raised here."""
    client = TestClient(api, raise_server_exceptions=raises)
    client.cookies.set(SESSION_COOKIE, token)
    response: Response = client.get(path)
    return response


def assert_shows_no_detail(response: Response) -> None:
    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "Something went wrong. Try again later.",
    }
    assert response.headers["cache-control"] == "no-store"
    assert "internal detail" not in str(response.headers)


def test_a_failure_in_a_route_shows_no_detail_and_reaches_the_server_log(
    api: FastAPI,
    session: Session,
    world: World,
) -> None:
    @api.get("/api/broken")
    def broken() -> None:
        raise RuntimeError("internal detail")

    token = open_session(session, world.csr_id)

    assert_shows_no_detail(get(api, "/api/broken", token, raises=False))

    # The server logs what the application raises.
    with pytest.raises(RuntimeError, match="internal detail"):
        get(api, "/api/broken", token, raises=True)


def test_a_failure_in_the_identity_check_shows_no_detail_and_reaches_the_server_log(
    environ: dict[str, str],
    tmp_path: Path,
) -> None:
    """The database cannot be opened, so nobody can be identified."""
    environ["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'no-such-folder' / 'avo.db').as_posix()}"
    api = create_app(load_settings(environ))

    assert_shows_no_detail(get(api, "/api/auth/me", "token", raises=False))

    with pytest.raises(OperationalError):
        get(api, "/api/auth/me", "token", raises=True)
