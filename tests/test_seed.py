from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import NO_CHOICE, Client, Company, Contact, RateSheet, StaticCode
from app.seed import read_static_codes, seed

VALUES_PER_TYPE = {
    "address_type": 6,
    "authorization_type": 7,
    "cancellation_reason": 6,
    "category_high_priority": 10,
    "category_normal_priority": 22,
    "certification_type": 4,
    "gender": 3,
    "interpreter_type": 5,
    "sent_by": 9,
    "sent_via": 7,
    "service_status": 13,
    "vehicle_type": 12,
}
TEST_DATA_MODELS: tuple[type[Base], ...] = (Company, Client, Contact, RateSheet)


def stored_test_data(session: Session) -> list[int | None]:
    """The number of companies, clients, contacts and rate sheets."""
    return [session.scalar(select(func.count()).select_from(model)) for model in TEST_DATA_MODELS]


def stored_values_per_type(session: Session) -> dict[str, int]:
    return dict(Counter(session.scalars(select(StaticCode.type))))


def test_the_seed_file_repeats_no_code_or_label_within_a_type() -> None:
    values = read_static_codes()

    assert len({(value.type, value.code) for value in values}) == len(values)
    assert len({(value.type, value.label) for value in values}) == len(values)


def test_the_default_gender_of_a_patient_is_a_dropdown_value() -> None:
    genders = [(value.code, value.label) for value in read_static_codes() if value.type == "gender"]

    assert genders == [(NO_CHOICE, "No Choice"), ("MALE", "Male"), ("FEMALE", "Female")]


def test_the_first_run_adds_the_dropdown_values_and_the_test_client(session: Session) -> None:
    added = seed(session, include_test_data=True)

    assert stored_values_per_type(session) == VALUES_PER_TYPE
    assert stored_test_data(session) == [1, 1, 1, 1]
    assert session.scalars(select(RateSheet)).one().is_active
    assert added == sum(VALUES_PER_TYPE.values()) + 4


def test_the_second_run_adds_nothing(session: Session) -> None:
    seed(session, include_test_data=True)
    session.commit()

    assert seed(session, include_test_data=True) == 0
    assert stored_values_per_type(session) == VALUES_PER_TYPE
    assert stored_test_data(session) == [1, 1, 1, 1]


def test_a_value_that_is_missing_is_added_back(session: Session) -> None:
    seed(session, include_test_data=False)
    session.delete(session.scalars(select(StaticCode).where(StaticCode.code == "SUV")).one())
    session.flush()

    assert seed(session, include_test_data=False) == 1


def test_production_gets_no_test_data(session: Session) -> None:
    seed(session, include_test_data=False)

    assert stored_values_per_type(session) == VALUES_PER_TYPE
    assert stored_test_data(session) == [0, 0, 0, 0]


def test_values_keep_the_order_of_the_file(session: Session) -> None:
    seed(session, include_test_data=False)

    labels = session.scalars(
        select(StaticCode.label)
        .where(StaticCode.type == "certification_type")
        .order_by(StaticCode.sort_order),
    ).all()

    assert labels == ["Court", "Medical", "Administrative Certified", "Qualified Non-Certified"]
