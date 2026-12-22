"""Phase 9, V5: the schedule's backups - one a day, proven, the runs of the
day leaning on it; 7 daily ones kept and the first of each of the last 3
months; the schedule removes only its own (lead_engine/backup.py,
discover_command.backup_and_verify; 22.12.2026).

No database is dumped here: the files of a backup are invented.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from lead_engine import backup, discover_command

NOW = datetime(2027, 2, 3, 6, 0, tzinfo=timezone.utc)


def made(folder, when, proven=True, checked_at=None, size=4):
    """A backup of the schedule's kind: the dump, its description and,
    when proven, the note of its restore."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    dump = folder / f"lead_engine-{when:%Y%m%d-%H%M%S}.dump"
    dump.write_bytes(b"d" * size)
    dump.with_suffix(".json").write_text(json.dumps({
        "created_at": when.isoformat(), "bytes": 4,
        "schema_step": "e6a9c3d17b52"}), encoding="utf-8")
    if proven:
        backup.note_checked(dump, {"tables": 30, "rows": 1000},
                            checked_at or when + timedelta(minutes=5))
    return dump


# ---------------------------------------------------------- the proof

def test_the_note_of_a_restore_is_written_once(tmp_path):
    dump = made(tmp_path, NOW)
    note = backup.checked_path(dump)
    assert note.name == dump.stem + ".checked.json"
    said = json.loads(note.read_text(encoding="utf-8"))
    assert said == {"dump": dump.name, "checked_at": "2027-02-03T06:05:00+00:00",
                    "tables": 30, "rows": 1000}
    with pytest.raises(FileExistsError):
        backup.note_checked(dump, {"tables": 1}, NOW)


# --------------------------------------------------------- reusable

def test_a_proven_whole_backup_of_the_day_is_leant_on(tmp_path):
    dump = made(tmp_path, NOW - timedelta(hours=2))
    found = backup.reusable(dump, now=NOW, folder=tmp_path)
    assert found == {"dump": str(dump), "reused": True,
                     "checked_at": "2027-02-03T04:05:00+00:00",
                     "tables": 30, "rows": 1000,
                     "schema_step": "e6a9c3d17b52"}


@pytest.mark.parametrize("why, how", [
    ("outside the schedule's folder", "elsewhere"),
    ("not whole", "cut"),
    ("not proven", "unproven"),
    ("proven more than a day ago", "old"),
    ("proven in the future", "future"),
    ("its note unreadable", "broken"),
    ("gone", "gone"),
])
def test_a_backup_that_cannot_be_leant_on(tmp_path, why, how):
    folder = tmp_path / "schedule"
    when = NOW - timedelta(hours=2)
    if how == "elsewhere":
        dump = made(tmp_path / "by-hand", when)
    elif how == "cut":
        dump = made(folder, when, size=3)
    elif how == "unproven":
        dump = made(folder, when, proven=False)
    elif how == "old":
        dump = made(folder, NOW - timedelta(hours=30))
    elif how == "future":
        dump = made(folder, when, checked_at=NOW + timedelta(hours=1))
    elif how == "broken":
        dump = made(folder, when, proven=False)
        backup.checked_path(dump).write_text("{not json", encoding="utf-8")
    else:
        dump = folder / "lead_engine-none.dump"
    assert backup.reusable(dump, now=NOW, folder=folder) is None, why


# ------------------------------------------------- which ones are kept

def days(start, count):
    return [start + timedelta(days=number) for number in range(count)]


def names(dumps):
    return sorted(Path(dump).name[12:20] for dump in dumps)


def test_the_backups_newest_first(tmp_path):
    for when in days(datetime(2027, 1, 30, 6, tzinfo=timezone.utc), 3):
        made(tmp_path, when, proven=when.day != 31)
    found = backup.schedule_backups(tmp_path)
    assert [(entry["dump"].name[12:20], entry["checked"])
            for entry in found] == [("20270201", True), ("20270131", False),
                                    ("20270130", True)]
    assert backup.schedule_backups(tmp_path / "none") == []


def test_seven_daily_ones_and_the_first_of_each_month_stay(tmp_path):
    for when in days(datetime(2027, 1, 25, 6, tzinfo=timezone.utc), 10):
        made(tmp_path, when)
    gone = backup.to_remove(backup.schedule_backups(tmp_path))
    # Of the ten, 28.01-03.02 are the seven newest; the 25th is January's
    # first. The 26th and 27th have seven newer proven ones.
    assert names(gone) == ["20270126", "20270127"]


def test_with_seven_or_fewer_proven_nothing_goes(tmp_path):
    for when in days(datetime(2027, 1, 20, 6, tzinfo=timezone.utc), 9):
        made(tmp_path, when, proven=when.day < 23 or when.day > 26)
    # Five proven ones and four that failed their proof: the failed ones
    # do not count as the seven - nothing goes.
    assert backup.to_remove(backup.schedule_backups(tmp_path)) == []


def test_an_unproven_one_does_not_count_among_the_seven(tmp_path):
    for when in days(datetime(2027, 1, 24, 6, tzinfo=timezone.utc), 9):
        made(tmp_path, when, proven=when.day != 31)
    gone = backup.to_remove(backup.schedule_backups(tmp_path))
    # Proven: 24-30 and 01.02: eight. The seventh newest proven is the
    # 25th; only the 24th is older - and it is January's first.
    assert gone == []


def test_the_first_of_a_month_stays_only_three_months(tmp_path):
    for month in (10, 11, 12):
        made(tmp_path, datetime(2026, month, 1, 6, tzinfo=timezone.utc))
    for when in days(datetime(2027, 1, 1, 6, tzinfo=timezone.utc), 8):
        made(tmp_path, when)
    gone = backup.to_remove(backup.schedule_backups(tmp_path))
    # The firsts of November, December and January stay; October's goes.
    assert names(gone) == ["20261001"]


# ------------------------------------------------------------ remove

def test_only_the_schedules_own_backups_are_removed(tmp_path):
    folder = tmp_path / "schedule"
    old = made(folder, NOW - timedelta(days=9))
    by_hand = made(tmp_path, NOW - timedelta(days=9))
    with pytest.raises(backup.BackupError):
        backup.remove([by_hand], folder)
    assert by_hand.exists()
    assert backup.remove([old], folder) == [old.name]
    assert sorted(path.name for path in folder.iterdir()) == []


# ------------------------------------------------- the day's backup

@pytest.fixture
def no_new_backup(monkeypatch, tmp_path):
    made_now = []

    def create(folder=None):
        made_now.append(folder)
        dump = tmp_path / "new.dump"
        dump.write_bytes(b"new")
        return dump

    monkeypatch.setattr(backup, "create", create)
    monkeypatch.setattr(backup, "verify", lambda dump: {
        "tables": 1, "rows": 1, "schema_step": "x"})
    monkeypatch.setattr(backup, "SCHEDULE_FOLDER", tmp_path / "schedule")
    return made_now


def test_a_run_of_the_schedule_leans_on_the_days_backup(monkeypatch,
                                                        tmp_path,
                                                        no_new_backup):
    dump = made(tmp_path / "schedule",
                datetime.now(timezone.utc) - timedelta(hours=1))
    monkeypatch.setenv(backup.DAY_BACKUP_ENV, str(dump))
    found = discover_command.backup_and_verify()
    assert found["dump"] == str(dump) and found["reused"] is True
    assert no_new_backup == []


def test_by_hand_or_without_a_good_one_a_backup_is_made(monkeypatch,
                                                        tmp_path,
                                                        no_new_backup):
    monkeypatch.delenv(backup.DAY_BACKUP_ENV, raising=False)
    assert discover_command.backup_and_verify()["dump"].endswith("new.dump")
    old = made(tmp_path / "schedule",
               datetime.now(timezone.utc) - timedelta(days=2))
    monkeypatch.setenv(backup.DAY_BACKUP_ENV, str(old))
    found = discover_command.backup_and_verify()
    assert found["dump"].endswith("new.dump") and "reused" not in found
    assert len(no_new_backup) == 2
