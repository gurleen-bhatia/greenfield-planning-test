"""The pipeline: its record and deployment (AC-1), and the gates that fail a change (AC-2).

The API gates are run on a sample project, with the commands of ci.yml and the configuration of
pyproject.toml. What only GitHub can do is checked in the workflow files.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from tests.helpers import ROOT
from tests.processes import clean_environment, run_module


def workflow(name: str) -> dict[Any, Any]:
    path = ROOT / ".github" / "workflows" / name
    loaded: dict[Any, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def triggers(name: str) -> dict[str, Any]:
    # YAML 1.1 reads the key `on` as true.
    found: dict[str, Any] = workflow(name)[True]
    return found


def commands(job: dict[str, Any]) -> list[str]:
    """Every line of every script of the job."""
    return [line.strip() for step in job["steps"] for line in step.get("run", "").splitlines()]


def only_command(prefix: str) -> list[str]:
    """The arguments of the one command of the API job that starts with the prefix."""
    (command,) = (c for c in commands(workflow("ci.yml")["jobs"]["api"]) if c.startswith(prefix))
    return shlex.split(command)


def write_sample(folder: Path, covered: int, passes: bool) -> None:
    """A project of 100 statements, of which its one test runs `covered`."""
    shutil.copy(ROOT / "pyproject.toml", folder)
    lines = [f"value_{number} = {number}" for number in range(covered - 1)]
    lines.append("def never_called():")
    lines += [f"    print({number})" for number in range(100 - covered)]
    (folder / "app").mkdir()
    (folder / "app" / "__init__.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "tests").mkdir()
    (folder / "tests" / "test_sample.py").write_text(
        f"import app\n\n\ndef test_sample():\n    assert (app.value_0 == 0) is {passes}\n",
        encoding="utf-8",
    )


def test_a_failing_test_fails_the_test_command(tmp_path: Path) -> None:
    write_sample(tmp_path, covered=100 - 1, passes=False)

    result = run_module(only_command("coverage run"), {}, tmp_path)

    assert result.returncode == 1, result.stderr
    assert "1 failed" in result.stdout


@pytest.mark.parametrize(("covered", "succeeds"), [(79, False), (80, True)])
def test_coverage_below_80_percent_fails_the_coverage_command(
    tmp_path: Path,
    covered: int,
    succeeds: bool,
) -> None:
    write_sample(tmp_path, covered=covered, passes=True)
    tests = run_module(only_command("coverage run"), {}, tmp_path)
    assert tests.returncode == 0, tests.stdout + tests.stderr

    report = run_module(only_command("coverage report --fail-under="), {}, tmp_path)

    assert f"{covered}%" in report.stdout
    assert (report.returncode == 0) is succeeds


def test_the_web_client_has_the_same_coverage_gate() -> None:
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    config = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    thresholds = dict(re.findall(r"\b(statements|branches|functions|lines): (\d+)", config))

    assert "npm run coverage" in commands(workflow("ci.yml")["jobs"]["web"])
    assert package["scripts"]["coverage"] == "vitest run --coverage"
    assert set(thresholds) == {"statements", "branches", "functions", "lines"}
    assert all(int(percent) >= 80 for percent in thresholds.values())


def test_the_web_client_is_installed_from_its_lock_file() -> None:
    web = workflow("ci.yml")["jobs"]["web"]
    (setup,) = (s for s in web["steps"] if s.get("uses", "").startswith("actions/setup-node@"))
    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")

    assert (ROOT / "frontend" / "package-lock.json").is_file()
    assert "npm ci" in commands(web)
    assert setup["with"]["cache-dependency-path"] == "frontend/package-lock.json"
    assert "COPY package.json package-lock.json ./\nRUN npm ci " in dockerfile
    assert "npm install" not in "\n".join([*commands(web), dockerfile])


def test_no_check_may_fail_without_failing_the_pipeline() -> None:
    for job in workflow("ci.yml")["jobs"].values():
        assert "if" not in job
        for part in (job, *job["steps"]):
            assert "continue-on-error" not in part
            # A step may run after a failure, but none may be left out for another reason.
            assert part.get("if", "${{ !cancelled() }}") == "${{ !cancelled() }}"


def test_ci_runs_every_check_for_pull_requests_and_main() -> None:
    jobs = workflow("ci.yml")["jobs"]

    assert "pull_request" in triggers("ci.yml")
    assert triggers("ci.yml")["push"]["branches"] == ["main"]
    assert {"ruff check .", "ruff format --check .", "mypy"} <= set(commands(jobs["api"]))
    assert {"npm run lint", "npm run typecheck", "npm run build"} <= set(commands(jobs["web"]))
    assert "docker compose build api web" in commands(jobs["images"])
    security = " ".join(commands(jobs["security"]))
    assert "gitleaks" in security
    assert "pip-audit" in security
    assert any(command.startswith("npm audit") for command in commands(jobs["web"]))


@pytest.mark.parametrize(("job", "path"), [("api", "reports/"), ("web", "frontend/coverage/")])
def test_ci_records_the_results_even_when_a_check_fails(job: str, path: str) -> None:
    steps = workflow("ci.yml")["jobs"][job]["steps"]
    (upload,) = (s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))

    assert upload["with"]["path"] == path
    assert upload["if"] == "${{ !cancelled() }}"


def test_a_commit_on_main_is_deployed_only_after_ci_has_passed() -> None:
    trigger = triggers("deploy-test.yml")["workflow_run"]
    jobs = workflow("deploy-test.yml")["jobs"]

    assert trigger["workflows"] == [workflow("ci.yml")["name"]]
    assert trigger["branches"] == ["main"]
    assert "github.event.workflow_run.conclusion == 'success'" in jobs["images"]["if"]
    assert jobs["deploy"]["needs"] == "images"
    assert jobs["deploy"]["environment"] == "test"
    assert any("BUILD_SHA=$DEPLOY_SHA" in command for command in commands(jobs["images"]))


def test_the_deployment_takes_every_secret_from_the_secret_store() -> None:
    steps = workflow("deploy-test.yml")["jobs"]["deploy"]["steps"]
    (deploy,) = (step for step in steps if "DATABASE_URL" in step.get("env", {}))

    for name in (
        "DATABASE_URL",
        "FIELD_ENCRYPTION_KEY",
        "FIELD_LOOKUP_KEY",
        "POSTGRES_PASSWORD",
        "TEST_SSH_KEY",
    ):
        assert deploy["env"][name] == f"${{{{ secrets.{name} }}}}"


def test_every_service_starts_again_after_the_host_restarts() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    policies = {name: service.get("restart") for name, service in compose["services"].items()}

    assert policies == dict.fromkeys(("db", "api", "web"), "unless-stopped")


@pytest.mark.skipif(
    os.name != "posix" or shutil.which("bash") is None,
    reason="needs bash on a POSIX system",
)
@pytest.mark.parametrize(("running", "succeeds"), [("new-build", True), ("old-build", False)])
def test_the_deployment_succeeds_only_when_the_new_version_answers(
    tmp_path: Path,
    running: str,
    succeeds: bool,
) -> None:
    """Runs deploy-remote.sh as the workflow does, with stand-ins for docker, curl and sleep."""
    (tmp_path / "avo").mkdir()
    for name, body in {
        "docker": 'echo "$*" >> "$CALLS"\ncat > /dev/null',
        "curl": 'printf "%s" "$HEALTH"',
        "sleep": "exit 0",
    }.items():
        command = tmp_path / name
        command.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        command.chmod(0o755)
    health = {"status": "ok", "database": "up", "version": running}
    environment = clean_environment()
    environment["PATH"] = f"{tmp_path}{os.pathsep}{environment['PATH']}"

    result = subprocess.run(
        ["bash", "-s"],
        input=(ROOT / "scripts" / "deploy-remote.sh").read_text(encoding="utf-8"),
        cwd=tmp_path,
        env={
            **environment,
            "CALLS": str(tmp_path / "calls.txt"),
            "HEALTH": json.dumps(health, separators=(",", ":")),
            "DEPLOY_SHA": "new-build",
            "REGISTRY_USER": "unused",
            "REGISTRY_TOKEN": "unused",
        },
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert (result.returncode == 0) is succeeds, result.stderr
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8")
    assert "compose up --detach" in calls
