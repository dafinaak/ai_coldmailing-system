"""The decisions of the zone chain, where tests can reach them (10.12.2026).

werkzeuge/zonen-komplett.sh runs a zone from collecting to the Excel. What
it decides - how far Maps may go, whether a folder is judged already,
which folders a new one takes its judgements from - lives here, so it can
be tested on an invented zone without starting the script (the script
calls Apify, and a test must not).

Part C3 - the Maps limit (Dafina, 10.12.2026): places per search word at
Google Maps come from the config, per profile (pipeline/zielgruppen.py,
`maps_kufi`) and, where needed, per zone and profile (pipeline/zonen.py,
"maps_kufi": {"it": 60}). Today's 110 stays the default. 0 means Maps is
not used: the chain leaves the step out, and werkzeuge/zonen-maps.py sends
nothing - Apify is never handed a 0, since nothing confirms how the actor
reads it (it may mean "no limit").
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pipeline import zonen
from pipeline.lauf_ordner import dated_runs, quell_ordner
from pipeline.zielgruppen import ZIELGRUPPEN, zielgruppe

LEADQUELLEN = Path("laeufe") / "leadquellen"   # from the project root


def _whole_number(value, where: str) -> int:
    # bool is an int in Python: True would read as a limit of 1.
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"maps_kufi {value!r} at {where} is not a whole number of 0 or "
            f"more (0 = Maps not used)")
    return value


def maps_limit(zone: str, profile: str) -> int:
    """Places per search word for this zone and profile; 0 = no Maps.

    The zone's value for this profile wins over the profile's own."""
    group = zielgruppe(profile)
    per_zone = zonen.zone(zone, profile).get("maps_kufi")
    if per_zone is not None:
        if not isinstance(per_zone, dict):
            raise ValueError(
                f"maps_kufi of zone {zone} must name its profile, e.g. "
                f'{{"it": 60}} - a bare {per_zone!r} would apply to every '
                f"profile, also where Maps is off")
        unknown = sorted(set(per_zone) - set(ZIELGRUPPEN))
        if unknown:
            raise ValueError(
                f"maps_kufi of zone {zone} names {', '.join(unknown)}, which "
                f"is no profile - known: {', '.join(sorted(ZIELGRUPPEN))}")
        if group.schluessel in per_zone:
            return _whole_number(per_zone[group.schluessel],
                                 f"zone {zone}, profile {group.schluessel}")
    return _whole_number(group.maps_kufi, f"profile {group.schluessel}")


def maps_used(zone: str, profile: str) -> bool:
    return maps_limit(zone, profile) > 0


# ------------------------------------------------------ Part C2: the chain

def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def is_judged(folder) -> bool:
    """Has the profile filter run on this folder?

    Then the chain does not run it again. werkzeuge/zona32-lauf.py writes
    firmen.json anew from its own files; the later re-judgements
    (listen-nachpruefung.py, impressum-rilexo.py) live only in firmen.json,
    so a second run would wipe them without a word. One judged record is
    enough: a raw firm left over stays visible as "not_checked" in the
    Excel, while a lost re-judgement is seen by nobody. An empty zone
    counts once the filter has finished (kosten.json is its last file)."""
    folder = Path(folder)
    firms = _read_json(folder / "firmen.json")
    if not isinstance(firms, list):
        return False
    if not firms:
        return (folder / "kosten.json").is_file()
    return any(isinstance(f, dict) and "profil_passt" in f for f in firms)


def zone_folders(leadquellen, zone: str, profile: str) -> list:
    """The collection folders of this zone and profile (with a firmen.json),
    in name order. Gelbe Seiten is out of the chain (AGENTS.md, 04.09.2026)."""
    root = Path(leadquellen)
    names = [p.parent.name for p in root.glob("*/firmen.json")
             if "gelbeseiten" not in p.parent.name]
    return quell_ordner(names, zone, profile)


def judged_in(leadquellen, zone: str, profile: str, target: str) -> list:
    """The folders whose judgements `target` takes over (zona32-lauf.py
    --judged-in): the judged folders of the same zone and profile, in name
    order. That is the order master.db reads them in (the later one wins),
    so the copy holds the judgement the database already shows."""
    root = Path(leadquellen)
    return [name for name in zone_folders(root, zone, profile)
            if name != target and is_judged(root / name)]


def overture_folder(leadquellen, zone: str, profile: str):
    """(the newest judged Overture folder or None, a note for the log).

    The Dropcontact step and the final list take it. A folder whose filter
    has not run is left out: its firms carry no judgement and would read
    as rejected."""
    root = Path(leadquellen)
    runs = dated_runs(root, zone, profile, "overture")
    judged = [name for name in runs if is_judged(root / name)]
    newest = judged[-1] if judged else None
    waiting = [name for name in runs if name not in judged
               and (newest is None or name > newest)]
    if waiting:
        note = (f"{', '.join(waiting)} not judged yet (profile filter) - "
                f"left out")
        if newest:
            note = f"{newest} taken; " + note
    elif newest:
        note = f"{newest} taken"
    else:
        note = f"no Overture folder for zone {zone}, profile {profile}"
    return newest, note


def with_overture(folders, leadquellen, zones, profile: str):
    """(folders + the Overture folders added, the added ones, the notes).

    The Dropcontact step and the final list list their folders by hand,
    per zone. Each zone in `zones` (the zone, and for the final list also
    its corners) adds its newest judged Overture folder after them, unless
    it is already there. Both tools let an added folder bring only firms
    their other folders do not know."""
    folders = list(folders)
    added, notes = [], []
    for zone in zones:
        found, note = overture_folder(leadquellen, zone, profile)
        notes.append(note)
        if found and found not in folders:
            folders.append(found)
            added.append(found)
    return folders, added, notes


def maps_datasets(leadquellen, zone: str, profile: str):
    """The Maps data files of the zone when the paid run is already here -
    else None, and werkzeuge/zonen-maps.py fetches it (asking Apify).

    The run id names the dataset; the zone's own file comes first, then
    the places a neighbour's paid run found in the zone ("maps_dazu"). A
    file that does not read as a list is not "here". A run that hit its
    money cap has its id renamed by zonen-maps.py, so it is not taken."""
    root = Path(leadquellen)
    entry = zonen.zone(zone, profile)
    run = _read_json(root / entry["lauf"] / "apify-run-id.json")
    if not isinstance(run, dict) or not run.get("dataset_id"):
        return None
    files = [f"apify-ds-{run['dataset_id']}.json",
             *entry.get("maps_dazu", [])]
    for name in files:
        if not isinstance(_read_json(root / name), list):
            return None
    return files


# ------------------------------------------------------------ for the shell

USAGE = """python -m pipeline.zone_chain <question> ...   (from the project root)

  maps-limit ZONE PROFILE              places per search word; 0 = no Maps
  maps-datasets ZONE PROFILE           Maps data files, if the paid run is
                                       here (exit 1: fetch it)
  judged FOLDER_PATH                   exit 0 when the filter ran there
  judged-in ZONE PROFILE FOLDER        folders to take judgements from
  newest ZONE PROFILE KIND             newest run folder of that kind
  run-folder ZONE PROFILE KIND DATE    the folder name a run gets
"""


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        sys.exit(USAGE)
    question, rest = args[0], args[1:]
    root = LEADQUELLEN
    if question == "maps-limit" and len(rest) == 2:
        print(maps_limit(*rest))
        return 0
    if question == "maps-datasets" and len(rest) == 2:
        files = maps_datasets(root, *rest)
        if files is None:
            return 1
        print(",".join(files))
        return 0
    if question == "judged" and len(rest) == 1:
        return 0 if is_judged(rest[0]) else 1
    if question == "judged-in" and len(rest) == 3:
        print(",".join(judged_in(root, *rest)))
        return 0
    if question == "newest" and len(rest) == 3:
        runs = dated_runs(root, *rest)
        print(runs[-1] if runs else "")
        return 0
    if question == "run-folder" and len(rest) == 4:
        zone, profile, kind, date = rest
        print(zielgruppe(profile).lauf_ordner(zone, kind, date))
        return 0
    sys.exit(f"Unknown question: {' '.join(args)}\n\n{USAGE}")


if __name__ == "__main__":
    sys.exit(main())
