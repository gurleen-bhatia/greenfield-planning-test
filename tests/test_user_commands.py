"""The server commands that create and change users."""

import io
import logging
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.models import AuditEntry, Client, User, UserSession
from app.passwords import UNKNOWN_USER_HASH, hash_password
from tests.helpers import add_company, add_user
from tests.world import World

pytestmark = pytest.mark.usefixtures("configured")

EMAIL = "person@example.com"
BY = ["--operator", "Test Operator"]
ACTOR = "command line: Test Operator"
CREATE = ["create-user", "--company", "Company", "--email", EMAIL, *BY]
CREATE_CSR = [*CREATE, "--role", "CSR"]
CREATE_CLIENT_USER = [*CREATE, "--role", "CLIENT"]

# Every user command, without the email and the operator, which they all need.
COMMANDS = [
    ["create-user", "--company", "Company", "--role", "CSR"],
    ["set-access", "--billing"],
    ["set-password"],
    ["disable-user"],
    ["enable-user"],
]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def password(monkeypatch: pytest.MonkeyPatch) -> str:
    """A new password, which the next command reads from its standard input."""
    generated = secrets.token_urlsafe(16)
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{generated}\n"))
    return generated


@pytest.fixture
def company_id(session: Session) -> int:
    """The company called Company, with a client called Client."""
    company = add_company(session)
    created: int = company.id
    session.add(Client(company_id=created, name="Client"))
    session.commit()
    return created


def read_user(session: Session) -> User:
    session.expire_all()
    return session.scalars(select(User).where(User.email == EMAIL)).one()


def audited(
    session: Session,
) -> list[tuple[int, int | None, str | None, str, str, str, str | None]]:
    return [
        (
            entry.company_id,
            entry.actor_user_id,
            entry.actor_text,
            entry.action,
            entry.record_type,
            entry.record_id,
            entry.detail,
        )
        for entry in session.scalars(select(AuditEntry).order_by(AuditEntry.id))
    ]


def test_a_created_user_can_sign_in_and_the_password_is_not_shown(
    api: FastAPI,
    session: Session,
    company_id: int,
    password: str,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)

    assert cli.main([*CREATE_CSR, "--manager"]) == 0

    user = read_user(session)
    assert (user.company_id, user.client_id, user.role) == (company_id, None, "CSR")
    assert user.has_manager_access
    assert not user.has_scheduling_access
    detail = "role: CSR, manager access: on"
    assert audited(session) == [
        (company_id, None, ACTOR, "create", "user", str(user.id), detail),
    ]
    output = capsys.readouterr()
    shown = caplog.text + output.out + output.err
    assert f"done for user {user.id}" in caplog.text
    assert password not in shown
    assert EMAIL not in shown
    response = TestClient(api).post(
        "/api/auth/sign-in",
        json={"email": EMAIL, "password": password},
    )
    assert response.status_code == 204


def test_a_client_user_is_created_for_a_client_of_the_company(
    session: Session,
    company_id: int,
    password: str,
) -> None:
    assert cli.main([*CREATE_CLIENT_USER, "--client", "Client", "--billing"]) == 0

    user = read_user(session)
    assert user.role == "CLIENT"
    assert user.client_id == session.scalars(select(Client.id)).one()
    assert user.has_billing_access
    assert not user.has_manager_access


@pytest.mark.parametrize(
    ("arguments", "detail"),
    [
        (CREATE_CSR, "role: CSR"),
        ([*CREATE_CSR, "--no-manager", "--scheduling"], "role: CSR, scheduling access: on"),
        (
            [*CREATE_CLIENT_USER, "--client", "Client", "--vendor-relations", "--billing"],
            "role: CLIENT, billing access: on, vendor relations access: on",
        ),
    ],
)
def test_the_audit_entry_of_a_new_user_names_the_role_and_the_settings_that_are_on(
    session: Session,
    company_id: int,
    password: str,
    arguments: list[str],
    detail: str,
) -> None:
    assert cli.main(arguments) == 0

    assert session.scalars(select(AuditEntry)).one().detail == detail


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ([*CREATE_CSR, "--company", "Unknown"], "no company has this name"),
        ([*CREATE_CSR, "--email", "not an email"], "the email is not valid"),
        ([*CREATE_CSR, "--email", f"{'x' * 250}@example.com"], "the email is not valid"),
        ([*CREATE_CSR, "--client", "Client"], "a CSR has no client"),
        (CREATE_CLIENT_USER, "a client user needs a client"),
        ([*CREATE_CLIENT_USER, "--client", "Unknown"], "no client of the company has this name"),
        ([*CREATE_CLIENT_USER, "--client", "Client", "--manager"], "only a CSR can have manager"),
    ],
)
def test_a_user_that_cannot_be_created_is_explained(
    session: Session,
    company_id: int,
    password: str,
    caplog: pytest.LogCaptureFixture,
    arguments: list[str],
    message: str,
) -> None:
    assert cli.main(arguments) == 1

    assert message in caplog.text
    assert password not in caplog.text
    assert session.scalars(select(User)).all() == []
    assert audited(session) == []


def test_an_email_belongs_to_one_user(
    session: Session,
    company_id: int,
    password: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_user(session, add_company(session, "Other"), email=EMAIL)
    session.commit()

    assert cli.main([*CREATE_CSR, "--email", EMAIL.upper()]) == 1

    assert "a user with this email exists" in caplog.text


@pytest.mark.parametrize("length", [0, 11, 129])
def test_a_password_of_another_length_is_refused(
    session: Session,
    company_id: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    length: int,
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("x" * length))

    assert cli.main(CREATE_CSR) == 1

    assert "a password has 12 to 128 characters" in caplog.text
    assert session.scalars(select(User)).all() == []


@pytest.mark.parametrize(("repeats", "status"), [(True, 0), (False, 1)])
def test_a_terminal_is_asked_for_the_password_twice(
    session: Session,
    company_id: int,
    monkeypatch: pytest.MonkeyPatch,
    repeats: bool,
    status: int,
) -> None:
    first = secrets.token_urlsafe(16)
    answers = iter([first, first if repeats else secrets.token_urlsafe(16)])
    monkeypatch.setattr("sys.stdin", Terminal())
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(answers))

    assert cli.main(CREATE_CSR) == status

    assert len(session.scalars(select(User)).all()) == (1 if repeats else 0)


def test_the_password_cannot_be_an_argument(password: str) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main([*CREATE_CSR, "--password", password])

    assert raised.value.code == 2


@pytest.mark.parametrize("arguments", COMMANDS, ids=lambda arguments: arguments[0])
def test_every_user_command_needs_an_operator(
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main([*arguments, "--email", EMAIL])

    assert raised.value.code == 2
    assert "the following arguments are required: --operator" in capsys.readouterr().err


@pytest.mark.parametrize(
    "operator",
    ["", "   ", "x" * 51, "two\nlines", "\x1b[31mred", "half\udcff"],
    ids=["empty", "blank", "too long", "two lines", "control character", "half a character"],
)
def test_an_unusable_operator_name_is_refused_by_every_command(
    session: Session,
    company_id: int,
    password: str,
    caplog: pytest.LogCaptureFixture,
    operator: str,
) -> None:
    user = add_user(session, add_company(session, "Other"), email=EMAIL)
    user_id = user.id
    session.commit()

    for arguments in COMMANDS:
        caplog.clear()
        assert cli.main([*arguments, "--email", EMAIL, "--operator", operator]) == 1
        assert "the operator name must have 1 to 50 printable characters" in caplog.text

    unchanged = read_user(session)
    assert unchanged.id == user_id
    assert unchanged.is_active
    assert unchanged.password_hash == UNKNOWN_USER_HASH
    assert not unchanged.has_billing_access
    assert audited(session) == []


def test_the_longest_operator_name_is_stored_trimmed(session: Session, company_id: int) -> None:
    add_user(session, add_company(session, "Other"), email=EMAIL)
    session.commit()
    name = "\u00e9" * 50

    assert cli.main(["disable-user", "--email", EMAIL, "--operator", f"  {name} "]) == 0

    assert session.scalars(select(AuditEntry)).one().actor_text == f"command line: {name}"


def test_set_access_changes_only_what_is_named_and_keeps_the_session(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
) -> None:
    client = client_of(world.manager_id)
    email = session.scalars(select(User.email).where(User.id == world.manager_id)).one()
    # Hold no transaction while the command writes.
    session.rollback()

    assert cli.main(["set-access", "--email", email, "--no-manager", "--scheduling", *BY]) == 0

    me = client.get("/api/auth/me").json()
    assert me["hasManagerAccess"] is False
    assert me["hasSchedulingAccess"] is True
    assert me["hasBillingAccess"] is False
    detail = "manager access: off, scheduling access: on"
    assert audited(session) == [
        (world.company_id, None, ACTOR, "change", "user", str(world.manager_id), detail),
    ]


def test_set_access_refuses_manager_access_for_a_client_user(
    session: Session,
    world: World,
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = session.scalars(select(User.email).where(User.id == world.client_user_id)).one()
    session.rollback()

    assert cli.main(["set-access", "--email", email, "--manager", *BY]) == 1

    assert "only a CSR can have manager access" in caplog.text
    assert audited(session) == []


def test_set_access_needs_a_setting(caplog: pytest.LogCaptureFixture, company_id: int) -> None:
    assert cli.main(["set-access", "--email", EMAIL, *BY]) == 1

    assert "name at least one access setting" in caplog.text


@pytest.mark.parametrize("command", ["set-password", "disable-user"])
def test_a_new_password_or_disabling_ends_the_sessions_of_that_user_only(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
    password: str,
    command: str,
) -> None:
    client = client_of(world.csr_id)
    other = client_of(world.manager_id)
    user = session.scalars(select(User).where(User.id == world.csr_id)).one()
    email = user.email
    user.failed_sign_ins = 4
    session.commit()

    assert cli.main([command, "--email", email, *BY]) == 0

    assert client.get("/api/auth/me").status_code == 401
    assert other.get("/api/auth/me").status_code == 200
    assert session.scalars(select(UserSession.user_id)).all() == [world.manager_id]
    session.expire_all()
    changed = session.scalars(select(User).where(User.id == world.csr_id)).one()
    assert changed.is_active is (command == "set-password")
    assert changed.failed_sign_ins == (0 if command == "set-password" else 4)
    detail = "password" if command == "set-password" else "disabled"
    assert audited(session) == [
        (world.company_id, None, ACTOR, "change", "user", str(world.csr_id), detail),
    ]
    # Only set-password lets the user in again, with the new password.
    response = client.post("/api/auth/sign-in", json={"email": email, "password": password})
    assert response.status_code == (204 if command == "set-password" else 401)


def test_enable_user_lets_the_user_sign_in_again_but_restores_no_session(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
    password: str,
) -> None:
    user = session.scalars(select(User).where(User.id == world.csr_id)).one()
    email = user.email
    user.password_hash = hash_password(password)
    user.failed_sign_ins = 4
    user.locked_until = datetime.now(UTC) + timedelta(minutes=15)
    session.commit()
    ended = client_of(world.csr_id)
    assert cli.main(["disable-user", "--email", email, *BY]) == 0
    # A session that is there although the user is disabled.
    left_over = client_of(world.csr_id)

    assert cli.main(["enable-user", "--email", email, *BY]) == 0

    for client in (ended, left_over):
        assert client.get("/api/auth/me").status_code == 401
    session.expire_all()
    enabled = session.scalars(select(User).where(User.id == world.csr_id)).one()
    assert enabled.is_active
    assert enabled.failed_sign_ins == 0
    assert enabled.locked_until is None
    record_id = str(world.csr_id)
    assert audited(session) == [
        (world.company_id, None, ACTOR, "change", "user", record_id, "disabled"),
        (world.company_id, None, ACTOR, "change", "user", record_id, "enabled"),
    ]
    response = ended.post("/api/auth/sign-in", json={"email": email, "password": password})
    assert response.status_code == 204


@pytest.mark.parametrize("arguments", COMMANDS[1:], ids=lambda arguments: arguments[0])
def test_a_command_for_an_unknown_user_fails(
    session: Session,
    company_id: int,
    password: str,
    caplog: pytest.LogCaptureFixture,
    arguments: list[str],
) -> None:
    add_user(session, add_company(session, "Other"), password_hash=UNKNOWN_USER_HASH)
    session.commit()

    assert cli.main([*arguments, "--email", EMAIL, *BY]) == 1

    assert "no user has this email" in caplog.text
    assert audited(session) == []
