"""Settings read from the environment. Errors name a variable and never show its value."""

import os
from collections.abc import Mapping
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError, field_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

REQUIRED = ("DATABASE_URL", "FIELD_ENCRYPTION_KEY", "FIELD_LOOKUP_KEY")
MIN_LOOKUP_KEY_LENGTH = 32
SUPPORTED_DRIVERS = ("postgresql+psycopg", "sqlite")


class ConfigurationError(Exception):
    """The environment does not hold a usable configuration."""


class Settings(BaseModel):
    """Each field is read from the environment variable of the same name in upper case."""

    model_config = ConfigDict(frozen=True)

    database_url: SecretStr
    field_encryption_key: SecretStr
    field_lookup_key: SecretStr
    # Production is the default so that test data is only ever added on request.
    app_env: Literal["local", "test", "production"] = "production"
    build_sha: str = "unknown"
    port: int = 8000

    @field_validator("database_url")
    @classmethod
    def _supported_database(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except ArgumentError:
            raise ValueError("not a database URL") from None
        if driver not in SUPPORTED_DRIVERS:
            raise ValueError("unsupported database driver")
        return value

    @field_validator("field_encryption_key")
    @classmethod
    def _usable_encryption_key(cls, value: SecretStr) -> SecretStr:
        Fernet(value.get_secret_value())
        return value

    @field_validator("field_lookup_key")
    @classmethod
    def _long_enough_lookup_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < MIN_LOOKUP_KEY_LENGTH:
            raise ValueError("too short")
        return value

    @property
    def seeds_test_data(self) -> bool:
        return self.app_env != "production"


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Read the settings, or raise ConfigurationError naming every unusable variable."""
    source: Mapping[str, str] = os.environ if environ is None else environ
    values: dict[str, str] = {}
    for field in Settings.model_fields:
        value = source.get(field.upper(), "").strip()
        if value:
            values[field] = value

    missing = [name for name in REQUIRED if name.lower() not in values]
    if missing:
        raise ConfigurationError(f"missing required configuration: {', '.join(missing)}")
    try:
        return Settings.model_validate(values)
    except ValidationError as error:
        invalid = sorted({str(item["loc"][0]).upper() for item in error.errors()})
    # Raised outside the handler so that the original error, which holds the input, is not chained.
    raise ConfigurationError(f"invalid configuration: {', '.join(invalid)}")
