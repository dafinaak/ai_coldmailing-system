"""Phase 3: the command of the discovery (20.12.2026).

    .venv/bin/python werkzeuge/lead-engine-discover.py overture [--release R]
    .venv/bin/python werkzeuge/lead-engine-discover.py common-crawl \
        --crawl CC-MAIN-2026-47
    .venv/bin/python werkzeuge/lead-engine-discover.py osm \
        --file laeufe/lead-engine/osm/germany-latest.osm.pbf
    .venv/bin/python werkzeuge/lead-engine-discover.py gap-report --zone 30

A run first backs up the Lead Engine database (lead_engine/backup.py,
restored once as a proof), then reads its source step by step into
source_record (lead_engine/discovery.py). Everything the run must leave
alone is counted with a checksum before and after; a run during which it
changed fails. With --dry-run it only reads and counts: no backup, nothing
written, no database needed. --minutes stops a run after that long; the
same command started again goes on where it stopped. What was read is not
read again, except with --again: the proof that a second reading changes
nothing. The report of gaps only reads.

Nothing is paid and nothing is sent. Common Crawl's index lies on disk since
phase 0; Overture is read from its own storage (free, no account); the OSM
file is downloaded beforehand from https://download.geofabrik.de/europe/.

The report - numbers only - goes to laeufe/lead-engine/phase3/, and a run's
counts into its discovery_run row as well.

Exit codes: 0 done, 2 not finished yet (start it again), 1 failed or
refused, or something outside the discovery changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import itertools
import json
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from sqlalchemy import exc

from lead_engine import backup, discovery, settings

BERLIN = ZoneInfo("Europe/Berlin")
PROJECT = Path(__file__).resolve().parent.parent
REPORTS = PROJECT / "laeufe" / "lead-engine" / "phase3"
# The profiles of pipeline/zielgruppen.py (a test keeps them the same); not
# imported here, so that the command loads without the old chain's packages.
PROFILES = ("it", "prozess", "unternehmensberater")
DONE, NOT_FINISHED, FAILED = 0, 2, 1
_SHOWN = ("candidates", "kept", "inserted", "updated", "unchanged",
          "older_reading", "other_job", "linked")


def database_url():
    return settings.database_url(settings.load())


def backup_and_verify() -> dict:
    """The backup before a run, restored once into a database of its own
    to prove that it comes back (as before the import of phase 2).

    A run the schedule starts (phase 9, V5) names the day's backup in
    LEAD_ENGINE_BACKUP_OF_THE_DAY and leans on it, when backup.reusable()
    finds it proven within the day; otherwise - and always by hand - a
    backup is made here, as before."""
    named = os.environ.get(backup.DAY_BACKUP_ENV)
    if named:
        reused = backup.reusable(named)
        if reused is not None:
            return reused
    dump = backup.create()
    return {"dump": str(dump), **backup.verify(dump)}


def write_report(report, *parts, folder=None) -> Path:
    """The report as a file only its owner may read, named after what it is
    and when (Berlin time). A file is never overwritten: a second report in
    the same second gets -2, -3 ... folder: phase 3's, unless another is
    given (phase 4 has its own)."""
    stamp = datetime.now(BERLIN).strftime("%Y%m%d-%H%M%S")
    name = "-".join(re.sub(r"[^A-Za-z0-9._]+", "-", str(p)).strip("-")
                    for p in (*parts, stamp))
    folder = Path(folder or REPORTS)
    folder.mkdir(parents=True, exist_ok=True)
    for number in itertools.count(1):
        path = folder / (f"{name}.json" if number == 1
                         else f"{name}-{number}.json")
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                             0o600)
        except FileExistsError:
            continue
        with os.fdopen(handle, "w", encoding="utf-8") as target:
            json.dump(report, target, indent=2, ensure_ascii=False,
                      default=str)
            target.write("\n")
        return path


# ---------------------------------------------------------- the sources

def _source(asked):
    """(job, read_step) of the source asked for. The sources are imported
    here: each needs its own packages, and the report of gaps none of
    them."""
    if asked.command == "overture":
        from lead_engine import discovery_overture as module
        job = module.plan(asked.release, profiles=asked.profile)
    elif asked.command == "common-crawl":
        from lead_engine import discovery_cc as module
        job = module.plan(asked.crawl, asked.index_dir)
    else:
        from lead_engine import discovery_osm as module
        job = module.plan(asked.file, profiles=asked.profile)
    return job, module.read_step


def _size(count) -> str:
    """A number of bytes as people read it (1,024 bytes are 1 KB)."""
    for unit in ("bytes", "KB", "MB"):
        if count < 1024:
            return (f"{count:,.0f} {unit}" if unit == "bytes"
                    else f"{count:,.1f} {unit}")
        count /= 1024
    return f"{count:,.1f} GB"


def _print_run(report, path):
    name = f"{report['source']} {report['key']}"
    if report.get("dry_run"):
        print(f"{name}: dry run, read and counted, nothing written")
    elif report.get("already_done"):
        print(f"{name}: already read (discovery_run {report['run_id']}), "
              f"nothing to do")
    else:
        progress = report.get("progress") or {}
        print(f"{name}: {report['status']} (discovery_run "
              f"{report['run_id']}; steps: {progress.get('done', 0)} done, "
              f"{progress.get('pending', 0)} waiting, "
              f"{progress.get('failed', 0)} failed)")
    counts = report.get("counts") or {}
    for key in _SHOWN:
        if key in counts:
            print(f"  {key:<14} {counts[key]:>10,}")
    dropped = {key: n for key, n in (counts.get("dropped") or {}).items() if n}
    if dropped:
        print("  left out: " + ", ".join(f"{key} {n:,}"
                                         for key, n in dropped.items()))
    others = report.get("others")
    if others is not None:
        if report.get("others_unchanged"):
            print(f"  left alone, checked before and after: {len(others)} "
                  f"tables as they were (company "
                  f"{others['company']['rows']:,} rows, source_record of "
                  f"other runs {others['source_record']['rows']:,})")
        else:
            print("  WARNING: data the discovery must leave alone changed")
    if "seconds" in report:
        print(f"  took {report['seconds']:,} s; source_record is now "
              f"{_size(report['source_record_bytes'])} on disk")
    if report.get("status") == "running":
        print("  not finished: start the same command again to go on")
    for error in report.get("errors") or []:
        print(f"  failed: {error}")
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    print(f"report: {path}")


def _run(asked) -> int:
    job, read_step = _source(asked)
    if asked.dry_run:
        report = discovery.dry_run(job, read_step)
    else:
        seconds = None if asked.minutes is None else asked.minutes * 60
        report = discovery.run_job(database_url(), job,
                                   make_backup=backup_and_verify,
                                   seconds=seconds, again=asked.again)
    path = write_report(report, job.source, job.key,
                        "dry-run" if asked.dry_run else "run")
    _print_run(report, path)
    if report.get("dry_run") or report.get("already_done"):
        return DONE
    if report.get("others_unchanged") is False:
        return FAILED
    return {"done": DONE, "running": NOT_FINISHED}.get(report["status"],
                                                       FAILED)


# ------------------------------------------------------ the gap report

def _percent(value) -> str:
    return "  -  " if value is None else f"{value:5.1f}"


def _print_gaps(report, path):
    print("zone  profile               old firms  found     Maps found  "
          "Impressum  new domains  new without site")
    for part in report["zones"]:
        old, new = part["old_firms"], part["new_candidates"]
        print(f"{part['zone']:<5} {part['profile']:<21} "
              f"{old['with_domain']:>9,}  {_percent(old['found_percent'])} %"
              f"   {_percent(old['maps']['found_percent'])} %"
              f"    {_percent(old['with_impressum_percent'])} %"
              f"  {new['domains']:>11,}  "
              f"{sum(new['without_website'].values()):>16,}")
    for source, read in report["readings"].items():
        counted = read.get("counted")
        print(f"  {source}: read {', '.join(read['done']) or 'nothing'}"
              + (f"; counted {counted}" if counted else "")
              + (f"; not finished {', '.join(read['not_done'])}"
                 if read["not_done"] else ""))
    print(f"report: {path}")


def _zones(asked, gap_report) -> list:
    """(zone, profile, postal codes) of every zone and profile asked for. A
    zone the table does not know, or whose list of codes is not on this
    machine, is refused before anything is read."""
    zones = []
    for zone in asked.zone:
        for profile in asked.profile or PROFILES:
            try:
                codes = gap_report.zone_codes(zone, profile)
            except (KeyError, FileNotFoundError, ValueError) as error:
                reason = (error.args[0] if isinstance(error, KeyError)
                          and error.args else error)
                raise gap_report.GapReportRefused(
                    f"zone {zone} ({profile}): {reason}") from error
            zones.append((zone, profile, codes))
    return zones


def _gaps(asked) -> int:
    from lead_engine import gap_report
    zones = _zones(asked, gap_report)
    report = gap_report.report(database_url(), zones)
    path = write_report(report, "gap-report")
    _print_gaps(report, path)
    return DONE


# ---------------------------------------------------------- the command

def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 3: the free sources into the Lead Engine "
                    "database, and the report of gaps.")
    commands = top.add_subparsers(dest="command", required=True)

    def source(name, text):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--dry-run", action="store_true",
                         help="read and count only: no backup, nothing "
                              "written")
        sub.add_argument("--minutes", type=float,
                         help="stop after that long; started again, it goes "
                              "on where it stopped")
        sub.add_argument("--again", action="store_true",
                         help="read once more what was read already, as a "
                              "new run: shows that a second reading changes "
                              "nothing")
        return sub

    overture = source("overture", "Overture places of all of Germany")
    overture.add_argument("--release", help="a release that is still online "
                                            "(default: the newest)")
    overture.add_argument("--profile", action="append", choices=PROFILES,
                          help="only these profiles (default: all)")
    crawl = source("common-crawl", "one crawl of Common Crawl's .de index, "
                                   "from disk")
    crawl.add_argument("--crawl", required=True, help="e.g. CC-MAIN-2026-47")
    crawl.add_argument("--index-dir", default=None,
                       help="where the crawls' folders lie (default: "
                            "laeufe/lead-engine/cc-index)")
    osm = source("osm", "an OpenStreetMap extract of Germany")
    osm.add_argument("--file", required=True, action="append",
                     help="the extract (.osm.pbf); several files of one "
                          "moment are one run")
    osm.add_argument("--profile", action="append", choices=PROFILES,
                     help="only these profiles (default: all)")

    gaps = commands.add_parser("gap-report", help="what the free sources "
                               "find against the old chain, per zone and "
                               "profile (reads only)")
    gaps.add_argument("--zone", required=True, action="append")
    gaps.add_argument("--profile", action="append", choices=PROFILES,
                      help="only these profiles (default: all)")
    return top


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    if asked.command == "common-crawl" and asked.index_dir is None:
        from lead_engine.discovery_cc import INDEX_DIR
        asked.index_dir = INDEX_DIR
    refused = (discovery.DiscoveryRefused, backup.BackupError,
               settings.SettingsError)
    try:
        if asked.command == "gap-report":
            from lead_engine.gap_report import GapReportRefused
            refused += (GapReportRefused,)
            return _gaps(asked)
        if asked.command == "overture":
            from pipeline.sources.overture import OvertureError
            refused += (OvertureError,)
        return _run(asked)
    except refused as error:
        print(f"failed: {error}", file=sys.stderr)
        return FAILED
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: the Lead Engine database is not reachable "
              f"({reason}); start it with werkzeuge/lead-engine-stack.sh "
              f"up db", file=sys.stderr)
        return FAILED


if __name__ == "__main__":
    sys.exit(main())
