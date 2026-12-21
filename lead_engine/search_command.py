"""Phase 7: the command of the searches and the lists (21.12.2026).

    .venv/bin/python werkzeuge/lead-engine-search.py postcodes \\
        --plz-koordinaten
    .venv/bin/python werkzeuge/lead-engine-search.py postcodes \\
        --geonames ~/Downloads/DE.txt --dry-run
    .venv/bin/python werkzeuge/lead-engine-search.py find --profile it \\
        --zone 30 --show 20
    .venv/bin/python werkzeuge/lead-engine-search.py export --profile it \\
        --zone 30 --name "Zona 30"
    .venv/bin/python werkzeuge/lead-engine-search.py searches

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

postcodes  reads a file of postcodes and places into the Lead Engine
           (postcode_area): what turns a city, a radius, a Bundesland or a
           Kreis into postcodes (V3; lead_engine/regions.py). --geonames: the
           GeoNames file (with Bundesland and Kreis), downloaded once, by
           hand, on the Mac; --plz-koordinaten: the old chain's table
           (pipeline/daten/plz_koordinaten.csv; cities and radius only).
           The rows of that file replace what the same file gave before.
           Backs up first. --dry-run reads the file and counts.
find       the search with its exclusions (V3-V7; lead_engine/search.py,
           lead_engine/exclusions.py): counts, and with --show the first
           rows. Reads only.
export     the search written as a list of one profile (V8;
           lead_engine/export.py) in laeufe/lead-engine/exports/, and
           written down. Sends nothing.
searches   the saved searches (--archived: those put aside). Reads only.

A search is given with the same filters as on the page: --profile (one or
more), one region (--zone, --codes, --prefix, --city, --around with --km,
--state, --district), --include, --exclude, --legal-form, --role,
--all-heads, --catch-all; or --search with a saved search's id or name.

No mail is sent by any of these. None of them starts a campaign.

The reports go to laeufe/lead-engine/phase7/, readable only by their owner.
Exit codes: 0 done, 1 failed or refused.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from sqlalchemy import create_engine, exc
from sqlalchemy.pool import NullPool

from lead_engine import (backup, dashboard, discover_command, discovery,
                         email_candidates, exclusions, export, regions,
                         saved, search, settings)

DONE, FAILED = discover_command.DONE, discover_command.FAILED
PROJECT = discover_command.PROJECT
REPORTS = PROJECT / "laeufe" / "lead-engine" / "phase7"
PLZ_KOORDINATEN = PROJECT / "pipeline" / "daten" / "plz_koordinaten.csv"


class SearchCommandRefused(RuntimeError):
    """The command cannot run as asked."""


def write_report(report, *parts):
    return discover_command.write_report(report, *parts, folder=REPORTS)


def _engine():
    return create_engine(discover_command.database_url(), poolclass=NullPool)


def _readers():
    """What the exclusions read outside the Lead Engine; the tests give
    their own."""
    return {}


# ------------------------------------------------------------ filters

def raw_filters(asked) -> dict:
    region = None
    if asked.zone:
        region = {"mode": "zone", "zone": asked.zone}
    elif asked.codes:
        region = {"mode": "codes", "codes": asked.codes}
    elif asked.prefix:
        region = {"mode": "prefix", "prefix": asked.prefix}
    elif asked.city:
        region = {"mode": "city", "city": asked.city}
    elif asked.around or asked.km:
        region = {"mode": "radius", "around": asked.around, "km": asked.km}
    elif asked.state:
        region = {"mode": "state", "state": asked.state}
    elif asked.district:
        region = {"mode": "district", "district": asked.district}
    return {"profiles": asked.profile or [], "region": region,
            "include": asked.include or "", "exclude": asked.exclude or "",
            "legal_forms": asked.legal_form or [],
            "role_mode": "all" if asked.all_heads else "priority",
            "role_groups": asked.role or [],
            "catch_all": asked.catch_all}


def _given(asked) -> bool:
    return any(getattr(asked, name) for name in (
        "profile", "zone", "codes", "prefix", "city", "around", "km",
        "state", "district", "include", "exclude", "legal_form", "role",
        "all_heads", "catch_all"))


def filters_of(connection, asked):
    """(filters, the saved search or None)."""
    if asked.search:
        if _given(asked):
            raise SearchCommandRefused(
                "--search brings its own filters: give no others with it")
        found = (saved.one(connection, int(asked.search))
                 if asked.search.isdigit() else None)
        if found is None:
            found = next((row for row in saved.searches(connection)
                          + saved.searches(connection, archived=True)
                          if row["name"] == asked.search), None)
        if found is None:
            raise SearchCommandRefused(f"no saved search {asked.search!r}")
        return search.parse_filters(found["filters"]), found
    return search.parse_filters(raw_filters(asked)), None


# ------------------------------------------------------------- runs

def _postcodes(asked) -> dict:
    if bool(asked.geonames) == bool(asked.plz_koordinaten):
        raise SearchCommandRefused(
            "give one file: --geonames FILE or --plz-koordinaten [FILE]")
    if asked.geonames:
        source, path, rows = ("geonames", asked.geonames,
                              regions.read_geonames(asked.geonames))
    else:
        path = (PLZ_KOORDINATEN if asked.plz_koordinaten is True
                else asked.plz_koordinaten)
        source, rows = "plz_koordinaten", regions.read_plz_koordinaten(path)
    try:
        rows = list(rows)
    except OSError as error:
        raise SearchCommandRefused(f"{path} cannot be read ({error})") \
            from error
    report = {"source": "postcodes", "key": source, "file": str(path),
              "dry_run": asked.dry_run}
    if asked.dry_run:
        counted = Counter()
        kept = regions.clean_rows(rows, counted)
        report["counts"] = {**counted, "would_store": len(kept),
                            "postcodes": len({r["postcode"] for r in kept}),
                            "states": len({r["state"] for r in kept
                                           if r["state"]}),
                            "districts": len({r["district"] for r in kept
                                              if r["district"]})}
        return report
    report["backup"] = discover_command.backup_and_verify()
    engine = _engine()
    try:
        with engine.begin() as connection:
            report["counts"] = regions.load(connection, rows, source)
    finally:
        engine.dispose()
    return report


def _lines(result, show) -> list:
    return [{"sheet": row.sheet, "firm": row.firm, "person": row.person,
             "role": row.role, "address": row.address,
             "postcode": row.postcode, "reason": row.reason,
             "hints": row.hints} for row in result.rows[:show]]


def _find(asked) -> dict:
    context = exclusions.load_context(PROJECT, **_readers())
    engine = _engine()
    try:
        with dashboard.reading(engine) as connection:
            filters, found = filters_of(connection, asked)
            profile = (filters.profiles[0] if len(filters.profiles) == 1
                       else None)
            result = search.run(connection, filters, context,
                                profile=profile,
                                search_id=found["id"] if found else None)
    finally:
        engine.dispose()
    return {"source": "find", "key": found["name"] if found else "search",
            "filters": filters.to_json(),
            "region": result.region.description if result.region else None,
            "counts": dict(result.counts), "freshness": result.freshness,
            "warnings": export.warnings(result, english=True),
            "rows": _lines(result, asked.show or 0)}


def _export(asked) -> dict:
    engine = _engine()
    try:
        with dashboard.reading(engine) as connection:
            filters, found = filters_of(connection, asked)
        if len(filters.profiles) != 1:
            raise SearchCommandRefused(
                "a list is of one profile: give one --profile")
        name = asked.name or (found["name"] if found else None)
        made = export.write(
            engine, filters,
            exclusions.load_context(PROJECT, **_readers()), name=name,
            profile=filters.profiles[0], folder=PROJECT / export.FOLDER,
            fmt=asked.format, search_id=found["id"] if found else None,
            created_by=asked.by)
    finally:
        engine.dispose()
    return {"source": "export", "key": made["file_name"],
            "export_id": made["id"], "file": str(made["path"]),
            "filters": filters.to_json(), "counts": made["counts"],
            "warnings": export.warnings(made["result"], english=True)}


def _searches(asked) -> dict:
    engine = _engine()
    try:
        with dashboard.reading(engine) as connection:
            found = saved.searches(connection, archived=asked.archived)
    finally:
        engine.dispose()
    return {"source": "searches", "key": "archived" if asked.archived
            else "saved",
            "searches": [{"id": row["id"], "name": row["name"],
                          "filters": row["filters"],
                          "created_by": row["created_by"],
                          "exports": row["exports"]} for row in found]}


_RUNS = {"postcodes": _postcodes, "find": _find, "export": _export,
         "searches": _searches}


# ----------------------------------------------------------- the command

def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        description="Phase 7: searches and lists from the Lead Engine "
                    "database. No mail is sent.")
    commands = top.add_subparsers(dest="command", required=True)

    postcodes = commands.add_parser(
        "postcodes", help="read a file of postcodes and places")
    postcodes.add_argument("--geonames", help="the GeoNames file (DE.txt)")
    postcodes.add_argument("--plz-koordinaten", nargs="?", const=True,
                           help="the old chain's table (default: "
                                "pipeline/daten/plz_koordinaten.csv)")
    postcodes.add_argument("--dry-run", action="store_true",
                           help="read and count; write nothing")

    def searching(name, text):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--search", help="a saved search: its id or name")
        sub.add_argument("--profile", action="append",
                         choices=search.profiles.INDUSTRY)
        where = sub.add_mutually_exclusive_group()
        where.add_argument("--zone")
        where.add_argument("--codes", help="postcodes, e.g. '30159 30161'")
        where.add_argument("--prefix", help="e.g. 301")
        where.add_argument("--city")
        where.add_argument("--around", help="a postcode or a city")
        where.add_argument("--state", help="a Bundesland (GeoNames)")
        where.add_argument("--district", help="a Kreis (GeoNames)")
        sub.add_argument("--km", help="the radius around --around")
        sub.add_argument("--include", help="keywords, any of them")
        sub.add_argument("--exclude", help="keywords that leave a firm out")
        sub.add_argument("--legal-form", action="append")
        sub.add_argument("--role", action="append",
                         choices=search.HEAD_ORDER)
        sub.add_argument("--all-heads", action="store_true",
                         help="every head, not only the highest ready one")
        sub.add_argument("--catch-all", action="store_true",
                         help="the catch-all addresses on a sheet apart")
        return sub

    find = searching("find", "the search with its exclusions (reads only)")
    find.add_argument("--show", type=int, default=0,
                      help="print the first rows too")
    made = searching("export", "the search written as a list (sends "
                               "nothing)")
    made.add_argument("--name", help="the list's name (default: the saved "
                                     "search's)")
    made.add_argument("--format", choices=export.FORMATS, default="xlsx")
    made.add_argument("--by", help="who writes it (shown in the record)")

    listed = commands.add_parser("searches", help="the saved searches")
    listed.add_argument("--archived", action="store_true")
    return top


def _print(report, path) -> None:
    print(f"{report['source']} {report['key']}")
    for warning in report.get("warnings") or ():
        print(f"  WARNING: {warning}")
    if report.get("region"):
        print(f"  region: {report['region']}")
    counts = {key: value for key, value in (report.get("counts") or {})
              .items() if value}
    if counts:
        print("  counted:")
        for key in sorted(counts):
            print(f"    {key}: {counts[key]}")
    for row in report.get("rows") or ():
        print(f"  {row['sheet']:<15} {row['firm']} | {row['person']} | "
              f"{row['address'] or '-'} | {row['postcode'] or '-'}"
              f"{' | ' + row['reason'] if row['reason'] else ''}")
    for row in report.get("searches") or ():
        print(f"  {row['id']:>4}  {row['name']}  ({row['exports']} exports)")
    if report.get("file"):
        print(f"  file: {report['file']}")
    if report.get("backup"):
        print(f"  backup: {report['backup'].get('dump')}")
    print(f"report: {path}")


def main(argv=None) -> int:
    asked = parser().parse_args(argv)
    refused = (SearchCommandRefused, search.SearchRefused,
               regions.RegionRefused, exclusions.ExclusionsRefused,
               export.ExportRefused, saved.Refused,
               email_candidates.CandidatesRefused, settings.SettingsError,
               backup.BackupError, discovery.DiscoveryRefused)
    try:
        report = _RUNS[asked.command](asked)
        path = write_report(report, report["source"], report["key"],
                            "dry-run" if report.get("dry_run") else "run")
        _print(report, path)
        return DONE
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
