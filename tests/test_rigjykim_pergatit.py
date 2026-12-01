"""werkzeuge/rigjykim-pergatit.py - removes judgments so the chain judges
again, and since 26.11.2026 also empty Impressum reads.

Why these tests: the tool deletes entries from the run folders. A mistake
here loses paid work or silently keeps a wrong judgment. Dafina decided on
26.11.2026 that the whole third profile gets ONE judge (Claude Haiku 5.5),
and that the Impressum pages without a person are read again with the new
instruction (top management, one-person firms). Both run through this tool:

- `--zonat=` limits it to some zones, so zones Haiku judged a minute ago
  are not judged (and paid) twice;
- `--impressum` removes only the reads of TODAY's candidates that gave no
  person - a page with a person, or a firm outside the profile, stays.

Everything happens in a temporary folder; nothing is sent anywhere.
"""
import importlib.util
import json
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent

CREDIT_GONE = ('Fehler: OpenAI antwortet mit 429: {"error": {"message": '
               '"You have no credits remaining. Add credits to continue '
               'using the API."}}')


def load_tool(monkeypatch, leadquellen):
    spec = importlib.util.spec_from_file_location(
        "tool_rigjykim_pergatit", PROJECT / "werkzeuge/rigjykim-pergatit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "LEADQUELLEN", leadquellen)
    return module


def firm(domain, website=True):
    return {"name": domain.split(".")[0].title(), "domain": domain,
            "website": f"https://{domain}/" if website else ""}


def write(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(data, ensure_ascii=False),
                               encoding="utf-8")


def read(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


FITS = {"passt": True, "typ": "Unternehmensberatung", "grund": "ok",
        "quelle": "ki"}
NO_FIT = {"passt": False, "typ": "branchenfremd", "grund": "nein",
          "quelle": "ki"}
CLEAN = {"wettbewerber": False, "unsicher": False, "belege": "Beratung"}
UNSURE = {"wettbewerber": False, "unsicher": True, "belege": "unklar"}
ANNA = {"personen": [{"vorname": "Anna", "nachname": "Muster",
                      "rolle": "Inhaberin"}], "grund": "", "telefon": ""}
NOBODY = {"personen": [], "grund": "asnje person ne impressum",
          "telefon": ""}
UNREADABLE = {"personen": [], "grund": "impressum i palexueshem",
              "telefon": ""}


def run_folder(root, name, *, firms, profile, automation, impressum,
               firm_file="00-firmen-roh.json"):
    folder = root / name
    write(folder, firm_file, firms)
    write(folder, "02-profil.json", profile)
    write(folder, "03-automation.json", automation)
    write(folder, "04-impressum.json", impressum)
    return folder


def standard_folder(root, name):
    """a: candidate without person | b: candidate with person |
    c: outside the profile, no person | d: automation unsure, no person |
    e: profile judgment failed on the credit."""
    return run_folder(
        root, name,
        firms=[firm("a.de"), firm("b.de"), firm("c.de"), firm("d.de"),
               firm("e.de")],
        profile={"a.de": FITS, "b.de": FITS, "c.de": NO_FIT, "d.de": FITS,
                 "e.de": {"passt": False, "typ": "fehler",
                          "grund": CREDIT_GONE, "quelle": "fehler"}},
        automation={"a.de": CLEAN, "b.de": CLEAN, "c.de": CLEAN,
                    "d.de": UNSURE, "e.de": CLEAN},
        impressum={"a.de": NOBODY, "b.de": ANNA, "c.de": UNREADABLE,
                   "d.de": UNREADABLE})


def backups(folder):
    return sorted(p.name for p in folder.iterdir() if ".para-" in p.name)


def test_default_removes_only_the_judgments_the_credit_broke(
        tmp_path, monkeypatch):
    folder = standard_folder(tmp_path, "zona85-ub-2026-10-21")
    tool = load_tool(monkeypatch, tmp_path)

    assert tool.main(["--zielgruppe=unternehmensberater"]) == 0

    assert sorted(read(folder, "02-profil.json")) == [
        "a.de", "b.de", "c.de", "d.de"]
    assert len(read(folder, "03-automation.json")) == 5
    assert len(read(folder, "04-impressum.json")) == 4
    # The backup holds the state BEFORE the change, failed judgment included.
    [kopje] = backups(folder)
    assert kopje.startswith("02-profil.json.para-")
    assert "e.de" in json.loads((folder / kopje).read_text(encoding="utf-8"))


def test_all_judgments_go_only_in_the_chosen_zones(tmp_path, monkeypatch):
    chosen = standard_folder(tmp_path, "zona85-ub-2026-10-21")
    other = standard_folder(tmp_path, "zona58-ub-2026-10-21")
    before = {n: (other / n).read_bytes() for n in
              ("02-profil.json", "03-automation.json", "04-impressum.json")}
    tool = load_tool(monkeypatch, tmp_path)

    tool.main(["--zielgruppe=unternehmensberater", "--te-gjitha",
               "--zonat=85"])

    assert read(chosen, "02-profil.json") == {}
    assert read(chosen, "03-automation.json") == {}
    for name, content in before.items():
        assert (other / name).read_bytes() == content, name
    assert backups(other) == []


def test_impressum_removes_only_empty_reads_of_todays_candidates(
        tmp_path, monkeypatch):
    folder = standard_folder(tmp_path, "zona45-essen-2026-09-29")
    tool = load_tool(monkeypatch, tmp_path)

    tool.main(["--zielgruppe=it", "--impressum"])

    # a: candidate, no person -> read again. b keeps its person. c is
    # outside the profile and d is unsure - not candidates, they stay.
    assert sorted(read(folder, "04-impressum.json")) == ["b.de", "c.de",
                                                         "d.de"]
    # The IT run had no credit failure, so judgments stay as they are -
    # except e, whose judgment failed (default mode still applies).
    assert "a.de" in read(folder, "02-profil.json")


def test_impressum_with_all_judgments_decides_on_the_old_judgments(
        tmp_path, monkeypatch):
    """One run removes the judgments AND the empty reads. The candidates
    must be taken before the judgments go - afterwards there are none."""
    folder = standard_folder(tmp_path, "zona85-ub-2026-10-21")
    tool = load_tool(monkeypatch, tmp_path)

    tool.main(["--zielgruppe=unternehmensberater", "--te-gjitha",
               "--impressum"])

    assert read(folder, "02-profil.json") == {}
    assert sorted(read(folder, "04-impressum.json")) == ["b.de", "c.de",
                                                         "d.de"]


def test_old_folders_without_raw_list_use_firmen_json(tmp_path, monkeypatch):
    folder = run_folder(
        tmp_path, "zona45-essen-2026-09-29", firm_file="firmen.json",
        firms=[firm("a.de"), firm("x.de", website=False)],
        profile={"a.de": FITS, "x.de": FITS},
        automation={"a.de": CLEAN, "x.de": CLEAN},
        impressum={"a.de": UNREADABLE, "x.de": NOBODY})
    tool = load_tool(monkeypatch, tmp_path)

    tool.main(["--zielgruppe=it", "--impressum"])

    # x has no website, so it was never a candidate for the Impressum.
    assert sorted(read(folder, "04-impressum.json")) == ["x.de"]


def test_look_only_changes_nothing(tmp_path, monkeypatch):
    folder = standard_folder(tmp_path, "zona85-ub-2026-10-21")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    tool = load_tool(monkeypatch, tmp_path)

    tool.main(["--zielgruppe=unternehmensberater", "--te-gjitha",
               "--impressum", "--vetem-shiko"])

    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_a_typo_stops_instead_of_running_the_default(tmp_path, monkeypatch):
    standard_folder(tmp_path, "zona85-ub-2026-10-21")
    tool = load_tool(monkeypatch, tmp_path)

    with pytest.raises(SystemExit):
        tool.main(["--zielgruppe=unternehmensberater", "--te-gjith"])
    # A zone that is not in this group - typed wrong or the wrong group.
    with pytest.raises(SystemExit):
        tool.main(["--zielgruppe=unternehmensberater", "--zonat=999"])
    assert backups(tmp_path / "zona85-ub-2026-10-21") == []


def test_a_second_run_in_the_same_minute_keeps_the_first_backup(
        tmp_path, monkeypatch):
    folder = standard_folder(tmp_path, "zona85-ub-2026-10-21")
    tool = load_tool(monkeypatch, tmp_path)
    monkeypatch.setattr(tool, "stempel", lambda: "20261126-1500")

    tool.main(["--zielgruppe=unternehmensberater"])
    profile = read(folder, "02-profil.json")
    profile["a.de"] = {"passt": False, "typ": "fehler",
                       "grund": CREDIT_GONE, "quelle": "fehler"}
    write(folder, "02-profil.json", profile)
    tool.main(["--zielgruppe=unternehmensberater"])

    names = backups(folder)
    assert len(names) == 2, names
    first = json.loads((folder / "02-profil.json.para-20261126-1500")
                       .read_text(encoding="utf-8"))
    assert "e.de" in first        # the very first state is still there
