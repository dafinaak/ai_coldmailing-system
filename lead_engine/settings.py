"""Where the Lead Engine finds its services.

Every value comes from the environment. A value that is missing there is
taken from the project's .env file, and only the keys that start with
LEAD_ENGINE_ are read from it: the other secrets in that file are none of
this package's business, and the process environment is not changed.

In the containers the stack file sets everything
(deploy/docker-compose.lead-engine.yml). On the development machine only
the password has to stand in .env; the rest defaults to the local stack.

The password is never shown: not when the settings are printed, and not in
the text of the database URL.
"""
from dataclasses import dataclass, field
import os
from pathlib import Path

from sqlalchemy.engine import URL

PREFIX = "LEAD_ENGINE_"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

DEFAULTS = {
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "5435",
    "DB_NAME": "lead_engine",
    "DB_USER": "lead_engine",
    "REDIS_URL": "redis://127.0.0.1:6379/0",
    "REACHER_URL": "http://127.0.0.1:8080",
    "REACHER_REAL_CHECKS": "0",
}
ON = {"1", "true", "yes", "on"}


class SettingsError(RuntimeError):
    """A setting is missing or cannot be used."""


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str = field(repr=False)
    redis_url: str
    reacher_url: str
    # Reacher may ask real mail servers only when this is on
    # (lead_engine/reacher.py).
    reacher_real_checks: bool


def _from_file(path) -> dict:
    """The LEAD_ENGINE_ lines of a KEY=VALUE file; {} when there is none."""
    if path is None or not Path(path).exists():
        return {}
    found = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not key.startswith(PREFIX):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[key] = value
    return found


_PROJECT_ENV = object()


def load(environ=None, env_file=_PROJECT_ENV) -> Settings:
    """The settings: environment first, then .env, then the defaults.

    env_file: another KEY=VALUE file, or None for no file at all.
    """
    environ = os.environ if environ is None else environ
    if env_file is _PROJECT_ENV:
        env_file = ENV_FILE
    from_file = _from_file(env_file)

    def value(name):
        key = PREFIX + name
        if environ.get(key):
            return environ[key]
        return from_file.get(key) or DEFAULTS.get(name, "")

    password = value("DB_PASSWORD")
    if not password:
        raise SettingsError(
            f"{PREFIX}DB_PASSWORD is missing: it has to stand in the "
            f"environment or in {env_file} (.env of the project)")
    try:
        port = int(value("DB_PORT"))
    except ValueError:
        raise SettingsError(
            f"{PREFIX}DB_PORT is not a number: {value('DB_PORT')!r}") from None
    return Settings(
        db_host=value("DB_HOST"), db_port=port, db_name=value("DB_NAME"),
        db_user=value("DB_USER"), db_password=password,
        redis_url=value("REDIS_URL"),
        reacher_url=value("REACHER_URL").rstrip("/"),
        reacher_real_checks=value("REACHER_REAL_CHECKS").lower() in ON)


def optional_number(name, environ=None, env_file=_PROJECT_ENV):
    """A number Dafina may set (phase 9: a budget, a monthly limit), as
    LEAD_ENGINE_<name> in the environment or in .env; None when it is not
    set. A value that is not a number is refused, not taken for none: a
    limit that was meant is never dropped without a word."""
    environ = os.environ if environ is None else environ
    if env_file is _PROJECT_ENV:
        env_file = ENV_FILE
    key = PREFIX + name
    value = environ.get(key) or _from_file(env_file).get(key) or ""
    if not value.strip():
        return None
    try:
        number = float(value)
    except ValueError:
        raise SettingsError(f"{key} is not a number: {value!r}") from None
    if number < 0 or number != number:
        raise SettingsError(f"{key} cannot be below 0: {value!r}")
    return number


def database_url(settings: Settings, database=None) -> URL:
    """The URL of the database, or of another one on the same server.

    Built from its parts, so a password with ':' or '@' in it arrives
    unchanged. Printed, the URL shows *** instead of the password.
    """
    return URL.create(
        "postgresql+psycopg", username=settings.db_user,
        password=settings.db_password, host=settings.db_host,
        port=settings.db_port, database=database or settings.db_name)
