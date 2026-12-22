from datetime import date

import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import encryption
from app.encryption import FieldCipher, active_cipher, normalise_phone
from app.models import Claim, Client, Company, Patient

PATIENT = {
    "first_name": "Plaintext-first",
    "middle_initial": "Q",
    "last_name": "Plaintext-last",
    "email": "plaintext@example.com",
    "cell_phone": "(555) 010-0001",
    "landline": "(555) 010-0002",
    "date_of_birth": date(1980, 2, 29),
    "employer": "Plaintext-employer",
    "notes": "Plaintext-notes",
}


def test_patient_data_is_ciphertext_in_storage_and_readable_in_the_application(
    session: Session,
) -> None:
    company = Company(name="Company")
    session.add(company)
    session.flush()
    session.add(Patient(company_id=company.id, **PATIENT))
    session.commit()

    stored = session.execute(text("SELECT * FROM tbl_patient")).mappings().one()
    patient = session.query(Patient).one()

    for field, value in PATIENT.items():
        assert stored[field] != str(value)
        assert active_cipher().decrypt(stored[field]) == str(value)
        assert getattr(patient, field) == value
    assert "5550100001" not in stored["cell_phone_lookup"]


def test_claim_notes_are_ciphertext_and_missing_values_stay_null(session: Session) -> None:
    company = Company(name="Company")
    session.add(company)
    session.flush()
    client = Client(company_id=company.id, name="Client")
    patient = Patient(company_id=company.id, first_name="A", last_name="B")
    session.add_all([client, patient])
    session.flush()
    session.add(
        Claim(
            company_id=company.id,
            patient_id=patient.id,
            client_id=client.id,
            claim_number="C-1",
            notes="Plaintext-notes",
        ),
    )
    session.commit()

    claim_notes = session.execute(text("SELECT notes FROM tbl_claim")).scalar_one()
    stored = session.execute(text("SELECT * FROM tbl_patient")).mappings().one()
    session.refresh(patient)

    assert "Plaintext" not in claim_notes
    assert stored["notes"] is None
    assert stored["date_of_birth"] is None
    assert stored["cell_phone_lookup"] is None
    assert patient.notes is None
    assert patient.date_of_birth is None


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
