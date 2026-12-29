"""Audit entries: who created, changed, cancelled or approved which record, and when."""

from enum import StrEnum

from sqlalchemy.orm import Session

from app.models import AuditEntry


class AuditAction(StrEnum):
    CREATE = "create"
    CHANGE = "change"
    CANCEL = "cancel"
    APPROVE = "approve"


def record_audit(
    session: Session,
    *,
    company_id: int,
    action: AuditAction,
    record_type: str,
    record_id: str,
    actor_user_id: int | None = None,
    actor_text: str | None = None,
    detail: str | None = None,
) -> None:
    """Add an entry to the caller's transaction, so that it is saved with the change or not at all.

    Give the signed-in user or, when there is none, a text that says who acted. The detail holds
    names and settings only: never a password, an email or patient data.
    """
    session.add(
        AuditEntry(
            company_id=company_id,
            actor_user_id=actor_user_id,
            actor_text=actor_text,
            action=action.value,
            record_type=record_type,
            record_id=record_id,
            detail=detail,
        ),
    )
