"""Phase 8, V2: a list after a person has looked at it
(lead_engine/review.py; 22.12.2026).

What it promises: only what is in the reviewed file is approved, with the
Anrede the person left in it; a deleted row is simply not approved; a row
taken from "Nur Impressum-PLZ" is approved and counted apart; a row of
another sheet, a row added by hand, an empty Anrede or an address twice
refuse the whole file, and nothing is written; a file changed after its
approval is no longer approved. Every firm, person and address here is
invented; the domains end in ".example".
"""
from openpyxl import load_workbook
import pytest

from lead_engine import export, review
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import engine, one, sql  # noqa: F401
from tests.test_lead_engine_export import five, make  # noqa: F401


def written(engine, daten_dir, **asked):
    """A list of the five invented firms, in the exports folder."""
    asked.setdefault("catch_all", True)
    return make(engine, daten_dir / export.FOLDER, **asked)


def lines_of(path, sheet="Versandfertig") -> list[dict]:
    book = load_workbook(path)
    rows = list(book[sheet].iter_rows(values_only=True))
    return [dict(zip(rows[0], row)) for row in rows[1:]]


def edited(path, change):
    """The file as a person saves it after change(sheet "Versandfertig",
    the book)."""
    book = load_workbook(path)
    change(book["Versandfertig"], book)
    book.save(path)


def line_of(sheet, person) -> int:
    for number in range(2, sheet.max_row + 1):
        if sheet.cell(number, 3).value == person:
            return number
    raise AssertionError(f"{person} is not on the sheet")


def add_line(sheet, **cells):
    line = [None] * len(export.KOPF)
    for name, value in cells.items():
        line[export.KOPF.index(name.replace("_", "-"))] = value
    sheet.append(line)


def approve(engine, made, daten_dir, file_name=None, by="Dafina"):
    with engine.begin() as connection:
        return review.approve(connection, made["id"], daten_dir,
                              file_name or made["file_name"], by)


def approved(engine):
    return sql(engine, "SELECT address, anrede, line FROM export_review_row "
                       "ORDER BY line")


# --------------------------------------------------------- what is taken

def test_the_list_as_written_is_approved_row_by_row(engine, five, tmp_path):
    made = written(engine, tmp_path)
    found = approve(engine, made, tmp_path)
    assert found["counts"] == {"lines": 2, "accepted": 2, "refused": 0,
                               "from_send": 2, "from_impressum_only": 0,
                               "removed_by_the_reviewer": 0}
    assert found["digest"] == review.digest(made["path"])
    rows = approved(engine)
    assert {(found, anrede) for found, anrede, _ in rows} == {
        ("kay@kay-muster.example", "Kay Lang"),
        ("nina@gut-muster.example", "Frau Muster")}
    assert [line for *_, line in rows] == [2, 3]
    [(file_name, by, digest)] = sql(
        engine, "SELECT file_name, reviewed_by, file_digest FROM "
                "export_review")
    assert (file_name, by, digest) == (made["file_name"], "Dafina",
                                       found["digest"])


def test_a_deleted_row_is_not_approved(engine, five, tmp_path):
    made = written(engine, tmp_path)
    edited(made["path"], lambda sheet, _: sheet.delete_rows(
        line_of(sheet, "Kay Lang")))
    found = approve(engine, made, tmp_path)
    assert [row[0] for row in approved(engine)] == ["nina@gut-muster.example"]
    assert found["counts"]["removed_by_the_reviewer"] == 1


def test_the_anrede_the_person_put_right_is_the_one_taken(engine, five,
                                                          tmp_path):
    made = written(engine, tmp_path)

    def put_right(sheet, _):
        sheet.cell(line_of(sheet, "Kay Lang"),
                   export.KOPF.index("Anrede") + 1).value = " Herr  Lang "
    edited(made["path"], put_right)
    approve(engine, made, tmp_path)
    anrede = {row[0]: row[1] for row in approved(engine)}
    assert anrede["kay@kay-muster.example"] == "Herr Lang"


def test_a_row_taken_from_the_impressum_sheet_is_approved_apart(
        engine, five, tmp_path):
    made = written(engine, tmp_path)
    [emil] = lines_of(made["path"], "Nur Impressum-PLZ")

    def taken(sheet, book):
        sheet.append([emil[name] for name in export.KOPF])
    edited(made["path"], taken)
    found = approve(engine, made, tmp_path)
    assert found["counts"]["from_impressum_only"] == 1
    assert found["counts"]["accepted"] == 3
    assert emil["E-Mail"] in {row[0] for row in approved(engine)}


def test_the_address_is_read_in_any_case(engine, five, tmp_path):
    made = written(engine, tmp_path)

    def shouted(sheet, _):
        cell = sheet.cell(line_of(sheet, "Nina Muster"),
                          export.KOPF.index("E-Mail") + 1)
        cell.value = f"  {cell.value.upper()} "
    edited(made["path"], shouted)
    approve(engine, made, tmp_path)
    assert "nina@gut-muster.example" in {row[0] for row in approved(engine)}


# ------------------------------------------------------- what is refused

def _from_catch_all(sheet, _):
    add_line(sheet, Person="Cora Muster", Anrede="Frau Muster",
             E_Mail="cora@offen-muster.example")


def _contacted(sheet, _):
    add_line(sheet, Person="Dora Muster", Anrede="Frau Muster",
             E_Mail="dora@gesendet-muster.example")


def _by_hand(sheet, _):
    add_line(sheet, Person="Neu Muster", Anrede="Herr Muster",
             E_Mail="neu@neu-muster.example")


def _no_anrede(sheet, _):
    sheet.cell(line_of(sheet, "Kay Lang"),
               export.KOPF.index("Anrede") + 1).value = "  "


def _twice(sheet, _):
    line = [cell.value for cell in sheet[line_of(sheet, "Nina Muster")]]
    sheet.append(line)


def _no_address(sheet, _):
    sheet.cell(line_of(sheet, "Kay Lang"),
               export.KOPF.index("E-Mail") + 1).value = None


@pytest.mark.parametrize("change, why", [
    (_from_catch_all, "Catch-all"),
    (_contacted, "Schon angeschrieben"),
    (_by_hand, "not in this export"),
    (_no_anrede, "the Anrede is empty"),
    (_twice, "in the file twice"),
    (_no_address, "no address"),
])
def test_one_row_that_cannot_go_refuses_the_whole_file(engine, five,
                                                       tmp_path, change,
                                                       why):
    made = written(engine, tmp_path)
    edited(made["path"], change)
    with pytest.raises(review.ReviewRefused, match=why):
        approve(engine, made, tmp_path)
    assert one(engine, "SELECT count(*) FROM export_review") == 0
    assert one(engine, "SELECT count(*) FROM export_review_row") == 0


def test_an_approval_needs_a_name(engine, five, tmp_path):
    made = written(engine, tmp_path)
    with pytest.raises(review.ReviewRefused, match="--by"):
        approve(engine, made, tmp_path, by="  ")


@pytest.mark.parametrize("file_name", [
    "../IT-Liste.xlsx", "nowhere.xlsx", "..\\..\\x.xlsx"])
def test_only_a_file_in_the_exports_folder(engine, five, tmp_path,
                                           file_name):
    made = written(engine, tmp_path)
    (tmp_path / export.FOLDER.parent / "IT-Liste.xlsx").write_bytes(
        made["path"].read_bytes())
    with pytest.raises(review.ReviewRefused, match="not a file in"):
        approve(engine, made, tmp_path, file_name=file_name)


def test_a_csv_list_is_not_reviewed(engine, five, tmp_path):
    made = written(engine, tmp_path, fmt="csv")
    with pytest.raises(review.ReviewRefused, match="Excel"):
        approve(engine, made, tmp_path)


def test_a_sheet_without_its_columns_is_refused(engine, five, tmp_path):
    made = written(engine, tmp_path)
    edited(made["path"], lambda sheet, _: sheet.delete_cols(
        export.KOPF.index("Anrede") + 1))
    with pytest.raises(review.ReviewRefused, match="no column Anrede"):
        approve(engine, made, tmp_path)


# ---------------------------------------------------- the file afterwards

def test_a_file_changed_after_its_approval_is_no_longer_approved(
        engine, five, tmp_path):
    made = written(engine, tmp_path)
    found = approve(engine, made, tmp_path)
    with engine.begin() as connection:
        same = review.unchanged(connection, found["review"], tmp_path)
    assert same["export_id"] == made["id"] and same["profile"] == "it"
    edited(made["path"], _no_anrede)
    with engine.begin() as connection, pytest.raises(
            review.ReviewRefused, match="changed after it was approved"):
        review.unchanged(connection, found["review"], tmp_path)
    made["path"].unlink()
    with engine.begin() as connection, pytest.raises(
            review.ReviewRefused, match="is gone"):
        review.unchanged(connection, found["review"], tmp_path)


def test_the_fingerprint_changes_with_the_file(tmp_path):
    path = tmp_path / "a.xlsx"
    path.write_bytes(b"one")
    first = review.digest(path)
    assert first.startswith("sha256:") and len(first) == 7 + 64
    path.write_bytes(b"two")
    assert review.digest(path) != first
