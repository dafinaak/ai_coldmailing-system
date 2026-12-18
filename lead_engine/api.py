"""The API of the Lead Engine. In phase 1 it answers one question: is
everything there?

    GET /health/live   the process answers. Docker asks this every few
                       seconds, so it asks nobody else.
    GET /health        database, schema, Redis, Reacher and worker, each
                       with an answer of its own. 200 when all are there,
                       503 when one is not - and which one, and why.

Started by the stack (service "api" in
deploy/docker-compose.lead-engine.yml):

    uvicorn lead_engine.api:app --host 0.0.0.0 --port 8010
"""
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager

from alembic.migration import MigrationContext
from fastapi import FastAPI
from fastapi.responses import JSONResponse
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from lead_engine import migrate, reacher, settings, worker

# How long one part may take to answer, and all of them together. A part
# that is down must not make the whole page hang.
PART_SECONDS = 3
DEADLINE_SECONDS = 5
ERROR_LENGTH = 300

app = FastAPI(title="Lead Engine", version="0.1.0")


class NotThere(RuntimeError):
    """A part answers, but is not in the state it has to be in."""


@contextmanager
def _database():
    # A connection of its own every time: the page shows whether the
    # database can be reached now, not whether an old connection is open.
    engine = create_engine(settings.database_url(settings.load()),
                           poolclass=NullPool,
                           connect_args={"connect_timeout": PART_SECONDS})
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


def _redis():
    return redis.Redis.from_url(settings.load().redis_url,
                                socket_timeout=PART_SECONDS,
                                socket_connect_timeout=PART_SECONDS)


def check_database() -> dict:
    with _database() as connection:
        return {
            "postgres": connection.scalar(text("SHOW server_version")),
            "postgis": connection.scalar(text(
                "SELECT extversion FROM pg_extension "
                "WHERE extname = 'postgis'"))}


def check_schema() -> dict:
    with _database() as connection:
        at = MigrationContext.configure(connection).get_current_revision()
    newest = migrate.head()
    how = "run: python -m lead_engine.migrate upgrade"
    if at is None:
        raise NotThere(f"the database has no schema yet; {how}")
    if at != newest:
        raise NotThere(f"the schema is at step {at}, the code expects "
                       f"{newest}; {how}")
    return {"step": at}


def check_redis() -> dict:
    _redis().ping()
    return {}


def check_reacher() -> dict:
    return {"version": reacher.version(timeout=PART_SECONDS)}


def check_worker() -> dict:
    ago = worker.seconds_since_sign_of_life(_redis())
    if ago is None:
        raise NotThere("no sign of life from the worker")
    if ago > worker.SILENT_AFTER_SECONDS:
        raise NotThere(f"the worker was last seen {ago:.0f} s ago")
    return {"last_seen_seconds_ago": round(ago, 1)}


CHECKS = {
    "database": check_database,
    "schema": check_schema,
    "redis": check_redis,
    "reacher": check_reacher,
    "worker": check_worker,
}


def _secret() -> str:
    try:
        return settings.load().db_password
    except settings.SettingsError:
        return ""


def _error_text(error, secret) -> str:
    lines = str(error).strip().splitlines()
    said = f"{type(error).__name__}: {lines[0] if lines else ''}"
    if secret:
        said = said.replace(secret, "***")
    return said[:ERROR_LENGTH]


def look() -> tuple:
    """Ask every part at the same time. Returns (all there?, the answers)."""
    secret = _secret()
    pool = ThreadPoolExecutor(max_workers=len(CHECKS),
                              thread_name_prefix="health")
    asked = {name: pool.submit(check) for name, check in CHECKS.items()}
    wait(asked.values(), timeout=DEADLINE_SECONDS)
    # Whoever has not answered by now is not waited for.
    pool.shutdown(wait=False, cancel_futures=True)
    answers = {}
    for name, part in asked.items():
        if not part.done():
            answers[name] = {"ok": False, "error":
                             f"no answer within {DEADLINE_SECONDS} s"}
        elif part.exception() is not None:
            answers[name] = {"ok": False, "error":
                             _error_text(part.exception(), secret)}
        else:
            answers[name] = {"ok": True, **(part.result() or {})}
    return all(answer["ok"] for answer in answers.values()), answers


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health")
def health():
    all_there, answers = look()
    return JSONResponse(
        {"status": "ok" if all_there else "failed", "checks": answers},
        status_code=200 if all_there else 503)
