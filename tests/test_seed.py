from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import NO_CHOICE, Client, Company, Contact, RateSheet, StaticCode
from app.seed import STATIC_CODES_FILE, read_static_codes, seed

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


def stored_values(session: Session) -> dict[tuple[str, str], tuple[int, str, int]]:
    """The id, label and sort order of each dropdown value, by its type and code."""
    rows = session.execute(
        select(
            StaticCode.type,
            StaticCode.code,
            StaticCode.id,
            StaticCode.label,
            StaticCode.sort_order,
        ),
    )
    return {(row.type, row.code): (row.id, row.label, row.sort_order) for row in rows}


def change_seed_file(monkeypatch: pytest.MonkeyPatch, folder: Path, old: str, new: str) -> None:
    """Seed from a copy of the seed file in which the line `old` is replaced."""
    content = STATIC_CODES_FILE.read_text(encoding="utf-8")
    assert content.count(old) == 1
    changed = folder / "static_codes.csv"
    changed.write_text(content.replace(old, new), encoding="utf-8")
    monkeypatch.setattr("app.seed.read_static_codes", lambda: read_static_codes(changed))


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


def test_a_changed_label_updates_only_its_own_row(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    seed(session, include_test_data=False)
    session.commit()
    before = stored_values(session)
    change_seed_file(monkeypatch, tmp_path, "vehicle_type,SUV,SUV\n", "vehicle_type,SUV,Large\n")

    assert seed(session, include_test_data=False) == 1
    session.commit()

    row_id, _, sort_order = before["vehicle_type", "SUV"]
    after = {**before, ("vehicle_type", "SUV"): (row_id, "Large", sort_order)}
    assert stored_values(session) == after
    assert seed(session, include_test_data=False) == 0


def test_a_value_inserted_mid_list_moves_the_values_after_it(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    seed(session, include_test_data=False)
    session.commit()
    before = stored_values(session)
    line = "certification_type,MEDICAL,Medical\n"
    change_seed_file(monkeypatch, tmp_path, line, f"{line}certification_type,NEW,New\n")

    # The new value, and the two after it.
    assert seed(session, include_test_data=False) == 3
    session.commit()

    after = stored_values(session)
    order = {code: row[2] for (kind, code), row in after.items() if kind == "certification_type"}
    assert order == {
        "COURT": 1,
        "MEDICAL": 2,
        "NEW": 3,
        "ADMINISTRATIVE_CERTIFIED": 4,
        "QUALIFIED_NON_CERTIFIED": 5,
    }
    # No row was replaced, and no other dropdown changed.
    assert {key: after[key][:2] for key in before} == {key: before[key][:2] for key in before}
    others = [key for key in before if key[0] != "certification_type"]
    assert [after[key] for key in others] == [before[key] for key in others]
    assert seed(session, include_test_data=False) == 0


def test_a_value_removed_from_the_file_is_kept(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Patients, claims and appointments may still hold its code."""
    seed(session, include_test_data=False)
    session.commit()
    before = stored_values(session)
    change_seed_file(monkeypatch, tmp_path, "vehicle_type,TRAVEL_HOTEL,Travel Hotel\n", "")

    assert seed(session, include_test_data=False) == 0
    session.commit()

    assert stored_values(session) == before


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
