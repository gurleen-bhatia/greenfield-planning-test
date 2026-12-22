"""The pins of pyproject.toml and of the requirements files must not drift apart."""

import tomllib

from tests.helpers import ROOT


def pins(file_name: str) -> list[str]:
    lines = (ROOT / file_name).read_text(encoding="utf-8").splitlines()
    return sorted(line for line in lines if line and not line.startswith("-r "))


def test_the_pins_are_the_same_in_both_places() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert sorted(project["dependencies"]) == pins("requirements.txt")
    assert sorted(project["optional-dependencies"]["dev"]) == pins("requirements-dev.txt")
    assert all("==" in pin for pin in pins("requirements.txt") + pins("requirements-dev.txt"))
