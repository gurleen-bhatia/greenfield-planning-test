from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from app.database import Base
from tests.helpers import downgrade, migrate

BRD_TABLES = {
    "tbl_patient",
    "tbl_claim",
    "tbl_claim_contact_notification",
    "tbl_address",
    "tbl_patient_x_address",
    "tbl_patient_x_language",
    "tbl_patient_preferred_vendor",
    "tbl_patient_restrict_vendor",
    "tbl_appointment",
    "tbl_appointment_trip",
    "tbl_static_code",
}
SUPPORTING_TABLES = {"tbl_company", "tbl_client", "tbl_contact", "tbl_vendor", "tbl_rate_sheet"}


def test_a_new_database_gets_every_table(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())

    assert tables == BRD_TABLES | SUPPORTING_TABLES | {"alembic_version"}


def test_the_migrations_match_the_models(engine: Engine) -> None:
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert differences == []


def test_the_migrations_can_run_again(engine: Engine) -> None:
    migrate(engine)

    assert set(inspect(engine).get_table_names()) >= BRD_TABLES


def test_the_migrations_can_be_undone(engine: Engine) -> None:
    downgrade(engine)

    assert inspect(engine).get_table_names() == ["alembic_version"]
