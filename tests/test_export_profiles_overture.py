"""The zone export per profile, with Overture (C4, 10.12.2026).

werkzeuge/zona32-export.py writes the zone's Excel. Until 10.12.2026 it took
every "zona<N>-*" folder, so one zone's IT Excel showed the consultants'
judgements, and --zielgruppe was ignored. Now:

  - each profile reads only its own folders, and its file carries the
    profile in the name (zona<N>-ub-<city>-hapi1-...);
  - of the Overture folders only the newest JUDGED one is read - the one
    the Dropcontact step and the final list take. A folder whose filter has
    not run would show known firms as "not_checked". Overture adds firms; a
    firm the other folders know keeps their judgement;
  - the zones written by hand (32-34) get their Overture folder too;
  - a last column "Found By" says which sources found the firm in the zone,
    and a sheet "Sources" holds the source report of pipeline/zone_sources,
    with the final contacts.

The tool runs from a copy in tmp_path, so it reads and writes only there;
the database rebuild is replaced by a fake. Invented zone 977.
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import openpyxl
import pytest

from pipeline import zonen

PROJECT = Path(__file__).resolve().parent.parent
ZONE = "977"
UB = "unternehmensberater"


def put(root, name, firms):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "firmen.json").write_text(json.dumps(firms), encoding="utf-8")


def firm(domain, source, fits=None):
    record = {"name": domain.split(".")[0].upper(), "domain": domain,
              "website": f"https://{domain}/", "plz": "97700",
              "quelle": source, "quellen": [source]}
    if fits is not None:
        record.update(profil_passt=fits, profil_grund=f"{source} says {fits}")
    return record


def row(domain, **more):
    base = {"domain": domain, "name": domain.split(".")[0].upper(),
            "website": f"https://{domain}/", "plz": "97700", "ort": "Testburg",
            "strasse": "", "land": "DE", "telefon": "", "email_allgemein": "",
            "offers_automation_services": "no", "automation_check_reason": "",
            "campaign_eligible": 0, "ineligibility_reason": "", "sektor": "",
            "keywords": "", "completeness": 50, "automation_checked_at": ""}
    base.update(more)
    return base


class FakeDB:
    """What pipeline.firmen_lesen gives the export, without a database."""
    def __init__(self, firms):
        self.firms = firms

    def alle(self, _name):
        return self.firms

    def quellen(self, _firm):
        return [{"provider": "maps", "herkunft": "sammlung:x",
                 "collected_at": "2026-10-01T00:00:00"}]

    def personen(self, _firm):
        return []

    def schliessen(self):
        pass


DB_FIRMS = [row(d) for d in ("a.de", "b.de", "k.de", "e.de", "n.de",
                             "u1.de", "z.de")]


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "laeufe" / "leadquellen"
    put(root, "zona977-stadt-2026-10-01", [
        firm("a.de", "maps", True), firm("b.de", "maps", True),
        firm("k.de", "maps", False)])
    put(root, "zona977-overpass-2026-10-01", [firm("b.de", "overpass", True)])
    # Judged Overture folder: copies for known firms, e.de is its own. Its
    # k.de says True - the Maps folder said False, and that stays.
    put(root, "zona977-overture-2026-12-01", [
        firm("b.de", "overture", True), firm("k.de", "overture", True),
        firm("e.de", "overture", True)])
    # A newer Overture folder whose filter has not run yet.
    put(root, "zona977-overture-2026-12-10", [firm("e.de", "overture"),
                                              firm("n.de", "overture")])
    put(root, "zona977-ub-2026-10-01", [firm("u1.de", "maps", True)])
    (root / "plz-977.txt").write_text("97700\n97701\n", encoding="utf-8")
    entry = {"stadt": "Testburg", "plz": "plz-977.txt",
             "kreise": [{"ort": "Testburg", "mitte": (50.0, 10.0),
                         "radius": 5}]}
    for table in zonen.ZONEN_JE_ZIELGRUPPE.values():
        monkeypatch.setitem(table, ZONE, dict(entry))
    monkeypatch.setattr(zonen, "PLZ_ORDNER", root)
    monkeypatch.setattr("pipeline.master_db.bauen", lambda _p: {"fake": True})
    monkeypatch.setattr("pipeline.firmen_lesen.oeffnen",
                        lambda _p: FakeDB(DB_FIRMS))
    monkeypatch.setattr(sys, "path", list(sys.path))
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Versandfertig"
    sheet.append(["Nr", "Firma", "Person", "E-Mail", "Webseite"])
    sheet.append([1, "B", "Bea Berg", "bea@b.de", "https://www.b.de"])
    book.save(tmp_path / "IT-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx")
    return tmp_path


def load(project, monkeypatch, *args):
    copy = project / "werkzeuge" / "zona32-export.py"
    copy.parent.mkdir(exist_ok=True)
    shutil.copy(PROJECT / "werkzeuge" / "zona32-export.py", copy)
    spec = importlib.util.spec_from_file_location("export_copy", copy)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "argv", ["zona32-export.py", *args])
    spec.loader.exec_module(module)
    return module


def sheet_rows(path, title):
    book = openpyxl.load_workbook(path, read_only=True)
    rows = [list(r) for r in book[title].iter_rows(values_only=True)]
    book.close()
    return rows


def by_domain(path):
    rows = sheet_rows(path, f"Zona {ZONE} - Hapi 1")
    head = rows[0]
    website = head.index("Website")
    return head, {r[website].split("//")[1].strip("/"): dict(zip(head, r))
                  for r in rows[1:]}


# ------------------------------------------------------------- the folders

def test_it_reads_its_folders_and_the_newest_judged_overture(project,
                                                             monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=it")
    assert [p.name for p in tool.LAEUFE] == [
        "zona977-overpass-2026-10-01", "zona977-stadt-2026-10-01",
        "zona977-overture-2026-12-01"]
    assert tool.NAME == "zona977-testburg"
    assert any("not judged" in note for note in tool.OVERTURE_NOTES)


def test_consultants_read_theirs_under_their_own_name(project, monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", f"--zielgruppe={UB}")
    assert [p.name for p in tool.LAEUFE] == ["zona977-ub-2026-10-01"]
    assert tool.NAME == "zona977-ub-testburg"


def test_zone_written_by_hand_gets_its_overture_folder(project, monkeypatch):
    put(project / "laeufe" / "leadquellen", "zona32-overture-2026-12-10",
        [firm("q.de", "overture", True)])
    tool = load(project, monkeypatch, "--zone=32")
    assert [p.name for p in tool.LAEUFE] == [
        "zona32-herford-2026-08-21", "zona32-overpass-2026-08-21",
        "zona32-overture-2026-12-10"]
    assert tool.NAME == "zona32-herford"


def test_zone_written_by_hand_is_for_it_only(project, monkeypatch):
    # The table of zones 32-34 lists IT folders; the consultants of zone 32
    # read their own (the zone itself is the real one, the folders are not).
    put(project / "laeufe" / "leadquellen", "zona32-ub-2026-10-21",
        [firm("q.de", "maps", True)])
    tool = load(project, monkeypatch, "--zone=32", f"--zielgruppe={UB}")
    assert [p.name for p in tool.LAEUFE] == ["zona32-ub-2026-10-21"]
    assert tool.NAME.startswith("zona32-ub-")


def test_unknown_profile_stops(project, monkeypatch):
    with pytest.raises(SystemExit):
        load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=marketing")


# -------------------------------------------------------------- the Excel

def test_found_by_is_the_last_column(project, monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=it")
    path, *_ = tool.bauen(True)
    head, rows = by_domain(path)
    assert head[-1] == "Found By"
    assert head[:-1] == tool.KOPF[:-1] and len(head) == len(tool.KOPF)
    assert rows["b.de"]["Found By"] == "maps+overpass+overture"
    assert rows["a.de"]["Found By"] == "maps"
    # Found only by the Overture folder whose filter has not run: the
    # export says who found it, and that it is not judged.
    assert rows["n.de"]["Found By"] == "overture"
    assert rows["n.de"]["IT Profile"] == "not_checked"
    # In the zone by postal code only, found by no folder of this profile.
    assert rows["z.de"]["Found By"] == "—"
    assert rows["u1.de"]["Found By"] == "—"


def test_overture_does_not_change_a_known_firms_judgement(project,
                                                          monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=it")
    path, *_ = tool.bauen(True)
    _, rows = by_domain(path)
    assert rows["k.de"]["IT Profile"] == "no"
    assert rows["k.de"]["IT Profile Reason"] == "maps says False"
    assert rows["e.de"]["IT Profile"] == "yes"     # Overture's own firm


def test_consultant_file_and_judgements(project, monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", f"--zielgruppe={UB}")
    path, *_ = tool.bauen(True)
    assert path.name.startswith("zona977-ub-testburg-hapi1-")
    _, rows = by_domain(path)
    assert rows["u1.de"]["IT Profile"] == "yes"
    assert rows["u1.de"]["Found By"] == "maps"
    assert rows["b.de"]["IT Profile"] == "not_checked"   # an IT firm


def test_sources_sheet(project, monkeypatch):
    tool = load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=it")
    path, *_ = tool.bauen(True)
    rows = sheet_rows(path, "Sources")
    cells = [[c for c in r if c not in (None, "")] for r in rows]
    # a, b, k, e, n
    assert cells[0][0].startswith("Zone 977 (IT-Dienstleister): 5 companies")
    head = rows[cells.index(["Source", "Found", "Only this source",
                             "Only this source, new", "Also found by maps",
                             "Also found by overpass",
                             "Also found by overture",
                             "Found by 2+ other sources"])]
    assert head[0] == "Source"
    # found b, k, e, n - alone e, n (both new) - with Maps b, k - with
    # OSM b - with two or more others b.
    assert ["overture", 4, 2, 2, 2, 1, 1] in cells
    assert ["Source combination", "Companies", "Final contacts"] in cells
    assert ["maps+overpass+overture", 1, 1] in cells
    assert ["overture", 2, 0] in cells
    assert ["Total", 5, 1] in cells
    assert ["B", "Bea Berg", "bea@b.de", "maps+overpass+overture"] in cells


# ------------------------------------------ the campaign column per profile
#
# 16.12.2026: the database's campaign column is the IT campaign's - only IT
# folders judge it. The Excel of another profile takes that profile's own
# judgement for the same gate.

class FakeDBWithPeople(FakeDB):
    """As FakeDB, with one checked decision-maker for every firm."""
    def personen(self, firm):
        return [{"name": "Anna Alt", "rolle": "Inhaberin",
                 "email": f"anna@{firm['domain']}", "telefon": "",
                 "quelle": "dropcontact", "status": "mail_geprueft"}]


def test_a_consultant_export_judges_the_campaign_by_its_own_profile(
        project, monkeypatch):
    put(project / "laeufe" / "leadquellen", "zona977-ub-overpass-2026-10-02",
        [firm("k.de", "overpass", False)])
    firms = [row("u1.de", ineligibility_reason="it_profile_not_checked"),
             row("k.de", ineligibility_reason="it_profile_no"),
             row("b.de", campaign_eligible=1)]
    monkeypatch.setattr("pipeline.firmen_lesen.oeffnen",
                        lambda _p: FakeDBWithPeople(firms))
    tool = load(project, monkeypatch, f"--zone={ZONE}", f"--zielgruppe={UB}")
    path, *_ = tool.bauen(True)
    _, rows = by_domain(path)

    assert rows["u1.de"]["Campaign Eligibility"] == "yes"
    assert rows["u1.de"]["Ineligibility Reason"] in ("", None)
    assert rows["k.de"]["Campaign Eligibility"] == "no"
    assert rows["k.de"]["Ineligibility Reason"] == f"{UB}_profile_no"
    # Ready for the IT campaign, but never judged as a consultant.
    assert rows["b.de"]["Campaign Eligibility"] == "no"
    assert rows["b.de"]["Ineligibility Reason"] == f"{UB}_profile_not_checked"


def test_the_it_export_keeps_the_database_campaign_column(project,
                                                          monkeypatch):
    firms = [row("b.de", campaign_eligible=1),
             row("u1.de", ineligibility_reason="it_profile_not_checked")]
    monkeypatch.setattr("pipeline.firmen_lesen.oeffnen",
                        lambda _p: FakeDBWithPeople(firms))
    tool = load(project, monkeypatch, f"--zone={ZONE}", "--zielgruppe=it")
    path, *_ = tool.bauen(True)
    _, rows = by_domain(path)

    assert rows["b.de"]["Campaign Eligibility"] == "yes"
    assert rows["u1.de"]["Campaign Eligibility"] == "no"
    assert rows["u1.de"]["Ineligibility Reason"] == "it_profile_not_checked"
