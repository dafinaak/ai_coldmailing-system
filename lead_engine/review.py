"""Phase 8, V2: a list after a person has looked at it (22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026.

The Excel file of an export is what the team looks at, as with the old
lists: a person opens it, puts an Anrede right or deletes a row, and saves
it. Approving it writes down which file it was (its name and fingerprint),
who approved it, when, and every row of its sheet "Versandfertig" with the
Anrede left in it. Only these rows can go to Instantly
(lead_engine/instantly_push.py), and only while the file is still the one
approved: a file changed afterwards must be approved again.

What the sheet may hold, row by row:

- a row of the export's "Versandfertig": accepted;
- a row the person copied from "Nur Impressum-PLZ": accepted - that is
  seeing it and taking it, as the rule of 15.12.2026 asks; counted apart;
- a row of another sheet of the export ("Catch-all", "Schon
  angeschrieben", "Schon auf einer Liste", "Prozess - hequr"), a row that
  is not in the export at all (added by hand), a row without an address or
  without an Anrede, an address twice: refused.

One refused row refuses the whole file, and nothing is written: what is
approved is exactly what is in the file. A row the person deleted is simply
not approved (counted).

Approving sends nothing and starts nothing (AGENTS.md, 17.08.2026).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

from sqlalchemy import text

from lead_engine import clean, export as exports

SHEET = "Versandfertig"
ACCEPTED_SHEETS = ("send", "impressum_only")
NEEDED = ("E-Mail", "Anrede")


class ReviewRefused(ValueError):
    """The file cannot be approved as it is: nothing is written."""


@dataclass(frozen=True)
class Line:
    """One row of the sheet "Versandfertig" of the reviewed file."""
    line: int
    address: str
    anrede: str
    person: str


def digest(path) -> str:
    """The file's fingerprint: changed by any change of the file."""
    found = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            found.update(block)
    return f"sha256:{found.hexdigest()}"


def read_lines(path) -> list[Line]:
    """The rows of the sheet "Versandfertig", as the person left them."""
    from openpyxl import load_workbook
    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:
        raise ReviewRefused(f"{Path(path).name} cannot be read "
                            f"({type(error).__name__})") from error
    try:
        if SHEET not in book.sheetnames:
            raise ReviewRefused(f"{Path(path).name} has no sheet "
                                f"\"{SHEET}\"")
        rows = book[SHEET].iter_rows(values_only=True)
        header = [str(cell or "").strip() for cell in next(rows, ())]
        missing = [name for name in NEEDED if name not in header]
        if missing:
            raise ReviewRefused(f"the sheet \"{SHEET}\" has no column "
                                f"{', '.join(missing)}")
        where = {name: header.index(name)
                 for name in ("E-Mail", "Anrede", "Person") if name in header}

        def cell(row, name):
            at = where.get(name)
            if at is None or at >= len(row) or row[at] is None:
                return ""
            return " ".join(str(row[at]).split())
        found = []
        for number, row in enumerate(rows, 2):
            if not any(value not in (None, "") for value in row):
                continue
            found.append(Line(number, cell(row, "E-Mail").lower(),
                              cell(row, "Anrede"), cell(row, "Person")))
        return found
    finally:
        book.close()


_EXPORT = "SELECT id, file_name, format, profile FROM export WHERE id = :id"

_ROWS = """
SELECT id, sheet, address, reason FROM export_row
WHERE export_id = :export AND address IS NOT NULL
"""


def check(connection, export_id, lines) -> dict:
    """{accepted: [(line, export_row id)], refused: [(line, why)], counts}:
    the rows of the file against the rows of the export."""
    rows = {row.address: row for row in connection.execute(
        text(_ROWS), {"export": export_id})}
    accepted, refused, seen = [], [], set()
    for line in lines:
        address = clean.address(line.address) if line.address else None
        row = rows.get(address) if address else None
        if not line.address:
            refused.append((line, "no address"))
        elif address is None:
            refused.append((line, f"not an address: {line.address}"))
        elif address in seen:
            refused.append((line, "the address is in the file twice"))
        elif row is None:
            refused.append((line, "not in this export (added by hand?)"))
        elif row.sheet not in ACCEPTED_SHEETS:
            refused.append((
                line, f"on the sheet \"{exports.SHEETS.get(row.sheet, row.sheet)}"
                      f"\" of the export: {row.reason or ''}".rstrip(": ")))
        elif not line.anrede:
            refused.append((line, "the Anrede is empty"))
        else:
            accepted.append((line, row))
        if address:
            seen.add(address)
    on_send = {address for address, row in rows.items()
               if row.sheet == "send"}
    taken = {row.address for _, row in accepted}
    counts = {"lines": len(lines), "accepted": len(accepted),
              "refused": len(refused),
              "from_send": sum(1 for _, row in accepted
                               if row.sheet == "send"),
              "from_impressum_only": sum(1 for _, row in accepted
                                         if row.sheet == "impressum_only"),
              "removed_by_the_reviewer": len(on_send - taken)}
    return {"accepted": accepted, "refused": refused, "counts": counts}


_REVIEW = """
INSERT INTO export_review (export_id, file_name, file_digest, reviewed_by,
                           counts)
VALUES (:export, :file, :digest, :by, CAST(:counts AS jsonb))
RETURNING id, reviewed_at
"""

_REVIEW_ROW = """
INSERT INTO export_review_row (review_id, export_row_id, line, address,
                               anrede)
VALUES (:review, :row, :line, :address, :anrede)
"""


def approve(connection, export_id, daten_dir, file_name, by) -> dict:
    """Approves the reviewed file of an export: every row checked, then the
    approval written down - or nothing, with every refused row. The caller
    commits."""
    import json
    if not str(by or "").strip():
        raise ReviewRefused("an approval needs the name of who gives it "
                            "(--by)")
    found = connection.execute(text(_EXPORT), {"id": export_id}).first()
    if found is None:
        raise ReviewRefused(f"no export {export_id}")
    if found.format != "xlsx":
        raise ReviewRefused("only an Excel export can be reviewed: write "
                            "the list as xlsx")
    try:
        path = exports.path_of(daten_dir, file_name or found.file_name)
    except exports.ExportRefused as error:
        raise ReviewRefused(
            f"{file_name or found.file_name} is not a file in "
            f"{exports.FOLDER}") from error
    fingerprint = digest(path)
    checked = check(connection, export_id, read_lines(path))
    if checked["refused"]:
        shown = "; ".join(f"line {line.line} ({line.address or line.person})"
                          f": {why}" for line, why in checked["refused"][:10])
        more = len(checked["refused"]) - 10
        raise ReviewRefused(
            f"{len(checked['refused'])} row(s) cannot be approved - "
            f"{shown}{f'; and {more} more' if more > 0 else ''}. Put them "
            f"right or delete them in the file, then approve again")
    if not checked["accepted"]:
        raise ReviewRefused("the sheet \"Versandfertig\" has no row to "
                            "approve")
    made = connection.execute(text(_REVIEW), {
        "export": export_id, "file": path.name, "digest": fingerprint,
        "by": str(by).strip(),
        "counts": json.dumps(checked["counts"])}).one()
    connection.execute(text(_REVIEW_ROW), [
        {"review": made.id, "row": row.id, "line": line.line,
         "address": row.address, "anrede": line.anrede}
        for line, row in checked["accepted"]])
    return {"review": made.id, "reviewed_at": made.reviewed_at,
            "export": export_id, "file": path.name, "digest": fingerprint,
            "counts": checked["counts"]}


def unchanged(connection, review_id, daten_dir) -> dict:
    """The approval, when its file is still the one approved; else refused:
    a file changed after its approval is no longer what was approved."""
    found = connection.execute(text(
        "SELECT r.id, r.export_id, r.file_name, r.file_digest, "
        "r.reviewed_by, r.reviewed_at, e.profile, e.search_id, e.name "
        "FROM export_review r JOIN export e ON e.id = r.export_id "
        "WHERE r.id = :id"), {"id": review_id}).first()
    if found is None:
        raise ReviewRefused(f"no approval {review_id}")
    try:
        path = exports.path_of(daten_dir, found.file_name)
    except exports.ExportRefused as error:
        raise ReviewRefused(f"the approved file {found.file_name} is gone"
                            ) from error
    if digest(path) != found.file_digest:
        raise ReviewRefused(
            f"{found.file_name} changed after it was approved (approval "
            f"{review_id}): approve it again")
    return found._asdict()
