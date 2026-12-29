"""The commands of `python -m app`."""

import argparse
import logging
import time
from collections.abc import Sequence

import uvicorn
from sqlalchemy.orm import Session

from app.config import ConfigurationError, Settings, load_settings
from app.database import build_engine
from app.encryption import configure_encryption
from app.main import create_app
from app.seed import seed

logger = logging.getLogger(__name__)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("serve", "check-config", "seed"),
        default="serve",
        help="serve the API (the default), check the configuration, or write the seed data",
    )
    command = parser.parse_args(argv).command
    _configure_logging()

    try:
        settings = load_settings()
    except ConfigurationError as error:
        logger.error("refusing to start: %s", error)
        return 1

    configure_encryption(settings)
    if command == "seed":
        _seed(settings)
    elif command == "serve":
        uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port)
    return 0


def _seed(settings: Settings) -> None:
    engine = build_engine(settings)
    with Session(engine) as session:
        written = seed(session, include_test_data=settings.seeds_test_data)
        session.commit()
    engine.dispose()
    logger.info("seeds: %d records added or updated", written)


def _configure_logging() -> None:
    formatter = logging.Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s")
    formatter.converter = time.gmtime
    formatter.default_msec_format = "%s.%03d"
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[handler])
