"""Runs the migrations on DATABASE_URL, or on a connection the caller passes in."""

from typing import Any, Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext
from sqlalchemy import Connection

from app import models  # noqa: F401 - registers the tables on Base
from app.config import load_settings
from app.database import Base, UtcDateTime, build_engine
from app.encryption import EncryptedDate, EncryptedString


def render_item(kind: str, item: Any, _context: AutogenContext) -> str | Literal[False]:
    """Write the application's column types into a generated migration as the types they store.

    A migration then needs no import from the application, and keeps its meaning when that changes.
    False leaves the item to Alembic.
    """
    if kind == "type" and isinstance(item, EncryptedString | EncryptedDate):
        return "sa.Text()"
    if kind == "type" and isinstance(item, UtcDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_item=render_item,
    )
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
