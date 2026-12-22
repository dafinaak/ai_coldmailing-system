"""Phase 7: a search written as a list (lead_engine/export.py; 21.12.2026).

What it promises: the sheet "Versandfertig" has the 24 columns and the look
of the old lists, so whatever reads those reads this; only fresh, valid,
personal addresses on it, each once; every moved row on a sheet of its
own; the file in its own folder, never over another; every export written
down, so the next list knows who is on this one; a list of one profile.
Every firm, person and address here is invented; the domains end in
".example".
"""
import ast
import csv
import json
from pathlib import Path
from types import SimpleNamespace

from openpyxl import load_workbook
import pytest

from lead_engine import exclusions, export, search
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, engine, firm, head, one, ready, sent, sql)
from tests.test_lead_engine_search import a_firm, source

PROJECT = Path(__file__).resolve().parents[1]
OLD_LIST = PROJECT / "werkzeuge" / "zona32-itliste-final.py"


def old_constants() -> dict:
    """The constants of the old list's script, read without running it."""
    found = {}
    for node in ast.walk(ast.parse(OLD_LIST.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in (
                        "KOPF", "KOPF_FUELL", "GELB", "GRUEN", "breiten"):
                    found[target.id] = ast.literal_eval(node.value)
    return found


def make(engine, folder, name="Zona 30 Test", profile="it", fmt="xlsx",
         context=None, search_id=None, **raw):
    raw.setdefault("profiles", [profile])
    raw.setdefault("region", {"mode": "codes", "codes": "30159"})
    filters = search.parse_filters(raw)
    return export.write(engine, filters, context or exclusions.Context([]),
                        name=name, profile=profile, folder=folder, fmt=fmt,
                        search_id=search_id, created_by="test")


def rows_of(sheet) -> list:
    return [list(row) for row in sheet.iter_rows(values_only=True)]


# ----------------------------------------------------- the old columns

def test_the_columns_and_the_look_are_the_old_lists():
    old = old_constants()
    assert export.KOPF == old["KOPF"]
    assert len(export.KOPF) == 24
    assert export.WIDTHS == old["breiten"]
    assert (export.KOPF_FUELL, export.GELB, export.GRUEN) == (
        old["KOPF_FUELL"], old["GELB"], old["GRUEN"])


@pytest.mark.parametrize("name, slug", [
    ("Zona 30 – Hannover/Süd", "Zona-30-Hannover-Sued"),
    ("  ", "Suche"),
    ("Größe: 100%", "Groesse-100"),
])
def test_the_file_name_is_plain(name, slug):
    assert export.slug(name) == slug


def test_the_file_name_is_never_a_fertig_list():
    from datetime import datetime
    name = export.file_name("Zona30", "unternehmensberater",
                            datetime(2026, 12, 21, 9, 5), "xlsx")
    assert name == "Beratung-Liste-Emails-Zona30-LE-20261221-0905.xlsx"
    assert "FERTIG" not in name


# -------------------------------------------------------------- Anrede

@pytest.mark.parametrize("first, last, salutation, civility, expected", [
    ("Max", "Muster", None, None, ("Herr Muster", "Vorname männlich", False)),
    # Phase 8, V8: no more "Herr" for a woman whose name the old list of 16
    # did not know.
    ("Anna", "Muster", None, None, ("Frau Muster", "Vorname weiblich",
                                    False)),
    ("Anna", "Muster", None, "Mrs", ("Frau Muster", "Frau laut Dropcontact",
                                     False)),
    ("Anna", "Muster", "Frau", "Mr", ("Frau Muster", "Frau laut Impressum",
                                      False)),
    ("Max", "Muster", None, "Mr", ("Herr Muster", "Herr laut Dropcontact",
                                   False)),
    ("Kay", "Lang", None, None, ("Kay Lang",
                                 "Vorname nicht eindeutig - neutral", True)),
    ("Xaver", "Muster", None, None, ("Xaver Muster",
                                     "Vorname unbekannt - neutral", True)),
])
def test_the_anrede_goes_by_what_was_said_and_is_neutral_when_unsure(
        first, last, salutation, civility, expected):
    row = SimpleNamespace(first_name=first, last_name=last,
                          salutation=salutation, civility=civility)
    assert tuple(export.anrede(row)) == expected


def test_the_search_brings_what_dropcontact_said(engine):
    uid = a_firm(engine, "Civility Muster", first="Anna",
                 checked_by="dropcontact")
    email = one(engine, "SELECT id FROM email WHERE firma_uid = :uid",
                uid=uid)
    for days, said in ((30, "Mr"), (3, "Mrs")):
        sql(engine, "INSERT INTO email_check (email_id, mail_domain, "
                    "checker, outcome, checked_at, raw) VALUES (:email, "
                    "'civility-muster.example', 'dropcontact', 'valid', "
                    "now() - make_interval(days => :days), "
                    "CAST(:raw AS jsonb))",
            email=email, days=days, raw=json.dumps({"civility": said}))
    filters = search.parse_filters({"profiles": ["it"]})
    with engine.begin() as connection:
        [row] = search.find(connection, filters).rows
    assert row.civility == "Mrs"
    assert export.anrede(row)[:2] == ("Frau Muster", "Frau laut Dropcontact")


# ------------------------------------------------------------ the file

@pytest.fixture
def five(engine):
    """Five invented firms: one for each sheet a row can end on."""
    names = {}
    names["send"] = a_firm(engine, "Gut Muster", first="Nina",
                           last="Muster")
    sql(engine, "UPDATE company SET phone = '+49 511 000000', city = "
                "'Hannover', legal_form = 'GmbH' WHERE firma_uid = :uid",
        uid=names["send"])
    names["kay"] = a_firm(engine, "Kay Muster", first="Kay", last="Lang",
                          role="vertreten durch", group="representative")
    names["catch_all"] = a_firm(engine, "Offen Muster", first="Cora",
                                status="catch_all")
    names["contacted"] = a_firm(engine, "Gesendet Muster", first="Dora")
    sent(engine, "dora@gesendet-muster.example")
    names["impressum"] = a_firm(engine, "Impressum Muster", first="Emil")
    source(engine, names["impressum"], "impressum", "30159")
    for uid in names.values():
        if uid != names["impressum"]:
            source(engine, uid, "osm", "30159")
    return names


def test_the_list_has_the_sheets_the_columns_and_the_look(engine, five,
                                                         tmp_path):
    made = make(engine, tmp_path, catch_all=True)
    path = made["path"]
    assert path.parent == tmp_path and path.name.startswith(
        "IT-Liste-Emails-Zona-30-Test-LE-")
    assert not list(tmp_path.glob("*.part"))
    book = load_workbook(path)
    assert book.sheetnames == ["Versandfertig", "Zur Kontrolle",
                               "Nur Impressum-PLZ",
                               "Catch-all, nicht bestätigt",
                               "Schon angeschrieben", "Info"]
    sheet = book["Versandfertig"]
    lines = rows_of(sheet)
    assert lines[0] == export.KOPF
    by_person = {line[2]: dict(zip(export.KOPF, line)) for line in lines[1:]}
    assert sorted(by_person) == ["Kay Lang", "Nina Muster"]
    nina = by_person["Nina Muster"]
    assert nina["E-Mail"] == "nina@gut-muster.example"
    assert nina["Anrede"] == "Frau Muster"
    assert nina["Position"] == "Geschäftsführer"
    assert nina["PLZ"] == "30159" and nina["Ort"] == "Hannover"
    assert nina["Telefon (Firma)"] == "+49 511 000000"
    assert nina["Quelle - Firma"] == "OpenStreetMap"
    assert nina["Quelle - E-Mail"].startswith("Webseite (geprüft: Reacher, ")
    assert nina["Land"] == "DE"
    assert not nina["Adresse (Handelsregister)"]
    kay = by_person["Kay Lang"]
    assert kay["Anrede"] == "Kay Lang"
    assert not kay["Position"]
    assert "rechtliche Formel" in kay["Hinweis"]
    # The look of the old lists.
    assert sheet.freeze_panes == "A2"
    assert sheet["A1"].fill.fgColor.rgb == export.KOPF_FUELL
    colours = {sheet.cell(line, 3).value: sheet.cell(line, 4).fill.fgColor.rgb
               for line in range(2, sheet.max_row + 1)}
    assert colours == {"Nina Muster": export.GRUEN, "Kay Lang": export.GELB}

    control = rows_of(book["Zur Kontrolle"])
    assert control[0] == export.CONTROL
    # A sure Anrede needs no look; a neutral one does (phase 8, V8).
    assert {line[1] for line in control[1:]} == {"Kay Lang"}
    assert rows_of(book["Catch-all, nicht bestätigt"])[1][2] == "Cora Muster"
    assert rows_of(book["Schon angeschrieben"])[1][2] == "Dora Muster"
    # The 24 columns, so a person can copy the row to "Versandfertig"
    # (phase 8, V2).
    impressum = rows_of(book["Nur Impressum-PLZ"])
    assert impressum[0] == export.KOPF
    emil = dict(zip(export.KOPF, impressum[1]))
    assert emil["Hinweis"].startswith("PLZ 30159 nur aus dem Impressum")
    assert emil["Anrede"] == "Herr Muster" and emil["E-Mail"]
    info = dict(rows_of(book["Info"]))
    assert info["Versandfertig"] == 2
    assert info["Instantly zuletzt gelesen"] == "nie"
    assert info["WARNUNG"].startswith("Die Instantly-Historie wurde noch nie")
    assert made["warnings"] and made["counts"]["sheet_send"] == 2


def test_each_address_once_and_no_catch_all_on_the_sheet_to_send(
        engine, five, tmp_path):
    made = make(engine, tmp_path, catch_all=True, role_mode="all")
    sheet = load_workbook(made["path"])["Versandfertig"]
    addresses = [line[4] for line in rows_of(sheet)[1:]]
    assert len(addresses) == len(set(addresses)) == 2
    status = dict(sql(engine, "SELECT address, status FROM email"))
    assert {status[address] for address in addresses} == {"valid"}


def test_what_came_from_the_web_stays_text(engine, five, tmp_path):
    sql(engine, "UPDATE company SET trading_name = '=HYPERLINK(\"x\")' "
                "WHERE firma_uid = :uid", uid=five["send"])
    made = make(engine, tmp_path, name="=1+1")
    book = load_workbook(made["path"])
    sheet = book["Versandfertig"]
    names = {sheet.cell(line, 2).value: sheet.cell(line, 2).data_type
             for line in range(2, sheet.max_row + 1)}
    assert names['=HYPERLINK("x")'] == "s"
    assert (book["Info"]["B1"].value, book["Info"]["B1"].data_type) == (
        "=1+1", "s")


def test_the_export_is_written_down_and_known_to_the_next(engine, five,
                                                         tmp_path):
    made = make(engine, tmp_path, catch_all=True)
    registered = sql(engine, "SELECT name, profile, file_name, format, "
                             "created_by FROM export")
    assert registered == [("Zona 30 Test", "it", made["file_name"], "xlsx",
                           "test")]
    sheets = dict(sql(engine, "SELECT sheet, count(*) FROM export_row "
                              "GROUP BY sheet"))
    assert sheets == {"send": 2, "catch_all": 1, "contacted": 1,
                      "impressum_only": 1}
    # The next list, of another search: the people of this one are listed.
    again = make(engine, tmp_path, name="Zona 30 Nochmal")
    assert again["counts"].get("sheet_send", 0) == 0
    assert again["counts"]["sheet_listed"] == 2


def test_a_saved_search_written_again_keeps_its_people(engine, five,
                                                       tmp_path):
    saved = one(engine, "INSERT INTO search (name, filters) VALUES "
                        "('Zona 30', '{}') RETURNING id")
    first = make(engine, tmp_path, search_id=saved)
    second = make(engine, tmp_path, name="Zona 30 b", search_id=saved)
    assert first["counts"]["sheet_send"] == second["counts"]["sheet_send"]
    lines = rows_of(load_workbook(second["path"])["Versandfertig"])
    assert all("derselben Suche" in (line[6] or "") for line in lines[1:])


def test_the_csv_is_the_sheet_versandfertig(engine, five, tmp_path):
    made = make(engine, tmp_path, fmt="csv")
    assert made["path"].suffix == ".csv"
    with open(made["path"], encoding="utf-8", newline="") as handle:
        lines = list(csv.reader(handle))
    assert lines[0] == export.KOPF
    assert sorted(line[4] for line in lines[1:]) == [
        "kay@kay-muster.example", "nina@gut-muster.example"]
    assert lines[1][0] == "1"


def test_the_old_chain_reads_the_list(engine, five, tmp_path):
    from pipeline import liste_als_json
    made = make(engine, tmp_path)
    quelle = tmp_path / "quelle.json"
    quelle.write_text(json.dumps([
        {"name": "Gut Muster", "website": "gut-muster.example"},
        {"name": "Kay Muster", "website": "kay-muster.example"}]),
        encoding="utf-8")
    ziel = tmp_path / "ziel.json"
    liste_als_json.main(made["path"], quelle, ziel)
    read = {record["name"]: record["anrede"]
            for record in json.loads(ziel.read_text(encoding="utf-8"))}
    assert read == {"Gut Muster": "Frau Muster", "Kay Muster": "Kay Lang"}


# ---------------------------------------------------------- refusals

def test_a_list_is_of_one_profile(engine, tmp_path):
    with pytest.raises(export.ExportRefused, match="one profile"):
        make(engine, tmp_path, profiles=["it", "prozess"])
    with pytest.raises(export.ExportRefused, match="one profile"):
        make(engine, tmp_path, profile="it", profiles=["prozess"])
    with pytest.raises(export.ExportRefused, match="format"):
        make(engine, tmp_path, fmt="pdf")
    with pytest.raises(export.ExportRefused, match="name"):
        make(engine, tmp_path, name=" ")
    assert sql(engine, "SELECT * FROM export") == []


def test_nothing_is_written_over_and_nothing_half(engine, five, tmp_path,
                                                 monkeypatch):
    from datetime import datetime
    when = datetime(2026, 12, 21, 10, 0)
    filters = search.parse_filters({"profiles": ["it"]})
    asked = dict(name="Zona 30", profile="it", folder=tmp_path, when=when)
    made = export.write(engine, filters, exclusions.Context([]), **asked)
    with pytest.raises(export.ExportRefused, match="exists already"):
        export.write(engine, filters, exclusions.Context([]), **asked)

    def broken(path, result, record):
        Path(path).write_bytes(b"half")
        raise OSError("the disk is full")
    monkeypatch.setattr(export, "write_xlsx", broken)
    with pytest.raises(OSError):
        export.write(engine, filters, exclusions.Context([]),
                     **{**asked, "name": "Zona 30 b"})
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        made["file_name"]]
    assert [name for name, in sql(engine, "SELECT name FROM export")] == [
        "Zona 30"]


def test_a_download_stays_inside_the_exports_folder(tmp_path):
    folder = tmp_path / export.FOLDER
    folder.mkdir(parents=True)
    (folder / "IT-Liste-Emails-X-LE-20261221-1000.xlsx").write_bytes(b"x")
    (tmp_path / "secret.txt").write_text("no")
    assert export.path_of(tmp_path, "IT-Liste-Emails-X-LE-20261221-1000.xlsx"
                          ).name.endswith(".xlsx")
    for wrong in ("../../../secret.txt", "missing.xlsx", ""):
        with pytest.raises(export.ExportRefused):
            export.path_of(tmp_path, wrong)
