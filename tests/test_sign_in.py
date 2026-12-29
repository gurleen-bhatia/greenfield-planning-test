"""Sign-in, sign-out, the session cookie, and the lock after wrong passwords."""

import secrets
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app import identity
from app.access import SESSION_COOKIE
from app.config import load_settings
from app.identity import hash_token
from app.main import create_app
from app.models import User, UserSession
from app.passwords import UNKNOWN_USER_HASH, hash_password, verify_password
from tests.helpers import add_company, add_user
from tests.world import World, open_session

SIGN_IN = "/api/auth/sign-in"
SIGN_OUT = "/api/auth/sign-out"
ME = "/api/auth/me"
EMAIL = "person@example.com"


@pytest.fixture
def password() -> str:
    return secrets.token_urlsafe(16)


@pytest.fixture
def user_id(session: Session, password: str) -> int:
    """A CSR who can sign in with EMAIL and the password."""
    company = add_company(session)
    user = add_user(session, company, email=EMAIL, password_hash=hash_password(password))
    created: int = user.id
    session.commit()
    return created


def sign_in(client: TestClient, password: str, email: str = EMAIL) -> Response:
    response: Response = client.post(SIGN_IN, json={"email": email, "password": password})
    return response


def change_user(session: Session, user_id: int, **values: object) -> None:
    session.execute(update(User).where(User.id == user_id).values(**values))
    session.commit()


def read_user(session: Session, user_id: int) -> User:
    session.expire_all()
    return session.scalars(select(User).where(User.id == user_id)).one()


def cookie_attributes(response: Response) -> set[str]:
    """The attributes of the cookie the response sets, without its name and value."""
    return {part.strip().lower() for part in response.headers["set-cookie"].split(";")[1:]}


def test_a_user_signs_in_and_the_session_identifies_them(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    client = TestClient(api)

    response = sign_in(client, password, email=" Person@Example.com ")

    assert response.status_code == 204
    assert response.headers["cache-control"] == "no-store"
    assert cookie_attributes(response) == {
        "httponly",
        "max-age=43200",
        "path=/api",
        "samesite=strict",
    }
    me = client.get(ME)
    assert me.status_code == 200
    assert me.headers["cache-control"] == "no-store"
    assert me.json() == {
        "id": user_id,
        "companyId": read_user(session, user_id).company_id,
        "clientId": None,
        "email": EMAIL,
        "role": "CSR",
        "hasManagerAccess": False,
        "hasSchedulingAccess": False,
        "hasBillingAccess": False,
        "hasVendorRelationsAccess": False,
    }


def test_the_database_holds_only_a_hash_of_the_token(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    client = TestClient(api)
    sign_in(client, password)
    token = client.cookies[SESSION_COOKIE]

    stored = session.scalars(select(UserSession)).one()

    assert stored.user_id == user_id
    assert stored.token_hash == hash_token(token)
    assert stored.token_hash != token
    assert stored.expires_at - stored.created_at == timedelta(hours=12)


def test_the_cookie_is_secure_in_production(
    environ: dict[str, str],
    engine: Engine,
    user_id: int,
    password: str,
) -> None:
    production = create_app(load_settings({**environ, "APP_ENV": "production"}))

    response = sign_in(TestClient(production), password)
    production.state.engine.dispose()

    assert response.status_code == 204
    assert "secure" in cookie_attributes(response)


def test_sign_out_ends_the_session_on_the_server(
    api: FastAPI,
    session: Session,
    client_of: Callable[[int], TestClient],
    world: World,
) -> None:
    client = client_of(world.csr_id)
    token = client.cookies[SESSION_COOKIE]
    other = open_session(session, world.csr_id)

    response = client.post(SIGN_OUT, json={})

    assert response.status_code == 204
    assert {"max-age=0", "path=/api"} <= cookie_attributes(response)
    # A copy of the cookie is of no use, and the user's other session goes on.
    for kept, expected in ((token, 401), (other, 200)):
        again = TestClient(api)
        again.cookies.set(SESSION_COOKIE, kept)
        assert again.get(ME).status_code == expected


def test_every_refused_sign_in_has_the_same_answer(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    client = TestClient(api)
    refused = [
        sign_in(client, password, email="unknown@example.com"),
        sign_in(client, secrets.token_urlsafe(16)),
    ]
    change_user(session, user_id, locked_until=datetime.now(UTC) + timedelta(minutes=1))
    refused.append(sign_in(client, password))
    change_user(session, user_id, locked_until=None, is_active=False)
    refused.append(sign_in(client, password))

    for response in refused:
        assert response.status_code == 401
        assert response.json()["code"] == "sign_in_refused"
        assert response.content == refused[0].content
        assert response.headers == refused[0].headers
        assert "set-cookie" not in response.headers
    assert session.scalars(select(UserSession)).all() == []


def test_an_unknown_email_takes_the_same_hashing_work(
    api: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked: list[str] = []

    def verify(password: str, stored: str) -> bool:
        checked.append(stored)
        return verify_password(password, stored)

    monkeypatch.setattr("app.identity.verify_password", verify)

    sign_in(TestClient(api), secrets.token_urlsafe(16))

    assert checked == [UNKNOWN_USER_HASH]


def test_five_wrong_passwords_lock_the_user_for_15_minutes(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    client = TestClient(api)
    for failures in range(1, 5):
        assert sign_in(client, secrets.token_urlsafe(16)).status_code == 401
        user = read_user(session, user_id)
        assert (user.failed_sign_ins, user.locked_until) == (failures, None)

    before = datetime.now(UTC)
    assert sign_in(client, secrets.token_urlsafe(16)).status_code == 401

    locked_until = read_user(session, user_id).locked_until
    assert locked_until is not None
    assert before < locked_until - timedelta(minutes=15) <= datetime.now(UTC)
    # Neither the right password nor another wrong one changes the lock.
    assert sign_in(client, password).status_code == 401
    assert sign_in(client, secrets.token_urlsafe(16)).status_code == 401
    assert read_user(session, user_id).locked_until == locked_until


@pytest.mark.parametrize(("attempts", "failures", "locks"), [(4, 4, False), (8, 0, True)])
def test_wrong_passwords_at_the_same_moment_all_count(
    engine: Engine,
    session: Session,
    user_id: int,
    monkeypatch: pytest.MonkeyPatch,
    attempts: int,
    failures: int,
    locks: bool,
) -> None:
    # Every attempt has read the user before any of them counts its failure.
    all_have_read = Barrier(attempts, timeout=10)

    def refuse_together(_password: str, _stored: str) -> bool:
        all_have_read.wait()
        return False

    monkeypatch.setattr("app.identity.verify_password", refuse_together)

    def attempt(_number: int) -> str | None:
        with Session(engine) as own_session:
            return identity.sign_in(own_session, EMAIL, "wrong")

    with ThreadPoolExecutor(attempts) as threads:
        tokens = list(threads.map(attempt, range(attempts)))

    assert tokens == [None] * attempts
    user = read_user(session, user_id)
    assert user.failed_sign_ins == failures
    assert (user.locked_until is not None) is locks


def test_a_user_can_sign_in_after_the_lock_has_ended(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    ended = datetime.now(UTC) - timedelta(seconds=1)
    change_user(session, user_id, locked_until=ended)
    client = TestClient(api)

    # The count starts again after a lock.
    assert sign_in(client, secrets.token_urlsafe(16)).status_code == 401
    user = read_user(session, user_id)
    assert (user.failed_sign_ins, user.locked_until) == (1, None)

    assert sign_in(client, password).status_code == 204


def test_a_sign_in_ends_the_count_of_wrong_passwords(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    change_user(session, user_id, failed_sign_ins=4)

    assert sign_in(TestClient(api), password).status_code == 204

    assert read_user(session, user_id).failed_sign_ins == 0


def test_a_password_changed_during_the_check_is_refused(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def change_then_verify(submitted: str, stored: str) -> bool:
        change_user(session, user_id, password_hash=UNKNOWN_USER_HASH)
        return verify_password(submitted, stored)

    monkeypatch.setattr("app.identity.verify_password", change_then_verify)

    assert sign_in(TestClient(api), password).status_code == 401
    assert session.scalars(select(UserSession)).all() == []


@pytest.mark.parametrize(
    "change",
    [{"locked_until": datetime(2999, 1, 1, tzinfo=UTC)}, {"is_active": False}],
    ids=["locked", "disabled"],
)
def test_a_user_locked_or_disabled_during_the_check_is_refused(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, object],
) -> None:
    def change_then_accept(_submitted: str, _stored: str) -> bool:
        change_user(session, user_id, **change)
        return True

    monkeypatch.setattr("app.identity.verify_password", change_then_accept)

    assert sign_in(TestClient(api), password).status_code == 401
    assert session.scalars(select(UserSession)).all() == []


def test_sign_in_removes_the_sessions_that_have_ended(
    api: FastAPI,
    session: Session,
    user_id: int,
    password: str,
) -> None:
    now = datetime.now(UTC)
    open_token, idle_token, old_token = (open_session(session, user_id) for _ in range(3))
    for token, values in (
        (idle_token, {"last_seen_at": now - timedelta(minutes=31)}),
        (old_token, {"expires_at": now - timedelta(seconds=1)}),
    ):
        session.execute(
            update(UserSession).where(UserSession.token_hash == hash_token(token)).values(**values),
        )
    session.commit()
    client = TestClient(api)

    assert sign_in(client, password).status_code == 204

    left = set(session.scalars(select(UserSession.token_hash)))
    assert left == {hash_token(open_token), hash_token(client.cookies[SESSION_COOKIE])}


def test_use_keeps_a_session_open_but_not_beyond_its_12_hours(
    client_of: Callable[[int], TestClient],
    session: Session,
    world: World,
) -> None:
    client = client_of(world.csr_id)
    now = datetime.now(UTC)
    end = now + timedelta(minutes=1)
    session.execute(
        update(UserSession).values(last_seen_at=now - timedelta(minutes=29), expires_at=end),
    )
    session.commit()

    assert client.get(ME).status_code == 200

    session.expire_all()
    stored = session.scalars(select(UserSession)).one()
    assert stored.last_seen_at >= now
    assert stored.expires_at == end


@pytest.mark.parametrize(
    "body",
    [
        {"email": EMAIL},
        {"email": "", "password": "submitted"},
        {"email": "a\x00", "password": "submitted"},
        {"email": EMAIL, "password": "submitted" * 15},
        {"email": EMAIL, "password": ["submitted"]},
        {"email": EMAIL, "password": "submitted", "role": "CSR"},
    ],
)
def test_an_invalid_sign_in_never_repeats_the_password(
    api: FastAPI,
    body: dict[str, object],
) -> None:
    response = TestClient(api).post(SIGN_IN, json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert "submitted" not in response.text


def test_an_email_with_half_a_character_is_refused(api: FastAPI) -> None:
    """JSON can hold one half of a surrogate pair, which cannot be sent to a database."""
    response = TestClient(api).post(
        SIGN_IN,
        content=r'{"email": "\ud800", "password": "submitted"}',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_a_sign_in_must_be_sent_as_json(api: FastAPI, password: str) -> None:
    response = TestClient(api).post(SIGN_IN, data={"email": EMAIL, "password": password})

    assert response.status_code == 415
