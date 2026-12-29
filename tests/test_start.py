"""The start of the application: refused without its configuration (AC-5), and its order."""

import os
import subprocess
from pathlib import Path

import pytest

from app.config import REQUIRED
from tests.helpers import ROOT
from tests.processes import clean_environment, run_module

START = [
    "python -m app check-config",
    "alembic upgrade head",
    "python -m app seed",
    "python -m app serve",
]


@pytest.mark.parametrize("name", REQUIRED)
@pytest.mark.parametrize("blank", [None, "  "])
def test_the_start_command_refuses_and_logs_only_the_missing_name(
    environ: dict[str, str],
    name: str,
    blank: str | None,
) -> None:
    del environ[name]
    others = [other for other in REQUIRED if other != name]
    if blank is not None:
        environ[name] = blank

    result = run_module(["app"], environ)

    output = result.stdout + result.stderr
    assert result.returncode == 1
    assert f"missing required configuration: {name}" in output
    assert not [other for other in others if other in output]
    assert not [other for other in others if environ[other] in output]


def run_entrypoint(folder: Path, fails: str = "") -> tuple[int, list[str]]:
    """Run the entrypoint with stand-ins that record each command. The one in `fails` fails."""
    for name in ("python", "alembic"):
        command = folder / name
        command.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "$CALLS"\n[ "{name} $*" != "$FAILS" ]\n',
            encoding="utf-8",
        )
        command.chmod(0o755)
    calls = folder / "calls.txt"
    environment = clean_environment()
    environment["PATH"] = f"{folder}{os.pathsep}{environment['PATH']}"
    result = subprocess.run(
        ["sh", "scripts/docker-entrypoint.sh"],
        cwd=ROOT,
        env={**environment, "CALLS": str(calls), "FAILS": fails},
        timeout=60,
        check=False,
    )
    return result.returncode, calls.read_text(encoding="utf-8").splitlines()


@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell")
def test_the_image_checks_migrates_and_seeds_before_it_serves(tmp_path: Path) -> None:
    assert run_entrypoint(tmp_path) == (0, START)


@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell")
@pytest.mark.parametrize("position", [0, 1, 2])
def test_the_image_does_not_serve_after_a_failure(tmp_path: Path, position: int) -> None:
    status, calls = run_entrypoint(tmp_path, fails=START[position])

    assert status != 0
    assert calls == START[: position + 1]
