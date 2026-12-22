"""The rules, defaults and limits of the data model."""

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfoNotFoundError

import pytest
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.models import (
    Address,
    Appointment,
    Claim,
    Patient,
    PatientPreferredVendor,
    PatientRestrictedVendor,
    StaticCode,
    Vendor,
)
from tests.helpers import add_address, add_claim, add_company, add_patient

PHONE = "(555) 010-0001"


def add_patient_and_vendor(session: Session) -> tuple[Patient, Vendor]:
    company = add_company(session)
    vendor = Vendor(company_id=company.id, name="Vendor")
    session.add(vendor)
    return add_patient(session, company), vendor


def new_appointment(claim: Claim, scheduled_at: datetime, file_number: str = "F-1") -> Appointment:
    return Appointment(
        company_id=claim.company_id,
        patient_id=claim.patient_id,
        claim_id=claim.id,
        file_number=file_number,
        scheduled_at=scheduled_at,
        timezone="America/New_York",
    )


@pytest.mark.parametrize(
    ("table", "required"),
    [
        ("tbl_patient", {"first_name", "last_name", "preferred_language"}),
        ("tbl_claim", {"claim_number", "authorization_from", "authorization_to"}),
        ("tbl_address", {"address_type", "street_address_1", "city", "state", "zip_code"}),
        ("tbl_patient_preferred_vendor", {"kind"}),
    ],
)
def test_the_fields_the_brd_requires_cannot_be_null(
    engine: Engine,
    table: str,
    required: set[str],
) -> None:
    columns = inspect(engine).get_columns(table)

    assert required <= {column["name"] for column in columns if not column["nullable"]}


@pytest.mark.parametrize(
    ("table", "limits"),
    [
        (
            "tbl_patient",
            {"landline_extension": 10, "height": 20, "weight": 20, "preferred_language": 45},
        ),
        ("tbl_claim", {"claim_number": 30}),
        (
            "tbl_address",
            {
                "name": 100,
                "phone_extension": 10,
                "street_address_1": 60,
                "street_address_2": 60,
                "zip_code": 10,
            },
        ),
    ],
)
def test_columns_have_the_limits_of_the_brd_screens(
    engine: Engine,
    table: str,
    limits: dict[str, int],
) -> None:
    columns = {column["name"]: column["type"] for column in inspect(engine).get_columns(table)}

    assert {name: getattr(columns[name], "length", None) for name in limits} == limits


def test_a_new_patient_has_the_defaults_of_the_brd(session: Session) -> None:
    patient = add_patient(session, add_company(session))
    session.commit()
    session.refresh(patient)

    assert patient.is_active
    assert patient.send_text_messages
    assert patient.qa_status == "Not Done"
    assert patient.gender == "NO_CHOICE"
    assert patient.preferred_provider_gender == "NO_CHOICE"
    assert not patient.is_cell_preferred_contact
    assert not patient.is_email_preferred_contact
    assert not patient.is_non_english_driver_requested
    assert not patient.is_same_provider_authorized
    assert not patient.is_hotlisted
    assert patient.created_at.utcoffset() == timedelta(0)


def test_a_new_address_has_no_ramp_wait_time_or_verification(session: Session) -> None:
    address = add_address(session)

    assert not address.is_ramp_required
    assert not address.is_wait_time_authorized
    assert not address.is_verified
    assert address.number_of_stairs is None


@pytest.mark.parametrize("zip_code", ["12345", "12345-6789"])
def test_a_zip_code_has_5_digits_or_is_zip_plus_4(zip_code: str) -> None:
    assert Address(zip_code=zip_code).zip_code == zip_code


@pytest.mark.parametrize("zip_code", ["", "1234", "123456", "12345-", "12345-678", "ABCDE"])
def test_another_zip_code_is_refused(zip_code: str) -> None:
    with pytest.raises(ValueError, match="zip code"):
        Address(zip_code=zip_code)


def test_two_active_patients_of_a_company_cannot_share_a_cell_phone(session: Session) -> None:
    company = add_company(session)
    add_patient(session, company, cell_phone=PHONE)

    with pytest.raises(IntegrityError):
        add_patient(session, company, cell_phone="+1 555 010 0001")


def test_a_changed_cell_phone_is_checked_too(session: Session) -> None:
    company = add_company(session)
    add_patient(session, company, cell_phone=PHONE)
    other = add_patient(session, company, cell_phone="(555) 010-0002")

    other.cell_phone = PHONE

    with pytest.raises(IntegrityError):
        session.flush()


def test_a_cell_phone_can_repeat_for_inactive_patients_and_other_companies(
    session: Session,
) -> None:
    company = add_company(session)
    add_patient(session, company, cell_phone=PHONE)
    add_patient(session, company, cell_phone=PHONE, is_active=False)
    add_patient(session, company, cell_phone=PHONE, is_active=False)
    add_patient(session, add_company(session, "Other"), cell_phone=PHONE)

    assert session.query(Patient).count() == 4


def test_a_claim_number_is_unique_in_its_company_only(session: Session) -> None:
    claim = add_claim(session, add_company(session))
    add_claim(session, add_company(session, "Other"))

    session.add(
        Claim(
            company_id=claim.company_id,
            patient_id=claim.patient_id,
            client_id=claim.client_id,
            claim_number=claim.claim_number,
            authorization_from=claim.authorization_from,
            authorization_to=claim.authorization_to,
        ),
    )
    with pytest.raises(IntegrityError, match="(?i)unique"):
        session.flush()


def test_a_claim_is_open_or_close(session: Session) -> None:
    company = add_company(session)
    assert add_claim(session, company, "C-1").status == "Open"
    add_claim(session, company, "C-2", status="Close")

    with pytest.raises(IntegrityError):
        add_claim(session, company, "C-3", status="Pending")


def test_a_dropdown_value_is_unique_within_its_type(session: Session) -> None:
    session.add(StaticCode(type="one", code="OTHER", label="Other", sort_order=1))
    session.add(StaticCode(type="two", code="OTHER", label="Other", sort_order=1))
    session.flush()

    session.add(StaticCode(type="one", code="OTHER", label="Again", sort_order=2))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_vendor_is_preferred_for_interpretation_or_for_a_route(session: Session) -> None:
    patient, vendor = add_patient_and_vendor(session)
    pickup, drop = add_address(session), add_address(session)

    session.add_all(
        [
            PatientPreferredVendor(
                patient_id=patient.id,
                vendor_id=vendor.id,
                kind="Interpretation",
            ),
            PatientPreferredVendor(
                patient_id=patient.id,
                vendor_id=vendor.id,
                kind="Route",
                pickup_address_id=pickup.id,
                drop_address_id=drop.id,
            ),
        ],
    )
    session.flush()

    assert session.query(PatientPreferredVendor).count() == 2


@pytest.mark.parametrize(
    ("kind", "has_pickup"),
    [("Interpretation", True), ("Route", True), ("Route", False), ("Other", False)],
)
def test_a_preferred_vendor_needs_the_addresses_of_its_kind(
    session: Session,
    kind: str,
    has_pickup: bool,
) -> None:
    patient, vendor = add_patient_and_vendor(session)
    pickup = add_address(session)

    session.add(
        PatientPreferredVendor(
            patient_id=patient.id,
            vendor_id=vendor.id,
            kind=kind,
            pickup_address_id=pickup.id if has_pickup else None,
        ),
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_restricted_vendor_needs_a_reason(session: Session) -> None:
    patient, vendor = add_patient_and_vendor(session)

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
