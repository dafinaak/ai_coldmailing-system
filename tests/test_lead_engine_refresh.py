"""Phase 9, V1, V2, V5, V7, V9 and V10: the monthly refresh and the regular
work of the schedule (lead_engine/refresh.py; 22.12.2026).

What it promises:
- the steps go in their order, and the next start goes on where one
  stopped; every command runs once;
- of two starts at once only one works;
- a failed step is tried again after 1, 6 and 24 hours, then the refresh
  stops, the monitor tells it, and it waits for a person; a step only not
  finished is no failed try, and after a refusal of the archive it waits a
  day;
- no step costs money or reaches somebody, and check() refuses every such
  command whatever asks for it;
- one proven backup a day, and every step that writes leans on it;
- a button only asks: the next start does it;
- Instantly is read only after Dafina's first reading by hand: its
  campaigns every hour, the whole reading once a day;
- the recheck runs only with the switch on and within the month's limit;
- only what can be fetched again is removed.

The commands, the backup, the sources, Instantly and the clock are
invented here: nothing is started, nothing leaves this machine.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (backup, instantly_history, monitor, monthly_command,
                         refresh)
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, engine, firm, head, one, sql, url_of)

START = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
CRAWL = "CC-MAIN-2026-51"
FOUND = {
    "checked_at": "2027-01-01T06:00:00+00:00",
    "common_crawl": {"newest": CRAWL, "newest_read": "CC-MAIN-2026-47",
                     "to_read": [CRAWL]},
    "overture": {"newest": "2026-12-17.0", "read_before": False},
    "osm": {"day": "2026-12-31", "file": "germany-20261231.osm.pbf",
            "on_disk": False},
}
COMMANDS = [
    "lead-engine-cc-index.py", "lead-engine-discover.py common-crawl",
    "lead-engine-discover.py overture", "lead-engine-monthly.py fetch-osm",
    "lead-engine-discover.py osm", "lead-engine-impressum.py fetch",
    "lead-engine-impressum.py read", "lead-engine-companies.py create",
    "lead-engine-companies.py merge", "lead-engine-companies.py proposals",
    "lead-engine-companies.py home", "lead-engine-companies.py classify",
    "lead-engine-emails.py home-emails", "lead-engine-emails.py mx",
    "lead-engine-emails.py learn", "lead-engine-emails.py candidates"]
NOT_WRITING = {"lead-engine-cc-index.py", "lead-engine-monthly.py fetch-osm"}


class Clock:
    """The time of the tests: the wall clock and the monotonic one go on
    together."""

    def __init__(self, now=START):
        self.at = now
        self.t = 0.0

    def advance(self, seconds=0, **more):
        step = timedelta(seconds=seconds, **more)
        self.at += step
        self.t += step.total_seconds()

    def now(self):
        return self.at

    def monotonic(self):
        return self.t


class FakeRun:
    """The commands of the schedule, invented. answers: "<tool> <command>"
    -> an exit code, "timeout", (code, report) or a callable."""

    def __init__(self, clock, tmp_path, answers=None, seconds=60):
        self.clock = clock
        self.tmp = tmp_path
        self.answers = dict(answers or {})
        self.seconds = seconds
        self.calls = []

    def __call__(self, argv, *, cwd, env, stdout, stderr, timeout):
        tool = Path(argv[1]).name
        command = (argv[2] if len(argv) > 2 and not argv[2].startswith("--")
                   else None)
        key = f"{tool} {command}" if command else tool
        self.calls.append({"key": key, "argv": list(argv), "env": env,
                           "timeout": timeout})
        self.clock.advance(self.seconds)
        answer = self.answers.get(key, 0)
        if callable(answer):
            answer = answer(argv)
        if answer == "timeout":
            raise subprocess.TimeoutExpired(argv, timeout)
        if isinstance(answer, tuple):
            answer, report = answer
            path = self.tmp / f"report-{len(self.calls)}.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            stdout.write(f"some line\nreport: {path}\n")
        if answer == 1:
            stdout.write("failed: the invented command failed\n")
        return subprocess.CompletedProcess(argv, answer)

    def keys(self):
        return [call["key"] for call in self.calls]


class FakeBackup:
    """A backup and its proof, invented: the files as backup.create and
    note_checked write them."""

    def __init__(self, clock, fail=False):
        self.clock = clock
        self.made = []
        self.fail = fail

    def __call__(self, folder):
        if self.fail:
            raise backup.BackupError("the restored database is not what "
                                     "was written down")
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = self.clock.now().strftime("%Y%m%d-%H%M%S")
        dump = folder / f"lead_engine-{stamp}-{len(self.made)}.dump"
        dump.write_bytes(b"dump")
        dump.with_suffix(".json").write_text(json.dumps({
            "created_at": self.clock.now().isoformat(), "bytes": 4,
            "schema_step": "e6a9c3d17b52"}), encoding="utf-8")
        self.made.append(dump)
        return dump, {"tables": 3, "rows": 10, "schema_step": "e6a9c3d17b52"}


def fetch_osm_into(folder):
    def answer(argv):
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / "germany-20261231.osm.pbf").write_bytes(b"osm")
        return 0
    return answer


@pytest.fixture
def world(engine, tmp_path):
    """Everything a start needs, invented."""
    clock = Clock()
    told = []
    folders = {"logs": tmp_path / "phase9", "schedule": tmp_path / "schedule",
               "osm": tmp_path / "osm", "index": tmp_path / "cc-index",
               "backups": tmp_path / "backups"}
    run = FakeRun(clock, tmp_path, {
        "lead-engine-monthly.py fetch-osm": fetch_osm_into(folders["osm"])})
    made = FakeBackup(clock)

    def quiet_look(connection, now):
        return monitor.look(connection, now, health=None,
                            disk=lambda path: (100, 10, 90),
                            backups_folder=folders["backups"],
                            schedule_folder=folders["schedule"],
                            last_tick=tmp_path / "last-tick", budgets={})

    def osascript(argv, **more):
        told.append(argv[-1])

    def options(**more):
        found = {
            "now": clock.now, "clock": clock.monotonic, "run": run,
            "make_backup": made,
            "look": lambda connection, osm_folder=None: json.loads(
                json.dumps(FOUND)),
            "reader_of": lambda: None, "monitor_look": quiet_look,
            "tell": {"run": osascript, "platform": "darwin"},
            "environ": {}, "env_file": None, "python": "python",
            "logs": folders["logs"], "schedule_folder": folders["schedule"],
            "osm_folder": folders["osm"], "index_folder": folders["index"],
            "real_checks": False, "last_tick": tmp_path / "last-tick"}
        found.update(more)
        return found

    def start(**more):
        return refresh.tick(url_of(engine), **options(**more))

    return {"engine": engine, "clock": clock, "run": run, "made": made,
            "told": told, "folders": folders, "options": options,
            "start": start, "tmp": tmp_path}


def steps(engine, key=None):
    return sql(engine, "SELECT s.name, s.status, s.tries FROM refresh_step s "
                       "JOIN refresh_run r ON r.id = s.refresh_run_id "
                       + ("WHERE r.key = :key " if key else "")
                       + "ORDER BY s.position", key=key)


def status_of(engine, key):
    return one(engine, "SELECT status FROM refresh_run WHERE key = :key",
               key=key)


# ------------------------------------------------ the order of the steps

def test_the_steps_go_in_order_and_the_next_start_goes_on(world):
    world["run"].seconds = 600          # ten minutes a command
    first = world["start"]()
    assert first["month"] == {"month": "month-2027-01", "made": True}
    done_first = list(world["run"].keys())
    assert 0 < len(done_first) < len(COMMANDS)
    for _ in range(6):
        world["clock"].advance(minutes=15)
        world["start"]()
    assert world["run"].keys() == COMMANDS
    assert {status for _, status, _ in steps(world["engine"])} == {"done"}
    assert status_of(world["engine"], "month-2027-01") == "done"
    report = Path(one(world["engine"], "SELECT counts->>'report' FROM "
                                       "refresh_run"))
    written = json.loads(report.read_text(encoding="utf-8"))
    assert [step["name"] for step in written["steps"]] == [
        step.name for step in refresh.STEPS]
    assert written["quality"]["month"] == "2027-01"


def test_every_command_is_one_the_schedule_may_start(world):
    world["run"].seconds = 1
    world["start"]()
    for call in world["run"].calls:
        refresh.check(call["argv"])
        if call["key"].endswith(("classify",)):
            assert "--free-only" in call["argv"]


def test_a_step_with_minutes_gets_them_and_the_writing_ones_the_backup(
        world):
    world["run"].seconds = 1
    world["start"]()
    dump = str(world["made"].made[0])
    for call in world["run"].calls:
        step = next(step for step in refresh.STEPS
                    if step.tool == Path(call["argv"][1]).name
                    and (not step.words or step.words[0] in call["argv"]))
        assert ("--minutes" in call["argv"]) == step.minutes, call["key"]
        if call["key"] in NOT_WRITING:
            assert backup.DAY_BACKUP_ENV not in call["env"]
        else:
            assert call["env"][backup.DAY_BACKUP_ENV] == dump, call["key"]
    assert len(world["made"].made) == 1


def test_of_two_starts_at_once_only_one_works(world):
    engine = sa.create_engine(url_of(world["engine"]), poolclass=NullPool)
    try:
        with refresh.locked(engine) as got:
            assert got
            assert world["start"]() == {"busy": True}
            assert world["run"].calls == []
            assert one(world["engine"],
                       "SELECT count(*) FROM refresh_run") == 0
    finally:
        engine.dispose()
    assert world["start"]()["month"]["made"] is True


def test_a_new_month_waits_for_the_refresh_before_it(world):
    with world["engine"].begin() as connection:
        refresh.create_run(connection, "month-2026-12", "monthly",
                           now=START - timedelta(days=20))
        connection.execute(sa.text(
            "UPDATE refresh_run SET status = 'stopped', completed_at = "
            "now()"))
        found = refresh.ensure_month(connection, START)
    assert found == {"month": "month-2027-01", "made": False,
                     "waits_for": "month-2026-12 (stopped)"}


# ------------------------------------------------- tries and stops

def test_a_failed_step_is_tried_again_after_1_6_and_24_hours_then_stops(
        world):
    world["run"].answers["lead-engine-cc-index.py"] = 1
    world["start"]()
    assert steps(world["engine"])[1] == ("cc_index", "pending", 1)
    told_first = list(world["told"])
    assert told_first and "failed and is tried again" in told_first[-1]

    for waited, tries in ((timedelta(minutes=59), 1),
                          (timedelta(minutes=1), 2),
                          (timedelta(hours=6), 3)):
        world["clock"].advance(waited.total_seconds())
        world["start"]()
        assert steps(world["engine"])[1] == ("cc_index", "pending", tries)
    world["clock"].advance(hours=23)
    world["start"]()
    assert steps(world["engine"])[1][2] == 3       # waits a day
    world["clock"].advance(hours=1)
    world["start"]()
    assert steps(world["engine"])[1] == ("cc_index", "failed", 4)
    assert status_of(world["engine"], "month-2027-01") == "stopped"
    assert world["run"].keys().count("lead-engine-cc-index.py") == 4
    kinds = {row[0] for row in sql(world["engine"],
                                   "SELECT kind FROM alert WHERE "
                                   "resolved_at IS NULL")}
    assert "refresh_stopped" in kinds
    assert "the refresh stopped" in world["told"][-1]
    error = one(world["engine"], "SELECT error FROM refresh_step "
                                 "WHERE name = 'cc_index'")
    assert error == "failed: the invented command failed"

    # Nothing goes on by itself, not even a day later.
    world["clock"].advance(days=1)
    world["start"]()
    assert world["run"].keys().count("lead-engine-cc-index.py") == 4


def test_a_person_lets_a_stopped_refresh_go_on_or_leaves_the_step_out(
        world):
    world["run"].answers["lead-engine-cc-index.py"] = 1
    for _ in range(5):
        world["start"]()
        world["clock"].advance(days=2)
    assert status_of(world["engine"], "month-2027-01") == "stopped"
    with world["engine"].begin() as connection:
        with pytest.raises(ValueError):
            refresh.resume(connection, " ")
        found = refresh.resume(connection, "Dafina")
    assert found == {"run": "month-2027-01", "step": "cc_index",
                     "skipped": False}
    assert steps(world["engine"])[1] == ("cc_index", "pending", 0)
    world["start"]()
    assert steps(world["engine"])[1] == ("cc_index", "pending", 1)

    for _ in range(4):
        world["clock"].advance(days=2)
        world["start"]()
    with world["engine"].begin() as connection:
        assert refresh.resume(connection, "Dafina", skip=True)["skipped"]
    world["run"].answers["lead-engine-cc-index.py"] = 0
    world["run"].seconds = 1
    world["start"]()
    assert steps(world["engine"])[1][1] == "skipped"
    assert status_of(world["engine"], "month-2027-01") == "done"
    resumed = one(world["engine"], "SELECT counts->'resumed' FROM "
                                   "refresh_step WHERE name = 'cc_index'")
    assert [entry["by"] for entry in resumed] == ["Dafina", "Dafina"]


def test_a_step_not_finished_is_no_failed_try(world):
    world["run"].answers["lead-engine-discover.py common-crawl"] = 2
    world["start"]()
    world["clock"].advance(minutes=15)
    world["start"]()
    assert steps(world["engine"])[2] == ("cc_read", "pending", 0)
    assert world["run"].keys().count(
        "lead-engine-discover.py common-crawl") == 2


def test_after_the_archive_refused_the_step_waits_a_day_and_says_so(world):
    world["run"].seconds = 1
    world["run"].answers["lead-engine-impressum.py fetch"] = (
        2, {"status": "running", "key": "all-1", "archive_refused": True,
            "counts": {"stored": 40}})
    world["start"]()
    row = sql(world["engine"], "SELECT tries, not_before, counts FROM "
                               "refresh_step WHERE name = 'impressum_fetch'")
    tries, not_before, counts = row[0]
    assert tries == 0
    assert counts["archive_refused"] is True
    assert counts["reports"]["impressum_fetch"]["counts"] == {"stored": 40}
    assert not_before >= START + refresh.ARCHIVE_WAIT
    with world["engine"].begin() as connection:
        kinds = [finding.kind for finding in monitor._refresh(
            connection, world["clock"].now())]
    assert "archive_refused" in kinds
    world["clock"].advance(hours=23)
    world["start"]()
    assert world["run"].keys().count("lead-engine-impressum.py fetch") == 1
    world["clock"].advance(hours=1)
    world["run"].answers["lead-engine-impressum.py fetch"] = 0
    world["start"]()
    assert one(world["engine"], "SELECT status FROM refresh_step WHERE "
                                "name = 'impressum_fetch'") == "done"
    assert one(world["engine"], "SELECT counts ? 'archive_refused' FROM "
                                "refresh_step WHERE name = "
                                "'impressum_fetch'") is False


def test_a_download_cut_off_at_its_time_goes_on_a_step_that_hangs_fails(
        world):
    world["run"].answers["lead-engine-cc-index.py"] = "timeout"
    world["start"]()
    assert steps(world["engine"])[1] == ("cc_index", "pending", 0)
    world["run"].answers["lead-engine-cc-index.py"] = 0
    world["run"].answers["lead-engine-discover.py common-crawl"] = "timeout"
    world["clock"].advance(minutes=15)
    world["start"]()
    assert steps(world["engine"])[2] == ("cc_read", "pending", 1)


def test_the_releases_fail_as_a_try_when_a_source_cannot_be_asked(world):
    broken = {**FOUND, "overture": {"error": "ConnectionError: down"}}
    world["start"](look=lambda connection, osm_folder=None: broken)
    assert steps(world["engine"])[0] == ("releases", "pending", 1)
    assert "overture: ConnectionError" in one(
        world["engine"], "SELECT error FROM refresh_step "
                         "WHERE name = 'releases'")
    assert world["run"].calls == []


def test_a_source_with_nothing_new_is_skipped(world):
    quiet = {**FOUND,
             "common_crawl": {"newest": CRAWL, "newest_read": CRAWL,
                              "to_read": []},
             "overture": {"newest": "2026-12-17.0", "read_before": True}}
    world["run"].seconds = 1
    world["start"](look=lambda connection, osm_folder=None: quiet)
    skipped = dict(sql(world["engine"], "SELECT name, counts->>'skipped' "
                                        "FROM refresh_step WHERE status = "
                                        "'skipped'"))
    assert skipped == {"cc_index": "nothing new at Common Crawl",
                       "cc_read": "nothing new at Common Crawl",
                       "overture": "Overture 2026-12-17.0 was read before"}
    assert "lead-engine-discover.py overture" not in world["run"].keys()


# ------------------------------------------------------------ the guard

@pytest.mark.parametrize("words", [
    ("lead-engine-impressum.py", "ai", "--all", "--budget-usd", "5"),
    ("lead-engine-impressum.py", "live", "--all"),
    ("lead-engine-companies.py", "home", "--live", "--all"),
    ("lead-engine-companies.py", "classify", "--all"),
    ("lead-engine-companies.py", "classify", "--all", "--budget-usd", "3"),
    ("lead-engine-companies.py", "compare"),
    ("lead-engine-companies.py", "confirm", "3", "--by", "x"),
    ("lead-engine-emails.py", "verify", "--max-checks", "10"),
    ("lead-engine-emails.py", "dropcontact", "--max-credits", "5"),
    ("lead-engine-emails.py", "recheck", "--waiting-lists", "--max-checks",
     "5"),
    ("lead-engine-emails.py", "instantly-history"),
    ("lead-engine-instantly.py", "push", "--review", "1"),
    ("lead-engine-instantly.py", "send-approval", "--campaign", "c"),
    ("lead-engine-discover.py", "overture", "--again"),
    ("lead-engine-search.py", "export"),
])
def test_check_refuses_every_command_that_costs_or_reaches_out(words):
    with pytest.raises(refresh.Refused):
        refresh.check(["python", str(refresh.TOOLS / words[0]), *words[1:]])


def test_every_command_of_the_schedule_is_one_its_tool_takes(tmp_path):
    """Each step's words, with --minutes where it gets them, as the tool's
    own parser reads them: a word it does not know would fail only on the
    Mac, at the first real start."""
    from lead_engine import (companies_command, discover_command,
                             emails_command, impressum_command)
    parsers = {"lead-engine-discover.py": discover_command.parser,
               "lead-engine-impressum.py": impressum_command.parser,
               "lead-engine-companies.py": companies_command.parser,
               "lead-engine-emails.py": emails_command.parser,
               "lead-engine-monthly.py": monthly_command.parser}
    (tmp_path / "germany-20261231.osm.pbf").write_bytes(b"osm")
    checked = []
    for step in refresh.STEPS:
        folder = tmp_path / "empty" if step.name == "osm_download" \
            else tmp_path
        for label, argv in refresh.parts_of(step, FOUND, python="python",
                                            osm_folder=folder):
            if argv is None:
                continue
            words = argv[2:] + (["--minutes", "45"] if step.minutes else [])
            tool = Path(argv[1]).name
            if tool == "lead-engine-cc-index.py":
                # Its parser lives in its main(): the words it knows.
                assert set(words[::2]) <= {"--crawl", "--tld", "--fetch",
                                           "--out"}, words
            else:
                parsers[tool]().parse_args(words)
            checked.append(step.name)
    tool = str(refresh.TOOLS / "lead-engine-emails.py")
    for routine, words in (("instantly_read", ["instantly-history"]),
                           ("instantly_read", ["learn"]),
                           ("recheck", ["recheck", "--waiting-lists",
                                        "--max-checks", "7", "--minutes",
                                        "45"])):
        refresh.check(["python", tool, *words], routine=routine)
        emails_command.parser().parse_args(words)
    assert len(checked) == len(COMMANDS)


def test_check_refuses_a_tool_outside_werkzeuge(tmp_path):
    with pytest.raises(refresh.Refused):
        refresh.check(["python", str(tmp_path / "lead-engine-emails.py"),
                       "mx"])


def test_a_routine_may_start_only_its_own_command():
    tool = str(refresh.TOOLS / "lead-engine-emails.py")
    refresh.check(["python", tool, "instantly-history"],
                  routine="instantly_read")
    refresh.check(["python", tool, "recheck", "--waiting-lists",
                   "--max-checks", "4"], routine="recheck")
    with pytest.raises(refresh.Refused):
        refresh.check(["python", tool, "recheck", "--max-checks", "4"],
                      routine="recheck")
    with pytest.raises(refresh.Refused):
        refresh.check(["python", tool, "recheck", "--waiting-lists",
                       "--max-checks", "4"], routine="instantly_read")


def test_no_step_and_no_subcommand_is_one_that_costs_or_reaches_out(
        tmp_path):
    empty, with_file = tmp_path / "empty", tmp_path / "with-file"
    empty.mkdir()
    with_file.mkdir()
    (with_file / "germany-20261231.osm.pbf").write_bytes(b"osm")
    started = []
    for step in refresh.STEPS:
        assert not refresh.FORBIDDEN.intersection(step.words), step.name
        # The download is asked for while the file is missing, the reading
        # once it is there.
        folder = empty if step.name == "osm_download" else with_file
        parts = refresh.parts_of(step, FOUND, python="python",
                                 osm_folder=folder)
        assert not isinstance(parts, str), (step.name, parts)
        for label, argv in parts:
            if argv is not None:
                refresh.check(argv)
                started.append(argv)
    assert len(started) == len(COMMANDS)
    commands = monthly_command.parser()._subparsers._group_actions[0]
    assert set(commands.choices) == {"tick", "plan", "status", "resume",
                                     "monitor", "quality", "backup",
                                     "fetch-osm"}


# ------------------------------------------------------------- backups

def test_one_proven_backup_a_day(world):
    world["run"].seconds = 2900         # one command a start
    world["start"]()
    world["clock"].advance(minutes=15)
    world["start"]()
    assert len(world["made"].made) == 1
    world["clock"].advance(days=1)
    world["start"]()
    assert len(world["made"].made) == 2
    checked = sorted(world["folders"]["schedule"].glob("*.checked.json"))
    assert len(checked) == 2
    assert sql(world["engine"], "SELECT name, status FROM routine_run "
                                "WHERE name = 'backup'") == [
        ("backup", "done"), ("backup", "done")]


def test_without_a_proven_backup_nothing_that_writes_runs(world):
    world["made"].fail = True
    world["run"].seconds = 1
    world["start"]()
    # The download needs no backup; the first step that writes waits.
    assert world["run"].keys() == ["lead-engine-cc-index.py"]
    assert one(world["engine"], "SELECT status FROM refresh_step WHERE "
                                "name = 'cc_read'") == "pending"
    assert one(world["engine"], "SELECT count(*) FROM alert WHERE kind = "
                                "'backup_failed'") == 1
    assert any("backup" in said for said in world["told"])
    # Tried again only after six hours, not at every start.
    world["clock"].advance(minutes=15)
    world["start"]()
    assert one(world["engine"], "SELECT count(*) FROM routine_run "
                                "WHERE name = 'backup'") == 1


def test_the_schedule_removes_only_its_own_old_backups(world):
    world["run"].seconds = 2900
    for _ in range(9):
        world["start"]()
        world["clock"].advance(days=1)
    kept = sorted(path.name for path in
                  world["folders"]["schedule"].glob("*.dump"))
    # Seven of the days, and the first of the month (the 1st of January).
    assert len(kept) == 8
    assert kept[0] == world["made"].made[0].name


# ------------------------------------------------------------ requests

def request(engine, action, by="Dafina"):
    return one(engine, "INSERT INTO run_request (action, requested_by) "
                       "VALUES (:action, :by) RETURNING id",
               action=action, by=by)


def outcome(engine, request_id):
    return one(engine, "SELECT outcome FROM run_request WHERE id = :id",
               id=request_id)


def test_a_button_only_asks_and_the_next_start_does_it(world):
    with world["engine"].begin() as connection:
        refresh.create_run(connection, "month-2027-01", "monthly", now=START)
        connection.execute(sa.text(
            "UPDATE refresh_run SET status = 'done', completed_at = now()"))
    asked = request(world["engine"], "refresh")
    assert one(world["engine"], "SELECT count(*) FROM refresh_run") == 1
    world["run"].seconds = 2900
    world["start"]()
    assert outcome(world["engine"], asked) == f"started: request-{asked}"
    assert one(world["engine"], "SELECT requested_by FROM refresh_run "
                                "WHERE kind = 'requested'") == "Dafina"
    again = request(world["engine"], "refresh", by="Oliver")
    world["clock"].advance(minutes=15)
    world["start"]()
    assert outcome(world["engine"], again) == (
        f"not started: the refresh request-{asked} is running")


def test_the_buttons_for_backup_monitor_and_instantly(world):
    with world["engine"].begin() as connection:
        refresh.create_run(connection, "month-2027-01", "monthly", now=START)
        connection.execute(sa.text(
            "UPDATE refresh_run SET status = 'done', completed_at = now()"))
    made = request(world["engine"], "backup")
    looked = request(world["engine"], "monitor")
    read = request(world["engine"], "instantly")
    world["start"]()
    assert outcome(world["engine"], made).startswith("made and proven: ")
    assert outcome(world["engine"], looked).endswith("new")
    assert outcome(world["engine"], read) == (
        "not started: Instantly was never read by hand; the first reading "
        "is Dafina's (phase 8, step 11)")
    assert one(world["engine"], "SELECT count(*) FROM run_request "
                                "WHERE finished_at IS NULL") == 0


# ------------------------------------------------------------ Instantly

class FakeReader:
    def __init__(self, status=0):
        self.status = status
        self.asked = 0

    def campaigns(self):
        self.asked += 1
        return [{"id": "c-1", "name": "Testkampagne", "status": self.status}]

    def leads(self, campaign_id):
        raise AssertionError("the hourly look reads no contacts")


def first_read_by_hand(engine):
    sql(engine, "INSERT INTO discovery_run (source, status, params, counts, "
                "completed_at) VALUES (:source, 'done', '{\"key\": \"all\"}', "
                "'{}', :at)", source=instantly_history.SOURCE,
        at=START - timedelta(days=1))


def test_instantly_is_not_read_before_the_first_reading_by_hand(world):
    reader = FakeReader()
    world["start"](reader_of=lambda: reader)
    assert reader.asked == 0
    assert "lead-engine-emails.py instantly-history" not in world["run"].keys()


def test_the_campaigns_every_hour_and_the_whole_reading_once_a_day(world):
    first_read_by_hand(world["engine"])
    reader = FakeReader(status=0)
    world["run"].seconds = 1
    world["start"](reader_of=lambda: reader)
    assert reader.asked == 1
    reads = [call for call in world["run"].calls
             if call["key"] == "lead-engine-emails.py instantly-history"]
    assert len(reads) == 1
    assert reads[0]["env"][backup.DAY_BACKUP_ENV]
    assert sql(world["engine"], "SELECT campaign_id, status, source FROM "
                                "campaign_status") == [("c-1", 0, "status")]

    world["clock"].advance(minutes=30)
    world["start"](reader_of=lambda: reader)
    assert reader.asked == 1
    world["clock"].advance(minutes=30)
    reader.status = 1
    world["start"](reader_of=lambda: reader)
    assert reader.asked == 2
    assert sql(world["engine"], "SELECT status FROM campaign_status "
                                "ORDER BY id") == [(0,), (1,)]
    assert world["run"].keys().count(
        "lead-engine-emails.py instantly-history") == 1
    world["clock"].advance(hours=23)
    world["start"](reader_of=lambda: reader)
    assert world["run"].keys().count(
        "lead-engine-emails.py instantly-history") == 2


def test_a_campaign_sending_without_the_word_is_told_at_once(world,
                                                             monkeypatch):
    first_read_by_hand(world["engine"])
    monkeypatch.setattr(monitor, "instantly_findings", lambda connection: [
        monitor.Finding("sending_without_approval", "c-1",
                        "The campaign Testkampagne was seen Active.")])
    world["run"].seconds = 1
    world["start"](reader_of=lambda: FakeReader(status=1))
    assert one(world["engine"], "SELECT count(*) FROM alert WHERE kind = "
                                "'sending_without_approval'") == 1
    assert any("sends without Dafina's word" in said
               for said in world["told"])
    assert "Testkampagne" not in " ".join(world["told"])
    # Nothing at Instantly was changed: the reader can only read.
    assert not hasattr(FakeReader, "pause")


# -------------------------------------------------------------- recheck

def reacher_checks(engine, count, at):
    """count real checks of the mail server, made at at."""
    email = one(engine, "SELECT id FROM email WHERE address = "
                        "'anna.beispiel@recheck.example'")
    if email is None:
        uid = firm(engine, "Recheck Beispiel GmbH", "recheck.example")
        person = head(engine, uid, "Anna", "Beispiel")
        email = address(engine, "anna.beispiel@recheck.example", uid, person,
                        origin="generated", status="valid", when=at,
                        checked_by="reacher")
    for _ in range(count):
        sql(engine, "INSERT INTO email_check (email_id, mail_domain, "
                    "checker, outcome, checked_at) VALUES (:email, "
                    "'recheck.example', 'reacher', 'valid', :at)",
            email=email, at=at)


def rechecks(world):
    return [call for call in world["run"].calls
            if call["key"] == "lead-engine-emails.py recheck"]


def test_no_recheck_with_the_switch_off_or_without_a_limit(world):
    world["start"](environ={"LEAD_ENGINE_RECHECK_PER_MONTH": "50"})
    world["clock"].advance(days=1)
    world["start"](real_checks=True)
    assert rechecks(world) == []
    assert one(world["engine"], "SELECT count(*) FROM routine_run "
                                "WHERE name = 'recheck'") == 0


def test_the_recheck_stays_within_the_months_limit(world):
    # Three checks of this month and one of the month before.
    reacher_checks(world["engine"], 3, START + timedelta(hours=1))
    reacher_checks(world["engine"], 1, START - timedelta(days=2))
    world["clock"].advance(hours=2)
    limit = {"LEAD_ENGINE_RECHECK_PER_MONTH": "10"}
    world["start"](real_checks=True, environ=limit)
    [call] = rechecks(world)
    words = call["argv"][2:]
    assert words[:4] == ["recheck", "--waiting-lists", "--max-checks", "7"]
    assert "--minutes" in words
    assert call["env"][backup.DAY_BACKUP_ENV]

    # The recheck made its seven: the month's limit is used.
    reacher_checks(world["engine"], 7, world["clock"].now())
    world["clock"].advance(days=1)
    world["start"](real_checks=True, environ=limit)
    assert len(rechecks(world)) == 1
    assert sql(world["engine"], "SELECT status, error FROM routine_run "
                                "WHERE name = 'recheck' ORDER BY id") == [
        ("done", None), ("skipped", "the month's limit is used")]


# ---------------------------------------------------------------- tidy

def test_tidy_removes_only_what_can_be_fetched_again(world):
    index = world["folders"]["index"]
    crawls = ["CC-MAIN-2026-35", "CC-MAIN-2026-39", "CC-MAIN-2026-43",
              "CC-MAIN-2026-47"]
    for crawl in crawls + [CRAWL]:
        (index / crawl).mkdir(parents=True)
        (index / crawl / "part-0.parquet").write_bytes(b"12345")
        (index / crawl / "de-files.json").write_text("[]")
    for crawl in crawls:
        sql(world["engine"], "INSERT INTO discovery_run (source, status, "
                             "params, completed_at) VALUES ('common_crawl', "
                             "'done', CAST(:params AS jsonb), now())",
            params=json.dumps({"key": crawl}))
    osm = world["folders"]["osm"]
    osm.mkdir(parents=True)
    (osm / "germany-20261201.osm.pbf").write_bytes(b"old")

    def read_the_crawl(argv):
        # What the real reading leaves: a finished run of the crawl.
        sql(world["engine"], "INSERT INTO discovery_run (source, status, "
                             "params, completed_at) VALUES ('common_crawl', "
                             "'done', CAST(:params AS jsonb), now())",
            params=json.dumps({"key": CRAWL}))
        return 0

    world["run"].answers["lead-engine-discover.py common-crawl"] = (
        read_the_crawl)
    world["run"].seconds = 1
    world["start"]()
    # CC-MAIN-2026-51 is read now: the oldest two read ones go.
    assert not (index / "CC-MAIN-2026-35" / "part-0.parquet").exists()
    assert not (index / "CC-MAIN-2026-39" / "part-0.parquet").exists()
    assert (index / "CC-MAIN-2026-35" / "de-files.json").exists()
    assert (index / "CC-MAIN-2026-43" / "part-0.parquet").exists()
    assert sorted(path.name for path in osm.iterdir()) == [
        "germany-20261231.osm.pbf"]
    tidy = one(world["engine"], "SELECT counts->'reports'->'tidy' FROM "
                                "refresh_step WHERE name = 'tidy'")
    assert tidy == {"crawl_files": 2, "osm_files": 1, "bytes": 13}


# ------------------------------------------------------- what is kept

def test_a_report_keeps_numbers_and_never_names(tmp_path):
    report = tmp_path / "r.json"
    report.write_text(json.dumps({
        "status": "done", "key": "all-abc", "run_id": 4, "seconds": 2.5,
        "dry_run": False, "archive_refused": True,
        "counts": {"heads": 3, "first head": "Anna Beispiel"},
        "samples": [{"name": "Anna Beispiel"}]}), encoding="utf-8")
    log = tmp_path / "x.log"
    log.write_text(f"report: {tmp_path / 'old.json'}\nreport: {report}\n",
                   encoding="utf-8")
    found = refresh.numbers_of(refresh.report_of(log))
    assert found == {"status": "done", "key": "all-abc", "run_id": 4,
                     "seconds": 2.5, "archive_refused": True,
                     "counts": {"heads": 3}}
    assert "Anna" not in json.dumps(found)


def test_plan_says_what_the_next_start_would_do_and_writes_nothing(world):
    with world["engine"].connect() as connection:
        found = refresh.plan(connection, START)
    assert found["month"] == "month-2027-01 is made at the next start"
    assert "next_step" not in found
    world["start"](run=FakeRun(world["clock"], world["tmp"], {
        "lead-engine-cc-index.py": 2}))
    before = sql(world["engine"], "SELECT * FROM refresh_step ORDER BY id")
    with world["engine"].connect() as connection:
        found = refresh.plan(connection, START, python="python",
                             index_folder=world["folders"]["index"])
    assert found["next_step"]["step"] == "cc_index"
    assert found["next_step"]["commands"] == [
        f"{refresh.TOOLS / 'lead-engine-cc-index.py'} --crawl {CRAWL} "
        f"--fetch all --out {world['folders']['index']}"]
    assert sql(world["engine"], "SELECT * FROM refresh_step "
                                "ORDER BY id") == before


def test_the_heartbeat_is_written_at_every_start(world):
    world["start"]()
    said = (world["tmp"] / "last-tick").read_text(encoding="utf-8")
    assert datetime.fromisoformat(said) == world["clock"].now()
