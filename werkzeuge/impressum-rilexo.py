#!/usr/bin/env python3
"""Read the Impressum again for firms that wait for a name - and touch
nothing else.

Why (Dafina, 26.11.2026): in the IT profile about 548 firms have a fitting
profile and a clean automation check, but no person: their Impressum page
could not be read, or the old instruction found nobody. The new
instruction (top management, one-person firms - see AGENTS.md) reads them
again.

Why not the chain (zona32-lauf.py): it writes firmen.json anew. In 17 old
folders (zones 32-39, August-September) firmen.json also holds data found
nowhere else: 3,562 descriptions, 3,196 employee counts, 1,326 legal forms
and 250 profile re-judgments of 03.09.2026 (110 changed the decision). A
rebuild would erase them without a sound. This tool reads with the chain's
own function (zona32-lauf.impressum_lesen - same instruction, same model)
and writes ONLY the person fields into firmen.json: entscheider,
entscheider_primaer, impressum_grund, campaign_ineligibility_reason.

Who is read again: a firm whose firmen.json says profile fits, automation
"no", has a website and no decision maker - when its Impressum read gave
no person or is missing. firmen.json decides, not 02-profil.json: in the
old folders the re-judgments of 03.09 live only there.

Usage:
    .venv/bin/python werkzeuge/impressum-rilexo.py --zielgruppe=it --show-only
    .venv/bin/python werkzeuge/impressum-rilexo.py --zielgruppe=it
    ... --zones=45,47     only these zones

Every file is copied to `<name>.para-<stamp>` before it changes. When the
AI stops (credit, key): the run stops; what was read is kept and goes into
firmen.json, what is left is read by the next run.

NO Dropcontact. No email is sent. Instantly is not touched.
"""
import importlib.util
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from pipeline.decision_maker import sort_by_priority  # noqa: E402
from pipeline.lauf_ordner import gehoert_zu  # noqa: E402
from pipeline.zielgruppen import zielgruppe  # noqa: E402
from pipeline.zonen import ZONEN_JE_ZIELGRUPPE  # noqa: E402

LEAD_SOURCES = PROJECT / "laeufe/leadquellen"
IMPRESSUM = "04-impressum.json"
FIRMS = "firmen.json"


def load_chain():
    """zona32-lauf.py as a module: the Impressum reading is its own, no copy."""
    spec = importlib.util.spec_from_file_location(
        "zona32_lauf", PROJECT / "werkzeuge/zona32-lauf.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M")


def parse_args(argv) -> dict:
    """A typo stops the run instead of silently running the default."""
    args = {"zielgruppe": "it", "show_only": False, "zones": None}
    for arg in argv:
        if arg.startswith("--zielgruppe="):
            args["zielgruppe"] = arg.split("=", 1)[1]
        elif arg.startswith("--zones="):
            args["zones"] = [z.strip() for z in arg.split("=", 1)[1].split(",")
                             if z.strip()]
        elif arg == "--show-only":
            args["show_only"] = True
        else:
            sys.exit(f"STOP: unknown argument {arg!r}")
    return args


def group_folders(group, zones=None, lead_sources=None) -> list:
    """The collection folders of this target group (as in
    rigjykim-pergatit.py), optionally only some zones."""
    of_group = ZONEN_JE_ZIELGRUPPE[group.schluessel]
    if zones is not None:
        outside = [z for z in zones if z not in of_group]
        if outside:
            sys.exit(f"STOP: these zones are not in the group "
                     f"{group.schluessel!r}: {outside}")
        of_group = zones
    return [d for d in sorted((lead_sources or LEAD_SOURCES).iterdir())
            if d.is_dir() and "-dropcontact" not in d.name
            and any(gehoert_zu(d.name, z, group.schluessel) for z in of_group)]


def waiting_for_a_name(firms: list) -> list:
    """The firms that passed everything except the name."""
    return [f for f in firms
            if f.get("profil_passt")
            and f.get("offers_automation_services") == "no"
            and f.get("website") and f.get("domain")
            and not f.get("entscheider")]


def write_person_fields(firm: dict, impressum: dict) -> bool:
    """Write ONLY the person fields into the firm, exactly as
    zona32-lauf.firmen_json_bauen does (a test keeps the two together).
    True when at least one person was found."""
    persons = []
    for person in impressum.get("personen") or []:
        full = (f"{person.get('vorname', '')} "
                f"{person.get('nachname', '')}").strip()
        if not full:
            continue
        persons.append({
            "name": full,
            "vorname": person.get("vorname", ""),
            "nachname": person.get("nachname", ""),
            "rolle": person.get("rolle", ""),
            "email": "",
            "telefon": impressum.get("telefon", ""),
            "linkedin": person.get("linkedin"),
            "quelle": "impressum",
            "status": "",
        })
    persons = sort_by_priority(persons)
    firm["impressum_grund"] = impressum.get("grund", "")
    if not persons:
        return False
    firm["entscheider"] = persons
    firm["entscheider_primaer"] = persons[0]
    # A fitting profile and a clean automation check are the condition to
    # be read here, so with a person the firm only waits for the email -
    # the same reason the chain writes.
    firm["campaign_ineligibility_reason"] = (
        "personal_decision_maker_email_missing")
    return True


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _backup(path: Path, mark: str) -> None:
    """The first backup of a minute is never overwritten by a second run."""
    target = path.with_name(f"{path.name}.para-{mark}")
    number = 2
    while target.exists():
        target = path.with_name(f"{path.name}.para-{mark}-{number}")
        number += 1
    shutil.copy2(path, target)


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def main(argv=None, chain=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    group = zielgruppe(args["zielgruppe"])
    mark = stamp()
    folders = group_folders(group, args["zones"])
    print(f"Group: {group.name} | folders: {len(folders)}"
          + (f" | zones: {', '.join(args['zones'])}" if args["zones"] else ""))
    if args["show_only"]:
        print("--show-only: nothing is read, nothing changes\n")

    ki = None
    to_read_total = read_total = found_total = touched = 0
    for folder in folders:
        firms = _read(folder / FIRMS, None)
        if not isinstance(firms, list):
            continue
        impressum = _read(folder / IMPRESSUM, {})
        waiting = waiting_for_a_name(firms)
        to_read = [f for f in waiting
                   if not (impressum.get(f["domain"]) or {}).get("personen")]
        to_read_domains = {f["domain"] for f in to_read}
        # Read with a person, but firmen.json does not know it yet (a run
        # stopped between reading and writing): only written.
        write_only = [f for f in waiting if f["domain"] not in to_read_domains]
        if not to_read and not write_only:
            continue
        touched += 1
        to_read_total += len(to_read)
        print(f"  {folder.name}: {len(to_read)} to read"
              + (f", {len(write_only)} only to write" if write_only else ""))
        if args["show_only"]:
            continue

        if chain is None:
            chain = load_chain()
        if ki is None:
            ki = chain.KI()
            print(f"    AI model: {ki.model}")
        _backup(folder / FIRMS, mark)
        if (folder / IMPRESSUM).exists():
            _backup(folder / IMPRESSUM, mark)
        # Removed from 04 so that the chain's reading takes them as unread.
        for firm in to_read:
            impressum.pop(firm["domain"], None)
        _write(folder / IMPRESSUM, impressum)

        chain.LAUF = folder
        stop = None
        try:
            chain.impressum_lesen(to_read, ki)
        except RuntimeError as error:
            stop = error

        impressum = _read(folder / IMPRESSUM, {})
        for firm in waiting:
            read = impressum.get(firm["domain"])
            if read is None:         # not read (stop) - the next run reads it
                continue
            if firm["domain"] in to_read_domains:
                read_total += 1
            if write_person_fields(firm, read):
                found_total += 1
        _write(folder / FIRMS, firms)

        if stop is not None:
            print(f"\nSTOP in {folder.name}: {stop}")
            print("What was read is saved; the rest is read by the next run.")
            sys.exit(3)

    print(f"\nfolders touched      : {touched}")
    print(f"firms to read        : {to_read_total}")
    if not args["show_only"]:
        print(f"firms read           : {read_total}")
        print(f"firms with a person  : {found_total}")
        if ki is not None:
            cost = ki.cost_usd()
            print(f"COST ({ki.model}): {ki.calls} AI calls = "
                  + (f"{cost:.4f} USD" if cost is not None else "unknown"))
        if touched:
            print(f"Backups: *.para-{mark}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
