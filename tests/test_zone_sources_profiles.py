"""The source report per profile, with Overture (C4, 10.12.2026).

Dafina's questions, for every zone and every profile:

  - how many firms Overture brought, and how many only Overture found;
  - how many it shares with Maps, with OSM, with more than one source;
  - from which source, or combination of sources, each final contact comes.

The report knows no source by name: Overture is one more tag next to
"maps" and "overpass", so every zone and every future source is counted the
same way. Each profile counts only its own folders - until 10.12.2026 the
report took every "zona<N>-*" folder, so zone 30's IT numbers held the
consultants' firms too.

Invented zone 977 with three sources (Maps, OSM, Overture) and two profiles;
every expected number can be checked by eye. Nothing outside tmp_path is
read.
"""
import importlib.util
import json
import sys
from pathlib import Path

import openpyxl
import pytest

from pipeline import zonen
from pipeline.zone_sources import (final_contacts, firm_sources,
                                   format_final_contacts, format_report,
                                   zone_enrichment_report, zone_source_report)

PROJECT = Path(__file__).resolve().parent.parent
ZONE = "977"
UB = "unternehmensberater"


def firm(name, domain, source, plz_confirmed=True, **more):
    record = {"name": name, "domain": domain, "plz": "97700",
              "website": f"https://www.{domain}/" if domain else "",
              "quelle": source, "quellen": [source],
              "plz_bestaetigt": plz_confirmed}
    record.update(more)
    return record


def folder(root, name, firms):
    path = root / name
    path.mkdir(parents=True)
    (path / "firmen.json").write_text(json.dumps(firms), encoding="utf-8")


@pytest.fixture
def leadquellen(tmp_path):
    assert not any(ZONE in table for table in
                   zonen.ZONEN_JE_ZIELGRUPPE.values()), "zone must be invented"
    root = tmp_path / "leadquellen"
    # Before the zones: counts as known for every profile.
    folder(root, "plr-30-31", [firm("Old", "old.de", "maps")])
    # A lower zone: its IT folder makes low.de known for IT; its UB folder
    # must not make c.de known for IT - the profiles are kept apart.
    folder(root, "zona970-alpha-2026-10-01", [firm("Low", "low.de", "maps")])
    folder(root, "zona970-ub-2026-10-01", [firm("C", "c.de", "maps"),
                                           firm("U2", "u2.de", "maps")])
    # Zone 977, IT: Maps, OSM, Overture.
    folder(root, "zona977-stadt-2026-10-01", [
        firm("A", "a.de", "maps"), firm("B", "b.de", "maps"),
        firm("C", "c.de", "maps"), firm("Low", "low.de", "maps"),
        firm("Old", "old.de", "maps")])
    folder(root, "zona977-overpass-2026-10-01", [
        firm("B", "b.de", "overpass"), firm("D", "d.de", "overpass"),
        # OSM without a postal code: not proven in the zone, left out.
        firm("X", "x.de", "overpass", plz_confirmed=False)])
    folder(root, "zona977-overture-2026-12-10", [
        firm("B", "b.de", "overture"), firm("C", "c.de", "overture"),
        firm("D", "d.de", "overture"), firm("E", "e.de", "overture"),
        firm("F", "f.de", "overture")])
    # Zone 977, consultants: Maps and Overture.
    folder(root, "zona977-ub-2026-10-01", [firm("U1", "u1.de", "maps"),
                                           firm("A", "a.de", "maps")])
    folder(root, "zona977-ub-overture-2026-12-10", [
        firm("U1", "u1.de", "overture"), firm("U2", "u2.de", "overture")])
    # Dropcontact folders hold results, not collected firms.
    (root / "zona977-dropcontact-2026-12-11").mkdir()
    return root


def write_list(path, rows, header=("Nr", "Firma", "Person", "E-Mail",
                                   "Webseite")):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Versandfertig"
    sheet.append(list(header))
    for row in rows:
        sheet.append(list(row))
    book.create_sheet("Zur Kontrolle").append(["Firma", "Hinweis"])
    book.save(path)


@pytest.fixture
def lists(tmp_path):
    root = tmp_path / "lists"
    root.mkdir()
    write_list(root / "IT-Liste-Emails-Zona977-FERTIG-20261201-1000.xlsx",
               [(1, "A", "Anna Alt", "anna@a.de", "https://a.de")])
    write_list(root / "IT-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx", [
        (1, "B", "Bea Berg", "bea@b.de", "https://www.b.de/kontakt"),
        (2, "E", "Emil Eck", "emil@e.de", "e.de"),
        (3, "C", "Carl Chef", "carl@c.de", ""),          # by name
        (4, "Fremd GmbH", "Frank Fern", "f@fremd.de", "https://fremd.de"),
        (None, None, None, None, None)])                  # empty row
    # Another zone and a decade list, both "newer": never taken for 977.
    write_list(root / "IT-Liste-Emails-Zona97-FERTIG-20261230-1200.xlsx",
               [(1, "A", "Anna Alt", "anna@a.de", "https://a.de")])
    write_list(root / "IT-Liste-Emails-Zonat-90-99-20261230-1200.xlsx",
               [(1, "A", "Anna Alt", "anna@a.de", "https://a.de")])
    write_list(root / "Beratung-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx",
               [(1, "U2", "Uta Zwei", "uta@u2.de", "https://u2.de")])
    return root


# ------------------------------------------------------- per source and pair

def test_it_counts_only_its_own_folders(leadquellen):
    report = zone_source_report(ZONE, leadquellen, profile="it")
    assert report["profile"] == "it"
    assert report["folders"] == ["zona977-overpass-2026-10-01",
                                 "zona977-overture-2026-12-10",
                                 "zona977-stadt-2026-10-01"]
    # a, b, c, d, e, f, low, old - x has no postal code.
    assert report["companies"] == 8
    assert report["left_out_no_postal_code"] == 1
    # old.de from before the zones, low.de from the lower IT zone; c.de
    # sits only in the lower zone's CONSULTANT folder, so it is new for IT.
    assert report["known_before"] == 2


def test_overture_found_alone_and_shared(leadquellen):
    report = zone_source_report(ZONE, leadquellen)
    assert report["sources"]["overture"] == {
        "found": 5,                                     # b, c, d, e, f
        "only_this_source": 2,                          # e, f
        "new_only_this_source": 2}
    assert report["shared_with"]["overture"] == {"maps": 2,      # b, c
                                                 "overpass": 2}  # b, d
    assert report["with_two_or_more_others"]["overture"] == 1    # b


def test_every_source_says_whom_it_shares_with(leadquellen):
    report = zone_source_report(ZONE, leadquellen)
    assert report["shared_with"] == {
        "maps": {"overpass": 1, "overture": 2},
        # x.de (no postal code) is not counted for OSM either.
        "overpass": {"maps": 1, "overture": 2},
        "overture": {"maps": 2, "overpass": 2}}
    assert report["with_two_or_more_others"] == {"maps": 1, "overpass": 1,
                                                 "overture": 1}
    assert report["sources"]["maps"]["only_this_source"] == 3  # a, low, old


def test_a_source_that_shares_nothing_says_so(tmp_path):
    root = tmp_path / "leadquellen"
    folder(root, "zona977-stadt-2026-10-01", [firm("A", "a.de", "maps")])
    folder(root, "zona977-overture-2026-12-10", [firm("E", "e.de", "overture")])
    report = zone_source_report(ZONE, root)
    assert report["shared_with"] == {"maps": {}, "overture": {}}
    assert report["with_two_or_more_others"] == {"maps": 0, "overture": 0}
    assert "also found by: no other source" in format_report(report)


def test_companies_per_combination_of_sources(leadquellen):
    combinations = zone_source_report(ZONE, leadquellen)["combinations"]
    assert combinations == {"maps": 3, "maps+overpass+overture": 1,
                            "maps+overture": 1, "overpass+overture": 1,
                            "overture": 2}
    assert sum(combinations.values()) == 8


def test_consultants_count_only_theirs(leadquellen):
    report = zone_source_report(ZONE, leadquellen, profile=UB)
    assert report["folders"] == ["zona977-ub-2026-10-01",
                                 "zona977-ub-overture-2026-12-10"]
    assert report["companies"] == 3                     # u1, a, u2
    assert report["known_before"] == 1                  # u2, lower UB zone
    assert report["combinations"] == {"maps": 1, "maps+overture": 1,
                                      "overture": 1}


def test_profile_without_folders_is_an_error(leadquellen):
    with pytest.raises(ValueError, match="prozess"):
        zone_source_report(ZONE, leadquellen, profile="prozess")


def test_firm_sources_names_every_firm_of_the_zone(leadquellen):
    sources = firm_sources(ZONE, leadquellen)
    assert sources["b.de"] == "maps+overpass+overture"
    assert sources["e.de"] == "overture"
    # Not proven in the zone, but the export still shows who found it.
    assert sources["x.de"] == "overpass"
    assert "u1.de" not in sources


# ------------------------------------------------------------ final contacts

def test_each_final_contact_gets_the_sources_of_its_firm(leadquellen, lists):
    result = final_contacts(ZONE, leadquellen, lists_dir=lists)
    assert result["list"] == "IT-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx"
    assert [(c["firma"], c["found_by"]) for c in result["contacts"]] == [
        ("B", "maps+overpass+overture"), ("E", "overture"),
        ("C", "maps+overture"), ("Fremd GmbH", "")]
    assert result["by_combination"] == {"maps+overpass+overture": 1,
                                        "maps+overture": 1, "overture": 1}
    assert result["unmatched"] == ["Fremd GmbH"]


def test_consultant_contacts_come_from_their_own_list(leadquellen, lists):
    result = final_contacts(ZONE, leadquellen, profile=UB, lists_dir=lists)
    assert result["list"].startswith("Beratung-Liste-Emails-Zona977-")
    assert result["by_combination"] == {"overture": 1}


def test_a_row_finds_its_firm_by_a_website_written_another_way(tmp_path):
    root = tmp_path / "leadquellen"
    folder(root, "zona977-stadt-2026-10-01", [
        {"name": "G", "domain": "g.de", "website": "https://g.de/",
         "plz": "97700", "quelle": "maps", "quellen": ["maps"]}])
    write_list(tmp_path / "IT-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx",
               [(1, "Gamma Beratung", "Gina Gans", "gina@g.de",
                 "HTTP://WWW.G.de/impressum?x=1")])
    result = final_contacts(ZONE, root, lists_dir=tmp_path)
    assert result["by_combination"] == {"maps": 1}
    assert result["unmatched"] == []


def test_no_final_list_yet_is_said(leadquellen, tmp_path):
    result = final_contacts(ZONE, leadquellen, lists_dir=tmp_path)
    assert result == {"list": None, "contacts": [], "by_combination": {},
                      "unmatched": []}
    assert "no final list" in format_final_contacts(result)


# ---------------------------------------------------------------- the text

def test_report_text_names_profile_overlaps_and_combinations(leadquellen):
    text = format_report(zone_source_report(ZONE, leadquellen))
    assert "Zone 977 (IT-Dienstleister)" in text
    assert "also found by: maps 2, overpass 2" in text
    assert "by 2+ other sources: 1" in text
    assert "overpass+overture 1" in text


def test_final_contacts_text(leadquellen, lists):
    text = format_final_contacts(final_contacts(ZONE, leadquellen,
                                                lists_dir=lists))
    assert "IT-Liste-Emails-Zona977-FERTIG-20261210-1200.xlsx" in text
    assert "4 contacts" in text
    assert "overture 1" in text
    assert "not matched to a firm of the zone: 1 (Fremd GmbH)" in text


# --------------------------------------------------- enrichment per profile

def test_enrichment_counts_the_profiles_own_dropcontact_runs(tmp_path):
    root = tmp_path / "leadquellen"
    eligible = {"profil_passt": True, "offers_automation_services": "no",
                "entscheider": [{"vorname": "Uta", "nachname": "Zwei"}]}
    folder(root, "zona977-stadt-2026-10-01",
           [firm("A", "a.de", "maps", **eligible)])
    folder(root, "zona977-ub-2026-10-01",
           [firm("U1", "u1.de", "maps", **eligible),
            firm("U2", "u2.de", "maps", **eligible)])
    for name, sent in (("zona977-dropcontact-2026-10-21", [0]),
                       ("zona977-ub-dropcontact-2026-10-21", [0, 1])):
        (root / name).mkdir()
        (root / name / "request-id.json").write_text(json.dumps(
            {"request_id": name, "gesendet_nr": sent}), encoding="utf-8")
    it = zone_enrichment_report(ZONE, root, daten_dir=tmp_path)
    ub = zone_enrichment_report(ZONE, root, daten_dir=tmp_path, profile=UB)
    assert (it["companies"], it["asked"]) == (1, 1)
    assert (ub["companies"], ub["asked"]) == (2, 2)


# ------------------------------------------------------------------ the tool

def load_tool():
    spec = importlib.util.spec_from_file_location(
        "zone_source_report_tool", PROJECT / "werkzeuge" / "zone-source-report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tool(leadquellen, lists, monkeypatch):
    module = load_tool()
    monkeypatch.setattr(module, "LEADQUELLEN", leadquellen)
    monkeypatch.setattr(module, "LISTS", lists)
    monkeypatch.setattr(module, "DATEN", leadquellen.parent)
    return module


def test_tool_reports_one_profile(tool, capsys):
    assert tool.main(["--zone=977", "--zielgruppe=it"]) == 0
    out = capsys.readouterr().out
    assert "Zone 977 (IT-Dienstleister)" in out
    assert "final contacts" in out and "enrichment:" in out
    assert "Unternehmensberater" not in out


def test_tool_reports_every_profile_that_has_folders(tool, capsys):
    assert tool.main(["--zone=977"]) == 0
    out = capsys.readouterr().out
    assert "Zone 977 (IT-Dienstleister)" in out
    assert "Zone 977 (Unternehmensberater)" in out
    assert ("Zone 977 (Prozess- und Organisationsberater): no collection "
            "folder") in out


def test_tool_without_a_zone_reads_each_profiles_zone_table(tool, capsys,
                                                            monkeypatch):
    # Zone 977 is in the consultants' table only.
    monkeypatch.setattr(zonen, "ZONEN_JE_ZIELGRUPPE",
                        {"it": {}, "prozess": {}, UB: {ZONE: {}}})
    assert tool.main([]) == 0
    out = capsys.readouterr().out
    assert "Zone 977 (Unternehmensberater)" in out
    assert "IT-Dienstleister" not in out


@pytest.mark.parametrize("argument", ["--zielgruppe=marketing", "--zone",
                                      "977"])
def test_tool_stops_on_a_wrong_argument(tool, argument):
    with pytest.raises(SystemExit) as stop:
        tool.main([argument])
    assert stop.value.code not in (0, None)
