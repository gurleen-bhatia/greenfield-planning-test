"""The rules the database keeps for users, sessions and audit entries."""

from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditEntry, Client, Company
from tests.helpers import add_company, add_user


def add_client(session: Session, company: Company) -> Client:
    client = Client(company_id=company.id, name="Client")
    session.add(client)
    session.flush()
    return client


def new_entry(company: Company, **values: Any) -> AuditEntry:
    usual: dict[str, Any] = {
        "company_id": company.id,
        "actor_text": "command line",
        "action": "create",
        "record_type": "user",
        "record_id": "1",
    }
    return AuditEntry(**{**usual, **values})


def test_a_new_user_has_no_access_setting_and_is_active(session: Session) -> None:
    user = add_user(session, add_company(session))

    assert user.is_active
    assert user.failed_sign_ins == 0
    assert user.locked_until is None
    assert not user.has_manager_access
    assert not user.has_scheduling_access
    assert not user.has_billing_access
    assert not user.has_vendor_relations_access


def test_an_email_is_stored_trimmed_and_in_lower_case_and_is_unique(session: Session) -> None:
    user = add_user(session, add_company(session), email=" Some.One@Example.com ")
    assert user.email == "some.one@example.com"

    with pytest.raises(IntegrityError):
        add_user(session, add_company(session, "Other"), email="SOME.ONE@example.com")


def test_a_client_user_belongs_to_a_client_of_the_company(session: Session) -> None:
    company = add_company(session)
    client = add_client(session, company)
    assert add_user(session, company, role="CLIENT", client_id=client.id).client_id == client.id

    with pytest.raises(IntegrityError):
        add_user(session, add_company(session, "Other"), role="CLIENT", client_id=client.id)


def test_a_client_user_needs_a_client(session: Session) -> None:
    with pytest.raises(IntegrityError):
        add_user(session, add_company(session), role="CLIENT")


def test_a_csr_has_no_client(session: Session) -> None:
    company = add_company(session)
    client = add_client(session, company)

    with pytest.raises(IntegrityError):
        add_user(session, company, role="CSR", client_id=client.id)


def test_a_client_user_cannot_have_manager_access(session: Session) -> None:
    company = add_company(session)
    client = add_client(session, company)

    with pytest.raises(IntegrityError):
        add_user(session, company, role="CLIENT", client_id=client.id, has_manager_access=True)


def test_another_role_is_refused(session: Session) -> None:
    with pytest.raises(IntegrityError):
        add_user(session, add_company(session), role="ADMIN")


def test_an_audit_entry_needs_a_known_action(session: Session) -> None:
    session.add(new_entry(add_company(session), action="view"))

    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize("has_both", [True, False])
def test_an_audit_entry_has_a_user_or_another_actor(session: Session, has_both: bool) -> None:
    company = add_company(session)
    user = add_user(session, company)
    entry = new_entry(company)
    if has_both:
        entry.actor_user_id = user.id
    else:
        entry.actor_text = None
    session.add(entry)

    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize("deletes", [True, False])
def test_an_audit_entry_is_never_changed_or_deleted(session: Session, deletes: bool) -> None:
    entry = new_entry(add_company(session))
    session.add(entry)
    session.commit()

    if deletes:
        session.delete(entry)
    else:
        entry.record_id = "2"

    with pytest.raises(RuntimeError, match="never changed or deleted"):
        session.flush()
