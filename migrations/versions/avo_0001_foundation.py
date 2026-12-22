"""Create the records of the BRD data table."""

from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _id() -> sa.Column[int]:
    return sa.Column("id", sa.Integer(), primary_key=True)


def _reference(name: str, table: str, nullable: bool = False) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id"), nullable=nullable)


def _key_reference(name: str, table: str) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id"), primary_key=True)


def _moment(name: str, nullable: bool = False) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _encrypted(name: str, nullable: bool = True) -> sa.Column[str]:
    """A column that holds ciphertext, which is longer than the value."""
    return sa.Column(name, sa.Text(), nullable=nullable)


def _flag(name: str) -> sa.Column[bool]:
    return sa.Column(name, sa.Boolean(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "tbl_static_code",
        _id(),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("type", "code", name="uq_tbl_static_code_type_code"),
    )
    op.create_table(
        "tbl_company",
        _id(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.UniqueConstraint("name", name="uq_tbl_company_name"),
    )
    op.create_table(
        "tbl_client",
        _id(),
        _reference("company_id", "tbl_company"),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("priority_contact_type", sa.String(64), nullable=True),
        sa.UniqueConstraint("company_id", "name", name="uq_tbl_client_company_name"),
    )
    op.create_table(
        "tbl_contact",
        _id(),
        _reference("client_id", "tbl_client"),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("contact_type", sa.String(64), nullable=True),
        sa.UniqueConstraint("client_id", "email", name="uq_tbl_contact_client_email"),
    )
    op.create_table(
        "tbl_rate_sheet",
        _id(),
        _reference("client_id", "tbl_client"),
        sa.Column("name", sa.String(255), nullable=False),
        _flag("is_active"),
        sa.UniqueConstraint("client_id", "name", name="uq_tbl_rate_sheet_client_name"),
    )
    op.create_table(
        "tbl_vendor",
        _id(),
        _reference("company_id", "tbl_company"),
        sa.Column("name", sa.String(255), nullable=False),
        _flag("is_active"),
        sa.UniqueConstraint("company_id", "name", name="uq_tbl_vendor_company_name"),
    )

    op.create_table(
        "tbl_patient",
        _id(),
        _reference("company_id", "tbl_company"),
        _encrypted("first_name", nullable=False),
        _encrypted("middle_initial"),
        _encrypted("last_name", nullable=False),
        _encrypted("cell_phone"),
        sa.Column("cell_phone_lookup", sa.String(64), nullable=True),
        _flag("is_cell_preferred_contact"),
        _encrypted("email"),
        _flag("is_email_preferred_contact"),
        _encrypted("landline"),
        sa.Column("landline_extension", sa.String(10), nullable=True),
        _encrypted("employer"),
        _encrypted("date_of_birth"),
        sa.Column("height", sa.String(20), nullable=True),
        sa.Column("weight", sa.String(20), nullable=True),
        sa.Column("gender", sa.String(64), nullable=False),
        sa.Column("preferred_provider_gender", sa.String(64), nullable=False),
        sa.Column("preferred_language", sa.String(45), nullable=False),
        _flag("is_non_english_driver_requested"),
        _encrypted("important_information"),
        _encrypted("special_instructions"),
        _flag("send_text_messages"),
        _flag("is_same_provider_authorized"),
        _flag("is_hotlisted"),
        sa.Column("qa_status", sa.String(64), nullable=False),
        _flag("is_active"),
        _moment("created_at"),
        _moment("updated_at"),
    )
    op.create_index(
        "uq_tbl_patient_active_cell_phone",
        "tbl_patient",
        ["company_id", "cell_phone_lookup"],
        unique=True,
        postgresql_where=sa.text("is_active"),
        sqlite_where=sa.text("is_active"),
    )

    op.create_table(
        "tbl_claim",
        _id(),
        _reference("company_id", "tbl_company"),
        _reference("patient_id", "tbl_patient"),
        sa.Column("claim_number", sa.String(30), nullable=False),
        _reference("client_id", "tbl_client"),
        _reference("adjuster_id", "tbl_contact", nullable=True),
        _reference("nurse_case_manager_id", "tbl_contact", nullable=True),
        _reference("field_case_manager_id", "tbl_contact", nullable=True),
        _reference("other_manager_id", "tbl_contact", nullable=True),
        sa.Column("injury_date", sa.Date(), nullable=True),
        sa.Column("injury_description", sa.Text(), nullable=True),
        sa.Column("authorization_from", sa.Date(), nullable=False),
        sa.Column("authorization_to", sa.Date(), nullable=False),
        sa.Column("authorization_types", sa.JSON(), nullable=False),
        sa.Column("vehicle_type", sa.String(64), nullable=True),
        _flag("is_rideshare"),
        _flag("is_avo_next"),
        sa.Column("status", sa.String(16), nullable=False),
        _encrypted("notes"),
        _encrypted("special_instructions"),
        _moment("created_at"),
        _moment("updated_at"),
        sa.UniqueConstraint("company_id", "claim_number", name="uq_tbl_claim_company_claim_number"),
        sa.CheckConstraint("status IN ('Open', 'Close')", name="ck_tbl_claim_status"),
    )
    op.create_index("ix_tbl_claim_patient_id", "tbl_claim", ["patient_id"])
    op.create_table(
        "tbl_claim_contact_notification",
        _id(),
        _reference("claim_id", "tbl_claim"),
        _reference("contact_id", "tbl_contact"),
        _flag("on_scheduled"),
        _flag("on_cancelled"),
        sa.UniqueConstraint(
            "claim_id",
            "contact_id",
            name="uq_tbl_claim_contact_notification_claim_contact",
        ),
    )

    op.create_table(
        "tbl_address",
        _id(),
        sa.Column("address_type", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        _encrypted("phone"),
        sa.Column("phone_extension", sa.String(10), nullable=True),
        sa.Column("street_address_1", sa.String(60), nullable=False),
        sa.Column("street_address_2", sa.String(60), nullable=True),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("state", sa.String(64), nullable=False),
        sa.Column("zip_code", sa.String(10), nullable=False),
        sa.Column("number_of_stairs", sa.Integer(), nullable=True),
        _flag("is_ramp_required"),
        _flag("is_wait_time_authorized"),
        _flag("is_verified"),
    )
    op.create_table(
        "tbl_patient_x_address",
        _key_reference("patient_id", "tbl_patient"),
        _key_reference("address_id", "tbl_address"),
        _flag("is_home"),
    )
    op.create_table(
        "tbl_patient_x_language",
        _key_reference("patient_id", "tbl_patient"),
        sa.Column("language", sa.String(64), primary_key=True),
    )
    op.create_table(
        "tbl_patient_preferred_vendor",
        _id(),
        _reference("patient_id", "tbl_patient"),
        _reference("vendor_id", "tbl_vendor"),
        sa.Column("kind", sa.String(16), nullable=False),
        _reference("pickup_address_id", "tbl_address", nullable=True),
        _reference("drop_address_id", "tbl_address", nullable=True),
        sa.CheckConstraint(
            "(kind = 'Interpretation' AND pickup_address_id IS NULL AND drop_address_id IS NULL)"
            " OR (kind = 'Route' AND pickup_address_id IS NOT NULL"
            " AND drop_address_id IS NOT NULL)",
            name="ck_tbl_patient_preferred_vendor_kind",
        ),
    )
    op.create_index(
        "ix_tbl_patient_preferred_vendor_patient_id",
        "tbl_patient_preferred_vendor",
        ["patient_id"],
    )
    op.create_table(
        "tbl_patient_restrict_vendor",
        _key_reference("patient_id", "tbl_patient"),
        _key_reference("vendor_id", "tbl_vendor"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.CheckConstraint("reason <> ''", name="ck_tbl_patient_restrict_vendor_reason"),
    )

    op.create_table(
        "tbl_appointment",
        _id(),
        _reference("company_id", "tbl_company"),
        _reference("patient_id", "tbl_patient"),
        _reference("claim_id", "tbl_claim"),
        sa.Column("file_number", sa.String(32), nullable=False),
        _moment("scheduled_at"),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("services", sa.JSON(), nullable=False),
        sa.Column("transport_status", sa.String(64), nullable=True),
        sa.Column("interpretation_status", sa.String(64), nullable=True),
        sa.Column("sub_status", sa.String(64), nullable=True),
        sa.Column("draft_status", sa.String(64), nullable=True),
        _flag("is_rush"),
        _moment("created_at"),
        _moment("updated_at"),
        sa.UniqueConstraint("file_number", name="uq_tbl_appointment_file_number"),
    )
    op.create_index("ix_tbl_appointment_patient_id", "tbl_appointment", ["patient_id"])
    op.create_index("ix_tbl_appointment_claim_id", "tbl_appointment", ["claim_id"])
    op.create_table(
        "tbl_appointment_trip",
        _id(),
        _reference("appointment_id", "tbl_appointment"),
        sa.Column("leg_number", sa.Integer(), nullable=False),
        _reference("pickup_address_id", "tbl_address"),
        _reference("drop_address_id", "tbl_address"),
        _moment("pickup_at", nullable=True),
        sa.Column("distance_miles", sa.Numeric(8, 2), nullable=True),
        sa.Column("travel_minutes", sa.Integer(), nullable=True),
        sa.UniqueConstraint("appointment_id", "leg_number", name="uq_tbl_appointment_trip_leg"),
    )


def downgrade() -> None:
    for table in (
        "tbl_appointment_trip",
        "tbl_appointment",
        "tbl_patient_restrict_vendor",
        "tbl_patient_preferred_vendor",
        "tbl_patient_x_language",
        "tbl_patient_x_address",
        "tbl_address",
        "tbl_claim_contact_notification",
        "tbl_claim",
        "tbl_patient",
        "tbl_vendor",
        "tbl_rate_sheet",
        "tbl_contact",
        "tbl_client",
        "tbl_company",
        "tbl_static_code",
    ):
        op.drop_table(table)
