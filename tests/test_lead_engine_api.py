"""The API of the Lead Engine. In phase 1 it answers one question: is
everything there?

    GET /health/live   the process answers; Docker asks this every few
                       seconds, so it asks nobody else
    GET /health        database, schema, Redis, Reacher and worker, each
                       with an answer of its own

Redis and Reacher are not open to this machine, so their good answers are
shown by the running stack (/health there says "ok"). Here: how the answer
is put together, what the database parts really say on a test database,
and what every part says when it is not there.
"""
import time

from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
import pytest

from lead_engine import api, migrate, reacher, settings, worker
from tests.lead_engine_db import (  # noqa: F401
    db, empty_database, migrated_database)
from tests.test_lead_engine_worker import Memory

PARTS = ["database", "schema", "redis", "reacher", "worker"]


@pytest.fixture
def client():
    return TestClient(api.app)


def _parts(monkeypatch, **replaced):
    """Every part answers at once, except the ones replaced."""
    checks = {name: (lambda name=name: {"seen": name}) for name in PARTS}
    checks.update(replaced)
    monkeypatch.setattr(api, "CHECKS", checks)


def _fails(error):
    def check():
        raise error
    return check


def _on(monkeypatch, url):
    """What the API opens by itself is this database."""
    url = make_url(url)
    monkeypatch.setenv("LEAD_ENGINE_DB_NAME", url.database)


def _everything_down(monkeypatch):
    monkeypatch.setenv("LEAD_ENGINE_DB_PASSWORD", "not-the-real-one")
    monkeypatch.setenv("LEAD_ENGINE_DB_HOST", "127.0.0.1")
    monkeypatch.setenv("LEAD_ENGINE_DB_PORT", "1")
    monkeypatch.setenv("LEAD_ENGINE_REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setenv("LEAD_ENGINE_REACHER_URL", "http://127.0.0.1:1")


# ------------------------------------------------ how the answer is built

def test_the_five_parts_of_the_stack_are_looked_at():
    assert list(api.CHECKS) == PARTS


def test_health_says_ok_when_every_part_is_there(client, monkeypatch):
    _parts(monkeypatch)

    answer = client.get("/health")

    assert answer.status_code == 200
    assert answer.json() == {"status": "ok", "checks": {
        name: {"ok": True, "seen": name} for name in PARTS}}


def test_one_missing_part_fails_the_whole_answer_and_is_named(client,
                                                              monkeypatch):
    _parts(monkeypatch, reacher=_fails(
        reacher.ReacherError("Reacher is not reachable at http://reacher")))

    answer = client.get("/health")

    assert answer.status_code == 503
    body = answer.json()
    assert body["status"] == "failed"
    assert body["checks"]["reacher"] == {
        "ok": False,
        "error": "ReacherError: Reacher is not reachable at http://reacher"}
    assert all(body["checks"][name]["ok"] for name in PARTS
               if name != "reacher")


def test_a_part_that_does_not_answer_does_not_hold_up_the_others(
        client, monkeypatch):
    monkeypatch.setattr(api, "DEADLINE_SECONDS", 0.2)
    _parts(monkeypatch, redis=lambda: time.sleep(1.5) or {})

    started = time.monotonic()
    answer = client.get("/health")

    assert time.monotonic() - started < 1.0
    assert answer.status_code == 503
    assert answer.json()["checks"]["redis"] == {
        "ok": False, "error": "no answer within 0.2 s"}
    assert answer.json()["checks"]["database"]["ok"] is True


def test_live_asks_nobody(client, monkeypatch):
    _parts(monkeypatch, **{name: _fails(RuntimeError("asked"))
                           for name in PARTS})

    answer = client.get("/health/live")

    assert (answer.status_code, answer.json()) == (200, {"status": "ok"})


def test_an_error_never_shows_the_password(client, monkeypatch):
    monkeypatch.setenv("LEAD_ENGINE_DB_PASSWORD", "s3cret-p@ss")
    _parts(monkeypatch, database=_fails(RuntimeError(
        "could not log in with postgresql://lead_engine:s3cret-p@ss@db/x")))

    answer = client.get("/health")

    assert "s3cret-p@ss" not in answer.text
    assert answer.json()["checks"]["database"]["error"] == (
        "RuntimeError: could not log in with "
        "postgresql://lead_engine:***@db/x")


def test_a_long_error_is_cut_to_its_first_line(client, monkeypatch):
    _parts(monkeypatch, database=_fails(RuntimeError(
        "connection refused\n\tIs the server running?\n(Background ...)")))

    assert client.get("/health").json()["checks"]["database"]["error"] == (
        "RuntimeError: connection refused")


# ----------------------------------------- the parts, on a real database

def test_the_database_part_names_postgres_and_postgis(migrated_database,
                                                      monkeypatch):
    _on(monkeypatch, migrated_database)

    seen = api.check_database()

    assert seen["postgres"].startswith("17.")
    assert seen["postgis"].startswith("3.")


def test_the_schema_part_names_the_step_the_database_is_at(
        migrated_database, monkeypatch):
    _on(monkeypatch, migrated_database)

    assert api.check_schema() == {"step": migrate.head()}


def test_a_database_without_schema_is_not_ok(empty_database, monkeypatch):
    _on(monkeypatch, empty_database)

    with pytest.raises(api.NotThere, match="no schema yet"):
        api.check_schema()
    assert api.check_database()["postgis"] is None


def test_a_schema_behind_the_code_is_not_ok(migrated_database, monkeypatch):
    _on(monkeypatch, migrated_database)
    monkeypatch.setattr(migrate, "head", lambda: "a-newer-step")

    with pytest.raises(api.NotThere, match="the code expects a-newer-step"):
        api.check_schema()


# ------------------------------------------------------ the worker part

@pytest.mark.parametrize("seconds_ago",
                         [0, 12, worker.SILENT_AFTER_SECONDS - 5])
def test_a_worker_seen_lately_is_ok(monkeypatch, seconds_ago):
    memory = Memory()
    worker.sign_of_life(memory, now=time.time() - seconds_ago)
    monkeypatch.setattr(api, "_redis", lambda: memory)

    seen = api.check_worker()["last_seen_seconds_ago"]

    assert seconds_ago <= seen < seconds_ago + 2


def test_a_silent_worker_is_not_ok(monkeypatch):
    memory = Memory()
    monkeypatch.setattr(api, "_redis", lambda: memory)
    with pytest.raises(api.NotThere, match="no sign of life"):
        api.check_worker()

    worker.sign_of_life(memory,
                        now=time.time() - worker.SILENT_AFTER_SECONDS - 30)
    with pytest.raises(api.NotThere, match="last seen 7[5-9] s ago"):
        api.check_worker()


# ------------------------------------------------- when nothing is there

def test_with_everything_down_every_part_says_so_and_soon(client,
                                                          monkeypatch):
    _everything_down(monkeypatch)

    started = time.monotonic()
    answer = client.get("/health")
    took = time.monotonic() - started

    assert answer.status_code == 503
    checks = answer.json()["checks"]
    assert [name for name in PARTS if checks[name]["ok"]] == []
    assert "127.0.0.1" in checks["database"]["error"]
    assert "not reachable" in checks["reacher"]["error"]
    assert "not-the-real-one" not in answer.text
    assert took < api.DEADLINE_SECONDS + 2


def test_without_the_password_health_says_what_is_missing(client,
                                                          monkeypatch):
    monkeypatch.delenv("LEAD_ENGINE_DB_PASSWORD", raising=False)
    monkeypatch.setattr(settings, "ENV_FILE", None)     # as if without .env

    answer = client.get("/health")

    assert answer.status_code == 503
    assert "LEAD_ENGINE_DB_PASSWORD is missing" in (
        answer.json()["checks"]["database"]["error"])
