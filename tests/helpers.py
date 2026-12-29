"""Helpers shared by the tests."""

import secrets
from datetime import date
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.models import Address, Claim, Client, Company, Patient, User
from app.passwords import UNKNOWN_USER_HASH

ROOT = Path(__file__).parent.parent


def alembic_config() -> Config:
    config = Config(ROOT / "alembic.ini")
    config.set_main_option("script_location", (ROOT / "migrations").as_posix())
    return config


def migrate(engine: Engine, revision: str = "head") -> None:
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def downgrade(engine: Engine, revision: str = "base") -> None:
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, revision)


def add_company(session: Session, name: str = "Company") -> Company:
    company = Company(name=name)
    session.add(company)
    session.flush()
    return company


def add_user(session: Session, company: Company, **values: Any) -> User:
    """Add a CSR whom no password lets in, with the given values."""
    required = {
        "email": f"{secrets.token_hex(8)}@example.com",
        "password_hash": UNKNOWN_USER_HASH,
        "role": "CSR",
    }
    user = User(company_id=company.id, **{**required, **values})
    session.add(user)
    session.flush()
    return user


def add_patient(session: Session, company: Company, **values: Any) -> Patient:
    """Add a patient with only the required fields, and the given values."""
    required = {"first_name": "First", "last_name": "Last", "preferred_language": "English"}
    patient = Patient(company_id=company.id, **{**required, **values})
    session.add(patient)
    session.flush()
    return patient


def add_claim(
    session: Session,
    company: Company,
    claim_number: str = "C-1",
    **values: Any,
) -> Claim:
    """Add a claim, with a patient and a client of its own."""
    client = Client(company_id=company.id, name=f"Client of {claim_number}")
    session.add(client)
    patient = add_patient(session, company)
    claim = Claim(
        company_id=company.id,
        patient_id=patient.id,
        client_id=client.id,
        claim_number=claim_number,
        authorization_from=date(2027, 1, 1),
        authorization_to=date(2027, 12, 31),
        **values,
    )
    session.add(claim)
    session.flush()
    return claim


def add_address(session: Session, **values: Any) -> Address:
    """Add an address with only the required fields, and the given values."""
    required = {
        "address_type": "HOME",
        "street_address_1": "1 Test Street",
        "city": "Testville",
        "state": "NY",
        "zip_code": "12345",
    }
    address = Address(**{**required, **values})
    session.add(address)
    session.flush()
    return address
