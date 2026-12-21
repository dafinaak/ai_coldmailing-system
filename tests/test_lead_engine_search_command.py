"""Phase 7: the command of the searches and the lists
(lead_engine/search_command.py, werkzeuge/lead-engine-search.py;
21.12.2026).

What it promises: a file of postcodes is read and counted on a dry run, and
stored after a backup otherwise; a search reads only; a list is of one
profile, written apart from the FERTIG lists and written down; nothing is
sent. Every firm, person and address here is invented; the domains end in
".example".
"""
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import exclusions, profiles
from lead_engine import search_command as command
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import sql
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)
from tests.test_lead_engine_search import a_firm


@pytest.fixture
def engine(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(command, "PROJECT", tmp_path)
    monkeypatch.setattr(command, "REPORTS", tmp_path / "phase7")
    monkeypatch.setattr(command, "_readers", lambda: {
        "blocklist": lambda daten_dir: [],
        "contacted": lambda daten_dir: set(),
        "lists": lambda daten_dir: exclusions.old_lists(daten_dir)})
    from lead_engine import gap_report
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: {"30159"})
    return tmp_path


def run(project, *argv):
    """The exit code and the report this call wrote (None: none)."""
    folder = project / "phase7"
    before = set(folder.glob("*.json")) if folder.exists() else set()
    code = command.main(list(argv))
    new = (set(folder.glob("*.json")) if folder.exists() else set()) - before
    assert len(new) <= 1
    return code, (json.loads(new.pop().read_text(encoding="utf-8"))
                  if new else None)


# ------------------------------------------------------------ postcodes

def test_postcodes_are_counted_then_stored_after_a_backup(engine, project,
                                                          backups):
    table = project / "plz.csv"
    table.write_text("plz,ort,lat,lon\n30159,Hannover,52.37,9.73\n"
                     "30159,Hannover,52.37,9.73\n3015,Kaputt,1,1\n"
                     "38100,Braunschweig,52.26,10.52\n", encoding="utf-8")
    code, report = run(project, "postcodes", "--plz-koordinaten",
                       str(table), "--dry-run")
    assert code == command.DONE
    assert report["counts"]["would_store"] == 2
    assert report["counts"]["skipped_twice"] == 1
    assert report["counts"]["skipped_unreadable"] == 1
    assert sql(engine, "SELECT * FROM postcode_area") == [] and backups == []
    code, report = run(project, "postcodes", "--plz-koordinaten", str(table))
    assert code == command.DONE and len(backups) == 1
    assert report["counts"]["stored"] == 2
    assert sorted(sql(engine, "SELECT postcode, place, source FROM "
                              "postcode_area")) == [
        ("30159", "Hannover", "plz_koordinaten"),
        ("38100", "Braunschweig", "plz_koordinaten")]


def test_postcodes_need_one_readable_file(engine, project, backups):
    assert run(project, "postcodes")[0] == command.FAILED
    assert run(project, "postcodes", "--geonames", "a.txt",
               "--plz-koordinaten")[0] == command.FAILED
    assert run(project, "postcodes", "--geonames",
               str(project / "missing.txt"))[0] == command.FAILED
    assert backups == []


def test_the_default_table_is_the_old_chains():
    assert command.PLZ_KOORDINATEN.name == "plz_koordinaten.csv"
    assert command.PLZ_KOORDINATEN.parent.name == "daten"


# ----------------------------------------------------- find and export

def test_find_reads_only_and_shows_rows(engine, project, backups):
    a_firm(engine, "Gut Muster", first="Nina")
    code, report = run(project, "find", "--profile", "it", "--zone", "30",
                       "--show", "5")
    assert code == command.DONE
    assert report["counts"]["sheet_send"] == 1
    assert report["rows"][0]["address"] == "nina@gut-muster.example"
    assert report["region"] == "zone 30 (1 postcodes)"
    assert report["warnings"][0].startswith("The history of Instantly")
    assert backups == [] and sql(engine, "SELECT * FROM export") == []


def test_an_export_is_one_profile_and_written_apart(engine, project,
                                                    backups):
    a_firm(engine, "Gut Muster", first="Nina")
    assert run(project, "export", "--profile", "it", "--profile", "prozess",
               "--name", "Zwei")[0] == command.FAILED
    code, report = run(project, "export", "--profile", "it", "--zone", "30",
                       "--name", "Zona 30", "--by", "dafina")
    assert code == command.DONE
    folder = project / "laeufe" / "lead-engine" / "exports"
    [path] = list(folder.iterdir())
    assert report["file"] == str(path)
    assert path.name.startswith("IT-Liste-Emails-Zona-30-LE-")
    assert "FERTIG" not in path.name
    assert sql(engine, "SELECT name, created_by FROM export") == [
        ("Zona 30", "dafina")]
    # The next list of the same people says they are on a list already.
    code, report = run(project, "find", "--profile", "it", "--zone", "30")
    assert report["counts"]["sheet_listed"] == 1


def test_a_saved_search_is_found_by_its_name(engine, project, backups):
    a_firm(engine, "Gut Muster", first="Nina")
    sql(engine, "INSERT INTO search (name, filters) VALUES ('Zona 30', "
                "CAST(:filters AS jsonb))",
        filters=json.dumps({"profiles": ["it"], "region": {
            "mode": "zone", "zone": "30"}}))
    code, report = run(project, "find", "--search", "Zona 30")
    assert code == command.DONE and report["key"] == "Zona 30"
    assert report["counts"]["sheet_send"] == 1
    assert run(project, "find", "--search", "Zona 30", "--profile",
               "it")[0] == command.FAILED
    assert run(project, "find", "--search", "Zona 99")[0] == command.FAILED
    code, report = run(project, "export", "--search", "Zona 30")
    assert code == command.DONE
    assert sql(engine, "SELECT e.name, s.name FROM export e JOIN search s "
                       "ON s.id = e.search_id") == [("Zona 30", "Zona 30")]
    code, report = run(project, "searches")
    assert [row["name"] for row in report["searches"]] == ["Zona 30"]
    assert report["searches"][0]["exports"] == 1
