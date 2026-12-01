"""The sheet "IT - hequr" begins with its header on row 1 (01.12.2026).

werkzeuge/it-firmat-jashte.py asked whether cell A1 of a new sheet was
empty before writing the header - and asking created A1, so the header
landed on row 2: every "IT - hequr" sheet since October began with an empty
row. Sending was never affected (that sheet is not sent, and the checks
read only "Versandfertig"), but the sheet looked broken to whoever opened
it.

Everything here is built in a temporary folder; the IT judgment is a
stand-in, since the sheet is what is tested, not the judgment.
"""
import importlib.util
import json
import sys
from pathlib import Path

import openpyxl

PROJECT = Path(__file__).resolve().parent.parent
HEADER = ["Nr", "Firma", "Person", "E-Mail", "Webseite"]


def load_tool(monkeypatch, folder):
    spec = importlib.util.spec_from_file_location(
        "tool_it_out", PROJECT / "werkzeuge" / "it-firmat-jashte.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "argv", ["it-firmat-jashte.py",
                                      "--zielgruppe=prozess", "--hiq"])
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "PROJEKT", folder)
    monkeypatch.setattr(module, "ist_it_firma",
                        lambda firm: (True, "stand-in: IT firm"))
    return module


def test_the_it_sheet_starts_with_its_header(monkeypatch, tmp_path):
    run = tmp_path / "laeufe/leadquellen/zona41-prozess-2026-10-15"
    run.mkdir(parents=True)
    (run / "firmen.json").write_text(json.dumps(
        [{"domain": "it-firma.de", "profil_typ": "IT"}]), encoding="utf-8")
    wb = openpyxl.Workbook()
    wb.active.title = "Versandfertig"
    wb.active.append(HEADER)
    wb.active.append([1, "IT Firma GmbH", "Ida Isen", "ida@it-firma.de",
                      "https://www.it-firma.de/"])
    wb.active.append([2, "Beratung GmbH", "Bea Bauer", "bea@beratung.de",
                      "https://beratung.de/"])
    path = tmp_path / "Prozess-Liste-Emails-Zonat-40-49-20261201-0900.xlsx"
    wb.save(path)

    load_tool(monkeypatch, tmp_path).main()

    wb = openpyxl.load_workbook(path)
    moved = list(wb["IT - hequr"].iter_rows(values_only=True))
    assert list(moved[0][:len(HEADER)]) == HEADER
    assert [r[1] for r in moved[1:]] == ["IT Firma GmbH"]
    left = list(wb["Versandfertig"].iter_rows(values_only=True))
    assert [(r[0], r[1]) for r in left[1:]] == [(1, "Beratung GmbH")]
