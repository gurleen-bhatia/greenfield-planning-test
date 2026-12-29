from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, load_settings
from app.main import create_app


def test_health_reports_the_database_and_the_build(settings: Settings) -> None:
    response = TestClient(create_app(settings)).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up", "version": "abc123"}
    assert response.headers["cache-control"] == "no-store"


def test_health_reports_a_database_that_does_not_answer_without_details(
    environ: dict[str, str],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    environ["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'no-such-folder' / 'avo.db').as_posix()}"

    response = TestClient(create_app(load_settings(environ))).get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "down", "version": "abc123"}
    assert "the database does not answer" in caplog.text
    assert "no-such-folder" not in caplog.text
