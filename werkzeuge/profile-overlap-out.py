#!/usr/bin/env python3
"""People the Prozess lists already have move out of the Beratung lists.

Dafina, 01.12.2026. 67 people were in the process consultant lists
(Prozess, October) and in the new business consultant lists (Beratung,
27.11.2026), with the same email. Sent together, the two campaigns would
write to each of them twice - the mistake of 17.08.2026, between profiles.
Her decision: the Prozess lists keep them.

So in the newest Beratung list of every ten zones, a row whose person is
already in a Prozess list moves from "Versandfertig" to the sheet
"Prozess - hequr" of the same file - moved, not deleted: it stays visible
and can be moved back. The Prozess lists are only read.

"The same person" means what werkzeuge/dublikata-mes-profileve.py means:
the same email, or the same person at the same firm, counted on rows with
an email. Matching it exactly is what makes that check come out clean.

Usage:
    .venv/bin/python werkzeuge/profile-overlap-out.py          shows only
    .venv/bin/python werkzeuge/profile-overlap-out.py --hiq    moves

`after-collection.sh lists` runs it every time: a rebuilt Beratung list
starts again from the zone lists, where these people still are. A file is
saved only when a row moves. No email is sent, Instantly is not touched.
"""
import glob
import os
import sys
from pathlib import Path

import openpyxl

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from pipeline.zielgruppen import ZIELGRUPPEN  # noqa: E402

KEEPS = "prozess"                  # its lists keep a shared person
GIVES_UP = "unternehmensberater"   # its lists give the shared person up
SHEET = "Versandfertig"
MOVED_SHEET = "Prozess - hequr"
NEEDED = ("Firma", "Person", "E-Mail")


def newest_lists(folder, prefix: str) -> list:
    """One file per ten zones, the newest - the choice of
    dublikata-mes-profileve.py, so both tools look at the same files."""
    newest = {}
    for f in glob.glob(str(Path(folder) / f"{prefix}Zonat-*.xlsx")):
        decade = "-".join(os.path.basename(f).split("-")[4:6])
        if decade not in newest or f > newest[decade]:
            newest[decade] = f
    return [newest[k] for k in sorted(newest)]


def columns(sheet, path) -> dict:
    """{name: position} of the needed columns; stops loudly when one is
    missing - reading the wrong column would find nobody, quietly."""
    header = [c.value for c in next(sheet.iter_rows(max_row=1))]
    missing = [name for name in NEEDED if name not in header]
    if missing:
        sys.exit(f"{os.path.basename(path)}: no column {missing} in "
                 f"{SHEET!r} - the list format changed; fix NEEDED in "
                 f"werkzeuge/profile-overlap-out.py before trusting it.")
    return {name: header.index(name) for name in NEEDED}


def keys(row, col) -> tuple:
    """(email, (person, firm)) of a row - each None when it cannot count."""
    email = str(row[col["E-Mail"]] or "").strip().casefold() or None
    person = str(row[col["Person"]] or "").strip().casefold()
    firm = str(row[col["Firma"]] or "").strip().casefold()
    return email, ((person, firm) if person and firm else None)


def kept_people(folder) -> dict:
    """{key: file name} of every person in the lists of the KEEPS group."""
    kept = {}
    for f in newest_lists(folder, ZIELGRUPPEN[KEEPS].listen_prefix):
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        if SHEET not in wb.sheetnames:
            continue
        col = columns(wb[SHEET], f)
        for row in wb[SHEET].iter_rows(min_row=2, values_only=True):
            email, pair = keys(row, col)
            if not email:
                continue
            kept.setdefault(("email", email), os.path.basename(f))
            if pair:
                kept.setdefault(("pair", pair), os.path.basename(f))
    return kept


def move_out(path, kept: dict, move: bool) -> list:
    """The rows of one list whose person the KEEPS group has.

    With `move` they leave the sheet and go to MOVED_SHEET, the file is
    saved; without it nothing changes."""
    wb = openpyxl.load_workbook(path)
    if SHEET not in wb.sheetnames:
        return []
    sheet = wb[SHEET]
    col = columns(sheet, path)
    header = [c.value for c in sheet[1]]
    found = []
    for r in range(sheet.max_row, 1, -1):          # from the bottom up,
        values = [sheet.cell(r, c).value          # so deleting keeps the
                  for c in range(1, sheet.max_column + 1)]   # row numbers
        email, pair = keys(values, col)
        if not email:
            continue
        if ("email", email) in kept:
            reason, where = "i njejti email", kept[("email", email)]
        elif pair and ("pair", pair) in kept:
            reason, where = ("i njejti njeri te e njejta firme",
                             kept[("pair", pair)])
        else:
            continue
        found.append((values, reason, where, values[col["Firma"]]))
        if move:
            sheet.delete_rows(r)
    found.reverse()                                  # back in list order
    if move and found:
        if MOVED_SHEET in wb.sheetnames:
            moved = wb[MOVED_SHEET]
        else:
            # A new sheet gets its header right away, on row 1. Asking
            # first whether cell A1 is empty would create A1, and append()
            # would then write the header on row 2.
            moved = wb.create_sheet(MOVED_SHEET)
            moved.append(header + ["Pse u hoq", "Lista Prozess"])
        for values, reason, where, _ in found:
            moved.append(values + [reason, where])
        if header[:1] == ["Nr"]:                     # no gaps in the numbers
            for nr, r in enumerate(range(2, sheet.max_row + 1), 1):
                sheet.cell(r, 1).value = nr
        wb.save(path)
    return found


def main(argv=None, folder=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    unknown = [a for a in argv if a != "--hiq"]
    if unknown:
        sys.exit(f"Unknown argument(s) {unknown} - only --hiq is known.")
    move = "--hiq" in argv
    folder = PROJECT if folder is None else Path(folder)
    kept = kept_people(folder)
    total = 0
    for f in newest_lists(folder, ZIELGRUPPEN[GIVES_UP].listen_prefix):
        found = move_out(f, kept, move)
        total += len(found)
        print(f"{os.path.basename(f)}: {len(found)} already in a "
              f"{ZIELGRUPPEN[KEEPS].name} list")
        for _, reason, where, firm in found:
            print(f"   {str(firm)[:40]:<42} {reason} ({where})")
    print(f"\ntotal {total}" + (f" - moved to the sheet {MOVED_SHEET!r}"
                                if move else " - nothing changed (no --hiq)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
