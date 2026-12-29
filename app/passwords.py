"""Password hashing with scrypt. See docs/adr/0003-access-control.md."""

import base64
import hashlib
import hmac
import secrets

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

_N = 2**15
_R = 8
_P = 3
# scrypt needs 128 * n * r bytes, which is 32 MiB, and OpenSSL refuses more than this limit.
_MAX_MEMORY = 64 * 1024 * 1024
_SALT_BYTES = 16
_KEY_BYTES = 32


def is_unicode_text(password: str) -> bool:
    """Whether the password can be hashed. Half of a surrogate pair cannot be encoded."""
    try:
        password.encode()
    except UnicodeEncodeError:
        return False
    return True


def is_acceptable_password(password: str) -> bool:
    return MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH


def hash_password(password: str) -> str:
    """Hash with a new salt. The result holds the parameters, so that they can change later."""
    salt = secrets.token_bytes(_SALT_BYTES)
    return _join(salt, _derive(password, salt, _N, _R, _P))


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    derived = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(derived, base64.b64decode(key))


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=_MAX_MEMORY,
        dklen=_KEY_BYTES,
    )


def _join(salt: bytes, key: bytes) -> str:
    encoded = (base64.b64encode(part).decode() for part in (salt, key))
    return "$".join(("scrypt", str(_N), str(_R), str(_P), *encoded))


# Checked when no user has the email, so that the answer takes as long as for a user.
UNKNOWN_USER_HASH = _join(bytes(_SALT_BYTES), bytes(_KEY_BYTES))
