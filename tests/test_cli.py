import os
import subprocess
import sys
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import cli
from app.config import REQUIRED
from app.models import Client, StaticCode
from app.seed import read_static_codes
from tests.helpers import ROOT


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Records the calls that would start the web server."""
    calls: list[dict[str, Any]] = []

    def run(app: FastAPI, **options: Any) -> None:
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", run)
    return calls


@pytest.mark.parametrize("arguments", [[], ["serve"]])
def test_the_default_command_serves_the_api(
    configured: dict[str, str],
    served: list[dict[str, Any]],
    arguments: list[str],
) -> None:
    assert cli.main(arguments) == 0

    assert len(served) == 1
    assert served[0]["port"] == 8000


def test_check_config_does_not_serve(
    configured: dict[str, str],
    served: list[dict[str, Any]],
) -> None:
    assert cli.main(["check-config"]) == 0
    assert served == []


def test_an_unknown_command_is_refused(served: list[dict[str, Any]]) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["unknown"])

    assert raised.value.code == 2
    assert served == []


@pytest.mark.parametrize("name", REQUIRED)
def test_a_missing_value_stops_the_start_and_is_logged(
    configured: dict[str, str],
    served: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    name: str,
) -> None:
    monkeypatch.delenv(name)

    assert cli.main([]) == 1

    assert served == []
    assert f"refusing to start: missing required configuration: {name}" in caplog.text


def test_the_real_start_command_refuses_and_names_the_missing_value() -> None:
    environment = {key: value for key, value in os.environ.items() if key not in REQUIRED}

    result = subprocess.run(
        [sys.executable, "-m", "app"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 1
    assert all(name in result.stderr for name in REQUIRED)
    assert "Traceback" not in result.stderr


def test_the_seed_command_saves_the_seed_data(configured: dict[str, str], engine: Engine) -> None:
    assert cli.main(["seed"]) == 0
    assert cli.main(["seed"]) == 0

    with Session(engine) as session:
        codes = session.scalar(select(func.count()).select_from(StaticCode))
        assert codes == len(read_static_codes())
        assert session.scalar(select(func.count()).select_from(Client)) == 1


def test_a_seed_command_that_fails_part_way_saves_nothing(
    configured: dict[str, str],
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The database refuses a company without a name, after the dropdown values are written.
    monkeypatch.setattr("app.seed.TEST_COMPANY", None)

    with pytest.raises(IntegrityError):
        cli.main(["seed"])

    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(StaticCode)) == 0
