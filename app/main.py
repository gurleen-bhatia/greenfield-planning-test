"""The HTTP application."""

import logging
from typing import Literal

from fastapi import FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import build_engine

logger = logging.getLogger(__name__)


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["up", "down"]
    version: str


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="AVO API")
    engine = build_engine(settings)

    @app.get("/api/health", responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Health}})
    def health(response: Response) -> Health:
        """Report whether the database answers, and which build is running."""
        response.headers["Cache-Control"] = "no-store"
        if _database_answers(engine):
            return Health(status="ok", database="up", version=settings.build_sha)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="unavailable", database="down", version=settings.build_sha)

    return app


def _database_answers(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        # Only the kind of error: its message can hold the host and user of the database.
        logger.error("health check: the database does not answer (%s)", type(error).__name__)
        return False
    return True
