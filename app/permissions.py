"""What each user may do: the action table of the BRD, section Scope and users.

This says nothing about which records a user reaches. That is app/scoping.py.
"""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    CSR = "CSR"
    CLIENT = "CLIENT"


@dataclass(frozen=True)
class CurrentUser:
    """The signed-in user of one request, as the database described them when it began."""

    id: int
    company_id: int
    client_id: int | None
    email: str
    role: Role
    has_manager_access: bool
    has_scheduling_access: bool
    has_billing_access: bool
    has_vendor_relations_access: bool


class Action(StrEnum):
    ADD_CLIENT_OR_CONTACT = "add_client_or_contact"
    ADD_LANGUAGE = "add_language"
    EDIT_PATIENT_CLAIM_OR_ADDRESS = "edit_patient_claim_or_address"
    # What a client user creates is a draft, which AVO approves or denies.
    CREATE_APPOINTMENT = "create_appointment"
    DECIDE_APPOINTMENT_DRAFT = "decide_appointment_draft"
    # What a client user cancels is recorded as Cancelled By Client.
    CANCEL_APPOINTMENT = "cancel_appointment"
    DELETE_PATIENT = "delete_patient"
    RESTRICT_VENDOR = "restrict_vendor"


_MANAGERS_ONLY = frozenset({Action.ADD_LANGUAGE, Action.DELETE_PATIENT, Action.RESTRICT_VENDOR})
_EVERY_CSR = frozenset({Action.ADD_CLIENT_OR_CONTACT, Action.DECIDE_APPOINTMENT_DRAFT})
_EVERY_USER = frozenset({Action.EDIT_PATIENT_CLAIM_OR_ADDRESS, Action.CREATE_APPOINTMENT})


def is_allowed(
    user: CurrentUser,
    action: Action,
    *,
    is_within_24_hours: bool | None = None,
) -> bool:
    """Whether the user may do this. An action that is in no row of the table is refused.

    To cancel an appointment, the caller says whether it is within 24 hours.
    """
    is_csr = user.role is Role.CSR
    is_manager = is_csr and user.has_manager_access
    if action is Action.CANCEL_APPOINTMENT:
        if is_within_24_hours is None:
            raise ValueError("say whether the appointment is within 24 hours")
        has_late_access = (
            user.has_scheduling_access
            or user.has_billing_access
            or user.has_vendor_relations_access
        )
        return not is_within_24_hours or is_manager or has_late_access
    if action in _MANAGERS_ONLY:
        return is_manager
    if action in _EVERY_CSR:
        return is_csr
    return action in _EVERY_USER
