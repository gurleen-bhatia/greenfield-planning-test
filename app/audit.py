"""Audit entries: who created, changed, cancelled or approved which record, and when."""

from enum import StrEnum

from sqlalchemy.orm import Session

from app.models import AuditEntry

COMMAND_LINE = "command line"


class AuditAction(StrEnum):
    CREATE = "create"
    CHANGE = "change"
    CANCEL = "cancel"
    APPROVE = "approve"


def record_audit(
    session: Session,
    *,
    company_id: int,
    actor_user_id: int | None,
    action: AuditAction,
    record_type: str,
    record_id: str,
) -> None:
    """Add an entry to the caller's transaction, so that it is saved with the change or not at all.

    Without a user, the actor is the command line. Pass ids only, never patient data.
    """
    session.add(
        AuditEntry(
            company_id=company_id,
            actor_user_id=actor_user_id,
            actor_text=COMMAND_LINE if actor_user_id is None else None,
            action=action.value,
            record_type=record_type,
            record_id=record_id,
        ),
    )
