#!/usr/bin/env python3
"""Overture Maps Places for one zone or for every zone - FREE (10.12.2026).

No Apify, no key, no cost: pipeline/sources/overture.py reads Overture's
own open files. Dafina's decision of 10.12.2026: Overture is a permanent
source for every zone, next to Maps and OSM (AGENTS.md, zone rule).

Usage:
    python werkzeuge/zonen-overture.py --zone=30 --zielgruppe=it
    python werkzeuge/zonen-overture.py --alle --zielgruppe=it
    python werkzeuge/zonen-overture.py --zone=30          # every profile
    python werkzeuge/zonen-overture.py --zone=30 --zielgruppe=it --neu
    python werkzeuge/zonen-overture.py --zone=30 --release=2026-11-18.0

  --alle         every zone of pipeline/zonen.py, read at run time - a zone
                 added there later is taken without touching this file
  --zielgruppe=  one profile; without it every profile that has Overture
                 categories (pipeline/zielgruppen.py)
  --neu          read again into a folder with today's date; a finished
                 folder is never written over
  --release=     repeat a read with an earlier Overture release (only while
                 Overture keeps it online)

Every zone and profile gets its own folder, named like the other sources:
laeufe/leadquellen/zona<N><profile part>-overture-<date>/ (IT
"zona30-overture-...", consultants "zona30-ub-overture-...", process
consultants "zona30-prozess-overture-..."). Inside:

  overture-meta.json  release, licenses as the data names them, start and
                      end, zone, profile, number of firms, the read report
  firmen.json         the firms, in the shape of the other sources

The meta is written first and firmen.json last, each one whole through a
temporary file. So "the folder exists" means "it has a firmen.json", and
no tool ever sees half a file. A zone whose folder exists is skipped;
after a stop the next start skips the finished zones and goes on with the
rest. A zone whose read fails writes nothing and is named in the summary,
and the tool then ends with an error, so the zone chain stops.

The firms then go through the profile filter like every other source
(werkzeuge/zona32-lauf.py --firmen=), see werkzeuge/zonen-komplett.sh.

No e-mail is sent. Instantly is not touched.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import zonen  # noqa: E402
from pipeline.lauf_ordner import dated_runs  # noqa: E402
from pipeline.sources import overture  # noqa: E402
from pipeline.zielgruppen import ZIELGRUPPEN, zielgruppe  # noqa: E402

LEADQUELLEN = PROJEKT / "laeufe" / "leadquellen"
KIND = "overture"
META = "overture-meta.json"
FIRMS = "firmen.json"


def log(*parts):
    print(f"[{datetime.now():%H:%M:%S}]", *parts, flush=True)


def parse_args(argv) -> dict:
    args = {"zone": None, "all": False, "profile": None, "new": False,
            "release": None}
    for arg in argv:
        if arg.startswith("--zone="):
            args["zone"] = arg.split("=", 1)[1].strip()
        elif arg == "--alle":
            args["all"] = True
        elif arg.startswith("--zielgruppe="):
            args["profile"] = arg.split("=", 1)[1].strip()
        elif arg == "--neu":
            args["new"] = True
        elif arg.startswith("--release="):
            args["release"] = arg.split("=", 1)[1].strip()
        else:
            sys.exit(f"Unknown argument: {arg}")
    if bool(args["zone"]) == args["all"]:
        sys.exit("Give either --zone=<number> or --alle.")
    return args


def _zone_order(number: str):
    return (not number.isdigit(), int(number) if number.isdigit() else 0,
            number)


def profiles_to_read(profile) -> list:
    """One profile when given (an unknown one is an error); otherwise all of
    them - those without Overture categories are named and skipped later."""
    if profile:
        try:
            return [zielgruppe(profile).schluessel]
        except KeyError as error:
            sys.exit(str(error))
    return list(ZIELGRUPPEN)


def zones_to_read(args, profiles) -> list:
    """[(zone, profile)] - the zones from the config at run time."""
    jobs = []
    for profile in profiles:
        table = zonen.zonen_tabelle(profile)
        if args["all"]:
            numbers = sorted(table, key=_zone_order)
        elif args["zone"] in table:
            numbers = [args["zone"]]
        else:
            sys.exit(f"Zone {args['zone']!r} is not in the zone table of "
                     f"profile {profile!r} (pipeline/zonen.py).")
        jobs.extend((number, profile) for number in numbers)
    return sorted(jobs, key=lambda job: (_zone_order(job[0]),
                                         profiles.index(job[1])))


def finished_folders(leadquellen: Path, zone: str, profile: str) -> list:
    """This zone's Overture folders of this profile that hold a firmen.json,
    oldest first - the rule of pipeline/lauf_ordner.dated_runs."""
    return dated_runs(leadquellen, zone, profile, KIND)


def _write_whole(path: Path, data) -> None:
    """Write through a temporary file: a stop leaves the old file or the
    new one, never half of one."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    os.replace(temporary, path)


def read_zone(zone, profile, *, source, leadquellen, today, new):
    """Read one zone for one profile. Returns one summary row."""
    row = {"zone": zone, "profile": profile}
    reason = overture.skip_reason(profile)
    if reason:
        return {**row, "status": "no categories", "note": reason}
    finished = finished_folders(leadquellen, zone, profile)
    target = zielgruppe(profile).lauf_ordner(zone, KIND, today)
    if finished and not new:
        return {**row, "status": "skipped", "folder": finished[-1],
                "note": "folder exists (--neu reads again)"}
    if target in finished:
        return {**row, "status": "skipped", "folder": target,
                "note": "today's folder is finished, not written over"}

    started = datetime.now().isoformat(timespec="seconds")
    try:
        firms = overture.search_zone(zone, profile, source=source)
    except Exception as error:      # noqa: BLE001 - one zone, not the run
        return {**row, "status": "failed",
                "note": f"{type(error).__name__}: {error}"}
    finished_at = datetime.now().isoformat(timespec="seconds")
    report = dict(source.report)

    folder = leadquellen / target
    folder.mkdir(parents=True, exist_ok=True)
    _write_whole(folder / META, {
        "source": "overture",
        "tool": "werkzeuge/zonen-overture.py",
        "zone": zone,
        "profile": profile,
        "profile_name": zielgruppe(profile).name,
        "folder": target,
        "release": report.get("release"),
        "licenses": report.get("licenses"),
        "started_at": started,
        "finished_at": finished_at,
        "firms": len(firms),
        "postcodes": len(zonen.plz_kodes(zone, profile)),
        "report": report,
    })
    _write_whole(folder / FIRMS, firms)
    return {**row, "status": "read", "folder": target, "firms": len(firms),
            "release": report.get("release"),
            "seconds": report.get("seconds")}


def summary_lines(rows) -> list:
    lines = ["SUMMARY"]
    for row in rows:
        text = f"  zone {row['zone']:<6} {row['profile']:<20} {row['status']:<14}"
        if row["status"] == "read":
            text += (f"{row['firms']} firms  {row['folder']}  (release "
                     f"{row['release']}, {row['seconds']} s)")
        elif row.get("folder"):
            text += f"{row['folder']} - {row['note']}"
        else:
            text += row.get("note", "")
        lines.append(text)
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    lines.append("  " + ", ".join(f"{status}: {count}"
                                  for status, count in sorted(counts.items())))
    return lines


def main(argv=None, *, source=None, leadquellen=None, today=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    profiles = profiles_to_read(args["profile"])
    jobs = zones_to_read(args, profiles)
    leadquellen = Path(leadquellen or LEADQUELLEN)
    today = today or datetime.now().strftime("%Y-%m-%d")
    # One source for the whole run: the catalog is walked once.
    source = source or overture.OvertureSource(release=args["release"])

    log("=" * 62)
    log(f"Overture Maps Places - {len(jobs)} zone/profile reads, free "
        f"(no Apify, no key)")
    log("=" * 62)
    rows = []
    for number, (zone, profile) in enumerate(jobs, 1):
        row = read_zone(zone, profile, source=source,
                        leadquellen=leadquellen, today=today,
                        new=args["new"])
        rows.append(row)
        log(f"{number}/{len(jobs)} zone {zone} {profile}: {row['status']}"
            + (f" - {row['firms']} firms" if row["status"] == "read"
               else f" - {row.get('note', '')}"))

    print()
    for line in summary_lines(rows):
        print(line)
    return 1 if any(row["status"] == "failed" for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
