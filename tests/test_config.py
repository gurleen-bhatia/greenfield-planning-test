import pytest

from app.config import REQUIRED, ConfigurationError, load_settings


def test_a_complete_environment_is_loaded(environ: dict[str, str]) -> None:
    settings = load_settings(environ)

    assert settings.database_url.get_secret_value() == environ["DATABASE_URL"]
    assert settings.build_sha == "abc123"
    assert settings.port == 8000


@pytest.mark.parametrize("name", REQUIRED)
@pytest.mark.parametrize("blank", [None, "", "   "])
def test_a_missing_or_blank_value_is_named(
    environ: dict[str, str],
    name: str,
    blank: str | None,
) -> None:
    del environ[name]
    if blank is not None:
        environ[name] = blank

    with pytest.raises(ConfigurationError) as raised:
        load_settings(environ)

    assert str(raised.value) == f"missing required configuration: {name}"


def test_every_missing_value_is_named() -> None:
    with pytest.raises(ConfigurationError) as raised:
        load_settings({})

    assert all(name in str(raised.value) for name in REQUIRED)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE_URL", "unusable-value"),
        ("DATABASE_URL", "mysql://unusable-value/avo"),
        ("FIELD_ENCRYPTION_KEY", "unusable-value"),
        ("FIELD_LOOKUP_KEY", "unusable-value"),
        ("APP_ENV", "unusable-value"),
        ("PORT", "unusable-value"),
    ],
)
def test_an_invalid_value_is_named_but_not_shown(
    environ: dict[str, str],
    name: str,
    value: str,
) -> None:
    environ[name] = value

    with pytest.raises(ConfigurationError) as raised:
        load_settings(environ)

    assert str(raised.value) == f"invalid configuration: {name}"
    assert raised.value.__context__ is None


def test_production_is_the_default_and_gets_no_test_data(environ: dict[str, str]) -> None:
    assert load_settings(environ).seeds_test_data

    del environ["APP_ENV"]

    assert not load_settings(environ).seeds_test_data
