"""The migration and seed commands the image runs, on a new database (AC-3) and again (AC-4)."""

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.models import Client, Contact, StaticCode
from tests.processes import run_module
from tests.test_migrations import BRD_TABLES

# Written out here, not read from the seed file, so that a wrong seed file fails.
BRD_LABELS = {
    "address_type": ["Home", "Doctor", "IME", "Work", "Physical Therapy", "MRI"],
    "authorization_type": [
        "Transportation",
        "Interpretation",
        "Teleconference",
        "Written Translation",
        "Virtual Translation",
        "Travel Flight",
        "Travel Hotel",
    ],
    "cancellation_reason": [
        "Cancelled By Client",
        "Cancelled By Patient",
        "Cancelled By Other",
        "No Provider Found",
        "Duplicate Appointment",
        "Quote Denied",
    ],
    "category_high_priority": [
        "IME",
        "AME",
        "FCE",
        "QME",
        "Surgery",
        "Pre-Op",
        "Post-Op",
        "Legal",
        "Deposition",
        "Other",
    ],
    "category_normal_priority": [
        "Doctor",
        "Orthopedic",
        "X-Ray",
        "MRI",
        "CT Scan",
        "Testing",
        "Prescription",
        "Home Visit",
        "Physical Therapy",
        "Work",
        "Home",
        "Psychologist",
        "Psychiatrist",
        "Airport",
        "Occupational Therapy",
        "Pain Management",
        "Lab",
        "Pharmacy",
        "DX",
        "PT",
        "Do Not Know",
        "Other",
    ],
    "certification_type": [
        "Court",
        "Medical",
        "Administrative Certified",
        "Qualified Non-Certified",
    ],
    "gender": ["No Choice", "Male", "Female"],
    "interpreter_type": [
        "On-Site",
        "Telephonic",
        "Written Translation",
        "Translation Travel",
        "Virtual Translation",
    ],
    "sent_by": [
        "Nurse Case Manager",
        "Adjuster",
        "Patient",
        "Appointment Facility",
        "Assisting/Covering Adjuster",
        "Field Case Manager",
        "Attorney for Patient",
        "Attorney for Client",
        "Other",
    ],
    "sent_via": ["Call", "Email", "Fax", "Portal", "Jarvis", "HES", "CareIQ"],
    "service_status": [
        "Unassigned",
        "Assigned",
        "PO Created",
        "PO Sent",
        "Accepted",
        "Scheduled",
        "Started",
        "Completed",
        "Invoiced",
        "Finalized",
        "Cancelled",
        "Rejected",
        "Unsuccessful",
    ],
    "vehicle_type": [
        "SUV",
        "MUV",
        "Sedan",
        "Wheel Chair",
        "Stretcher",
        "ALS",
        "BLS",
        "Travel Flight",
        "Bus",
        "Boat",
        "Air Ambulance",
        "Travel Hotel",
    ],
}


def set_up_database(environ: dict[str, str]) -> None:
    for arguments in (("alembic", "upgrade", "head"), ("app", "seed")):
        result = run_module(arguments, environ)
        assert result.returncode == 0, result.stderr


def stored_rows(database_url: str) -> dict[str, list[str]]:
    """Every row of every table."""
    engine = create_engine(database_url)
    with engine.connect() as connection:
        rows = {
            table: sorted(repr(row) for row in connection.execute(text(f"SELECT * FROM {table}")))
            for table in inspect(connection).get_table_names()
        }
    engine.dispose()
    return rows


def test_a_new_database_gets_the_brd_tables_and_dropdown_values(environ: dict[str, str]) -> None:
    set_up_database(environ)

    assert set(stored_rows(environ["DATABASE_URL"])) >= BRD_TABLES
    engine = create_engine(environ["DATABASE_URL"])
    labels: dict[str, list[str]] = {}
    with Session(engine) as session:
        for value in session.scalars(select(StaticCode).order_by(StaticCode.sort_order)):
            labels.setdefault(value.type, []).append(value.label)
    engine.dispose()
    assert labels == BRD_LABELS


def test_a_new_database_gets_one_test_client_with_one_contact(environ: dict[str, str]) -> None:
    set_up_database(environ)

    engine = create_engine(environ["DATABASE_URL"])
    with Session(engine) as session:
        client = session.scalars(select(Client)).one()
        contact = session.scalars(select(Contact)).one()
        assert contact.client_id == client.id
    engine.dispose()


def test_running_the_migrations_and_seeds_again_changes_no_row(environ: dict[str, str]) -> None:
    set_up_database(environ)
    first = stored_rows(environ["DATABASE_URL"])

    set_up_database(environ)

    assert len(first["tbl_static_code"]) == sum(len(labels) for labels in BRD_LABELS.values())
    assert stored_rows(environ["DATABASE_URL"]) == first
