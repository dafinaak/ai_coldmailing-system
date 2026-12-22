"""Phase 9: the monthly refresh and the regular work of the schedule
(22.12.2026).

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026 (V1-V3, V5, V7, V9, V10).

One command does it - werkzeuge/lead-engine-monthly.py tick - started every
15 minutes by launchd on the Mac, later by a systemd timer on the server.
Neither is installed without Dafina's word. A start (a "tick"):

1. takes a lock in the database: of two starts at once only one works;
2. takes the requests of the buttons of the pages (V9): a refresh now, a
   reading of Instantly, a backup, a look of the monitor;
3. does the routines that are due. The look at the campaigns of Instantly
   every hour, and its whole reading once a day - both only after Dafina's
   first reading by hand (V10). The recheck of the addresses on lists that
   wait for an upload - only with the switch of real checks on and a
   monthly limit set (V7);
4. works on the refresh, step by step, for at most 50 minutes; the next
   start goes on where this one stopped. The state is in the database
   (refresh_run, refresh_step), not in launchd: when the Mac sleeps, the
   work only waits.

The month's refresh starts on the 1st, or at the first start after it
(V3), once the refresh before it is done. One a person asks for on the page
has the same steps. They are only free ones that touch nobody outside (V2):
what is new at Common Crawl, Overture and OSM; the Impressum pages from the
archive and their reading with rules; new firms, merges on strong evidence
and proposals; the home pages from the archive; the judgment with the free
stages; the addresses on the home pages, DNS, the formats and the guesses.
Never by itself: the AI, Dropcontact, the visits of live websites, Google
Places, the real checks of Reacher outside the recheck of V7, the uploads
to Instantly and every change of a campaign. check() refuses such a command
before it starts, whatever a list of steps says.

A step that failed is tried again after 1, 6 and 24 hours; then the refresh
stops, the monitor tells it, and it waits for a person (resume). A step
that is only not finished - its minutes were up, the archive refused and
it waits for tomorrow - is no failed try.

Every step that writes leans on the day's backup (V5): one proven backup a
day, made before the first step that writes and kept in the schedule's own
folder. The schedule removes only its own backups, and only those with 7
newer proven ones (backup.to_remove).
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from lead_engine import backup, monitor, releases, settings

BERLIN = ZoneInfo("Europe/Berlin")
PROJECT = Path(__file__).resolve().parent.parent
TOOLS = PROJECT / "werkzeuge"
LOGS = monitor.LOGS
LOCK = "lead_engine.refresh"

TICK_MINUTES = 50          # the most one start works on
STEP_MINUTES = 45          # the most one start of a step may take
LEAST_MINUTES = 5          # less left: the step waits for the next start
GRACE = timedelta(minutes=15)    # a step that does not stop after --minutes
LONG_STEP = timedelta(hours=6)   # a step without --minutes
RETRY_WAITS = (timedelta(hours=1), timedelta(hours=6), timedelta(hours=24))
ARCHIVE_WAIT = timedelta(hours=24)
STATUS_EVERY = timedelta(hours=1)
READ_EVERY = timedelta(hours=24)
RECHECK_EVERY = timedelta(hours=24)
ROUTINE_RETRY = timedelta(hours=1)
BACKUP_RETRY = timedelta(hours=6)
KEEP_CRAWLS = 3
RECHECK_LIMIT = "RECHECK_PER_MONTH"

CC_INDEX = "lead-engine-cc-index.py"
DISCOVER = "lead-engine-discover.py"
IMPRESSUM = "lead-engine-impressum.py"
COMPANIES = "lead-engine-companies.py"
EMAILS = "lead-engine-emails.py"
MONTHLY = "lead-engine-monthly.py"


@dataclass(frozen=True)
class Step:
    name: str
    tool: Optional[str] = None    # in werkzeuge/; None: done here
    words: tuple = ()             # its subcommand and options
    minutes: bool = False         # takes --minutes and stops by itself
    download: bool = False        # a download that goes on where it stopped
    writes: bool = True           # leans on the day's backup
    source: Optional[str] = None  # needs what the step releases found


# The steps of a refresh, in their order (V2). Nothing here costs money or
# reaches anybody outside.
STEPS = (
    Step("releases", writes=False),
    Step("cc_index", CC_INDEX, download=True, writes=False,
         source="common_crawl"),
    Step("cc_read", DISCOVER, ("common-crawl",), minutes=True,
         source="common_crawl"),
    Step("overture", DISCOVER, ("overture",), minutes=True,
         source="overture"),
    Step("osm_download", MONTHLY, ("fetch-osm",), download=True,
         writes=False, source="osm"),
    Step("osm_read", DISCOVER, ("osm",), minutes=True, source="osm"),
    Step("impressum_fetch", IMPRESSUM, ("fetch",), minutes=True),
    Step("impressum_read", IMPRESSUM, ("read", "--only-new"), minutes=True),
    Step("companies_create", COMPANIES, ("create",), minutes=True),
    Step("companies_merge", COMPANIES, ("merge",)),
    Step("companies_proposals", COMPANIES, ("proposals",)),
    Step("home_pages", COMPANIES, ("home",), minutes=True),
    Step("classify_free", COMPANIES, ("classify", "--all", "--free-only"),
         minutes=True),
    Step("home_emails", EMAILS, ("home-emails",), minutes=True),
    Step("mx", EMAILS, ("mx",), minutes=True),
    Step("learn", EMAILS, ("learn",)),
    Step("candidates", EMAILS, ("candidates",), minutes=True),
    Step("tidy", writes=False),
    Step("quality", writes=False),
)
BY_NAME = {step.name: step for step in STEPS}
POSITION = {step.name: position for position, step in enumerate(STEPS, 1)}
INTERNAL = ("releases", "tidy", "quality")

# ------------------------------------------------------------ the guard

# The only tools and subcommands the schedule starts.
TOOL_WORDS = {
    CC_INDEX: None,
    DISCOVER: {"common-crawl", "overture", "osm"},
    IMPRESSUM: {"fetch", "read"},
    COMPANIES: {"create", "merge", "proposals", "home", "classify"},
    EMAILS: {"home-emails", "mx", "learn", "candidates",
             "instantly-history", "recheck"},
    MONTHLY: {"fetch-osm"},
}
# Never, whatever the tool (V2): what costs money, visits websites, asks
# mail servers outside V7, decides for a person or does a run again.
FORBIDDEN = frozenset({
    "ai", "live", "--live", "dropcontact", "verify", "compare", "measure",
    "threshold", "confirm", "reject", "undo", "push", "review",
    "send-approval", "approve", "--budget-usd", "--max-credits", "--again",
    "--rank-again"})
# Only in their own routine.
ROUTINE_WORDS = {"instantly-history": "instantly_read",
                 "recheck": "recheck"}


class Refused(RuntimeError):
    """A command the schedule may not start (V2)."""


def check(argv, routine=None) -> None:
    """Refuse every command the schedule may not start."""
    if len(argv) < 2:
        raise Refused("no command")
    tool = Path(argv[1])
    if (tool.name not in TOOL_WORDS
            or tool.resolve().parent != TOOLS.resolve()):
        raise Refused(f"{tool.name} is not one of the schedule's tools")
    words = [str(word) for word in argv[2:]]
    bad = sorted(FORBIDDEN.intersection(words))
    if bad:
        raise Refused(f"{tool.name} {' '.join(bad)}: never started by the "
                      f"schedule (V2)")
    allowed = TOOL_WORDS[tool.name]
    if allowed is None:
        return
    if not words or words[0] not in allowed:
        raise Refused(f"{tool.name} {words[0] if words else ''}: not one of "
                      f"the schedule's commands")
    command = words[0]
    if command in ROUTINE_WORDS and ROUTINE_WORDS[command] != routine:
        raise Refused(f"{command} runs only in the routine "
                      f"{ROUTINE_WORDS[command]}")
    if command == "classify" and "--free-only" not in words:
        raise Refused("classify only with --free-only: the AI waits for "
                      "Dafina's word")
    if command == "recheck" and not {"--waiting-lists",
                                     "--max-checks"} <= set(words):
        raise Refused("recheck only for the lists that wait, and with a "
                      "limit (V7)")


# ------------------------------------------------------- one command

REPORT_LINE = re.compile(r"^report: (.+?)\s*$", re.M)
FAILED_LINE = re.compile(r"^(failed|STOPPED)\b.*$", re.M)


@dataclass
class Ran:
    code: Optional[int]       # None: stopped at its time limit
    log: Path
    report: Optional[dict]
    seconds: float


def _said(error) -> str:
    first = (str(error).strip().splitlines() or [""])[0]
    return f"{type(error).__name__}: {first[:240]}"


def open_log(folder: Path, name: str, now, suffix=".log"):
    """A file only its owner may read; never written over."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = now.astimezone(BERLIN).strftime("%Y%m%d-%H%M%S")
    for number in itertools.count(1):
        path = folder / (f"{name}-{stamp}{suffix}" if number == 1
                         else f"{name}-{stamp}-{number}{suffix}")
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                             0o600)
        except FileExistsError:
            continue
        return path, os.fdopen(handle, "w", encoding="utf-8")


def report_of(log: Path) -> Optional[dict]:
    """The report a command wrote, by the line "report: <path>" it
    printed last."""
    try:
        said = Path(log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = REPORT_LINE.findall(said)
    if not found:
        return None
    path = Path(found[-1])
    if not path.is_absolute():
        path = PROJECT / path
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return report if isinstance(report, dict) else None


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def numbers_of(report: Optional[dict]) -> dict:
    """What of a report is kept with its step: numbers and the run, never
    names."""
    if not report:
        return {}
    found = {key: report[key] for key in ("status", "key", "source",
                                          "run_id")
             if isinstance(report.get(key), (str, int))
             and not isinstance(report.get(key), bool)}
    found.update({key: value for key, value in report.items()
                  if _number(value)})
    if report.get("archive_refused"):
        found["archive_refused"] = True
    if report.get("already_done"):
        found["already_done"] = True
    counts = report.get("counts")
    if isinstance(counts, dict):
        found["counts"] = {key: value for key, value in counts.items()
                           if _number(value)}
    return found


def last_failure(log: Path) -> str:
    """The line a command said why it stopped with, when it said one."""
    try:
        said = Path(log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = [match.group(0) for match in FAILED_LINE.finditer(said)]
    return lines[-1][:240] if lines else ""


def launch(argv, *, folder, name, now, env, timeout, run=subprocess.run,
           routine=None) -> Ran:
    """Start one command of the schedule, its output into a log."""
    check(argv, routine)
    path, out = open_log(folder, name, now)
    started = time.monotonic()
    with out:
        out.write("$ " + " ".join(str(word) for word in argv[1:]) + "\n")
        out.flush()
        try:
            done = run([str(word) for word in argv], cwd=str(PROJECT),
                       env=env, stdout=out, stderr=subprocess.STDOUT,
                       timeout=timeout.total_seconds())
            code = done.returncode
        except subprocess.TimeoutExpired:
            code = None
    return Ran(code, path, report_of(path),
               round(time.monotonic() - started, 1))


# ------------------------------------------------------------ the runs

def month_key(now) -> str:
    return f"month-{now.astimezone(BERLIN):%Y-%m}"


def create_run(connection, key, kind, by=None, now=None) -> int:
    run_id = connection.scalar(text(
        "INSERT INTO refresh_run (key, kind, requested_by, started_at) "
        "VALUES (:key, :kind, :by, :now) RETURNING id"),
        {"key": key, "kind": kind, "by": by,
         "now": now or datetime.now(timezone.utc)})
    for position, step in enumerate(STEPS, 1):
        connection.execute(text(
            "INSERT INTO refresh_step (refresh_run_id, position, name) "
            "VALUES (:run, :position, :name)"),
            {"run": run_id, "position": position, "name": step.name})
    return run_id


def busy_run(connection):
    """The refresh that is running, or that stopped and waits for a
    person: another one waits for it."""
    return connection.execute(text(
        "SELECT id, key, status FROM refresh_run "
        "WHERE status IN ('running', 'stopped') ORDER BY id LIMIT 1")).first()


# ---------------------------------------------- the buttons (V9)

# The four buttons of the page "Refresh": free work inside only. The AI,
# Dropcontact, the visits of live websites, the real Reacher and the upload
# to Instantly have no button; they stay in the terminal, with Dafina's
# word.
ACTIONS = {"refresh": "Start the refresh now",
           "instantly": "Read Instantly now",
           "backup": "Make the backup now",
           "monitor": "Check now"}
REQUEST_LOCK = "lead_engine.run_request"


class RequestRefused(ValueError):
    """A button that is not pressed now, with the reason."""


def instantly_button_refused(connection) -> Optional[str]:
    from lead_engine import instantly_history
    if instantly_history.last_read(connection) is None:
        return ("Instantly was never read by hand; the first reading is "
                "Dafina's (phase 8, step 11)")
    return None


def ask(connection, action, by, now=None) -> dict:
    """A button pressed on the page (V9). It only writes the request, with
    the name of who pressed it; the next start of the schedule does it,
    within 15 minutes. Pressed again before its request was done, it asks
    nothing new: {"id", "new", "requested_by", "requested_at"}."""
    if action not in ACTIONS:
        raise RequestRefused(f"no such button: {str(action)[:40]!r}")
    by = (by or "").strip()
    if not by:
        raise RequestRefused("who presses the button is not known")
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"),
                       {"name": REQUEST_LOCK})
    if action == "instantly":
        refused = instantly_button_refused(connection)
        if refused:
            raise RequestRefused(refused)
    if action == "refresh":
        busy = busy_run(connection)
        if busy is not None:
            raise RequestRefused(
                f"the refresh {busy.key} is {busy.status}: a new one starts "
                f"only after it" + (
                    "; a stopped one goes on with werkzeuge/"
                    "lead-engine-monthly.py resume --by <name>"
                    if busy.status == "stopped" else ""))
    waiting = connection.execute(text(
        "SELECT id, requested_by, requested_at FROM run_request "
        "WHERE action = :action AND finished_at IS NULL "
        "ORDER BY id LIMIT 1"), {"action": action}).first()
    if waiting is not None:
        return {"id": waiting.id, "new": False,
                "requested_by": waiting.requested_by,
                "requested_at": waiting.requested_at}
    now = now or datetime.now(timezone.utc)
    request_id = connection.scalar(text(
        "INSERT INTO run_request (action, requested_by, requested_at) "
        "VALUES (:action, :by, :now) RETURNING id"),
        {"action": action, "by": by, "now": now})
    return {"id": request_id, "new": True, "requested_by": by,
            "requested_at": now}


def ensure_month(connection, now) -> dict:
    """The month's refresh, made at the first start of the month (V3) once
    the refresh before it is done."""
    key = month_key(now)
    if connection.scalar(text("SELECT id FROM refresh_run WHERE key = :key"),
                         {"key": key}) is not None:
        return {"month": key, "made": False}
    busy = busy_run(connection)
    if busy is not None:
        return {"month": key, "made": False,
                "waits_for": f"{busy.key} ({busy.status})"}
    create_run(connection, key, "monthly", now=now)
    return {"month": key, "made": True}


def resume(connection, by, key=None, skip=False, now=None) -> dict:
    """A person lets a stopped refresh go on: its failed step is tried
    again from the start of its tries, or - skip - left out."""
    if not (by or "").strip():
        raise ValueError("who decides: --by")
    now = now or datetime.now(timezone.utc)
    run = connection.execute(text(
        "SELECT id, key FROM refresh_run WHERE status = 'stopped' "
        + ("AND key = :key " if key else "") + "ORDER BY id LIMIT 1"),
        {"key": key}).first()
    if run is None:
        raise ValueError(f"no stopped refresh{' ' + key if key else ''}")
    step = connection.execute(text(
        "SELECT id, name, counts FROM refresh_step WHERE refresh_run_id = "
        ":run AND status = 'failed' ORDER BY position LIMIT 1"),
        {"run": run.id}).first()
    counts = dict(step.counts or {}) if step else {}
    counts.setdefault("resumed", []).append(
        {"by": by.strip(), "at": now.isoformat(timespec="seconds"),
         "skip": bool(skip)})
    if step is not None:
        if skip:
            connection.execute(text(
                "UPDATE refresh_step SET status = 'skipped', counts = "
                "CAST(:counts AS jsonb), finished_at = :now WHERE id = :id"),
                {"counts": json.dumps(counts), "now": now, "id": step.id})
        else:
            connection.execute(text(
                "UPDATE refresh_step SET status = 'pending', tries = 0, "
                "not_before = NULL, finished_at = NULL, counts = "
                "CAST(:counts AS jsonb) WHERE id = :id"),
                {"counts": json.dumps(counts), "id": step.id})
    connection.execute(text(
        "UPDATE refresh_run SET status = 'running', completed_at = NULL "
        "WHERE id = :id"), {"id": run.id})
    return {"run": run.key, "step": step.name if step else None,
            "skipped": bool(skip)}


def newest_osm_file(folder) -> Optional[Path]:
    folder = Path(folder)
    if not folder.exists():
        return None
    found = sorted(path for path in folder.iterdir()
                   if releases.OSM_FILE.match(path.name))
    return found[-1] if found else None


def parts_of(step, found, *, python=sys.executable, osm_folder=None,
             index_folder=None):
    """What a step does in a run: [(label, command)] - a command of None
    is done here - or, as a text, why it is skipped. found: what the step
    releases found new at the run's start."""
    if step.name in INTERNAL:
        return [(step.name, None)]
    if step.source and not found:
        return "the releases were not looked at (step releases skipped)"
    osm_folder = Path(osm_folder or releases.OSM_FOLDER)
    index_folder = Path(index_folder or releases.INDEX_FOLDER)

    def tool(name):
        return str(TOOLS / name)

    if step.name in ("cc_index", "cc_read"):
        crawls = (found.get("common_crawl") or {}).get("to_read") or []
        if not crawls:
            return "nothing new at Common Crawl"
        if step.name == "cc_index":
            return [(crawl, [python, tool(CC_INDEX), "--crawl", crawl,
                             "--fetch", "all", "--out", str(index_folder)])
                    for crawl in crawls]
        return [(crawl, [python, tool(DISCOVER), "common-crawl", "--crawl",
                         crawl, "--index-dir", str(index_folder)])
                for crawl in crawls]
    if step.name == "overture":
        overture = found.get("overture") or {}
        if overture.get("read_before"):
            return f"Overture {overture.get('newest')} was read before"
        return [(overture.get("newest") or "newest",
                 [python, tool(DISCOVER), "overture"])]
    if step.name == "osm_download":
        osm = found.get("osm") or {}
        newest = newest_osm_file(osm_folder)
        wanted = Path(osm.get("file") or "").name
        if newest is not None and newest.name >= wanted:
            return f"{newest.name} is on disk"
        return [(osm.get("day") or "newest",
                 [python, tool(MONTHLY), "fetch-osm", "--folder",
                  str(osm_folder)])]
    if step.name == "osm_read":
        newest = newest_osm_file(osm_folder)
        if newest is None:
            return "no file of OSM on disk"
        return [(newest.name, [python, tool(DISCOVER), "osm", "--file",
                               str(newest)])]
    return [(step.name, [python, tool(step.tool), *step.words])]


def _make_backup(folder):
    dump = backup.create(folder)
    return dump, backup.verify(dump)


def _reader():
    from lead_engine import emails_command, instantly_history
    key = emails_command.key_of("INSTANTLY_API_KEY")
    return instantly_history.Reader(key) if key else None


def recheck_limit(environ=None, env_file=settings.ENV_FILE):
    """The checks the recheck of V7 may make in a month; None: not set."""
    number = settings.optional_number(RECHECK_LIMIT, environ, env_file)
    return None if number is None else int(number)


# ------------------------------------------------------------ one start

class Tick:
    """One start of the schedule. Everything outside - the commands, the
    backup, the sources, Instantly, the clock - can be handed in, so the
    tests run without any of them."""

    def __init__(self, engine, *, now: Optional[Callable] = None,
                 minutes=TICK_MINUTES, run=subprocess.run,
                 clock: Callable = time.monotonic, make_backup=None,
                 look=None, reader_of=None, monitor_look=None, tell=None,
                 environ=None, python=sys.executable, logs=None,
                 schedule_folder=None, osm_folder=None, index_folder=None,
                 real_checks=None, last_tick=None,
                 env_file=settings.ENV_FILE):
        self.engine = engine
        self._now = now or (lambda: datetime.now(timezone.utc))
        self.clock = clock
        self.deadline = clock() + minutes * 60
        self.run = run
        self.make_backup = make_backup or _make_backup
        self.look = look or releases.look
        self.reader_of = reader_of or _reader
        self.monitor_look = monitor_look or (
            lambda connection, now: monitor.look(connection, now))
        self.tell = tell or {}
        self.environ = dict(os.environ if environ is None else environ)
        self.python = python
        self.logs = Path(logs or LOGS)
        self.schedule_folder = Path(schedule_folder
                                    or backup.SCHEDULE_FOLDER)
        self.osm_folder = Path(osm_folder or releases.OSM_FOLDER)
        self.index_folder = Path(index_folder or releases.INDEX_FOLDER)
        self._real_checks = real_checks
        self.last_tick = Path(last_tick or monitor.LAST_TICK)
        self.env_file = env_file
        self.day_dump: Optional[str] = None
        self.failed = False
        self._routines: dict = {}
        self.report = {"requests": [], "routines": {}, "steps": []}

    # -------------------------------------------------------- helpers

    def now(self):
        return self._now()

    def minutes_left(self) -> float:
        return (self.deadline - self.clock()) / 60

    def heartbeat(self):
        self.last_tick.parent.mkdir(parents=True, exist_ok=True)
        self.last_tick.write_text(self.now().isoformat(timespec="seconds"),
                                  encoding="utf-8")

    def env(self, writes):
        env = {**self.environ, "PYTHONUNBUFFERED": "1",
               "PYTHONIOENCODING": "utf-8"}
        env.pop(backup.DAY_BACKUP_ENV, None)
        if writes and self.day_dump:
            env[backup.DAY_BACKUP_ENV] = self.day_dump
        return env

    def tool(self, name):
        return str(TOOLS / name)

    def _routine(self, name, request_id=None) -> int:
        with self.engine.begin() as connection:
            routine = connection.scalar(text(
                "INSERT INTO routine_run (name, request_id, started_at) "
                "VALUES (:name, :request, :now) RETURNING id"),
                {"name": name, "request": request_id, "now": self.now()})
        self._routines[routine] = name
        return routine

    def _routine_end(self, routine_id, status, counts=None, error=None):
        with self.engine.begin() as connection:
            connection.execute(text(
                "UPDATE routine_run SET status = :status, counts = "
                "CAST(:counts AS jsonb), error = :error, finished_at = :now "
                "WHERE id = :id"),
                {"status": status, "error": error, "now": self.now(),
                 "counts": json.dumps(counts or {}, default=str),
                 "id": routine_id})
        self.report["routines"][self._routines[routine_id]] = status
        if status == "failed":
            self.failed = True

    def due(self, name, every) -> bool:
        with self.engine.connect() as connection:
            row = connection.execute(text(
                "SELECT max(started_at) FILTER (WHERE status = 'done') "
                "AS done, max(started_at) FILTER (WHERE status = 'failed') "
                "AS failed FROM routine_run WHERE name = :name"),
                {"name": name}).one()
        now = self.now()
        return ((row.done is None or now - row.done >= every)
                and (row.failed is None or now - row.failed
                     >= ROUTINE_RETRY))

    # ------------------------------------------------------- the work

    def work(self) -> dict:
        self.heartbeat()
        self.requests()
        self.routines()
        self.refresh()
        if self.failed:
            self.monitor()
        self.heartbeat()
        return self.report

    # ----------------------------------------------------- requests

    def requests(self):
        with self.engine.begin() as connection:
            taken = connection.execute(text(
                "UPDATE run_request SET taken_at = :now "
                "WHERE finished_at IS NULL RETURNING id, action, "
                "requested_by"), {"now": self.now()}).all()
        for request in sorted(taken, key=lambda row: row.id):
            try:
                outcome = self._request(request)
            except Exception as error:   # noqa: BLE001 - said in outcome
                outcome = f"failed: {_said(error)}"
                self.failed = True
            with self.engine.begin() as connection:
                connection.execute(text(
                    "UPDATE run_request SET finished_at = :now, outcome = "
                    ":outcome WHERE id = :id"),
                    {"now": self.now(), "outcome": outcome[:500],
                     "id": request.id})
            self.report["requests"].append(
                {"id": request.id, "action": request.action,
                 "outcome": outcome})

    def _request(self, request) -> str:
        if request.action == "refresh":
            with self.engine.begin() as connection:
                busy = busy_run(connection)
                if busy is not None:
                    return (f"not started: the refresh {busy.key} is "
                            f"{busy.status}")
                key = f"request-{request.id}"
                create_run(connection, key, "requested",
                           request.requested_by, self.now())
            return f"started: {key}"
        if request.action == "backup":
            dump = self.day_backup(force=True, request_id=request.id)
            return (f"made and proven: {Path(dump).name}" if dump
                    else "failed: see the alerts")
        if request.action == "monitor":
            found = self.monitor(request_id=request.id)
            return (f"{found.get('open', 0)} open alert(s), "
                    f"{found.get('new', 0)} new")
        if request.action == "instantly":
            refused = self.instantly_refused()
            if refused:
                return f"not started: {refused}"
            status = self.instantly_status(request.id)
            read = self.instantly_read(request.id)
            return f"campaigns looked at: {status}; whole reading: {read}"
        return f"not known: {request.action}"

    # ----------------------------------------------------- routines

    def instantly_refused(self) -> Optional[str]:
        """Why the schedule may not read Instantly (V10), or None."""
        with self.engine.connect() as connection:
            refused = instantly_button_refused(connection)
        if refused:
            return refused
        if self.reader_of() is None:
            return "no key for Instantly (INSTANTLY_API_KEY in .env)"
        return None

    def real_checks(self) -> bool:
        if self._real_checks is not None:
            return bool(self._real_checks)
        return settings.load().reacher_real_checks

    def recheck_refused(self) -> Optional[str]:
        if not self.real_checks():
            return ("the switch of real checks is off "
                    "(LEAD_ENGINE_REACHER_REAL_CHECKS)")
        try:
            limit = recheck_limit(self.environ, self.env_file)
        except settings.SettingsError as error:
            return str(error)
        if not limit:
            return f"no monthly limit (LEAD_ENGINE_{RECHECK_LIMIT})"
        return None

    def routines(self):
        # The day's proven backup (V5) is made at the day's first start:
        # before the first step that writes, and also on a day without one.
        # So the newest backup is never older than a day while the schedule
        # works, and the alarm of two days only sounds when something is
        # wrong - not every month after the refresh is done.
        self.day_backup()
        if self.instantly_refused() is None:
            if self.due("instantly_status", STATUS_EVERY):
                self.instantly_status()
            if self.due("instantly_read", READ_EVERY):
                self.instantly_read()
        if self.recheck_refused() is None and self.due("recheck",
                                                       RECHECK_EVERY):
            self.recheck()

    def instantly_status(self, request_id=None) -> str:
        """The hourly look (V10): one question, the campaigns and their
        status; a campaign sending without Dafina's word is told at once.
        Nothing is stopped."""
        from lead_engine import instantly_history
        routine = self._routine("instantly_status", request_id)
        try:
            reader = self.reader_of()
            with self.engine.begin() as connection:
                numbers = instantly_history.note_statuses(connection, reader)
                kept = monitor.record(
                    connection, monitor.instantly_findings(connection),
                    self.now(), kinds=monitor.INSTANTLY_KINDS)
                if kept["new"]:
                    monitor.notify(connection, self.now(), **self.tell)
        except Exception as error:   # noqa: BLE001 - kept with the run
            self._routine_end(routine, "failed", error=_said(error))
            return "failed"
        self._routine_end(routine, "done",
                          {**numbers, "new_alerts": len(kept["new"])})
        return "done"

    def instantly_read(self, request_id=None) -> str:
        """The daily whole reading (V10), then the formats learn from it
        and the warnings of phase 8 are looked at."""
        routine = self._routine("instantly_read", request_id)
        if self.day_backup() is None:
            self._routine_end(routine, "skipped",
                              error="no proven backup of the day")
            return "skipped"
        counts = {}
        for name, words in (("instantly-history", ["instantly-history"]),
                            ("learn", ["learn"])):
            try:
                ran = launch([self.python, self.tool(EMAILS), *words],
                             folder=self.logs / "routines",
                             name=f"instantly_read-{name}", now=self.now(),
                             env=self.env(True), timeout=LONG_STEP,
                             run=self.run, routine="instantly_read")
            except Refused as error:
                self._routine_end(routine, "failed", counts, _said(error))
                return "failed"
            counts[name] = {"exit_code": ran.code, **numbers_of(ran.report)}
            if ran.code != 0:
                self._routine_end(routine, "failed", counts,
                                  last_failure(ran.log)
                                  or f"{name}: exit code {ran.code}")
                return "failed"
        with self.engine.begin() as connection:
            kept = monitor.record(
                connection, monitor.instantly_findings(connection),
                self.now(), kinds=monitor.INSTANTLY_KINDS)
            if kept["new"]:
                monitor.notify(connection, self.now(), **self.tell)
        counts["new_alerts"] = len(kept["new"])
        self._routine_end(routine, "done", counts)
        return "done"

    def recheck(self) -> str:
        """The addresses of the lists that wait for an upload, checked more
        than 80 days ago, checked again (V7): only within the month's
        limit, which counts every real check of the month."""
        routine = self._routine("recheck")
        limit = recheck_limit(self.environ, self.env_file)
        start = self.now().astimezone(BERLIN).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        with self.engine.connect() as connection:
            used = connection.scalar(text(
                "SELECT count(*) FROM email_check WHERE checker = 'reacher' "
                "AND checked_at >= :start"), {"start": start})
        left = limit - used
        counts = {"limit": limit, "used_this_month": used}
        if left <= 0:
            self._routine_end(routine, "skipped", counts,
                              "the month's limit is used")
            return "skipped"
        minutes = min(STEP_MINUTES, self.minutes_left() - 2)
        if minutes < LEAST_MINUTES:
            self._routine_end(routine, "skipped", counts,
                              "no time left in this start")
            return "skipped"
        if self.day_backup() is None:
            self._routine_end(routine, "skipped", counts,
                              "no proven backup of the day")
            return "skipped"
        try:
            ran = launch([self.python, self.tool(EMAILS), "recheck",
                          "--waiting-lists", "--max-checks", str(left),
                          "--minutes", f"{minutes:.0f}"],
                         folder=self.logs / "routines", name="recheck",
                         now=self.now(), env=self.env(True),
                         timeout=timedelta(minutes=minutes) + GRACE,
                         run=self.run, routine="recheck")
        except Refused as error:
            self._routine_end(routine, "failed", counts, _said(error))
            return "failed"
        counts.update({"exit_code": ran.code, **numbers_of(ran.report)})
        if ran.code in (0, 2):
            self._routine_end(routine, "done", counts)
            return "done"
        self._routine_end(routine, "failed", counts,
                          last_failure(ran.log) or f"exit code {ran.code}")
        return "failed"

    # -------------------------------------------------------- backup

    def todays_backup(self) -> Optional[str]:
        now = self.now()
        today = now.astimezone(BERLIN).date()
        for entry in backup.schedule_backups(self.schedule_folder):
            if entry["created_at"].astimezone(BERLIN).date() != today:
                break
            if entry["checked"] and backup.reusable(
                    entry["dump"], now=now, folder=self.schedule_folder):
                return str(entry["dump"])
        return None

    def _backup_failed_lately(self) -> bool:
        with self.engine.connect() as connection:
            row = connection.execute(text(
                "SELECT status, started_at FROM routine_run "
                "WHERE name = 'backup' ORDER BY started_at DESC, id DESC "
                "LIMIT 1")).first()
        return (row is not None and row.status == "failed"
                and self.now() - row.started_at < BACKUP_RETRY)

    def day_backup(self, force=False, request_id=None) -> Optional[str]:
        """The day's proven backup (V5): found, or made and proven now.
        None: there is none, and nothing that writes may run."""
        if not force:
            if self.day_dump:
                return self.day_dump
            found = self.todays_backup()
            if found:
                self.day_dump = found
                return found
            if self._backup_failed_lately():
                return None
        routine = self._routine("backup", request_id)
        try:
            dump, checked = self.make_backup(self.schedule_folder)
            backup.note_checked(dump, checked, self.now())
            removed = backup.remove(
                backup.to_remove(backup.schedule_backups(
                    self.schedule_folder)), self.schedule_folder)
        except Exception as error:   # noqa: BLE001 - kept with the run
            self._routine_end(routine, "failed", error=_said(error))
            return None
        self._routine_end(routine, "done", {
            "dump": Path(dump).name, "tables": checked.get("tables"),
            "rows": checked.get("rows"), "removed": removed})
        self.day_dump = str(dump)
        return self.day_dump

    # ------------------------------------------------------- monitor

    def monitor(self, request_id=None) -> dict:
        routine = self._routine("monitor", request_id)
        try:
            with self.engine.begin() as connection:
                findings = self.monitor_look(connection, self.now())
                kept = monitor.record(connection, findings, self.now())
                said = monitor.notify(connection, self.now(), **self.tell)
        except Exception as error:   # noqa: BLE001 - kept with the run
            self._routine_end(routine, "failed", error=_said(error))
            return {}
        counts = {"found": len(findings), "new": len(kept["new"]),
                  "open": kept["open"], "resolved": kept["resolved"],
                  "told": bool(said)}
        self._routine_end(routine, "done", counts)
        return counts

    # ------------------------------------------------------- refresh

    def refresh(self):
        with self.engine.begin() as connection:
            self.report["month"] = ensure_month(connection, self.now())
        while True:
            with self.engine.connect() as connection:
                run = connection.execute(text(
                    "SELECT id, key, releases FROM refresh_run "
                    "WHERE status = 'running' ORDER BY id LIMIT 1")).first()
            if run is None or not self.next_step(run):
                return

    def _step_row(self, run_id, name=None):
        with self.engine.connect() as connection:
            return connection.execute(text(
                "SELECT id, name, status, tries, not_before, counts, "
                "started_at FROM refresh_step WHERE refresh_run_id = :run "
                + ("AND name = :name " if name else
                   "AND status = 'pending' ")
                + "ORDER BY position LIMIT 1"),
                {"run": run_id, "name": name}).first()

    def _update_step(self, step_id, **fields):
        sets, values = [], {"id": step_id}
        for name, value in fields.items():
            if name == "counts":
                sets.append("counts = CAST(:counts AS jsonb)")
                values["counts"] = json.dumps(value, default=str)
            else:
                sets.append(f"{name} = :{name}")
                values[name] = value
        with self.engine.begin() as connection:
            connection.execute(text(
                f"UPDATE refresh_step SET {', '.join(sets)} WHERE id = :id"),
                values)

    def next_step(self, run) -> bool:
        """Work on the run's next step. True: go on with the one after it
        in this start; False: this start's work on the refresh is over."""
        row = self._step_row(run.id)
        if row is None:
            self.finish(run)
            return False
        now = self.now()
        if row.not_before is not None and now < row.not_before:
            return False
        if self.minutes_left() < LEAST_MINUTES:
            return False
        step = BY_NAME[row.name]
        counts = dict(row.counts or {})
        parts = self.parts(step, run)
        if isinstance(parts, str):
            self._update_step(row.id, status="skipped", finished_at=now,
                              counts={**counts, "skipped": parts})
            self.report["steps"].append({"step": step.name,
                                         "skipped": parts})
            return True
        done = int(counts.get("parts_done", 0))
        if done >= len(parts):
            self._update_step(row.id, status="done", finished_at=now,
                              exit_code=0)
            return True
        if step.writes and self.day_backup() is None:
            self.report["steps"].append({"step": step.name,
                                         "waits": "no proven backup"})
            return False
        label, argv = parts[done]
        if row.started_at is None:
            self._update_step(row.id, started_at=now)
        counts["parts"] = len(parts)
        counts.pop("archive_refused", None)
        try:
            outcome, numbers, error, log = self.do_part(step, label, argv,
                                                        run)
        except Exception as error_:   # noqa: BLE001 - a failed try
            outcome, numbers, error, log = ("failed", {}, _said(error_),
                                            None)
        if numbers:
            counts.setdefault("reports", {})[str(label)] = numbers
        fields = {"log_file": str(log) if log else None}
        self.report["steps"].append({"step": step.name, "part": label,
                                     "outcome": outcome})
        if outcome == "done":
            counts["parts_done"] = done + 1
            finished = done + 1 >= len(parts)
            self._update_step(row.id, counts=counts, exit_code=0,
                              not_before=None, **fields,
                              **({"status": "done", "finished_at":
                                  self.now()} if finished else {}))
            return True
        if outcome == "not_finished":
            wait = None
            if numbers.get("archive_refused"):
                counts["archive_refused"] = True
                wait = self.now() + ARCHIVE_WAIT
            self._update_step(row.id, counts=counts, exit_code=2,
                              not_before=wait, **fields)
            return False
        tries = row.tries + 1
        self.failed = True
        if tries > len(RETRY_WAITS):
            self._update_step(row.id, counts=counts, tries=tries,
                              status="failed", error=error,
                              finished_at=self.now(), **fields)
            with self.engine.begin() as connection:
                connection.execute(text(
                    "UPDATE refresh_run SET status = 'stopped', "
                    "completed_at = :now WHERE id = :id"),
                    {"now": self.now(), "id": run.id})
            return False
        self._update_step(row.id, counts=counts, tries=tries, error=error,
                          not_before=self.now() + RETRY_WAITS[tries - 1],
                          **fields)
        return False

    def parts(self, step, run):
        return parts_of(step, run.releases or {}, python=self.python,
                        osm_folder=self.osm_folder,
                        index_folder=self.index_folder)

    def do_part(self, step, label, argv, run):
        """One part of a step: (outcome, numbers, error, log) with outcome
        done, not_finished or failed."""
        if argv is None:
            numbers = getattr(self, f"_{step.name}")(run)
            return "done", numbers, None, None
        argv = list(argv)
        if step.minutes:
            minutes = min(STEP_MINUTES, self.minutes_left() - 2)
            argv += ["--minutes", f"{minutes:.0f}"]
            timeout = timedelta(minutes=minutes) + GRACE
        elif step.download:
            timeout = timedelta(minutes=max(1.0, self.minutes_left()))
        else:
            timeout = LONG_STEP
        ran = launch(argv, folder=self.logs / run.key,
                     name=f"{POSITION[step.name]:02d}-{step.name}",
                     now=self.now(), env=self.env(step.writes),
                     timeout=timeout, run=self.run)
        numbers = {"exit_code": ran.code, "seconds": ran.seconds,
                   **numbers_of(ran.report)}
        if ran.code == 0:
            return "done", numbers, None, ran.log
        if ran.code is None:
            if step.download:
                return "not_finished", numbers, None, ran.log
            return ("failed", numbers,
                    f"did not end within {timeout.total_seconds() / 60:.0f} "
                    f"minutes and was stopped", ran.log)
        if ran.code == 2:
            return "not_finished", numbers, None, ran.log
        return ("failed", numbers,
                last_failure(ran.log) or f"exit code {ran.code}", ran.log)

    # ---------------------------------------------- the inner steps

    def _releases(self, run) -> dict:
        with self.engine.connect() as connection:
            found = self.look(connection, osm_folder=self.osm_folder)
        errors = {name: (found.get(name) or {}).get("error")
                  for name in ("common_crawl", "overture", "osm")
                  if "error" in (found.get(name) or {"error": "no answer"})}
        if errors:
            raise releases.ReleaseError("not asked: " + "; ".join(
                f"{name}: {said}" for name, said in sorted(errors.items())))
        with self.engine.begin() as connection:
            connection.execute(text(
                "UPDATE refresh_run SET releases = CAST(:found AS jsonb) "
                "WHERE id = :id"),
                {"found": json.dumps(found, default=str), "id": run.id})
        return {"crawls_to_read": len(found["common_crawl"]["to_read"]),
                "overture_new": not found["overture"].get("read_before"),
                "osm_on_disk": bool(found["osm"].get("on_disk"))}

    def _tidy(self, run) -> dict:
        """Only what can be fetched again goes (V5): the index files of
        crawls read beyond the newest three, and the files of OSM older
        than the one this refresh read."""
        numbers = {"crawl_files": 0, "osm_files": 0, "bytes": 0}
        with self.engine.connect() as connection:
            read = releases.crawls_read(connection)
        for folder in releases.old_crawl_folders(read, KEEP_CRAWLS,
                                                 self.index_folder):
            for path in sorted(folder.glob("*.parquet")) + sorted(
                    folder.glob("*.parquet.part")):
                numbers["bytes"] += path.stat().st_size
                path.unlink()
                numbers["crawl_files"] += 1
        osm_read = self._step_row(run.id, "osm_read")
        if osm_read is not None and osm_read.status == "done":
            for path in releases.old_osm_files(
                    self.osm_folder, newest_osm_file(self.osm_folder)):
                numbers["bytes"] += path.stat().st_size
                path.unlink()
                numbers["osm_files"] += 1
        return numbers

    def _quality(self, run) -> dict:
        from lead_engine import quality
        with self.engine.begin() as connection:
            taken = quality.snapshot(connection, run.id, self.now(),
                                     self.environ, self.env_file)
        return {"snapshot_id": taken["id"],
                "changes_flagged": len(taken["changes"]),
                "waiting_for_word": len(taken["waiting_for_word"])}

    def finish(self, run):
        """The run is done: its numbers, and the month's report."""
        with self.engine.begin() as connection:
            steps = connection.execute(text(
                "SELECT name, status, tries, counts, started_at, finished_at "
                "FROM refresh_step WHERE refresh_run_id = :run "
                "ORDER BY position"), {"run": run.id}).all()
            by_status = {}
            for step in steps:
                by_status[step.status] = by_status.get(step.status, 0) + 1
            path = write_month_report(connection, run.id, self.logs,
                                      self.now())
            connection.execute(text(
                "UPDATE refresh_run SET status = 'done', completed_at = "
                ":now, counts = CAST(:counts AS jsonb) WHERE id = :id"),
                {"now": self.now(), "id": run.id,
                 "counts": json.dumps({"steps": by_status,
                                       "report": str(path)})})
        self.report["finished"] = run.key



def write_month_report(connection, run_id, logs=None, now=None) -> Path:
    """The month's report (V2, V8): the run, its steps, the numbers of the
    month and what waits for Dafina's word. Numbers only."""
    now = now or datetime.now(timezone.utc)
    run = connection.execute(text(
        "SELECT id, key, kind, requested_by, releases, started_at "
        "FROM refresh_run WHERE id = :id"), {"id": run_id}).one()
    steps = [row._asdict() for row in connection.execute(text(
        "SELECT position, name, status, tries, counts, error, started_at, "
        "finished_at FROM refresh_step WHERE refresh_run_id = :run "
        "ORDER BY position"), {"run": run_id})]
    snapshot = connection.execute(text(
        "SELECT id, month, metrics, costs, usage, taken_at "
        "FROM quality_snapshot WHERE refresh_run_id = :run "
        "ORDER BY taken_at DESC, id DESC LIMIT 1"), {"run": run_id}).first()
    report = {"run": run._asdict(), "steps": steps,
              "quality": snapshot._asdict() if snapshot else None,
              "written_at": now.isoformat(timespec="seconds")}
    path, out = open_log(Path(logs or LOGS) / run.key, "report", now,
                         suffix=".json")
    with out:
        json.dump(report, out, indent=2, ensure_ascii=False, default=str)
        out.write("\n")
    return path


# ------------------------------------------------------------ the tick

@contextmanager
def locked(engine):
    """The schedule's lock, held while the block runs: True, or False when
    another start holds it. It is a lock of the session: it goes with the
    connection, also when the process dies."""
    with engine.connect() as lock:
        got = lock.scalar(text(
            "SELECT pg_try_advisory_lock(hashtext(:name))"), {"name": LOCK})
        lock.commit()
        if not got:
            yield False
            return
        try:
            yield True
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(hashtext(:name))"),
                         {"name": LOCK})
            lock.commit()


def engine_of(url=None):
    if url is None:
        url = settings.database_url(settings.load())
    return create_engine(url, poolclass=NullPool)


def tick(url=None, **options) -> dict:
    """One start of the schedule. {"busy": True}: another start works."""
    engine = engine_of(url)
    try:
        with locked(engine) as got:
            if not got:
                return {"busy": True}
            return Tick(engine, **options).work()
    finally:
        engine.dispose()


# ------------------------------------------------------- what is there

def status(connection, runs=6) -> dict:
    """The refreshes and their steps, the requests, the routines and the
    alerts: what the command status and the page show."""
    shown = []
    for run in connection.execute(text(
            "SELECT id, key, kind, status, requested_by, releases, counts, "
            "started_at, completed_at FROM refresh_run "
            "ORDER BY id DESC LIMIT :limit"), {"limit": runs}):
        steps = [row._asdict() for row in connection.execute(text(
            "SELECT position, name, status, tries, not_before, exit_code, "
            "counts, error, started_at, finished_at, log_file "
            "FROM refresh_step WHERE refresh_run_id = :run "
            "ORDER BY position"), {"run": run.id})]
        shown.append({**run._asdict(), "steps": steps})
    requests = [row._asdict() for row in connection.execute(text(
        "SELECT id, action, requested_by, requested_at, taken_at, "
        "finished_at, outcome FROM run_request "
        "ORDER BY id DESC LIMIT 20"))]
    routines = {row.name: row._asdict() for row in connection.execute(text(
        "SELECT DISTINCT ON (name) name, status, counts, error, started_at, "
        "finished_at FROM routine_run "
        "ORDER BY name, started_at DESC, id DESC"))}
    return {"runs": shown, "requests": requests, "routines": routines,
            "alerts": monitor.open_alerts(connection)}


def plan(connection, now=None, *, look=None, osm_folder=None,
         index_folder=None, python=sys.executable) -> dict:
    """What the next start would do, without doing it: the requests, the
    month's refresh and its next step with its command. look: the sources
    are asked (read only); None: not asked (--offline)."""
    now = now or datetime.now(timezone.utc)
    found = {"now": now.isoformat(timespec="seconds"),
             "requests": [row._asdict() for row in connection.execute(text(
                 "SELECT id, action, requested_by FROM run_request "
                 "WHERE finished_at IS NULL ORDER BY id"))]}
    key = month_key(now)
    exists = connection.execute(text(
        "SELECT id, status FROM refresh_run WHERE key = :key"),
        {"key": key}).first()
    busy = busy_run(connection)
    if exists is not None:
        found["month"] = f"{key} is there ({exists.status})"
    elif busy is not None:
        found["month"] = f"{key} waits for {busy.key} ({busy.status})"
    else:
        found["month"] = f"{key} is made at the next start"
    if look is not None:
        found["releases"] = look(connection, osm_folder=osm_folder)
    running = connection.execute(text(
        "SELECT id, key, releases FROM refresh_run WHERE status = 'running' "
        "ORDER BY id LIMIT 1")).first()
    if running is not None:
        row = connection.execute(text(
            "SELECT name, tries, not_before FROM refresh_step "
            "WHERE refresh_run_id = :run AND status = 'pending' "
            "ORDER BY position LIMIT 1"), {"run": running.id}).first()
        if row is not None:
            parts = parts_of(BY_NAME[row.name], running.releases or {},
                             python=python, osm_folder=osm_folder,
                             index_folder=index_folder)
            found["next_step"] = {
                "run": running.key, "step": row.name, "tries": row.tries,
                "not_before": row.not_before,
                "commands": parts if isinstance(parts, str) else [
                    " ".join(str(word) for word in argv[1:]) if argv
                    else f"(done here: {label})" for label, argv in parts]}
    found["steps"] = [step.name for step in STEPS]
    return found
