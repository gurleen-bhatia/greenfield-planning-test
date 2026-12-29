"""The triggers that keep audit entries as they were written."""

import pytest
from sqlalchemy import Delete, Engine, Update, delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import AuditEntry
from tests.helpers import add_company, downgrade, migrate
from tests.test_access_models import new_entry

REFUSED = "an audit entry is never changed or deleted"


@pytest.fixture
def entry(session: Session) -> AuditEntry:
    """A saved entry, with the record id 1."""
    saved = new_entry(add_company(session))
    session.add(saved)
    session.commit()
    return saved


def stored_record_ids(session: Session) -> list[str]:
    return list(session.scalars(select(AuditEntry.record_id)))


def guards(engine: Engine) -> set[str]:
    """The names of the triggers in the database, and of the function they call."""
    query = "SELECT name FROM sqlite_master WHERE type = 'trigger'"
    if engine.dialect.name == "postgresql":
        query = (
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal"
            " UNION SELECT proname FROM pg_proc WHERE proname = 'refuse_audit_entry_change'"
        )
    with engine.connect() as connection:
        return set(connection.scalars(text(query)))


@pytest.mark.parametrize(
    "statement",
    [update(AuditEntry).values(record_id="2"), delete(AuditEntry)],
    ids=["update", "delete"],
)
def test_a_bulk_statement_cannot_change_or_delete_entries(
    session: Session,
    entry: AuditEntry,
    statement: Update | Delete,
) -> None:
    with pytest.raises(DBAPIError, match=REFUSED):
        session.execute(statement)
    session.rollback()

    assert stored_record_ids(session) == ["1"]


@pytest.mark.parametrize("deletes", [True, False])
def test_one_entry_cannot_be_changed_or_deleted(
    session: Session,
    entry: AuditEntry,
    deletes: bool,
) -> None:
    if deletes:
        session.delete(entry)
    else:
        entry.record_id = "2"

    with pytest.raises(DBAPIError, match=REFUSED):
        session.flush()
    session.rollback()

    assert stored_record_ids(session) == ["1"]


def test_the_entries_cannot_be_truncated(session: Session, entry: AuditEntry) -> None:
    if session.get_bind().dialect.name != "postgresql":
        pytest.skip("SQLite has no TRUNCATE")

    with pytest.raises(DBAPIError, match=REFUSED):
        session.execute(text("TRUNCATE tbl_audit_entry"))
    session.rollback()

    assert stored_record_ids(session) == ["1"]


def test_a_downgrade_removes_the_triggers_and_an_upgrade_adds_them_again(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(new_entry(add_company(session)))
        session.commit()
    added = guards(engine)
    assert len(added) == 2

    downgrade(engine, "0001")
    assert guards(engine) == set()

    migrate(engine)
    assert guards(engine) == added
