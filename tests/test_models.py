"""The rules the database itself enforces."""

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfoNotFoundError

import pytest
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    Claim,
    Client,
    Company,
    Patient,
    PatientRestrictedVendor,
    StaticCode,
    Vendor,
)

PHONE = "(555) 010-0001"


def add_company(session: Session, name: str = "Company") -> Company:
    company = Company(name=name)
    session.add(company)
    session.flush()
    return company


def add_patient(
    session: Session,
    company: Company,
    cell_phone: str | None = None,
    is_active: bool = True,
) -> Patient:
    patient = Patient(
        company_id=company.id,
        first_name="First",
        last_name="Last",
        cell_phone=cell_phone,
        is_active=is_active,
    )
    session.add(patient)
    session.flush()
    return patient


def add_claim(
    session: Session,
    company: Company,
    claim_number: str = "C-1",
    status: str = "Open",
) -> Claim:
    client = Client(company_id=company.id, name=f"Client of {claim_number} {status}")
    patient = add_patient(session, company)
    session.add(client)
    session.flush()
    claim = Claim(
        company_id=company.id,
        patient_id=patient.id,
        client_id=client.id,
        claim_number=claim_number,
        status=status,
    )
    session.add(claim)
    session.flush()
    return claim


def new_appointment(claim: Claim, scheduled_at: datetime, file_number: str = "F-1") -> Appointment:
    return Appointment(
        company_id=claim.company_id,
        patient_id=claim.patient_id,
        claim_id=claim.id,
        file_number=file_number,
        scheduled_at=scheduled_at,
        timezone="America/New_York",
    )


def test_a_new_patient_is_active_with_qa_not_done(session: Session) -> None:
    patient = add_patient(session, add_company(session))

    assert patient.is_active
    assert patient.qa_status == "Not Done"
    assert patient.created_at.tzinfo is not None


def test_two_active_patients_of_a_company_cannot_share_a_cell_phone(session: Session) -> None:
    company = add_company(session)
    add_patient(session, company, PHONE)

    with pytest.raises(IntegrityError):
        add_patient(session, company, "+1 555 010 0001")


def test_a_changed_cell_phone_is_checked_too(session: Session) -> None:
    company = add_company(session)
    add_patient(session, company, PHONE)
    other = add_patient(session, company, "(555) 010-0002")

    other.cell_phone = PHONE

    with pytest.raises(IntegrityError):
        session.flush()


def test_a_cell_phone_can_repeat_for_inactive_patients_and_other_companies(
    session: Session,
) -> None:
    company = add_company(session)
    add_patient(session, company, PHONE)
    add_patient(session, company, PHONE, is_active=False)
    add_patient(session, company, PHONE, is_active=False)
    add_patient(session, add_company(session, "Other"), PHONE)

    assert session.query(Patient).count() == 4


def test_a_claim_number_is_unique_in_its_company_only(session: Session) -> None:
    company = add_company(session)
    add_claim(session, company)
    add_claim(session, add_company(session, "Other"))

    claim = session.query(Claim).filter_by(company_id=company.id).one()
    session.add(
        Claim(
            company_id=company.id,
            patient_id=claim.patient_id,
            client_id=claim.client_id,
            claim_number=claim.claim_number,
        ),
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_claim_is_open_or_close(session: Session) -> None:
    company = add_company(session)
    add_claim(session, company, "C-1", "Close")

    with pytest.raises(IntegrityError):
        add_claim(session, company, "C-2", "Pending")


def test_a_dropdown_value_is_unique_within_its_type(session: Session) -> None:
    session.add(StaticCode(type="one", code="OTHER", label="Other", sort_order=1))
    session.add(StaticCode(type="two", code="OTHER", label="Other", sort_order=1))
    session.flush()

    session.add(StaticCode(type="one", code="OTHER", label="Again", sort_order=2))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_restricted_vendor_needs_a_reason(session: Session) -> None:
    company = add_company(session)
    patient = add_patient(session, company)
    vendor = Vendor(company_id=company.id, name="Vendor")
    session.add(vendor)
    session.flush()

    session.add(PatientRestrictedVendor(patient_id=patient.id, vendor_id=vendor.id, reason=""))
    with pytest.raises(IntegrityError):
        session.flush()


def test_an_appointment_is_stored_in_utc_with_its_timezone_name(session: Session) -> None:
    claim = add_claim(session, add_company(session))
    local = datetime(2027, 1, 4, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
    appointment = new_appointment(claim, local)
    session.add(appointment)
    session.commit()

    session.refresh(appointment)

    assert appointment.scheduled_at == datetime(2027, 1, 4, 14, 30, tzinfo=UTC)
    assert appointment.scheduled_at.utcoffset() == timedelta(0)
    assert appointment.timezone == "America/New_York"


def test_an_appointment_time_without_a_timezone_is_refused(session: Session) -> None:
    claim = add_claim(session, add_company(session))
    session.add(new_appointment(claim, datetime(2027, 1, 4, 9, 30)))

    with pytest.raises(StatementError, match="must have a timezone"):
        session.flush()


def test_an_unknown_timezone_name_is_refused() -> None:
    with pytest.raises(ZoneInfoNotFoundError):
        Appointment(timezone="Nowhere/Unknown")


def test_a_file_number_is_unique(session: Session) -> None:
    claim = add_claim(session, add_company(session))
    moment = datetime(2027, 1, 4, 14, 30, tzinfo=UTC)
    session.add(new_appointment(claim, moment))
    session.flush()

    session.add(new_appointment(claim, moment))
    with pytest.raises(IntegrityError):
        session.flush()
