"""Phase 8, V11: the check across profiles reads the lists of the Lead
Engine too (werkzeuge/dublikata-mes-profileve.py; 22.12.2026).

The rule of 01.12.2026: before any send the check has to say "Pa
perplasje". A list of the Lead Engine lies in laeufe/lead-engine/exports/,
with the 24 columns and no "Zona": the same person on it and on a list of
another profile is a collision all the same. The lists are built here in a
temporary folder; no real list is read. Every name and address is invented.
"""
import openpyxl
import pytest

from lead_engine import export
from tests.test_profile_overlap_out import (ANNA, BERATUNG, BERND, PROZESS,
                                            load, person, write_list)


@pytest.fixture
def check(tmp_path, monkeypatch):
    found = load("dublikata-mes-profileve.py")
    monkeypatch.setattr(found, "PROJEKT", tmp_path)
    return found


def write_le_list(folder, prefix, stamp, people, header=None):
    """A list as lead_engine/export.py writes it: 24 columns, no Zona."""
    folder = folder / export.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Versandfertig"
    header = header or export.KOPF
    sheet.append(header)
    for number, someone in enumerate(people, 1):
        sheet.append([number] + [someone.get(name) for name in header[1:]])
    path = folder / f"{prefix}Zona-30-LE-{stamp}.xlsx"
    book.save(path)
    return path


def test_the_columns_of_the_lead_engine_are_the_old_ones_but_zona():
    tool = load("dublikata-mes-profileve.py")
    for number, name in tool.KOKA_LE.items():
        assert export.KOPF[number - 1] == name


def test_a_person_on_a_lead_engine_list_and_an_old_one_collides(
        check, tmp_path, capsys):
    write_list(tmp_path, PROZESS, "30-39", "20261201-0900", [ANNA])
    write_le_list(tmp_path, BERATUNG, "20261222-0900", [ANNA, BERND])
    assert check.main() == 1
    printed = capsys.readouterr().out
    assert "1 nga Lead Engine" in printed
    assert "(zona LE)" in printed and "anna@a.de" in printed


def test_two_lead_engine_lists_of_two_profiles_collide(check, tmp_path):
    write_le_list(tmp_path, "IT-Liste-Emails-", "20261222-0900", [BERND])
    write_le_list(tmp_path, PROZESS, "20261222-0905",
                  [person("B GmbH", "Bernd Bau", "b.bau@b.de")])
    # The same person at the same firm, under another address.
    assert check.main() == 1


def test_without_a_collision_it_says_so(check, tmp_path, capsys):
    write_list(tmp_path, PROZESS, "30-39", "20261201-0900", [ANNA])
    write_le_list(tmp_path, BERATUNG, "20261222-0900", [BERND])
    assert check.main() == 0
    assert "Pa perplasje" in capsys.readouterr().out


def test_a_changed_lead_engine_list_stops_loudly(check, tmp_path):
    header = list(export.KOPF)
    header[4] = "Mail"
    write_le_list(tmp_path, BERATUNG, "20261222-0900", [], header=header)
    with pytest.raises(SystemExit) as stop:
        check.main()
    assert "E-Mail" in str(stop.value)


def test_a_file_being_written_or_open_in_excel_is_not_read(check, tmp_path):
    folder = tmp_path / export.FOLDER
    folder.mkdir(parents=True)
    (folder / f"{BERATUNG}Zona-30-LE-20261222-0900.xlsx.part").write_bytes(
        b"not yet")
    (folder / f"~${BERATUNG}Zona-30-LE-20261222-0900.xlsx").write_bytes(
        b"lock")
    assert check.listat_le(BERATUNG) == []
