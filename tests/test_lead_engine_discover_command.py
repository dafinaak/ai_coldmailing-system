"""Phase 3: the command of the discovery (lead_engine/discover_command.py,
werkzeuge/lead-engine-discover.py).

What it promises: a dry run reads and counts without a database; a run
backs up first and is not read twice; what is refused says why and fails;
a run that is not finished says so; the report of gaps prints one line per
zone and profile.
"""
from datetime import datetime
import json
import os
import re
import stat

import pytest
import sqlalchemy as sa

from lead_engine import discover_command as command
from lead_engine import gap_report
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_discovery_cc import NOV, hit, index
from tests.test_lead_engine_gap_report import CODES, seed


@pytest.fixture
def reports(tmp_path, monkeypatch):
    folder = tmp_path / "reports"
    monkeypatch.setattr(command, "REPORTS", folder)
    return folder


@pytest.fixture
def url(migrated_database, monkeypatch):
    empty_the_tables(migrated_database)
    monkeypatch.setattr(command, "database_url", lambda: migrated_database)
    return migrated_database


@pytest.fixture
def backups(monkeypatch):
    made = []

    def fake():
        made.append(1)
        return {"dump": f"test-{len(made)}.dump"}
    monkeypatch.setattr(command, "backup_and_verify", fake)
    return made


def crawl_on_disk(tmp_path):
    return index(tmp_path / "cc-index", NOV, {"part-00001.parquet": [
        hit("https://firma.de/"), hit("https://firma.de/impressum"),
        hit("https://andere.de/kontakt")]})


def written(folder):
    (path,) = folder.glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_report_is_never_overwritten(reports, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 20, 12, 0, tzinfo=tz)
    monkeypatch.setattr(command, "datetime", Frozen)

    first = command.write_report({"n": 1}, "osm", "2026-12-18T21:20:00Z")
    second = command.write_report({"n": 2}, "osm", "2026-12-18T21:20:00Z")

    assert first.name == "osm-2026-12-18T21-20-00Z-20261220-120000.json"
    assert second.name == "osm-2026-12-18T21-20-00Z-20261220-120000-2.json"
    assert json.loads(first.read_text(encoding="utf-8")) == {"n": 1}
    assert json.loads(second.read_text(encoding="utf-8")) == {"n": 2}


@pytest.mark.parametrize("count, shown", [
    (500, "500 bytes"), (2048, "2.0 KB"), (5 * 1024 ** 2, "5.0 MB"),
    (int(2.5 * 1024 ** 3), "2.5 GB"), (3 * 1024 ** 4, "3,072.0 GB")])
def test_sizes_are_shown_as_people_read_them(count, shown):
    assert command._size(count) == shown


@pytest.mark.skipif(os.name == "nt", reason="Windows has no owner-only mode")
def test_only_the_owner_may_read_a_report(reports):
    path = command.write_report({"n": 1}, "gap-report")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_dry_run_reads_and_counts_without_a_database(tmp_path, reports,
                                                       monkeypatch, capsys):
    def no_database():
        raise AssertionError("a dry run needs no database")
    monkeypatch.setattr(command, "database_url", no_database)

    code = command.main(["common-crawl", "--crawl", NOV, "--index-dir",
                         str(crawl_on_disk(tmp_path)), "--dry-run"])

    assert code == command.DONE
    out = capsys.readouterr().out
    assert "dry run, read and counted, nothing written" in out
    assert written(reports)["counts"]["candidates"] == 2


def test_a_run_backs_up_first_and_is_not_read_twice(tmp_path, reports, url,
                                                    backups, capsys):
    args = ["common-crawl", "--crawl", NOV, "--index-dir",
            str(crawl_on_disk(tmp_path))]

    assert command.main(args) == command.DONE
    first = capsys.readouterr().out
    assert f"common_crawl {NOV}: done" in first and "inserted" in first
    assert re.search(r"took [0-9.,]+ s; source_record is now [0-9.,]+ "
                     r"(bytes|KB|MB) on disk", first)
    assert backups == [1]

    assert command.main(args) == command.DONE
    assert "already read" in capsys.readouterr().out
    assert backups == [1]                       # no second backup
    assert len(list(reports.glob("*.json"))) == 2

    assert command.main([*args, "--again"]) == command.DONE
    again = capsys.readouterr().out
    assert re.search(r"inserted\s+0\n", again)
    assert re.search(r"updated\s+0\n", again)
    assert re.search(r"unchanged\s+2\n", again)
    assert "left alone, checked before and after" in again
    assert backups == [1, 1]


def test_a_run_cut_off_by_the_clock_says_it_is_not_finished(tmp_path, reports,
                                                            url, backups,
                                                            capsys):
    args = ["common-crawl", "--crawl", NOV, "--index-dir",
            str(crawl_on_disk(tmp_path))]

    assert command.main([*args, "--minutes", "0"]) == command.NOT_FINISHED
    assert "not finished: start the same command again" in \
        capsys.readouterr().out
    assert command.main(args) == command.DONE


def test_a_refused_run_says_why_and_fails(tmp_path, reports, capsys):
    code = command.main(["common-crawl", "--crawl", NOV, "--index-dir",
                         str(tmp_path)])
    assert code == command.FAILED
    assert "failed:" in capsys.readouterr().err
    assert not reports.exists()


def test_a_database_that_is_not_there_is_said_plainly(tmp_path, reports,
                                                      monkeypatch, backups,
                                                      capsys):
    monkeypatch.setattr(command, "database_url", lambda: sa.engine.URL.create(
        "postgresql+psycopg", username="nobody", password="none",
        host="127.0.0.1", port=1, database="nothing"))

    code = command.main(["common-crawl", "--crawl", NOV, "--index-dir",
                         str(crawl_on_disk(tmp_path))])

    assert code == command.FAILED
    assert "database is not reachable" in capsys.readouterr().err
    assert backups == []


def test_the_gap_report_prints_a_line_per_zone_and_profile(url, reports,
                                                           monkeypatch,
                                                           capsys):
    seed(url)
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: CODES)

    code = command.main(["gap-report", "--zone", "30", "--profile", "it",
                         "--profile", "prozess"])

    assert code == command.DONE
    lines = capsys.readouterr().out.splitlines()
    it_line = next(line for line in lines if line.startswith("30    it "))
    assert " 75.0 %" in it_line and " 66.7 %" in it_line
    assert any(line.startswith("30    prozess ") for line in lines)
    report = written(reports)
    assert [(z["zone"], z["profile"]) for z in report["zones"]] == [
        ("30", "it"), ("30", "prozess")]


@pytest.mark.parametrize("error", [
    KeyError("Zone '999' steht nicht in der Tabelle"),
    FileNotFoundError("laeufe/leadquellen/zone-999.csv")])
def test_a_zone_without_its_codes_fails_plainly_before_the_database(
        reports, monkeypatch, capsys, error):
    def unknown(zone, profile):
        raise error
    monkeypatch.setattr(gap_report, "zone_codes", unknown)

    def no_database():
        raise AssertionError("refused before the database")
    monkeypatch.setattr(command, "database_url", no_database)

    assert command.main(["gap-report", "--zone", "999"]) == command.FAILED
    err = capsys.readouterr().err
    assert err.startswith("failed: zone 999 (it): ")
    assert "Zone '999' steht" in err or "zone-999.csv" in err
    assert not reports.exists()


def test_the_profiles_are_those_of_the_old_chain():
    from pipeline.zielgruppen import ZIELGRUPPEN
    assert command.PROFILES == tuple(ZIELGRUPPEN)
