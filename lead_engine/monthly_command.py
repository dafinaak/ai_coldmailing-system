"""Phase 9: the command of the schedule (22.12.2026).

    .venv/bin/python werkzeuge/lead-engine-monthly.py tick
    .venv/bin/python werkzeuge/lead-engine-monthly.py plan [--offline]
    .venv/bin/python werkzeuge/lead-engine-monthly.py status
    .venv/bin/python werkzeuge/lead-engine-monthly.py resume --by Dafina \\
        [--skip] [--run month-2027-01]
    .venv/bin/python werkzeuge/lead-engine-monthly.py monitor [--notify]
    .venv/bin/python werkzeuge/lead-engine-monthly.py quality [--snapshot]
    .venv/bin/python werkzeuge/lead-engine-monthly.py backup
    .venv/bin/python werkzeuge/lead-engine-monthly.py fetch-osm

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026.

tick       one start of the schedule (lead_engine/refresh.py): the requests
           of the buttons, the routines that are due, and up to 50 minutes
           of the refresh. launchd starts it every 15 minutes, once Dafina
           installs it (deploy/mac/); by hand it does the same.
plan       what the next start would do, its next command included; asks
           Common Crawl, Overture and Geofabrik what is new (reads only).
           --offline: does not ask them. Writes nothing.
status     the refreshes and their steps, the requests, the routines and
           the open alerts. Reads only.
resume     lets a stopped refresh go on: its failed step is tried again,
           or with --skip left out. --by: who decides.
monitor    looks at what is wrong (lead_engine/monitor.py) and keeps the
           alerts; --notify tells the new ones on the Mac. When the
           database does not answer, --notify tells that.
quality    the month's numbers (lead_engine/quality.py); --snapshot keeps
           them, as the end of a refresh does.
backup     the schedule's backup now, made and proven (V5).
fetch-osm  the newest file of Germany from Geofabrik, checked with its md5:
           the step osm_download of the refresh.

The schedule never pays, never visits a website live, never asks a mail
server outside the recheck of V7, never uploads to Instantly and never
changes a campaign (V2): no command here can.

Logs and the month's reports go to laeufe/lead-engine/phase9/, readable
only by their owner. Exit codes: 0 done, 1 failed or refused, 2 busy:
another start of the schedule works (tick, backup).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import sys

from sqlalchemy import exc

from lead_engine import discover_command, monitor, quality, refresh, releases

DONE, BUSY, FAILED = discover_command.DONE, 2, discover_command.FAILED


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 9: the monthly refresh and the regular work of "
                    "the Lead Engine. Only free work that touches nobody "
                    "outside.")
    commands = top.add_subparsers(dest="command", required=True)
    commands.add_parser("tick", help="one start of the schedule")
    shown = commands.add_parser("plan", help="what the next start would do "
                                             "(writes nothing)")
    shown.add_argument("--offline", action="store_true",
                       help="do not ask the sources what is new")
    commands.add_parser("status", help="the refreshes, requests, routines "
                                       "and alerts (reads only)")
    resume = commands.add_parser("resume", help="let a stopped refresh go "
                                                "on")
    resume.add_argument("--by", required=True, help="who decides")
    resume.add_argument("--skip", action="store_true",
                        help="leave the failed step out instead of trying "
                             "it again")
    resume.add_argument("--run", help="the refresh, e.g. month-2027-01 "
                                      "(default: the stopped one)")
    looked = commands.add_parser("monitor", help="what is wrong; keeps the "
                                                 "alerts")
    looked.add_argument("--notify", action="store_true",
                        help="tell the new alerts on the Mac")
    measured = commands.add_parser("quality", help="the month's numbers")
    measured.add_argument("--snapshot", action="store_true",
                          help="keep them as the month's snapshot")
    commands.add_parser("backup", help="the schedule's backup now, made and "
                                       "proven")
    osm = commands.add_parser("fetch-osm", help="the newest file of Germany "
                                                "from Geofabrik")
    osm.add_argument("--folder", default=None,
                     help="where it is kept (default laeufe/lead-engine/"
                          "osm)")
    return top


def _when(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.astimezone(refresh.BERLIN).strftime("%d.%m.%Y %H:%M")


def _print_json(found) -> None:
    print(json.dumps(found, indent=2, ensure_ascii=False, default=str))


def _tick() -> int:
    found = refresh.tick()
    if found.get("busy"):
        print("busy: another start of the schedule works")
        return BUSY
    month = found.get("month") or {}
    print(f"month: {month.get('month')}"
          + (" (made now)" if month.get("made") else "")
          + (f", waits for {month['waits_for']}" if month.get("waits_for")
             else ""))
    for request in found["requests"]:
        print(f"request {request['id']} ({request['action']}): "
              f"{request['outcome']}")
    for name, status in found["routines"].items():
        print(f"routine {name}: {status}")
    for step in found["steps"]:
        said = step.get("outcome") or (f"skipped: {step['skipped']}"
                                       if "skipped" in step
                                       else f"waits: {step.get('waits')}")
        print(f"step {step['step']}"
              + (f" [{step['part']}]" if step.get("part") else "")
              + f": {said}")
    if found.get("finished"):
        print(f"the refresh {found['finished']} is done")
    return DONE


def _plan(asked) -> int:
    engine = refresh.engine_of()
    try:
        with engine.connect() as connection:
            found = refresh.plan(connection,
                                 look=None if asked.offline else releases.look)
    finally:
        engine.dispose()
    _print_json(found)
    return DONE


def _status() -> int:
    engine = refresh.engine_of()
    try:
        with engine.connect() as connection:
            found = refresh.status(connection)
    finally:
        engine.dispose()
    if not found["runs"]:
        print("no refresh yet")
    for run in found["runs"]:
        print(f"{run['key']} ({run['kind']}): {run['status']}, started "
              f"{_when(run['started_at'])}, ended "
              f"{_when(run['completed_at'])}")
        for step in run["steps"]:
            extra = ""
            if step["tries"]:
                extra += f", {step['tries']} failed tries"
            if step["not_before"]:
                extra += f", not before {_when(step['not_before'])}"
            if step["status"] == "skipped":
                extra += f" ({(step['counts'] or {}).get('skipped', '')})"
            print(f"  {step['position']:2d} {step['name']}: "
                  f"{step['status']}{extra}")
    for request in found["requests"]:
        print(f"request {request['id']} {request['action']} by "
              f"{request['requested_by']} ({_when(request['requested_at'])})"
              f": {request['outcome'] or 'waits for the next start'}")
    for name, routine in sorted(found["routines"].items()):
        print(f"routine {name}: {routine['status']} "
              f"({_when(routine['started_at'])})"
              + (f" - {routine['error']}" if routine["error"] else ""))
    print(f"open alerts: {len(found['alerts'])}")
    for alert in found["alerts"]:
        print(f"  [{alert['kind']}] {alert['message']}")
    return DONE


def _resume(asked) -> int:
    engine = refresh.engine_of()
    try:
        with engine.begin() as connection:
            found = refresh.resume(connection, asked.by, asked.run,
                                   asked.skip)
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    finally:
        engine.dispose()
    print(f"{found['run']} goes on at the next start: the step "
          f"{found['step']} is "
          + ("left out" if found["skipped"] else "tried again"))
    return DONE


def _monitor(asked) -> int:
    engine = refresh.engine_of()
    try:
        with engine.begin() as connection:
            now = datetime.now(timezone.utc)
            findings = monitor.look(connection, now)
            kept = monitor.record(connection, findings, now)
            said = monitor.notify(connection, now) if asked.notify else None
            alerts = monitor.open_alerts(connection)
    except exc.OperationalError:
        if asked.notify:
            monitor.tell("Lead Engine: the database does not answer "
                         "(Docker stopped?)")
        raise
    finally:
        engine.dispose()
    print(f"{len(findings)} found, {len(kept['new'])} new, "
          f"{kept['resolved']} resolved, {kept['open']} open")
    for alert in alerts:
        print(f"  [{alert['kind']}] {alert['message']}")
    if said:
        print(f"told: {said}")
    return DONE


def _quality(asked) -> int:
    engine = refresh.engine_of()
    try:
        with engine.begin() as connection:
            if asked.snapshot:
                found = quality.snapshot(connection)
            else:
                found = quality.measure(connection)
                found["waiting_for_word"] = quality.waiting_for_word(
                    connection)
    finally:
        engine.dispose()
    _print_json(found)
    return DONE


def _backup() -> int:
    engine = refresh.engine_of()
    try:
        with refresh.locked(engine) as got:
            if not got:
                print("busy: another start of the schedule works; the "
                      "button on the page asks the next one")
                return BUSY
            dump = refresh.Tick(engine).day_backup(force=True)
    finally:
        engine.dispose()
    if dump is None:
        print("failed: the backup was not made or not proven; see "
              "monitor", file=sys.stderr)
        return FAILED
    print(f"made and proven: {dump}")
    return DONE


def _fetch_osm(asked) -> int:
    try:
        found = releases.fetch_osm(asked.folder)
    except (releases.ReleaseError, RuntimeError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    if found.get("on_disk"):
        print(f"{found['file']} is on disk already")
    else:
        print(f"{found['file']}: {found.get('bytes', 0) / 1e9:.2f} GB, "
              f"md5 {found['md5']}")
    return DONE


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    from lead_engine import settings
    try:
        if asked.command == "tick":
            return _tick()
        if asked.command == "plan":
            return _plan(asked)
        if asked.command == "status":
            return _status()
        if asked.command == "resume":
            return _resume(asked)
        if asked.command == "monitor":
            return _monitor(asked)
        if asked.command == "quality":
            return _quality(asked)
        if asked.command == "backup":
            return _backup()
        return _fetch_osm(asked)
    except settings.SettingsError as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: the Lead Engine database is not reachable "
              f"({reason}); start it with werkzeuge/lead-engine-stack.sh "
              f"up db", file=sys.stderr)
        return FAILED
