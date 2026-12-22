"""Encryption of patient data at rest, and the keyed lookup of encrypted phone numbers.

See docs/adr/0002-data-model-and-encryption.md.
"""

import hashlib
import hmac
from datetime import date
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import Dialect, Text
from sqlalchemy.types import TypeDecorator

from app.config import Settings


class FieldCipher:
    """Encrypts field values and derives the lookup value of a phone number."""

    def __init__(self, encryption_key: str, lookup_key: str) -> None:
        self._fernet = Fernet(encryption_key)
        self._lookup_key = lookup_key.encode()

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        return self._fernet.decrypt(value.encode()).decode()

    def phone_lookup(self, phone: str) -> str:
        digits = normalise_phone(phone).encode()
        return hmac.new(self._lookup_key, digits, hashlib.sha256).hexdigest()


_active: FieldCipher | None = None


def configure_encryption(settings: Settings) -> None:
    """Set the keys used by every encrypted column in this process."""
    global _active
    _active = FieldCipher(
        settings.field_encryption_key.get_secret_value(),
        settings.field_lookup_key.get_secret_value(),
    )


def active_cipher() -> FieldCipher:
    if _active is None:
        raise RuntimeError("configure_encryption() has not been called")
    return _active


def normalise_phone(phone: str) -> str:
    """Keep the digits, without the North American country code: +1 (555) 010-0000 is 5550100000."""
    digits = "".join(character for character in phone if character in "0123456789")
    if not digits:
        raise ValueError("a phone number must contain digits")
    if len(digits) == 11 and digits.startswith("1"):
        return digits[1:]
    return digits


class EncryptedString(TypeDecorator[str]):
    """Text that is stored encrypted. Equal values differ in storage, so SQL cannot compare them."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        return None if value is None else active_cipher().encrypt(value)

    def process_result_value(self, value: Any | None, dialect: Dialect) -> str | None:
        return None if value is None else active_cipher().decrypt(value)


class EncryptedDate(TypeDecorator[date]):
    """A date that is stored as its encrypted ISO 8601 text."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: date | None, dialect: Dialect) -> str | None:
        return None if value is None else active_cipher().encrypt(value.isoformat())

    def process_result_value(self, value: Any | None, dialect: Dialect) -> date | None:
        return None if value is None else date.fromisoformat(active_cipher().decrypt(value))
