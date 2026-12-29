from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from app.config import Settings
from app.database import Base, build_engine
from tests.helpers import alembic_config, downgrade, migrate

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
ACCESS_TABLES = {"tbl_user", "tbl_user_session", "tbl_audit_entry"}


def test_a_new_database_gets_every_table(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())

    assert tables == BRD_TABLES | SUPPORTING_TABLES | ACCESS_TABLES | {"alembic_version"}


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


def test_the_access_migration_can_be_undone_alone_and_run_again(engine: Engine) -> None:
    downgrade(engine, "0001")

    tables = set(inspect(engine).get_table_names())
    assert tables == BRD_TABLES | SUPPORTING_TABLES | {"alembic_version"}
    indexes = {index["name"] for index in inspect(engine).get_indexes("tbl_client")}
    assert "uq_tbl_client_id_company_id" not in indexes

    migrate(engine)

    assert set(inspect(engine).get_table_names()) >= ACCESS_TABLES


def test_a_generated_migration_runs_without_the_application(
    settings: Settings,
    tmp_path: Path,
) -> None:
    """Generates one migration for all the models, on an empty database, and runs it."""
    versions = tmp_path / "versions"
    versions.mkdir()
    config = alembic_config()
    # Without this separator, Alembic would split a path that contains a space.
    config.set_main_option("version_path_separator", "os")
    config.set_main_option("version_locations", str(versions))
    engine = build_engine(settings)

    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.revision(config, message="generated", autogenerate=True)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()

    (migration,) = versions.glob("*.py")
    source = migration.read_text(encoding="utf-8")
    assert "app." not in source
    assert "sa.Column('first_name', sa.Text(), nullable=False)" in source
    assert "sa.Column('date_of_birth', sa.Text(), nullable=True)" in source
    assert "sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=False)" in source
    assert differences == []
