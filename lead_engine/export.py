"""A search written as a list, as the team knows it (phase 7, V8;
21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

The Excel file has the sheet "Versandfertig" first, with the 24 columns of
the old lists (werkzeuge/zona32-itliste-final.py, KOPF) and their look, so
that everything that reads those lists - the Instantly import, the
duplicate checks, pipeline/liste_als_json.py - reads this one too. After it
"Zur Kontrolle", then a sheet for each kind of row that was moved and not
dropped (only when it has rows), and "Info": what was asked, what was
counted, and how fresh the blocklist and the history were.

The file goes to laeufe/lead-engine/exports/, not to the root of the
project where the FERTIG lists lie: a Lead Engine list is not a FERTIG list
until someone has looked at it, and the root is where the old chain looks
for the lists already made. Its name says so:
<IT|Prozess|Beratung>-Liste-Emails-<search>-LE-<YYYYMMDD-HHMM>.xlsx.

Every export is written down (tables export and export_row): who was put on
which list, so the next list knows (V7.4). A list is one profile: the
rule "Prozess before Beratung" needs to know which list it is.

Writing a list sends nothing and starts nothing (AGENTS.md, 17.08.2026).
"""
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from sqlalchemy import text

from lead_engine import exclusions, salutation, search

PREFIX = {"it": "IT", "prozess": "Prozess", "unternehmensberater": "Beratung"}
FORMATS = ("xlsx", "csv")
FOLDER = Path("laeufe") / "lead-engine" / "exports"
# The 24 columns of the old lists (werkzeuge/zona32-itliste-final.py, KOPF;
# a test compares them).
KOPF = [
    "Nr", "Firma", "Person", "Position", "E-Mail", "Anrede", "Hinweis",
    "Telefon (Person)", "Telefon (Firma)", "Webseite", "PLZ", "Ort",
    "Quelle - Firma", "Quelle - Person", "Quelle - Position",
    "Quelle - E-Mail", "Quelle - Telefon",
    "LinkedIn (Person)", "LinkedIn (Firma)", "Mitarbeiter",
    "Adresse (Handelsregister)", "PLZ (HR)", "Ort (HR)", "Land",
]
WIDTHS = [5, 36, 24, 26, 36, 22, 46, 20, 20, 34, 8, 18,
          30, 18, 22, 32, 14, 40, 40, 12, 34, 10, 18, 8]
MOVED = ["Nr", "Firma", "Person", "Position", "E-Mail", "Grund", "Hinweis",
         "Webseite", "PLZ", "Ort"]
MOVED_WIDTHS = [5, 36, 24, 26, 36, 46, 46, 34, 8, 18]
CONTROL = ["Firma", "Person", "Warum auf dieser Liste"]
SHEETS = {
    "send": "Versandfertig",
    "control": "Zur Kontrolle",
    "impressum_only": "Nur Impressum-PLZ",
    "catch_all": "Catch-all, nicht bestätigt",
    "contacted": "Schon angeschrieben",
    "listed": "Schon auf einer Liste",
    "prozess": "Prozess - hequr",
    "info": "Info",
}
MOVED_SHEETS = ("impressum_only", "catch_all", "contacted", "listed",
                "prozess")
# Sheets with the 24 columns of "Versandfertig": a person may move a row from
# there to "Versandfertig" by copying it, and so accept it (phase 8, V2).
FULL_SHEETS = ("impressum_only",)
KOPF_FUELL = "FF1F3A56"
GELB = "FFF8ECD6"
GRUEN = "FFDFF0E8"
# The old lists' words that are no job title (rolle_saeubern).
NOT_A_TITLE = ("vertreten durch", "vertretungsberechtigt", "inhaltlich",
               "verantwortlich f", "dienstanbieter", "veranwortlich")
# How old the history of Instantly may be before a list warns (V7.6; the
# hard stop comes with phase 8).
HISTORY_DAYS = 7
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae",
                          "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


class ExportRefused(ValueError):
    """The list cannot be written as asked: nothing is written."""


# ---------------------------------------------------------------- name

def slug(name) -> str:
    plain = str(name or "").translate(_UMLAUTS)
    plain = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")
    return plain[:60].strip("-") or "Suche"


def file_name(name, profile, when, fmt) -> str:
    return (f"{PREFIX[profile]}-Liste-Emails-{slug(name)}-LE-"
            f"{when:%Y%m%d-%H%M}.{fmt}")


# ---------------------------------------------------------------- rows

def position(row) -> tuple:
    """(the position, a note): a legal phrase is no job title, as in the
    old lists; nothing is made up."""
    role = (row.role or "").strip()
    if not role:
        return "", "Position nicht im Impressum genannt"
    if any(word in role.casefold() for word in NOT_A_TITLE):
        return "", (f"Impressum sagt nur '{role}' - rechtliche Formel, "
                    f"keine Funktionsbezeichnung")
    return role, ""


def anrede(row) -> salutation.Anrede:
    """The Anrede of a row (phase 8, V8: lead_engine/salutation.py): the
    Impressum's "Herr"/"Frau", else Dropcontact's civility, else the first
    name - and neutral when none of them knows. Empty means a person must
    look; check means a person should."""
    return salutation.anrede(row.first_name, row.last_name,
                             impressum=row.salutation, civility=row.civility)


def _day(moment) -> str:
    return f"{moment:%d.%m.%Y}" if moment else ""


def email_source(row) -> str:
    origin = search.EMAIL_ORIGIN.get(row.email_origin, row.email_origin or "")
    checker = search.CHECKERS.get(row.email_checked_by,
                                  row.email_checked_by or "")
    status = "Catch-all" if row.email_status == "catch_all" else "geprüft"
    return (f"{origin} ({status}: {checker}, {_day(row.email_checked_at)})"
            if checker else f"{origin} ({status}, "
                            f"{_day(row.email_checked_at)})")


def firm_source(row) -> str:
    names = [search.SOURCE_NAMES.get(name, name) for name in row.sources
             if name != "dropcontact"]
    return ", ".join(names) or "Lead Engine"


def send_line(number, row) -> tuple:
    """(the 24 cells, the note for "Zur Kontrolle" or ""). A row of "Nur
    Impressum-PLZ" has the same cells (phase 8, V2: a person moves it to
    "Versandfertig" by copying it), with its reason first."""
    said = anrede(row)
    title, title_note = position(row)
    notes = []
    if row.sheet != "send" and row.reason:
        notes.append(row.reason)
    if row.sheet != "catch_all" and row.email_status == "catch_all":
        notes.append("Catch-all-Domain: Adresse nicht bestätigt")
    if not said.text:
        notes.append(f"Anrede fehlt: {said.reason}")
    elif said.check:
        notes.append(said.reason)
    if title_note:
        notes.append(title_note)
    notes.extend(row.hints)
    note = " | ".join(notes)
    found_on = search.FOUND_ON.get(row.found_on, row.found_on or "")
    cells = (
        number, row.firm, row.person, title, row.address or "", said.text,
        note, "", row.phone or "", row.website or row.domain or "",
        row.postcode or "", row.city or "", firm_source(row), found_on,
        f"{found_on} (wörtlich)" if title else "—", email_source(row),
        "Firma (Index)" if row.phone else "—",
        "", "", "", "", "", "", row.country or "")
    return cells, note


def moved_line(number, row) -> tuple:
    title, _ = position(row)
    hints = list(row.hints)
    if row.sheet != "catch_all" and row.email_status == "catch_all":
        hints.insert(0, "Catch-all-Domain: Adresse nicht bestätigt")
    return (number, row.firm, row.person, title, row.address or "",
            row.reason, " | ".join(hints), row.website or row.domain or "",
            row.postcode or "", row.city or "")


# --------------------------------------------------------------- write

def _info(export, result) -> list:
    counts = result.counts
    lines = [("Suche", export["name"]),
             ("Profil", PREFIX[export["profile"]]),
             ("Erstellt am",
              export["created_at"].astimezone().strftime("%d.%m.%Y %H:%M")),
             ("Erstellt von", export["created_by"] or ""),
             ("Datei", export["file_name"]),
             ("Region", result.region.description if result.region
              else "ganz Deutschland"),
             ("Filter", json.dumps(export["filters"], ensure_ascii=False)),
             ("", ""),
             ("Versandfertig", counts.get("sheet_send", 0))]
    for key in MOVED_SHEETS:
        lines.append((SHEETS[key], counts.get(f"sheet_{key}", 0)))
    lines += [
        ("Entfernt: Sperrliste", counts.get("dropped_blocklist", 0)),
        ("Entfernt: abgemeldet", counts.get("dropped_unsubscribed", 0)),
        ("Entfernt: unzustellbar", counts.get("dropped_bounced", 0)),
        ("", ""),
        ("Firmen bereit (Profil)", counts.get("firms_ready", 0)),
        ("Firmen in der Region", counts.get("firms_in_region", 0)
         if result.region else counts.get("firms", 0)),
        ("Firmen nur über Impressum-PLZ",
         counts.get("firms_only_by_impressum", 0)),
        ("Firmen nach Filtern", counts.get("firms", 0)),
        ("Firmen ohne bereite Adresse", counts.get("firms_waiting", 0)),
        ("Köpfe ohne vollständigen Namen",
         counts.get("heads_without_full_name", 0)),
        ("", "")]
    origins = {}
    for row in result.rows:
        if row.sheet == "send":
            key = search.EMAIL_ORIGIN.get(row.email_origin, row.email_origin)
            origins[key] = origins.get(key, 0) + 1
    for key in sorted(origins):
        lines.append((f"E-Mail-Herkunft: {key}", origins[key]))
    looked = sum(1 for row in result.rows if row.sheet == "send"
                 and anrede(row).check)
    lines.append(("Anrede neutral oder zu prüfen", looked))
    fresh = result.freshness or {}
    lines += [
        ("", ""),
        ("Sperrliste gelesen", fresh.get("blocklist_read_at", "")),
        ("Sperrliste: Einträge", fresh.get("blocklist_entries", 0)),
        ("Alte FERTIG-Listen geprüft", fresh.get("old_lists", 0)),
        ("Adressen alter Kampagnen", fresh.get("old_campaign_addresses", 0)),
        ("Instantly zuletzt gelesen",
         fresh.get("instantly_read_at") or "nie")]
    for warning in warnings(result):
        lines.append(("WARNUNG", warning))
    lines += [("", ""),
              ("Hinweis", "Diese Liste wurde nicht versendet. Keine Kampagne "
                          "startet ohne Dafinas ausdrückliches Wort.")]
    return lines


def warnings(result, now=None, english=False) -> list:
    """What the list must say before anyone uses it (V7.6): in German in
    the file, in English on the page (V2)."""
    found = []
    read = (result.freshness or {}).get("instantly_read_at")
    now = now or datetime.now(timezone.utc)
    if not read:
        found.append(
            "The history of Instantly was never read: who was written to "
            "is known only from the old campaigns." if english else
            "Die Instantly-Historie wurde noch nie gelesen: wer schon "
            "angeschrieben wurde, ist nur aus den alten Kampagnen bekannt.")
    elif datetime.fromisoformat(read) < now - timedelta(days=HISTORY_DAYS):
        found.append(
            f"The history of Instantly is older than {HISTORY_DAYS} days "
            f"({read[:10]})." if english else
            f"Die Instantly-Historie ist älter als {HISTORY_DAYS} Tage "
            f"({read[:10]}).")
    return found


def _header(sheet, widths):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFFFF", size=10)
        cell.fill = PatternFill("solid", fgColor=KOPF_FUELL)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width


def _as_text(sheet) -> None:
    """What came from the web stays text: a name that starts with "=" is
    no formula."""
    for line in sheet.iter_rows():
        for cell in line:
            if cell.data_type == "f":
                cell.data_type = "s"


def write_xlsx(path, result, export) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill
    book = Workbook()
    sheet = book.active
    sheet.title = SHEETS["send"]
    sheet.append(KOPF)
    control = []
    for number, row in enumerate(
            (row for row in result.rows if row.sheet == "send"), 1):
        cells, note = send_line(number, row)
        sheet.append(list(cells))
        if note:
            control.append((row.firm, row.person, note))
    _header(sheet, WIDTHS)
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for line in range(2, sheet.max_row + 1):
        cell = sheet.cell(line, 4)
        cell.fill = PatternFill("solid",
                                fgColor=GRUEN if cell.value else GELB)

    checks = book.create_sheet(SHEETS["control"])
    checks.append(CONTROL)
    for line in control:
        checks.append(list(line))
    _header(checks, [36, 26, 90])

    for key in MOVED_SHEETS:
        moved = [row for row in result.rows if row.sheet == key]
        if not moved:
            continue
        part = book.create_sheet(SHEETS[key])
        if key in FULL_SHEETS:
            part.append(KOPF)
            for number, row in enumerate(moved, 1):
                part.append(list(send_line(number, row)[0]))
            _header(part, WIDTHS)
        else:
            part.append(MOVED)
            for number, row in enumerate(moved, 1):
                part.append(list(moved_line(number, row)))
            _header(part, MOVED_WIDTHS)
        part.freeze_panes = "A2"

    info = book.create_sheet(SHEETS["info"])
    for line in _info(export, result):
        info.append(list(line))
    for part in book.worksheets:
        _as_text(part)
    info.column_dimensions["A"].width = 34
    info.column_dimensions["B"].width = 90
    book.save(path)


def write_csv(path, result) -> None:
    """The sheet "Versandfertig" alone: UTF-8, commas."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(KOPF)
        for number, row in enumerate(
                (row for row in result.rows if row.sheet == "send"), 1):
            writer.writerow(send_line(number, row)[0])


# ------------------------------------------------------------ register

_EXPORT = """
INSERT INTO export (search_id, name, profile, filters, created_by, file_name,
                    format, counts, freshness)
VALUES (:search, :name, :profile, CAST(:filters AS jsonb), :by, :file,
        :format, CAST(:counts AS jsonb), CAST(:freshness AS jsonb))
RETURNING id, created_at
"""

_ROW = """
INSERT INTO export_row (export_id, sheet, firma_uid, person_id, email_id,
                        address, reason)
VALUES (:export, :sheet, :uid, :person, :email, :address, :reason)
"""


def register(connection, result, export) -> int:
    found = connection.execute(text(_EXPORT), {
        "search": export["search_id"], "name": export["name"],
        "profile": export["profile"],
        "filters": json.dumps(export["filters"], ensure_ascii=False),
        "by": export["created_by"], "file": export["file_name"],
        "format": export["format"],
        "counts": json.dumps(dict(result.counts)),
        "freshness": json.dumps(result.freshness or {})}).one()
    rows = [{"export": found.id, "sheet": row.sheet, "uid": row.firma_uid,
             "person": row.person_id, "email": row.email_id,
             "address": row.address, "reason": row.reason or None}
            for row in result.rows]
    if rows:
        connection.execute(text(_ROW), rows)
    export["id"], export["created_at"] = found.id, found.created_at
    return found.id


def export(connection, filters, context, *, name, profile, folder,
           fmt="xlsx", search_id=None, created_by=None, zone_codes=None,
           when=None) -> dict:
    """Runs the search with its exclusions and writes it as one list of
    one profile; written down in the same transaction. The caller commits;
    write() does it all."""
    if profile not in PREFIX:
        raise ExportRefused(f"unknown profile: {profile!r}")
    if tuple(filters.profiles) != (profile,):
        raise ExportRefused(
            "a list is of one profile: choose only that profile in the "
            "search")
    if fmt not in FORMATS:
        raise ExportRefused(f"unknown format: {fmt!r}")
    if not str(name or "").strip():
        raise ExportRefused("a list needs a name")
    result = search.run(connection, filters, context, profile=profile,
                        search_id=search_id, zone_codes=zone_codes)
    when = when or datetime.now()
    folder = Path(folder)
    path = folder / file_name(name, profile, when, fmt)
    if path.exists():
        raise ExportRefused(f"{path.name} exists already; nothing was "
                            f"written over it")
    record = {"search_id": search_id, "name": str(name).strip(),
              "profile": profile, "filters": filters.to_json(),
              "created_by": created_by, "file_name": path.name,
              "format": fmt}
    register(connection, result, record)
    folder.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        if fmt == "xlsx":
            write_xlsx(part, result, record)
        else:
            write_csv(part, result)
        part.replace(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return {"id": record["id"], "path": path, "file_name": path.name,
            "counts": dict(result.counts), "warnings": warnings(result),
            "result": result}


def write(engine, filters, context, **asked) -> dict:
    """export() in its own transaction: when the base does not take the
    record, the file goes too - no list without its record."""
    made = None
    try:
        with engine.begin() as connection:
            made = export(connection, filters, context, **asked)
    except BaseException:
        if made is not None:
            Path(made["path"]).unlink(missing_ok=True)
        raise
    return made


def path_of(daten_dir, file_name) -> Path:
    """The file of a registered export, only inside the exports folder."""
    folder = (Path(daten_dir) / FOLDER).resolve()
    path = (folder / str(file_name)).resolve()
    if path.parent != folder or not path.is_file():
        raise ExportRefused("no such list")
    return path


def context_for(daten_dir, **readers):
    """The outside of the exclusions, read now (lead_engine/exclusions.py)."""
    return exclusions.load_context(daten_dir, **readers)
