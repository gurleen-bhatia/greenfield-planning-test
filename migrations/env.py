"""Runs the migrations on DATABASE_URL, or on a connection the caller passes in."""

from alembic import context
from sqlalchemy import Connection

from app import models  # noqa: F401 - registers the tables on Base
from app.config import load_settings
from app.database import Base, build_engine


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("offline migrations are not supported: they would need a database URL")

supplied: Connection | None = context.config.attributes.get("connection")
if supplied is not None:
    run_migrations(supplied)
else:
    engine = build_engine(load_settings())
    with engine.begin() as opened:
        run_migrations(opened)
    engine.dispose()
