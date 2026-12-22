"""The records of the BRD data table, and the few records they refer to.

Columns that hold a dropdown value store the code of a tbl_static_code row. The reasons for the
shape of these tables are in docs/adr/0002-data-model-and-encryption.md.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.database import Base, UtcDateTime
from app.encryption import EncryptedDate, EncryptedString, active_cipher


def _now() -> datetime:
    return datetime.now(UTC)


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
    __table_args__ = (UniqueConstraint("company_id", "name", name="uq_tbl_client_company_name"),)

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
    email: Mapped[str | None] = mapped_column(EncryptedString)
    cell_phone: Mapped[str | None] = mapped_column(EncryptedString)
    cell_phone_lookup: Mapped[str | None] = mapped_column(String(64))
    landline: Mapped[str | None] = mapped_column(EncryptedString)
    date_of_birth: Mapped[date | None] = mapped_column(EncryptedDate)
    employer: Mapped[str | None] = mapped_column(EncryptedString)
    notes: Mapped[str | None] = mapped_column(EncryptedString)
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
    authorization_from: Mapped[date | None] = mapped_column(Date)
    authorization_to: Mapped[date | None] = mapped_column(Date)
    # A list of codes. Assign a new list to change it: changes in place are not saved.
    authorization_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    vehicle_type: Mapped[str | None] = mapped_column(String(64))
    is_rideshare: Mapped[bool] = mapped_column(default=False)
    is_avo_next: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="Open")
    notes: Mapped[str | None] = mapped_column(EncryptedString)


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
    line_1: Mapped[str] = mapped_column(String(255))
    line_2: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(64))
    postal_code: Mapped[str] = mapped_column(String(16))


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
    """A vendor the patient prefers, for every trip or only for one route."""

    __tablename__ = "tbl_patient_preferred_vendor"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("tbl_patient.id"), index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("tbl_vendor.id"))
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
