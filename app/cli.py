"""The commands of `python -m app`."""

import argparse
import getpass
import logging
import sys
import time
from collections.abc import Sequence

import uvicorn
from sqlalchemy.orm import Session

from app.config import ConfigurationError, Settings, load_settings
from app.database import build_engine
from app.encryption import configure_encryption
from app.main import create_app
from app.permissions import Role
from app.seed import seed
from app.users import (
    UserCommandError,
    command_line_actor,
    create_user,
    disable_user,
    enable_user,
    set_access,
    set_password,
)

logger = logging.getLogger(__name__)

# Each option, and the column of the user it sets.
ACCESS_OPTIONS = {
    "--manager": "has_manager_access",
    "--scheduling": "has_scheduling_access",
    "--billing": "has_billing_access",
    "--vendor-relations": "has_vendor_relations_access",
}


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    command = arguments.command or "serve"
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
    elif command != "check-config":
        return _change_users(settings, arguments)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app")
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("serve", help="serve the API (the default)")
    commands.add_parser("check-config", help="check the configuration")
    commands.add_parser("seed", help="write the seed data")

    create = commands.add_parser("create-user", help="add a user; asks for the password")
    create.add_argument("--company", required=True, help="the name of the user's company")
    create.add_argument("--role", required=True, choices=[role.value for role in Role])
    create.add_argument("--client", help="the name of the client, for the role CLIENT")
    access = commands.add_parser("set-access", help="give or take away access settings")
    password = commands.add_parser("set-password", help="replace a password; asks for the new one")
    disable = commands.add_parser("disable-user", help="stop a user from signing in")
    enable = commands.add_parser("enable-user", help="let a disabled user sign in again")

    for user_command in (create, access, password, disable, enable):
        user_command.add_argument("--email", required=True)
        user_command.add_argument(
            "--operator",
            required=True,
            metavar="NAME",
            help="your name, for the audit entry",
        )
    for user_command in (create, access):
        for option, column in ACCESS_OPTIONS.items():
            user_command.add_argument(option, dest=column, action=argparse.BooleanOptionalAction)
    return parser


def _change_users(settings: Settings, arguments: argparse.Namespace) -> int:
    engine = build_engine(settings)
    try:
        with Session(engine) as session:
            user_id = _run_user_command(session, arguments)
            session.commit()
    except UserCommandError as error:
        logger.error("%s: %s", arguments.command, error)
        return 1
    finally:
        engine.dispose()
    logger.info("%s: done for user %d", arguments.command, user_id)
    return 0


def _run_user_command(session: Session, arguments: argparse.Namespace) -> int:
    email: str = arguments.email
    actor = command_line_actor(arguments.operator)
    if arguments.command == "disable-user":
        return disable_user(session, actor=actor, email=email)
    if arguments.command == "enable-user":
        return enable_user(session, actor=actor, email=email)
    if arguments.command == "set-password":
        return set_password(session, actor=actor, email=email, password=_read_password())

    # An option that is not given is None, and leaves its setting as it is.
    given = {column: getattr(arguments, column) for column in ACCESS_OPTIONS.values()}
    access = {column: value for column, value in given.items() if value is not None}
    if arguments.command == "set-access":
        return set_access(session, actor=actor, email=email, access=access)
    return create_user(
        session,
        actor=actor,
        company_name=arguments.company,
        email=email,
        role=Role(arguments.role),
        client_name=arguments.client,
        access=access,
        password=_read_password(),
    )


def _read_password() -> str:
    """Ask for the password twice, or read one line when the input is not a terminal.

    It is not an argument, because other users of the machine can see those.
    """
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("New password: ")
    if getpass.getpass("The new password again: ") != password:
        raise UserCommandError("the two passwords differ")
    return password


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
