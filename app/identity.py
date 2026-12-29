"""Sign-in with email and password, and the sessions that follow from it.

See docs/adr/0003-access-control.md. The functions here commit: a failed sign-in must be counted
even though its request is refused.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, and_, case, delete, literal, null, or_, select, update
from sqlalchemy.orm import Session

from app.database import UtcDateTime
from app.models import User, UserSession, normalise_email
from app.passwords import UNKNOWN_USER_HASH, verify_password
from app.permissions import CurrentUser, Role

SESSION_IDLE_TIME = timedelta(minutes=30)
SESSION_LIFETIME = timedelta(hours=12)
MAX_FAILED_SIGN_INS = 5
LOCK_TIME = timedelta(minutes=15)

_TOKEN_BYTES = 32


def hash_token(token: str) -> str:
    """A token is random and long, so a plain hash is enough to keep it out of the database."""
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(user_id: int, now: datetime) -> tuple[UserSession, str]:
    """A session to store, and its token, which only the user's browser keeps."""
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    session = UserSession(
        user_id=user_id,
        token_hash=hash_token(token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + SESSION_LIFETIME,
    )
    return session, token


def sign_in(session: Session, email: str, password: str) -> str | None:
    """Return the token of a new session, or None when the user may not sign in.

    The caller is not told why, and an unknown email takes the same hashing work.
    """
    found = session.execute(
        select(User.id, User.password_hash).where(User.email == normalise_email(email)),
    ).one_or_none()
    # Hold no connection while hashing.
    session.rollback()
    matches = verify_password(
        password,
        UNKNOWN_USER_HASH if found is None else found.password_hash,
    )
    if found is None:
        return None

    now = datetime.now(UTC)
    may_sign_in = and_(
        User.id == found.id,
        User.is_active.is_(True),
        or_(User.locked_until.is_(None), User.locked_until <= now),
    )
    if not matches:
        _count_failure(session, may_sign_in, now)
        session.commit()
        return None

    # Asked again in the same statement that ends the count: other attempts may have locked the
    # user, or a command may have changed the password, while this one was hashing.
    admitted = session.scalar(
        update(User)
        .where(may_sign_in, User.password_hash == found.password_hash)
        .values(failed_sign_ins=0, locked_until=None)
        .returning(User.id)
        .execution_options(synchronize_session=False),
    )
    if admitted is None:
        session.rollback()
        return None

    session.execute(
        delete(UserSession)
        .where(
            or_(
                UserSession.expires_at <= now,
                UserSession.last_seen_at <= now - SESSION_IDLE_TIME,
            ),
        )
        .execution_options(synchronize_session=False),
    )
    opened, token = new_session(admitted, now)
    session.add(opened)
    session.commit()
    return token


def _count_failure(session: Session, may_sign_in: ColumnElement[bool], now: datetime) -> None:
    """Add one to the count in the database, so that attempts at the same time all count.

    A locked user is left alone: more attempts do not make the lock longer.
    """
    failures = User.failed_sign_ins + 1
    is_last = failures >= MAX_FAILED_SIGN_INS
    session.execute(
        update(User)
        .where(may_sign_in)
        .values(
            failed_sign_ins=case((is_last, 0), else_=failures),
            locked_until=case(
                (is_last, literal(now + LOCK_TIME, UtcDateTime())),
                else_=null(),
            ),
        )
        .execution_options(synchronize_session=False),
    )


def authenticate(session: Session, token: str) -> CurrentUser | None:
    """Return the user of a session that has not ended, and note that it was used.

    The role and the access settings are read each time, so a change counts from the next request.
    """
    now = datetime.now(UTC)
    user_id = session.scalar(
        update(UserSession)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.expires_at > now,
            UserSession.last_seen_at > now - SESSION_IDLE_TIME,
        )
        .values(last_seen_at=now)
        .returning(UserSession.user_id)
        .execution_options(synchronize_session=False),
    )
    user = session.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    current = None if user is None else _describe(user)
    session.commit()
    return current


def _describe(user: User) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        company_id=user.company_id,
        client_id=user.client_id,
        email=user.email,
        role=Role(user.role),
        has_manager_access=user.has_manager_access,
        has_scheduling_access=user.has_scheduling_access,
        has_billing_access=user.has_billing_access,
        has_vendor_relations_access=user.has_vendor_relations_access,
    )


def sign_out(session: Session, token: str) -> None:
    session.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    session.commit()
