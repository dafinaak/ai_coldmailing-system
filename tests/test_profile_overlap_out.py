"""People the Prozess lists already have move out of the Beratung lists
(Dafina, 01.12.2026).

67 people were in both, with the same email; sent together, the two
campaigns would write to each of them twice - the mistake of 17.08.2026,
between profiles. Her decision: the Prozess lists keep them, and in the
Beratung lists they move to the sheet "Prozess - hequr" - moved, not
deleted.

The lists are built here in a temporary folder; no real list is touched.
"""
import importlib.util
from pathlib import Path

import openpyxl
import pytest

PROJECT = Path(__file__).resolve().parent.parent
PROZESS, BERATUNG = "Prozess-Liste-Emails-", "Beratung-Liste-Emails-"

# The columns of the final lists (werkzeuge/zona32-itliste-final.py).
HEADER = ["Nr", "Firma", "Person", "Position", "E-Mail", "Anrede", "Hinweis",
          "Telefon (Person)", "Telefon (Firma)", "Webseite", "PLZ", "Ort",
          "Quelle - Firma", "Quelle - Person", "Quelle - Position",
          "Quelle - E-Mail", "Quelle - Telefon", "LinkedIn (Person)",
          "LinkedIn (Firma)", "Mitarbeiter", "Adresse (Handelsregister)",
          "PLZ (HR)", "Ort (HR)", "Land", "Zona"]


def load(name):
    spec = importlib.util.spec_from_file_location(
        "tool_" + name.replace("-", "_").replace(".py", ""),
        PROJECT / "werkzeuge" / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tool():
    return load("profile-overlap-out.py")


def person(firm, name, email, zone="41"):
    row = dict.fromkeys(HEADER)
    row.update({"Firma": firm, "Person": name, "E-Mail": email, "Zona": zone})
    return row


ANNA = person("A GmbH", "Anna Alt", "anna@a.de")
BERND = person("B GmbH", "Bernd Bau", "bernd@b.de")


def write_list(folder, prefix, decade, stamp, people):
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "Versandfertig"
    sheet.append(HEADER)
    for nr, p in enumerate(people, 1):
        sheet.append([nr] + [p[h] for h in HEADER[1:]])
    path = Path(folder) / f"{prefix}Zonat-{decade}-{stamp}.xlsx"
    wb.save(path)
    return path


def rows(path, sheet="Versandfertig"):
    wb = openpyxl.load_workbook(path)
    if sheet not in wb.sheetnames:
        return None
    header = [c.value for c in wb[sheet][1]]
    return [dict(zip(header, r))
            for r in wb[sheet].iter_rows(min_row=2, values_only=True)]


def test_a_person_the_prozess_list_has_moves_out_of_the_beratung_list(
        tool, tmp_path):
    prozess = write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA])
    prozess_before = prozess.read_bytes()
    # The same address, written a little differently.
    beratung = write_list(tmp_path, BERATUNG, "40-49", "20261127-1550", [
        person("A GmbH", "Anna Alt", " Anna@A.de "), BERND])

    tool.main(["--hiq"], folder=tmp_path)

    left = rows(beratung)
    assert [r["Person"] for r in left] == ["Bernd Bau"]
    assert [r["Nr"] for r in left] == [1]            # numbered again
    moved = rows(beratung, "Prozess - hequr")
    assert [r["Person"] for r in moved] == ["Anna Alt"]
    assert moved[0]["Pse u hoq"] == "i njejti email"
    assert moved[0]["Lista Prozess"] == prozess.name
    assert prozess.read_bytes() == prozess_before     # only read


def test_the_same_person_at_the_same_firm_counts_with_another_email(
        tool, tmp_path):
    write_list(tmp_path, PROZESS, "50-59", "20261201-0900", [
        person("C Beratung", "Clara Cramer", "c.cramer@c.de")])
    beratung = write_list(tmp_path, BERATUNG, "50-59", "20261127-1550", [
        person("C Beratung", "Clara Cramer", "clara@c-beratung.de")])

    tool.main(["--hiq"], folder=tmp_path)

    assert rows(beratung) == []
    assert (rows(beratung, "Prozess - hequr")[0]["Pse u hoq"]
            == "i njejti njeri te e njejta firme")


def test_without_hiq_nothing_changes(tool, tmp_path, capsys):
    write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA])
    beratung = write_list(tmp_path, BERATUNG, "40-49", "20261127-1550",
                          [ANNA, BERND])
    before = beratung.read_bytes()

    tool.main([], folder=tmp_path)

    assert beratung.read_bytes() == before
    assert "total 1 - nothing changed" in capsys.readouterr().out


def test_a_second_run_moves_and_saves_nothing(tool, tmp_path):
    write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA])
    beratung = write_list(tmp_path, BERATUNG, "40-49", "20261127-1550",
                          [ANNA, BERND])
    tool.main(["--hiq"], folder=tmp_path)
    after_first = beratung.read_bytes()
    saved_at = beratung.stat().st_mtime_ns

    tool.main(["--hiq"], folder=tmp_path)

    # The content alone would not show a second save: an Excel file saved
    # again within the same second comes out byte for byte the same.
    assert beratung.stat().st_mtime_ns == saved_at
    assert beratung.read_bytes() == after_first
    assert len(rows(beratung, "Prozess - hequr")) == 1


def test_only_the_newest_list_of_each_ten_zones_counts(tool, tmp_path):
    dora = person("D GmbH", "Dora Dahl", "dora@d.de")
    # The October Prozess list still had Dora; the newest no longer does.
    write_list(tmp_path, PROZESS, "40-49", "20261020-1347", [dora])
    write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA])
    older = write_list(tmp_path, BERATUNG, "40-49", "20261127-1544", [ANNA])
    older_before = older.read_bytes()
    beratung = write_list(tmp_path, BERATUNG, "40-49", "20261127-1550",
                          [ANNA, dora])

    tool.main(["--hiq"], folder=tmp_path)

    assert [r["Person"] for r in rows(beratung)] == ["Dora Dahl"]
    assert older.read_bytes() == older_before


def test_afterwards_the_cross_profile_check_finds_nothing(
        tool, tmp_path, monkeypatch):
    check = load("dublikata-mes-profileve.py")
    monkeypatch.setattr(check, "PROJEKT", tmp_path)
    clara = person("C Beratung", "Clara Cramer", "c.cramer@c.de")
    write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA, clara])
    write_list(tmp_path, BERATUNG, "40-49", "20261127-1550", [
        ANNA, BERND, person("C Beratung", "Clara Cramer", "clara@c.de")])
    assert check.main() == 1           # it sees both kinds of the same person

    tool.main(["--hiq"], folder=tmp_path)

    assert check.main() == 0


def test_a_changed_list_format_stops_loudly(tool, tmp_path):
    write_list(tmp_path, PROZESS, "40-49", "20261201-0900", [ANNA])
    wb = openpyxl.Workbook()
    wb.active.title = "Versandfertig"
    wb.active.append(["Nr", "Firma", "Person", "Mail"])
    wb.active.append([1, "A GmbH", "Anna Alt", "anna@a.de"])
    wb.save(tmp_path / f"{BERATUNG}Zonat-40-49-20261127-1550.xlsx")

    with pytest.raises(SystemExit) as stop:
        tool.main(["--hiq"], folder=tmp_path)
    assert "E-Mail" in str(stop.value)


def test_a_typo_in_the_switch_stops(tool, tmp_path):
    with pytest.raises(SystemExit) as stop:
        tool.main(["--hig"], folder=tmp_path)
    assert "--hig" in str(stop.value)
