"""The records of the BRD data table, and the few records they refer to.

Columns that hold a dropdown value store the code of a tbl_static_code row. A column that holds a
fixed status text is not a dropdown and has no such row: Patient.qa_status, which starts as
"Not Done", and Claim.status, which is "Open" or "Close". The reasons for the shape of these tables
are in docs/adr/0002-data-model-and-encryption.md, and those for the users, their sessions and the
audit entries in docs/adr/0003-access-control.md.
"""

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.database import Base, UtcDateTime
from app.encryption import EncryptedDate, EncryptedString, active_cipher

NO_CHOICE = "NO_CHOICE"


def _now() -> datetime:
    return datetime.now(UTC)


def normalise_email(email: str) -> str:
    """The form in which the email of a user is stored and looked up."""
    return email.strip().lower()


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now, onupdate=_now)


class StaticCode(Base):
    """One value of one dropdown."""

    __tablename__ = "tbl_static_code"
    __table_args__ = (UniqueConstraint("type", "code", name="uq_tbl_static_code_type_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(64))
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(255))
    sort_order: Mapped[int]


class Company(Base):
    __tablename__ = "tbl_company"
    __table_args__ = (UniqueConstraint("name", name="uq_tbl_company_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))


class Client(Base):
    __tablename__ = "tbl_client"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_tbl_client_company_name"),
        # Lets a user refer to a client and its company together.
        Index("uq_tbl_client_id_company_id", "id", "company_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    name: Mapped[str] = mapped_column(String(255))
    priority_contact_type: Mapped[str | None] = mapped_column(String(64))


class Contact(Base):
    """A person who works for a client, such as an adjuster or a case manager."""

    __tablename__ = "tbl_contact"
    __table_args__ = (UniqueConstraint("client_id", "email", name="uq_tbl_contact_client_email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("tbl_client.id"))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    contact_type: Mapped[str | None] = mapped_column(String(64))


class RateSheet(Base):
    __tablename__ = "tbl_rate_sheet"
    __table_args__ = (UniqueConstraint("client_id", "name", name="uq_tbl_rate_sheet_client_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("tbl_client.id"))
    name: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)


class Vendor(Base):
    __tablename__ = "tbl_vendor"
    __table_args__ = (UniqueConstraint("company_id", "name", name="uq_tbl_vendor_company_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    name: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)


class Patient(Timestamps, Base):
    __tablename__ = "tbl_patient"
    __table_args__ = (
        # Rule P2: a cell phone belongs to one active patient of a company.
        Index(
            "uq_tbl_patient_active_cell_phone",
            "company_id",
            "cell_phone_lookup",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    first_name: Mapped[str] = mapped_column(EncryptedString)
    middle_initial: Mapped[str | None] = mapped_column(EncryptedString)
    last_name: Mapped[str] = mapped_column(EncryptedString)
    cell_phone: Mapped[str | None] = mapped_column(EncryptedString)
    cell_phone_lookup: Mapped[str | None] = mapped_column(String(64))
    is_cell_preferred_contact: Mapped[bool] = mapped_column(default=False)
    email: Mapped[str | None] = mapped_column(EncryptedString)
    is_email_preferred_contact: Mapped[bool] = mapped_column(default=False)
    landline: Mapped[str | None] = mapped_column(EncryptedString)
    landline_extension: Mapped[str | None] = mapped_column(EncryptedString)
    employer: Mapped[str | None] = mapped_column(EncryptedString)
    date_of_birth: Mapped[date | None] = mapped_column(EncryptedDate)
    height: Mapped[str | None] = mapped_column(String(20))
    weight: Mapped[str | None] = mapped_column(String(20))
    gender: Mapped[str] = mapped_column(String(64), default=NO_CHOICE)
    preferred_provider_gender: Mapped[str] = mapped_column(String(64), default=NO_CHOICE)
    preferred_language: Mapped[str] = mapped_column(String(45))
    is_non_english_driver_requested: Mapped[bool] = mapped_column(default=False)
    important_information: Mapped[str | None] = mapped_column(EncryptedString)
    special_instructions: Mapped[str | None] = mapped_column(EncryptedString)
    send_text_messages: Mapped[bool] = mapped_column(default=True)
    # One provider may both drive the patient and interpret.
    is_same_provider_authorized: Mapped[bool] = mapped_column(default=False)
    is_hotlisted: Mapped[bool] = mapped_column(default=False)
    # A status text, not the code of a dropdown value.
    qa_status: Mapped[str] = mapped_column(String(64), default="Not Done")
    is_active: Mapped[bool] = mapped_column(default=True)

    @validates("cell_phone")
    def _keep_lookup_in_step(self, _key: str, value: str | None) -> str | None:
        self.cell_phone_lookup = None if value is None else active_cipher().phone_lookup(value)
        return value


class Claim(Timestamps, Base):
    __tablename__ = "tbl_claim"
    __table_args__ = (
        # Rule P3: a claim number is unique in the company.
        UniqueConstraint("company_id", "claim_number", name="uq_tbl_claim_company_claim_number"),
        CheckConstraint("status IN ('Open', 'Close')", name="ck_tbl_claim_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), index=True)
    claim_number: Mapped[str] = mapped_column(String(30))
    client_id: Mapped[int] = mapped_column(ForeignKey("tbl_client.id"))
    adjuster_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_contact.id"))
    nurse_case_manager_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_contact.id"))
    field_case_manager_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_contact.id"))
    other_manager_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_contact.id"))
    injury_date: Mapped[date | None] = mapped_column(Date)
    injury_description: Mapped[str | None] = mapped_column(Text)
    authorization_from: Mapped[date] = mapped_column(Date)
    authorization_to: Mapped[date] = mapped_column(Date)
    # A list of codes. Assign a new list to change it: changes in place are not saved.
    authorization_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    vehicle_type: Mapped[str | None] = mapped_column(String(64))
    is_rideshare: Mapped[bool] = mapped_column(default=False)
    is_avo_next: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="Open")
    notes: Mapped[str | None] = mapped_column(EncryptedString)
    special_instructions: Mapped[str | None] = mapped_column(EncryptedString)


class ClaimContactNotification(Base):
    """Whether a contact is told when an appointment of the claim is scheduled or cancelled."""

    __tablename__ = "tbl_claim_contact_notification"
    __table_args__ = (
        UniqueConstraint(
            "claim_id",
            "contact_id",
            name="uq_tbl_claim_contact_notification_claim_contact",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("tbl_claim.id"))
    contact_id: Mapped[int] = mapped_column(ForeignKey("tbl_contact.id"))
    on_scheduled: Mapped[bool] = mapped_column(default=False)
    on_cancelled: Mapped[bool] = mapped_column(default=False)


class Address(Base):
    __tablename__ = "tbl_address"

    id: Mapped[int] = mapped_column(primary_key=True)
    address_type: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(EncryptedString)
    phone_extension: Mapped[str | None] = mapped_column(EncryptedString)
    street_address_1: Mapped[str] = mapped_column(String(60))
    street_address_2: Mapped[str | None] = mapped_column(String(60))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(64))
    zip_code: Mapped[str] = mapped_column(String(10))
    number_of_stairs: Mapped[int | None]
    is_ramp_required: Mapped[bool] = mapped_column(default=False)
    is_wait_time_authorized: Mapped[bool] = mapped_column(default=False)
    is_verified: Mapped[bool] = mapped_column(default=False)

    @validates("zip_code")
    def _zip_or_zip_plus_4(self, _key: str, value: str) -> str:
        if not re.fullmatch(r"[0-9]{5}(-[0-9]{4})?", value):
            raise ValueError("a zip code has 5 digits, or 5 digits, a hyphen and 4 digits")
        return value


class PatientAddress(Base):
    __tablename__ = "tbl_patient_x_address"

    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), primary_key=True)
    address_id: Mapped[int] = mapped_column(ForeignKey("tbl_address.id"), primary_key=True)
    is_home: Mapped[bool] = mapped_column(default=False)


class PatientLanguage(Base):
    __tablename__ = "tbl_patient_x_language"

    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), primary_key=True)
    language: Mapped[str] = mapped_column(String(64), primary_key=True)


class PatientPreferredVendor(Base):
    """A vendor the patient prefers: for interpretation, or for one pickup and drop route."""

    __tablename__ = "tbl_patient_preferred_vendor"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'Interpretation' AND pickup_address_id IS NULL AND drop_address_id IS NULL)"
            " OR (kind = 'Route' AND pickup_address_id IS NOT NULL"
            " AND drop_address_id IS NOT NULL)",
            name="ck_tbl_patient_preferred_vendor_kind",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("tbl_vendor.id"))
    kind: Mapped[str] = mapped_column(String(16))
    pickup_address_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_address.id"))
    drop_address_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_address.id"))


class PatientRestrictedVendor(Base):
    __tablename__ = "tbl_patient_restrict_vendor"
    __table_args__ = (
        CheckConstraint("reason <> ''", name="ck_tbl_patient_restrict_vendor_reason"),
    )

    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), primary_key=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("tbl_vendor.id"), primary_key=True)
    reason: Mapped[str] = mapped_column(Text)


class Appointment(Timestamps, Base):
    __tablename__ = "tbl_appointment"
    __table_args__ = (UniqueConstraint("file_number", name="uq_tbl_appointment_file_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("tbl_claim.id"), index=True)
    file_number: Mapped[str] = mapped_column(String(32))
    # Rule A10: the moment in UTC, and the timezone it is shown in, such as America/New_York.
    scheduled_at: Mapped[datetime] = mapped_column(UtcDateTime)
    timezone: Mapped[str] = mapped_column(String(64))
    # A list of codes. Assign a new list to change it: changes in place are not saved.
    services: Mapped[list[str]] = mapped_column(JSON, default=list)
    transport_status: Mapped[str | None] = mapped_column(String(64))
    interpretation_status: Mapped[str | None] = mapped_column(String(64))
    sub_status: Mapped[str | None] = mapped_column(String(64))
    draft_status: Mapped[str | None] = mapped_column(String(64))
    is_rush: Mapped[bool] = mapped_column(default=False)

    @validates("timezone")
    def _known_timezone(self, _key: str, value: str) -> str:
        ZoneInfo(value)
        return value


class AppointmentTrip(Base):
    """One leg of the transport for an appointment."""

    __tablename__ = "tbl_appointment_trip"
    __table_args__ = (
        UniqueConstraint("appointment_id", "leg_number", name="uq_tbl_appointment_trip_leg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("tbl_appointment.id"))
    leg_number: Mapped[int]
    pickup_address_id: Mapped[int] = mapped_column(ForeignKey("tbl_address.id"))
    drop_address_id: Mapped[int] = mapped_column(ForeignKey("tbl_address.id"))
    pickup_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    distance_miles: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    travel_minutes: Mapped[int | None]


class User(Timestamps, Base):
    """A person who signs in: a CSR of the company, or a user of one of its clients."""

    __tablename__ = "tbl_user"
    __table_args__ = (
        UniqueConstraint("email", name="uq_tbl_user_email"),
        # Together with the company, so that the client is one of the same company.
        ForeignKeyConstraint(
            ["client_id", "company_id"],
            ["tbl_client.id", "tbl_client.company_id"],
        ),
        CheckConstraint(
            "(role = 'CSR' AND client_id IS NULL) OR (role = 'CLIENT' AND client_id IS NOT NULL)",
            name="ck_tbl_user_role_client",
        ),
        CheckConstraint("role = 'CSR' OR NOT has_manager_access", name="ck_tbl_user_manager"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    client_id: Mapped[int | None]
    email: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    has_manager_access: Mapped[bool] = mapped_column(default=False)
    has_scheduling_access: Mapped[bool] = mapped_column(default=False)
    has_billing_access: Mapped[bool] = mapped_column(default=False)
    has_vendor_relations_access: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    # Wrong passwords since the last sign-in or lock.
    failed_sign_ins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UtcDateTime)

    @validates("email")
    def _normal_form(self, _key: str, value: str) -> str:
        return normalise_email(value)


class UserSession(Base):
    """One sign-in of a user. It holds a hash of the token, never the token."""

    __tablename__ = "tbl_user_session"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_tbl_user_session_token_hash"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("tbl_user.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    last_seen_at: Mapped[datetime] = mapped_column(UtcDateTime)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class AuditEntry(Base):
    """Who did what to which record, and when. It holds no patient data."""

    __tablename__ = "tbl_audit_entry"
    __table_args__ = (
        CheckConstraint(
            "action IN ('create', 'change', 'cancel', 'approve')",
            name="ck_tbl_audit_entry_action",
        ),
        CheckConstraint(
            "(actor_user_id IS NOT NULL AND actor_text IS NULL)"
            " OR (actor_user_id IS NULL AND actor_text IS NOT NULL)",
            name="ck_tbl_audit_entry_actor",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("tbl_company.id"))
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("tbl_user.id"))
    # Says who acted when it was not a signed-in user.
    actor_text: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    record_type: Mapped[str] = mapped_column(String(64))
    # Text, because the key of some records has two parts.
    record_id: Mapped[str] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)


@event.listens_for(AuditEntry, "before_update")
@event.listens_for(AuditEntry, "before_delete")
def _keep_audit_entry(_mapper: Any, _connection: Any, _entry: AuditEntry) -> None:
    raise RuntimeError("an audit entry is never changed or deleted")
