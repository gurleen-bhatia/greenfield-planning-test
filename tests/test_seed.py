from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Client, Company, Contact, RateSheet, StaticCode
from app.seed import read_static_codes, seed

VALUES_PER_TYPE = {
    "address_type": 6,
    "authorization_type": 7,
    "cancellation_reason": 6,
    "category_high_priority": 10,
    "category_normal_priority": 22,
    "certification_type": 4,
    "interpreter_type": 5,
    "sent_by": 9,
    "sent_via": 7,
    "service_status": 13,
    "vehicle_type": 12,
}
TEST_RECORDS: tuple[type[Base], ...] = (Company, Client, Contact, RateSheet)


def test_records(session: Session) -> list[int | None]:
    """The number of companies, clients, contacts and rate sheets."""
    return [session.scalar(select(func.count()).select_from(model)) for model in TEST_RECORDS]


def stored_values_per_type(session: Session) -> dict[str, int]:
    return dict(Counter(session.scalars(select(StaticCode.type))))


def test_the_seed_file_repeats_no_code_or_label_within_a_type() -> None:
    values = read_static_codes()

    assert len({(value.type, value.code) for value in values}) == len(values)
    assert len({(value.type, value.label) for value in values}) == len(values)
