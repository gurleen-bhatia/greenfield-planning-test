"""Creating and changing users for the server commands, which app/cli.py reads.

Each function adds an audit entry whose actor is the command line. The caller commits.
"""

import re
from collections.abc import Mapping

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.audit import AuditAction, record_audit
from app.models import Client, Company, User, UserSession, normalise_email
from app.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    hash_password,
    is_acceptable_password,
    is_unicode_text,
)
from app.permissions import Role

MAX_EMAIL_LENGTH = 255


class UserCommandError(Exception):
    """The command cannot be carried out. The message never holds a password or an email."""


def create_user(
    session: Session,
    *,
    company_name: str,
    email: str,
    role: Role,
    client_name: str | None,
    access: Mapping[str, bool],
    password: str,
) -> int:
    """Add a user and return their id.

    `access` maps columns of User, such as has_manager_access, to their values.
    """
    email = normalise_email(email)
    if len(email) > MAX_EMAIL_LENGTH or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise UserCommandError("the email is not valid")
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise UserCommandError("a user with this email exists")
    company_id = session.scalar(select(Company.id).where(Company.name == company_name))
    if company_id is None:
        raise UserCommandError("no company has this name")
    _check_access(role, access)

    user = User(
        company_id=company_id,
        client_id=_find_client(session, company_id, role, client_name),
        email=email,
        password_hash=_hash_acceptable(password),
        role=role.value,
        **access,
    )
    session.add(user)
    session.flush()
    _audit(session, user, AuditAction.CREATE)
    return user.id


def set_access(session: Session, *, email: str, access: Mapping[str, bool]) -> int:
    """Change the given access settings. They count from the user's next request."""
    if not access:
        raise UserCommandError("name at least one access setting")
    user = _find_user(session, email)
    _check_access(Role(user.role), access)
    for name, value in access.items():
        setattr(user, name, value)
    _audit(session, user, AuditAction.CHANGE)
    return user.id


def set_password(session: Session, *, email: str, password: str) -> int:
    """Replace the password, end a lock, and end the sessions of the user."""
    user = _find_user(session, email)
    user.password_hash = _hash_acceptable(password)
    user.failed_sign_ins = 0
    user.locked_until = None
    _end_sessions(session, user)
    _audit(session, user, AuditAction.CHANGE)
    return user.id


def disable_user(session: Session, *, email: str) -> int:
    """Stop the user from signing in, and end their sessions."""
    user = _find_user(session, email)
    user.is_active = False
    _end_sessions(session, user)
    _audit(session, user, AuditAction.CHANGE)
    return user.id


def _find_user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == normalise_email(email)))
    if user is None:
        raise UserCommandError("no user has this email")
    return user


def _find_client(
    session: Session,
    company_id: int,
    role: Role,
    client_name: str | None,
) -> int | None:
    if role is Role.CSR:
        if client_name is not None:
            raise UserCommandError("a CSR has no client")
        return None
    if client_name is None:
        raise UserCommandError("a client user needs a client")
    client_id = session.scalar(
        select(Client.id).where(Client.company_id == company_id, Client.name == client_name),
    )
    if client_id is None:
        raise UserCommandError("no client of the company has this name")
    return client_id


def _check_access(role: Role, access: Mapping[str, bool]) -> None:
    if role is not Role.CSR and access.get("has_manager_access"):
        raise UserCommandError("only a CSR can have manager access")


def _hash_acceptable(password: str) -> str:
    if not is_unicode_text(password):
        raise UserCommandError("the password is not valid text")
    if not is_acceptable_password(password):
        raise UserCommandError(
            f"a password has {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters",
        )
    return hash_password(password)


def _end_sessions(session: Session, user: User) -> None:
    # The change of the user goes first: it waits for a sign-in that is under way, whose session
    # is then deleted too.
    session.flush()
    session.execute(delete(UserSession).where(UserSession.user_id == user.id))


def _audit(session: Session, user: User, action: AuditAction) -> None:
    record_audit(
        session,
        company_id=user.company_id,
        actor_user_id=None,
        action=action,
        record_type="user",
        record_id=str(user.id),
    )
