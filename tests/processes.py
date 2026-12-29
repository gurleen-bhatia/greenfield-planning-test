"""Runs the commands of the project as separate processes, as the pipeline and the image do."""

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from app.config import Settings
from tests.helpers import ROOT


def clean_environment() -> dict[str, str]:
    """This process's environment, without settings of the application, coverage and pytest."""
    settings = {field.upper() for field in Settings.model_fields}
    return {
        name: value
        for name, value in os.environ.items()
        if name not in settings and not name.startswith(("COVERAGE_", "PYTEST_"))
    }


def run_module(
    arguments: Sequence[str],
    environ: Mapping[str, str],
    folder: Path = ROOT,
) -> subprocess.CompletedProcess[str]:
    """Run `python -m` with the arguments and only the given settings."""
    return subprocess.run(
        [sys.executable, "-m", *arguments],
        cwd=folder,
        env={**clean_environment(), **environ},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
