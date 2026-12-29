from datetime import date
from typing import Any

import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import encryption
from app.database import Base
from app.encryption import (
    EncryptedDate,
    EncryptedString,
    FieldCipher,
    active_cipher,
    normalise_phone,
)
from tests.helpers import add_address, add_claim, add_company, add_patient

PATIENT: dict[str, Any] = {
    "first_name": "Plaintext-first",
    "middle_initial": "Q",
    "last_name": "Plaintext-last",
    "cell_phone": "(555) 010-0001",
    "email": "plaintext@example.com",
    "landline": "(555) 010-0002",
    "landline_extension": "1234",
    "employer": "Plaintext-employer",
    "date_of_birth": date(1980, 2, 29),
    "important_information": "Plaintext-information",
    "special_instructions": "Plaintext-instructions",
}
CLAIM: dict[str, Any] = {
    "notes": "Plaintext-notes",
    "special_instructions": "Plaintext-instructions",
}
ADDRESS: dict[str, Any] = {"phone": "(555) 010-0003", "phone_extension": "5678"}


def assert_encrypted(session: Session, record: Base, table: str, values: dict[str, Any]) -> None:
    """The values are ciphertext in the table and readable on the record."""
    session.commit()
    stored = session.execute(text(f"SELECT * FROM {table}")).mappings().one()
    session.refresh(record)

    for field, value in values.items():
        assert stored[field] != str(value)
        assert active_cipher().decrypt(stored[field]) == str(value)
        assert getattr(record, field) == value


def test_patient_data_is_encrypted_in_storage(session: Session) -> None:
    patient = add_patient(session, add_company(session), **PATIENT)

    assert_encrypted(session, patient, "tbl_patient", PATIENT)
    assert "5550100001" not in (patient.cell_phone_lookup or "5550100001")


def test_claim_notes_and_instructions_are_encrypted_in_storage(session: Session) -> None:
    claim = add_claim(session, add_company(session), **CLAIM)

    assert_encrypted(session, claim, "tbl_claim", CLAIM)


def test_the_address_phone_and_extension_are_encrypted_in_storage(session: Session) -> None:
    address = add_address(session, **ADDRESS)

    assert_encrypted(session, address, "tbl_address", ADDRESS)


def test_these_tests_cover_every_encrypted_column() -> None:
    encrypted = {
        (table.name, column.name)
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, EncryptedString | EncryptedDate)
    }

    assert encrypted == {
        *(("tbl_patient", field) for field in PATIENT),
        *(("tbl_claim", field) for field in CLAIM),
        *(("tbl_address", field) for field in ADDRESS),
    }


def test_missing_values_stay_null(session: Session) -> None:
    patient = add_patient(session, add_company(session))
    session.commit()

    stored = session.execute(text("SELECT * FROM tbl_patient")).mappings().one()
    session.refresh(patient)

    for field in ("important_information", "date_of_birth", "cell_phone", "cell_phone_lookup"):
        assert stored[field] is None
        assert getattr(patient, field) is None


def test_equal_values_have_different_ciphertext() -> None:
    cipher = FieldCipher(Fernet.generate_key().decode(), "lookup")

    assert cipher.encrypt("value") != cipher.encrypt("value")


def test_another_key_cannot_decrypt() -> None:
    stored = FieldCipher(Fernet.generate_key().decode(), "lookup").encrypt("value")

    with pytest.raises(InvalidToken):
        FieldCipher(Fernet.generate_key().decode(), "lookup").decrypt(stored)


def test_the_phone_lookup_depends_on_the_digits_and_the_key() -> None:
    key = Fernet.generate_key().decode()
    cipher = FieldCipher(key, "lookup")

    assert cipher.phone_lookup("(555) 010-0001") == cipher.phone_lookup("+1 555.010.0001")
    assert cipher.phone_lookup("5550100001") != cipher.phone_lookup("5550100002")
    assert cipher.phone_lookup("5550100001") != FieldCipher(key, "other").phone_lookup("5550100001")


def test_a_phone_number_without_digits_is_refused() -> None:
    with pytest.raises(ValueError, match="must contain digits"):
        normalise_phone("unknown")


def test_using_encryption_before_it_is_configured_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(encryption, "_active", None)

    with pytest.raises(RuntimeError, match="configure_encryption"):
        active_cipher()
