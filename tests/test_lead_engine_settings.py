"""Where the Lead Engine finds its services, and how it keeps the password.

No service is needed here: the settings are read from a made-up
environment and a made-up .env file.
"""
import os

import pytest
from sqlalchemy.engine import make_url

from lead_engine import settings

PASSWORD = "s3cr3t-Pw_0815"


def _load(tmp_path, environ=None, file_lines=()):
    env_file = tmp_path / ".env"
    env_file.write_text("\n".join(file_lines) + "\n", encoding="utf-8")
    return settings.load(environ=environ or {}, env_file=env_file)


def test_with_only_a_password_it_points_at_the_local_stack(tmp_path):
    loaded = _load(tmp_path, {"LEAD_ENGINE_DB_PASSWORD": PASSWORD})

    assert (loaded.db_host, loaded.db_port, loaded.db_name,
            loaded.db_user) == ("127.0.0.1", 5435, "lead_engine",
                                "lead_engine")
    assert loaded.reacher_url == "http://127.0.0.1:8080"


def test_the_password_comes_from_the_env_file_of_the_project(tmp_path):
    loaded = _load(tmp_path, file_lines=[
        "# a comment", "", f'LEAD_ENGINE_DB_PASSWORD="{PASSWORD}"'])

    assert loaded.db_password == PASSWORD


def test_the_environment_wins_over_the_env_file(tmp_path):
    loaded = _load(tmp_path,
                   {"LEAD_ENGINE_DB_HOST": "db", "LEAD_ENGINE_DB_PORT": "5432",
                    "LEAD_ENGINE_DB_PASSWORD": PASSWORD},
                   ["LEAD_ENGINE_DB_HOST=elsewhere",
                    "LEAD_ENGINE_DB_PASSWORD=old"])

    assert (loaded.db_host, loaded.db_port) == ("db", 5432)
    assert loaded.db_password == PASSWORD


def test_reading_the_env_file_leaves_the_process_environment_alone(tmp_path):
    before = dict(os.environ)

    _load(tmp_path, file_lines=[f"LEAD_ENGINE_DB_PASSWORD={PASSWORD}",
                                "JIRA_API_TOKEN=not-ours"])

    assert dict(os.environ) == before


def test_without_a_password_it_says_what_is_missing_and_where(tmp_path):
    with pytest.raises(settings.SettingsError) as error:
        _load(tmp_path, file_lines=["JIRA_API_TOKEN=not-ours"])

    assert "LEAD_ENGINE_DB_PASSWORD" in str(error.value)
    assert ".env" in str(error.value)


def test_the_password_does_not_show_when_settings_are_printed(tmp_path):
    loaded = _load(tmp_path, {"LEAD_ENGINE_DB_PASSWORD": PASSWORD})

    assert PASSWORD not in repr(loaded)
    assert PASSWORD not in str(loaded)
    assert PASSWORD not in str(settings.database_url(loaded))
    assert PASSWORD not in repr(settings.database_url(loaded))


def test_a_password_with_odd_characters_reaches_the_database_unchanged(
        tmp_path):
    odd = "p@ss:w/rd #1%+=?"
    url = settings.database_url(
        _load(tmp_path, {"LEAD_ENGINE_DB_PASSWORD": odd}))

    assert url.password == odd
    assert make_url(url.render_as_string(hide_password=False)).password == odd


def test_the_url_can_point_at_another_database_of_the_same_server(tmp_path):
    loaded = _load(tmp_path, {"LEAD_ENGINE_DB_PASSWORD": PASSWORD})

    assert settings.database_url(loaded).database == "lead_engine"
    assert settings.database_url(
        loaded, database="lead_engine_test_1").database == "lead_engine_test_1"
    assert settings.database_url(loaded).drivername == "postgresql+psycopg"


@pytest.mark.parametrize("value, expected", [
    (None, False), ("", False), ("0", False), ("no", False),
    ("false", False), ("1", True), ("true", True), ("yes", True)])
def test_real_mailboxes_are_asked_only_when_switched_on(tmp_path, value,
                                                         expected):
    environ = {"LEAD_ENGINE_DB_PASSWORD": PASSWORD}
    if value is not None:
        environ["LEAD_ENGINE_REACHER_REAL_CHECKS"] = value

    assert _load(tmp_path, environ).reacher_real_checks is expected


def test_a_port_that_is_no_number_is_named_in_the_error(tmp_path):
    with pytest.raises(settings.SettingsError, match="LEAD_ENGINE_DB_PORT"):
        _load(tmp_path, {"LEAD_ENGINE_DB_PASSWORD": PASSWORD,
                         "LEAD_ENGINE_DB_PORT": "abc"})


# Phase 9 (22.12.2026): the budgets, prices and limits Dafina sets.

@pytest.mark.parametrize("environ, lines, expected", [
    ({}, (), None),
    ({"LEAD_ENGINE_BUDGET_AI_USD": " "}, (), None),
    ({"LEAD_ENGINE_BUDGET_AI_USD": "12.5"}, (), 12.5),
    ({}, ("LEAD_ENGINE_BUDGET_AI_USD=40",), 40.0),
    ({"LEAD_ENGINE_BUDGET_AI_USD": "7"}, ("LEAD_ENGINE_BUDGET_AI_USD=40",),
     7.0),
    ({"LEAD_ENGINE_BUDGET_AI_USD": "0"}, (), 0.0),
])
def test_a_number_dafina_set_or_none(tmp_path, environ, lines, expected):
    env_file = tmp_path / ".env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert settings.optional_number("BUDGET_AI_USD", environ,
                                    env_file) == expected


@pytest.mark.parametrize("value", ["zwölf", "-1", "nan", "1,5"])
def test_a_value_that_is_no_number_is_named(tmp_path, value):
    with pytest.raises(settings.SettingsError,
                       match="LEAD_ENGINE_BUDGET_AI_USD"):
        settings.optional_number("BUDGET_AI_USD",
                                 {"LEAD_ENGINE_BUDGET_AI_USD": value},
                                 tmp_path / "none.env")
