"""The action table of the BRD, row by row."""

from typing import Any

import pytest

from app.permissions import Action, CurrentUser, Role, is_allowed

LATE_ACCESS = ["has_scheduling_access", "has_billing_access", "has_vendor_relations_access"]


def new_user(role: Role, **access: bool) -> CurrentUser:
    values: dict[str, Any] = {
        "has_manager_access": False,
        **dict.fromkeys(LATE_ACCESS, False),
        **access,
    }
    return CurrentUser(
        id=1,
        company_id=1,
        client_id=1 if role is Role.CLIENT else None,
        email="user@example.com",
        role=role,
        **values,
    )


CSR = new_user(Role.CSR)
CLIENT = new_user(Role.CLIENT)
MANAGER = new_user(Role.CSR, has_manager_access=True)


@pytest.mark.parametrize(
    ("action", "csr", "client", "manager"),
    [
        (Action.ADD_CLIENT_OR_CONTACT, True, False, True),
        (Action.ADD_LANGUAGE, False, False, True),
        (Action.EDIT_PATIENT_CLAIM_OR_ADDRESS, True, True, True),
        (Action.CREATE_APPOINTMENT, True, True, True),
        (Action.DECIDE_APPOINTMENT_DRAFT, True, False, True),
        (Action.DELETE_PATIENT, False, False, True),
        (Action.RESTRICT_VENDOR, False, False, True),
    ],
)
def test_each_row_of_the_table(action: Action, csr: bool, client: bool, manager: bool) -> None:
    assert is_allowed(CSR, action) is csr
    assert is_allowed(CLIENT, action) is client
    assert is_allowed(MANAGER, action) is manager


@pytest.mark.parametrize("user", [CSR, CLIENT, MANAGER])
def test_every_user_may_cancel_more_than_24_hours_ahead(user: CurrentUser) -> None:
    assert is_allowed(user, Action.CANCEL_APPOINTMENT, is_within_24_hours=False)


def test_within_24_hours_only_a_manager_may_cancel_without_other_access() -> None:
    assert not is_allowed(CSR, Action.CANCEL_APPOINTMENT, is_within_24_hours=True)
    assert not is_allowed(CLIENT, Action.CANCEL_APPOINTMENT, is_within_24_hours=True)
    assert is_allowed(MANAGER, Action.CANCEL_APPOINTMENT, is_within_24_hours=True)


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("access", LATE_ACCESS)
def test_each_of_three_settings_allows_cancelling_within_24_hours(role: Role, access: str) -> None:
    user = new_user(role, **{access: True})

    assert is_allowed(user, Action.CANCEL_APPOINTMENT, is_within_24_hours=True)
    # The setting allows nothing else that its user could not do before.
    assert not is_allowed(user, Action.RESTRICT_VENDOR)


def test_cancelling_needs_to_know_how_near_the_appointment_is() -> None:
    with pytest.raises(ValueError, match="within 24 hours"):
        is_allowed(MANAGER, Action.CANCEL_APPOINTMENT)


def test_manager_access_means_nothing_for_a_client_user() -> None:
    user = new_user(Role.CLIENT, has_manager_access=True)

    assert not is_allowed(user, Action.RESTRICT_VENDOR)
    assert not is_allowed(user, Action.CANCEL_APPOINTMENT, is_within_24_hours=True)
