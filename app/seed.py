"""Seed data: the BRD dropdown values and, outside production, one test client.

Every function adds only what is missing, so running the seeds again adds nothing.
"""

import csv
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Client, Company, Contact, RateSheet, StaticCode

STATIC_CODES_FILE = Path(__file__).parent / "seed_data" / "static_codes.csv"

TEST_COMPANY = "AVO Test Company"
TEST_CLIENT = "AVO Test Client"
TEST_CONTACT_EMAIL = "test.contact@example.com"
TEST_RATE_SHEET = "AVO Test Rate Sheet"


class DropdownValue(NamedTuple):
    type: str
    code: str
    label: str
    sort_order: int


def read_static_codes(path: Path = STATIC_CODES_FILE) -> list[DropdownValue]:
    """Read the type, code and label of each value. Its place within its type is its sort order."""
    seen: Counter[str] = Counter()
    values = []
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            seen[row["type"]] += 1
            values.append(
                DropdownValue(row["type"], row["code"], row["label"], seen[row["type"]]),
            )
    return values


def seed(session: Session, *, include_test_data: bool) -> int:
    """Add the missing seed records and return how many were added. The caller commits."""
    added = _seed_static_codes(session)
    if include_test_data:
        added += _seed_test_client(session)
    return added


def _seed_static_codes(session: Session) -> int:
    rows = session.execute(select(StaticCode.type, StaticCode.code))
    existing = {(row.type, row.code) for row in rows}
    missing = [value for value in read_static_codes() if (value.type, value.code) not in existing]
    session.add_all(StaticCode(**value._asdict()) for value in missing)
    session.flush()
    return len(missing)


def _seed_test_client(session: Session) -> int:
    added = 0

    company = session.scalar(select(Company).where(Company.name == TEST_COMPANY))
    if company is None:
        company = Company(name=TEST_COMPANY)
        session.add(company)
        session.flush()
        added += 1

    client = session.scalar(
        select(Client).where(Client.company_id == company.id, Client.name == TEST_CLIENT),
    )
    if client is None:
        client = Client(company_id=company.id, name=TEST_CLIENT)
        session.add(client)
        session.flush()
        added += 1

    contacts = select(Contact.id).where(Contact.client_id == client.id).limit(1)
    if session.scalar(contacts) is None:
        session.add(
            Contact(
                client_id=client.id,
                first_name="Test",
                last_name="Contact",
                email=TEST_CONTACT_EMAIL,
            ),
        )
        added += 1

    rate_sheets = select(RateSheet.id).where(RateSheet.client_id == client.id).limit(1)
    if session.scalar(rate_sheets) is None:
        session.add(RateSheet(client_id=client.id, name=TEST_RATE_SHEET, is_active=True))
        added += 1

    session.flush()
    return added
