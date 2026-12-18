"""The Dropcontact step and the final list find Overture by themselves (C2).

Both tools list each zone's source folders by hand. Without a change an
Overture folder would never reach them, and Overture would bring no
contact at all. Now:

  - the newest JUDGED Overture folder of the zone and profile is added
    after the folders of the table (pipeline/zone_chain.with_overture);
    one whose profile filter has not run is left out with a note - its
    firms carry no judgement;
  - the IT list of zones 41 and 45 also takes the Overture folder of its
    corners 414 and 452, whose contacts it already lists;
  - Overture adds firms. What the zone's other sources say about a firm
    they know stays exactly as it was: its judgement, its decision maker,
    and its source in "Quelle - Firma". So no contact changes, and no one
    is paid for at Dropcontact whom the list would then leave out.

Nothing is sent to Dropcontact; folders are temporary.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from pipeline import zone_chain

PROJECT = Path(__file__).resolve().parent.parent
JUDGED = [{"name": "Alt", "domain": "alt.example", "profil_passt": True}]
RAW = [{"name": "Roh", "domain": "roh.example"}]


def put(root, name, records):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "firmen.json").write_text(json.dumps(records), encoding="utf-8")


# ------------------------------------------------------------ the helper

def test_newest_judged_overture_folder_comes_after_the_table(tmp_path):
    put(tmp_path, "zona30-overture-2026-11-01", JUDGED)
    put(tmp_path, "zona30-overture-2026-12-10", JUDGED)
    folders, added, notes = zone_chain.with_overture(
        ["zona30-hannover-2026-10-21", "zona30-overpass-2026-10-21"],
        tmp_path, ["30"], "it")
    assert folders == ["zona30-hannover-2026-10-21",
                       "zona30-overpass-2026-10-21",
                       "zona30-overture-2026-12-10"]
    assert added == ["zona30-overture-2026-12-10"]
    assert notes == ["zona30-overture-2026-12-10 taken"]


def test_unjudged_overture_folder_is_left_out_with_a_note(tmp_path):
    put(tmp_path, "zona30-overture-2026-12-10", RAW)
    folders, added, notes = zone_chain.with_overture(["a"], tmp_path, ["30"],
                                                     "it")
    assert folders == ["a"] and added == []
    assert "not judged" in notes[0]


def test_folder_already_in_the_table_is_not_added_twice(tmp_path):
    put(tmp_path, "zona30-overture-2026-12-10", JUDGED)
    folders, added, _ = zone_chain.with_overture(
        ["zona30-overture-2026-12-10"], tmp_path, ["30"], "it")
    assert folders == ["zona30-overture-2026-12-10"] and added == []


def test_corner_zones_add_their_own_overture_folder(tmp_path):
    put(tmp_path, "zona41-overture-2026-12-10", JUDGED)
    put(tmp_path, "zona414-overture-2026-12-10", JUDGED)
    folders, added, _ = zone_chain.with_overture(["m"], tmp_path,
                                                 ["41", "414"], "it")
    assert added == ["zona41-overture-2026-12-10",
                     "zona414-overture-2026-12-10"]


def test_other_profiles_folder_is_not_taken(tmp_path):
    put(tmp_path, "zona30-ub-overture-2026-12-10", JUDGED)
    _, added, _ = zone_chain.with_overture([], tmp_path, ["30"], "it")
    assert added == []
    _, added, _ = zone_chain.with_overture([], tmp_path, ["30"],
                                           "unternehmensberater")
    assert added == ["zona30-ub-overture-2026-12-10"]


# ------------------------------------------------------- loading the tools

def load(monkeypatch, tool_file, *args, overture=None):
    """Load a tool for zone/profile args; `overture` maps a zone to the
    Overture folder the helper finds for it (and records what is asked)."""
    asked = []

    def overture_folder(leadquellen, zone, profile):
        asked.append((zone, profile))
        found = (overture or {}).get(zone)
        return found, f"{found} taken" if found else "none"

    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    monkeypatch.setattr("pipeline.zone_sources.fehlende_quellen",
                        lambda *a, **k: [])
    monkeypatch.setattr(zone_chain, "overture_folder", overture_folder)
    spec = importlib.util.spec_from_file_location(
        f"tool_{tool_file.replace('-', '_')}",
        PROJECT / "werkzeuge" / f"{tool_file}.py")
    module = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = [f"{tool_file}.py", *args]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = old
    return module, asked


def test_dropcontact_takes_the_overture_folder_after_its_table(monkeypatch):
    tool, asked = load(monkeypatch, "zona32-dropcontact", "--zone=30",
                       "--zielgruppe=it",
                       overture={"30": "zona30-overture-2026-12-10"})
    assert tool.LAEUFE[-1] == "zona30-overture-2026-12-10"
    assert tool.LAEUFE[:-1] == tool.aufloesen(
        tool.ZONEN["30"]["laeufe"], PROJECT / "laeufe/leadquellen")
    assert tool.OVERTURE_ORDNER == ["zona30-overture-2026-12-10"]
    assert asked == [("30", "it")]


def test_dropcontact_without_overture_folder_is_as_before(monkeypatch):
    tool, _ = load(monkeypatch, "zona32-dropcontact", "--zone=30",
                   "--zielgruppe=unternehmensberater")
    assert tool.LAEUFE == tool.aufloesen(
        tool.ZONEN["30"]["laeufe"], PROJECT / "laeufe/leadquellen")
    assert tool.OVERTURE_ORDNER == []


def test_final_list_takes_the_overture_folder_after_its_table(monkeypatch):
    tool, asked = load(monkeypatch, "zona32-itliste-final", "--zone=30",
                       "--zielgruppe=it",
                       overture={"30": "zona30-overture-2026-12-10"})
    assert tool.QUELLEN[-1] == "zona30-overture-2026-12-10"
    assert asked == [("30", "it")]


def test_it_list_of_zone_41_also_takes_its_corner(monkeypatch):
    tool, asked = load(monkeypatch, "zona32-itliste-final", "--zone=41",
                       "--zielgruppe=it",
                       overture={"41": "zona41-overture-2026-12-10",
                                 "414": "zona414-overture-2026-12-10"})
    assert asked == [("41", "it"), ("414", "it")]
    assert tool.QUELLEN[-2:] == ["zona41-overture-2026-12-10",
                                 "zona414-overture-2026-12-10"]


def test_consultant_list_has_no_corners(monkeypatch):
    _, asked = load(monkeypatch, "zona32-itliste-final", "--zone=41",
                    "--zielgruppe=unternehmensberater")
    assert asked == [("41", "unternehmensberater")]


# ------------------------------------------- Overture adds, changes nothing

def firm(name, domain, fits, persons=True, **more):
    record = {"name": name, "domain": domain, "website": f"https://{domain}/",
              "plz": "30159", "ort": "Hannover", "telefon": "0511 1",
              "profil_passt": fits, "profil_typ": "it" if fits else "keine",
              "offers_automation_services": "no",
              "entscheider": ([{"vorname": "Eva", "nachname": name,
                                "rolle": "Inhaberin", "telefon": "0511 9"}]
                              if persons else [])}
    record.update(more)
    return record


@pytest.fixture
def zone30(tmp_path):
    root = tmp_path / "laeufe" / "leadquellen"
    put(root, "zona30-hannover-2026-10-21", [
        firm("Abgelehnt", "abgelehnt.example", False),
        firm("Ohneperson", "ohneperson.example", True, persons=False)])
    put(root, "zona30-overture-2026-12-10", [
        # the same firms, judged otherwise in the Overture folder
        firm("Abgelehnt", "abgelehnt.example", True),
        firm("Ohneperson", "ohneperson.example", True),
        firm("Neu", "neu.example", True)])
    return tmp_path


def test_dropcontact_asks_only_for_firms_overture_adds(monkeypatch, zone30):
    tool, _ = load(monkeypatch, "zona32-dropcontact", "--zone=30",
                   "--zielgruppe=it")
    tool.PROJEKT = zone30
    tool.LAEUFE = ["zona30-hannover-2026-10-21", "zona30-overture-2026-12-10"]
    tool.OVERTURE_ORDNER = ["zona30-overture-2026-12-10"]
    contacts = tool.kontakte_sammeln()
    assert [c["firma"]["name"] for c in contacts] == ["Neu"]


def test_final_list_keeps_the_judgement_and_source_of_known_firms(
        monkeypatch, zone30):
    tool, _ = load(monkeypatch, "zona32-itliste-final", "--zone=30",
                   "--zielgruppe=it")
    tool.PROJEKT = zone30
    tool.QUELLEN = ["zona30-hannover-2026-10-21", "zona30-overture-2026-12-10"]
    tool.OVERTURE_ORDNER = ["zona30-overture-2026-12-10"]
    index = tool.firmen_index()
    assert index["abgelehnt.example"]["profil_passt"] is False
    assert index["abgelehnt.example"]["lauf"] == "zona30-hannover-2026-10-21"
    assert index["ohneperson.example"]["personen"] == {}
    assert index["neu.example"]["profil_passt"] is True
    assert index["neu.example"]["lauf"] == "zona30-overture-2026-12-10"
