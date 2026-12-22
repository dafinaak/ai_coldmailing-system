"""Phase 9: the command of the schedule (lead_engine/monthly_command.py,
werkzeuge/lead-engine-monthly.py; 22.12.2026).

What it promises: exit 0 done, 1 failed or refused, 2 busy; resume needs a
name and a stopped refresh; status, plan and quality without --snapshot
write nothing; the backup waits while another start works.

The refresh, the sources and the notification are invented here.
"""
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import monitor, quality, refresh, releases
from lead_engine import monthly_command as command
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import engine, one, sql, url_of  # noqa: F401


@pytest.fixture
def database(engine, monkeypatch):
    """The command's database is the test's."""
    monkeypatch.setattr(refresh, "engine_of", lambda url=None: (
        sa.create_engine(url_of(engine), poolclass=NullPool)))
    monkeypatch.setattr(quality, "prices", lambda *args, **more: {})
    return engine


def a_stopped_refresh(engine):
    with engine.begin() as connection:
        run_id = refresh.create_run(connection, "month-2027-01", "monthly")
        connection.execute(sa.text(
            "UPDATE refresh_run SET status = 'stopped', completed_at = now() "
            "WHERE id = :id"), {"id": run_id})
        connection.execute(sa.text(
            "UPDATE refresh_step SET status = 'failed', tries = 4, "
            "finished_at = now() WHERE refresh_run_id = :id "
            "AND name = 'cc_index'"), {"id": run_id})
    return run_id


# ----------------------------------------------------------------- tick

def test_a_tick_that_finds_another_at_work_says_busy(monkeypatch, capsys):
    monkeypatch.setattr(refresh, "tick", lambda: {"busy": True})
    assert command.main(["tick"]) == command.BUSY
    assert "busy" in capsys.readouterr().out


def test_a_tick_says_what_it_did(monkeypatch, capsys):
    monkeypatch.setattr(refresh, "tick", lambda: {
        "month": {"month": "month-2027-01", "made": True},
        "requests": [{"id": 3, "action": "backup",
                      "outcome": "made and proven: x.dump"}],
        "routines": {"backup": "done"},
        "steps": [{"step": "cc_index", "part": "CC-MAIN-2026-51",
                   "outcome": "done"},
                  {"step": "overture",
                   "skipped": "Overture 2026-12-17.0 was read before"},
                  {"step": "cc_read", "waits": "no proven backup"}],
        "finished": "month-2027-01"})
    assert command.main(["tick"]) == command.DONE
    said = capsys.readouterr().out.splitlines()
    assert said == [
        "month: month-2027-01 (made now)",
        "request 3 (backup): made and proven: x.dump",
        "routine backup: done",
        "step cc_index [CC-MAIN-2026-51]: done",
        "step overture: skipped: Overture 2026-12-17.0 was read before",
        "step cc_read: waits: no proven backup",
        "the refresh month-2027-01 is done"]


# --------------------------------------------------------------- resume

def test_resume_needs_a_name(database):
    with pytest.raises(SystemExit):
        command.main(["resume"])


def test_resume_needs_a_stopped_refresh(database, capsys):
    assert command.main(["resume", "--by", "Dafina"]) == command.FAILED
    assert "no stopped refresh" in capsys.readouterr().err


def test_a_stopped_refresh_goes_on_or_leaves_its_step_out(database, capsys):
    a_stopped_refresh(database)
    assert command.main(["resume", "--by", "Dafina", "--skip"]) == \
        command.DONE
    assert capsys.readouterr().out.strip() == (
        "month-2027-01 goes on at the next start: the step cc_index is "
        "left out")
    assert one(database, "SELECT status FROM refresh_run") == "running"
    assert one(database, "SELECT status FROM refresh_step WHERE name = "
                         "'cc_index'") == "skipped"


# ------------------------------------------------- what reads only

def test_status_and_plan_write_nothing(database, capsys):
    assert command.main(["status"]) == command.DONE
    said = capsys.readouterr().out
    assert "no refresh yet" in said and "open alerts: 0" in said
    assert command.main(["plan", "--offline"]) == command.DONE
    shown = json.loads(capsys.readouterr().out)
    assert shown["month"].endswith("is made at the next start")
    assert "releases" not in shown
    assert one(database, "SELECT count(*) FROM refresh_run") == 0
    a_stopped_refresh(database)
    assert command.main(["status"]) == command.DONE
    said = capsys.readouterr().out
    assert "month-2027-01 (monthly): stopped" in said
    assert "   2 cc_index: failed, 4 failed tries" in said


def test_quality_keeps_the_numbers_only_with_snapshot(database, capsys):
    assert command.main(["quality"]) == command.DONE
    shown = json.loads(capsys.readouterr().out)
    assert set(shown) == {"month", "metrics", "costs", "usage",
                          "waiting_for_word"}
    assert one(database, "SELECT count(*) FROM quality_snapshot") == 0
    assert command.main(["quality", "--snapshot"]) == command.DONE
    assert one(database, "SELECT count(*) FROM quality_snapshot") == 1


# --------------------------------------------------------------- monitor

def test_monitor_keeps_the_alerts_and_tells_with_notify(database,
                                                        monkeypatch,
                                                        capsys):
    monkeypatch.setattr(monitor, "look", lambda connection, now: [
        monitor.Finding("disk_low", "", "Only 10% of the disk is free.")])
    told = []
    monkeypatch.setattr(monitor, "tell",
                        lambda said, **more: told.append(said))
    assert command.main(["monitor"]) == command.DONE
    assert capsys.readouterr().out.splitlines() == [
        "1 found, 1 new, 0 resolved, 1 open",
        "  [disk_low] Only 10% of the disk is free."]
    assert told == []
    assert command.main(["monitor", "--notify"]) == command.DONE
    assert told == ["Lead Engine: 1 new alert(s) - the disk is almost full"]
    assert command.main(["monitor", "--notify"]) == command.DONE
    assert len(told) == 1


# ---------------------------------------------------- backup and OSM

def test_the_backup_waits_while_a_start_works(database, monkeypatch,
                                              capsys):
    held = sa.create_engine(url_of(database), poolclass=NullPool)
    try:
        with refresh.locked(held) as got:
            assert got
            assert command.main(["backup"]) == command.BUSY
    finally:
        held.dispose()
    monkeypatch.setattr(refresh.Tick, "day_backup",
                        lambda self, force=False, request_id=None: None)
    assert command.main(["backup"]) == command.FAILED
    monkeypatch.setattr(refresh.Tick, "day_backup",
                        lambda self, force=False, request_id=None:
                        "schedule/lead_engine-1.dump")
    assert command.main(["backup"]) == command.DONE
    assert "made and proven: schedule/lead_engine-1.dump" in \
        capsys.readouterr().out


def test_fetch_osm_says_what_failed(monkeypatch, capsys, tmp_path):
    def broken(folder):
        raise releases.ReleaseError("the md5 of the file differs")

    monkeypatch.setattr(releases, "fetch_osm", broken)
    assert command.main(["fetch-osm", "--folder", str(tmp_path)]) == \
        command.FAILED
    assert "md5" in capsys.readouterr().err
    monkeypatch.setattr(releases, "fetch_osm", lambda folder: {
        "file": "germany-20261231.osm.pbf", "on_disk": True})
    assert command.main(["fetch-osm"]) == command.DONE
    assert "is on disk already" in capsys.readouterr().out
