import secrets

import pytest

from app.passwords import (
    UNKNOWN_USER_HASH,
    hash_password,
    is_acceptable_password,
    verify_password,
)


def test_only_the_right_password_matches_its_hash() -> None:
    password = secrets.token_urlsafe(16)
    stored = hash_password(password)

    assert verify_password(password, stored)
    assert not verify_password(f"{password}x", stored)
    assert password not in stored


def test_a_hash_has_its_own_salt_and_holds_the_parameters() -> None:
    password = secrets.token_urlsafe(16)
    first, second = hash_password(password), hash_password(password)

    assert first != second
    assert first.split("$")[:4] == ["scrypt", str(2**15), "8", "3"]
    assert len(first) <= 255


def test_the_hash_for_an_unknown_user_has_the_same_cost_and_does_not_match() -> None:
    password = secrets.token_urlsafe(16)

    assert UNKNOWN_USER_HASH.split("$")[:4] == hash_password(password).split("$")[:4]
    assert not verify_password(password, UNKNOWN_USER_HASH)


@pytest.mark.parametrize(
    ("length", "is_acceptable"),
    [(11, False), (12, True), (128, True), (129, False)],
)
def test_a_password_has_12_to_128_characters(length: int, is_acceptable: bool) -> None:
    assert is_acceptable_password("x" * length) is is_acceptable
