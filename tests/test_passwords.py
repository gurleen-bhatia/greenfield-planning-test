import io
import logging
import secrets

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.models import AuditEntry, User
from app.passwords import (
    UNKNOWN_USER_HASH,
    hash_password,
    is_acceptable_password,
    is_unicode_text,
    verify_password,
)
from tests.helpers import add_company, add_user

EMAIL = "person@example.com"


def test_only_the_right_password_matches_its_hash() -> None:
    password = secrets.token_urlsafe(16)
    stored = hash_password(password)

    assert verify_password(password, stored)
    assert not verify_password(f"{password}x", stored)
    assert password not in stored


def test_a_hash_has_its_own_salt_and_holds_the_parameters() -> None:
    password = secrets.token_urlsafe(16)
    first, second = hash_password(password), hash_password(password)

    assert first != second
    assert first.split("$")[:4] == ["scrypt", str(2**15), "8", "3"]
    assert len(first) <= 255


def test_the_hash_for_an_unknown_user_has_the_same_cost_and_does_not_match() -> None:
    password = secrets.token_urlsafe(16)

    assert UNKNOWN_USER_HASH.split("$")[:4] == hash_password(password).split("$")[:4]
    assert not verify_password(password, UNKNOWN_USER_HASH)


@pytest.mark.parametrize(
    ("length", "is_acceptable"),
    [(11, False), (12, True), (128, True), (129, False)],
)
def test_a_password_has_12_to_128_characters(length: int, is_acceptable: bool) -> None:
    assert is_acceptable_password("x" * length) is is_acceptable


@pytest.mark.parametrize(
    ("password", "is_text"),
    [("plain", True), ("caf\u00e9 \U0001f511", True), ("\ud800", False), ("x\udcff", False)],
    ids=["ascii", "other characters", "first half", "second half"],
)
def test_half_of_a_surrogate_pair_is_not_text(password: str, is_text: bool) -> None:
    assert is_unicode_text(password) is is_text


@pytest.mark.parametrize("email", [EMAIL, "unknown@example.com"])
def test_a_sign_in_with_half_a_character_in_the_password_is_refused(
    api: FastAPI,
    session: Session,
    caplog: pytest.LogCaptureFixture,
    email: str,
) -> None:
    add_user(session, add_company(session), email=EMAIL)
    session.commit()
    caplog.set_level(logging.DEBUG)

    response = TestClient(api).post(
        "/api/auth/sign-in",
        content=rf'{{"email": "{email}", "password": "submitted\ud800"}}',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert "submitted" not in response.text
    assert "submitted" not in caplog.text


@pytest.mark.usefixtures("configured")
@pytest.mark.parametrize(
    "arguments",
    [
        ["create-user", "--company", "Company", "--email", "new@example.com", "--role", "CSR"],
        ["set-password", "--email", EMAIL],
    ],
    ids=["create-user", "set-password"],
)
def test_a_command_refuses_a_password_that_is_not_text(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    arguments: list[str],
) -> None:
    """Python can read a byte that is not UTF-8 from standard input as half a character."""
    add_user(session, add_company(session), email=EMAIL)
    session.commit()
    monkeypatch.setattr("sys.stdin", io.StringIO("submitted-\udcff-password\n"))

    assert cli.main([*arguments, "--operator", "Test Operator"]) == 1

    assert "the password is not valid text" in caplog.text
    assert "submitted" not in caplog.text
    users = session.scalars(select(User)).all()
    assert [(user.email, user.password_hash) for user in users] == [(EMAIL, UNKNOWN_USER_HASH)]
    assert session.scalars(select(AuditEntry)).all() == []
