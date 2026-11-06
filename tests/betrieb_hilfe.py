"""Run one store's contract tests against both storages.

Phase 6, steps 6b onwards (05.11.2026). The same idea as the fixtures in
tests/test_sperrliste_speicher.py, written once for the stores that came
after it:

* every Postgres test gets its OWN schema, with the tables copied from
  the real ones (`LIKE betrieb.x INCLUDING ALL`). These tests empty and
  count tables; on the real ones they would delete real data.
* the DDL comes from the real tables, not from a copy in the test - a
  column added to the real table is in the test table too.

Usage, in a test module:

    @pytest.fixture(params=["datei", "postgres"])
    def speicher(request, tmp_path, monkeypatch):
        from pipeline import guthaben
        yield from beide_ablagen(request, tmp_path, monkeypatch, guthaben,
                                 ["dropcontact_guthaben"])
"""
from __future__ import annotations

import re

import pytest


def pg_url() -> str:
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


def beide_ablagen(request, tmp_path, monkeypatch, modul, tabellen,
                  quelle="betrieb"):
    """Yields (modul, tmp_path), switched to the storage in request.param."""
    if request.param == "datei":
        monkeypatch.setattr(modul, "ABLAGE", "datei")
        yield modul, tmp_path
        return

    psycopg = pytest.importorskip("psycopg")
    url = pg_url()
    if not url:
        pytest.skip("POSTGRES_URL steht nicht in .env")
    try:
        db = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError as fehler:
        pytest.skip(f"Postgres nicht erreichbar ({fehler})")

    schema = "btest_" + re.sub(r"[^a-z0-9]+", "_",
                               request.node.name.lower())[:45]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            c.execute(f"CREATE SCHEMA {schema}")
            for tabelle in tabellen:
                c.execute(f"CREATE TABLE {schema}.{tabelle} "
                          f"(LIKE {quelle}.{tabelle} INCLUDING ALL)")
        db.commit()
        monkeypatch.setattr(modul, "ABLAGE", "postgres")
        monkeypatch.setattr(modul, "SCHEMA", schema)
        monkeypatch.setattr(modul, "URL", url)
        yield modul, tmp_path
    finally:
        db.rollback()
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()
