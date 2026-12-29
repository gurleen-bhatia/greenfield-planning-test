"""The users and records that the access tests use."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.identity import new_session
from app.models import Appointment, Company, Vendor
from tests.helpers import add_claim, add_company, add_user


@dataclass(frozen=True)
class Records:
    """One patient with one claim of one client, and one appointment."""

    client_id: int
    patient_id: int
    claim_id: int
    appointment_id: int


@dataclass(frozen=True)
class World:
    company_id: int
    own: Records
    other_client: Records
    other_company: Records
    vendor_id: int
    other_company_vendor_id: int
    csr_id: int
    manager_id: int
    # Belongs to the client of `own`.
    client_user_id: int


def add_world(session: Session) -> World:
    company = add_company(session, "Own company")
    other_company = add_company(session, "Other company")
    own = _add_records(session, company, "1")
    vendor = Vendor(company_id=company.id, name="Vendor")
    other_vendor = Vendor(company_id=other_company.id, name="Vendor")
    session.add_all([vendor, other_vendor])
    session.flush()
    world = World(
        company_id=company.id,
        own=own,
        other_client=_add_records(session, company, "2"),
        other_company=_add_records(session, other_company, "3"),
        vendor_id=vendor.id,
        other_company_vendor_id=other_vendor.id,
        csr_id=add_user(session, company).id,
        manager_id=add_user(session, company, has_manager_access=True).id,
        client_user_id=add_user(session, company, role="CLIENT", client_id=own.client_id).id,
    )
    session.commit()
    return world


def _add_records(session: Session, company: Company, number: str) -> Records:
    claim = add_claim(session, company, f"C-{number}")
    appointment = Appointment(
        company_id=company.id,
        patient_id=claim.patient_id,
        claim_id=claim.id,
        file_number=f"F-{number}",
        scheduled_at=datetime(2027, 1, 4, 14, 30, tzinfo=UTC),
        timezone="America/New_York",
    )
    session.add(appointment)
    session.flush()
    return Records(claim.client_id, claim.patient_id, claim.id, appointment.id)


def open_session(session: Session, user_id: int) -> str:
    """Store a session of the user and return its token."""
    opened, token = new_session(user_id, datetime.now(UTC))
    session.add(opened)
    session.commit()
    return token
