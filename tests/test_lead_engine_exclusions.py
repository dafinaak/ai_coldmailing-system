"""Phase 7: who is left out of a list (lead_engine/exclusions.py;
21.12.2026).

What it promises: the blocklist of /domains drops a firm with everything
below its domain, and an address exactly, as the old chain does; the Lead
Engine's own blocklist drops too; whoever unsubscribed - under any of their
addresses - or bounced is dropped; whoever was written to, by Instantly or
by an old campaign, goes to "contacted"; whoever is on another list goes to
"listed", but a list written again keeps its own people; a person on a
Prozess list leaves the Beratung list, never the other way round. Without
the blocklist no list is written. Every firm, person and address here is
invented; the domains end in ".example".
"""
from openpyxl import Workbook
import pytest

from lead_engine import exclusions, instantly_history, search
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, blocked, days_ago, engine, firm, head, judged, one, ready, sent,
    sql)
from tests.test_lead_engine_search import a_firm

KOPF = ["Nr", "Firma", "Person", "Position", "E-Mail", "Anrede", "Hinweis",
        "Telefon (Person)", "Telefon (Firma)", "Webseite"]


def run(engine, context=None, profile=None, search_id=None, **raw):
    raw.setdefault("profiles", [profile or "it"])
    filters = search.parse_filters(raw)
    with engine.begin() as connection:
        return search.run(connection, filters,
                          context or exclusions.Context([]),
                          profile=profile, search_id=search_id)


def sheets(result) -> dict:
    return {row.person: (row.sheet, row.reason) for row in
            [*result.rows, *result.dropped]}


def person_of(engine, uid) -> int:
    return one(engine, "SELECT id FROM person WHERE firma_uid = :uid "
                       "ORDER BY id LIMIT 1", uid=uid)


def an_export(engine, person, name="Zona 30 IT", profile="it",
              search_id=None, sheet="send", address=None):
    export = one(engine, "INSERT INTO export (search_id, name, profile, "
                         "filters, file_name, format, counts, freshness) "
                         "VALUES (:search, :name, :profile, '{}', 'x.xlsx', "
                         "'xlsx', '{}', '{}') RETURNING id",
                 search=search_id, name=name, profile=profile)
    sql(engine, "INSERT INTO export_row (export_id, sheet, person_id, "
                "address) VALUES (:export, :sheet, :person, :address)",
        export=export, sheet=sheet, person=person, address=address)
    return export


def a_list(folder, name, rows, header=KOPF):
    book = Workbook()
    sheet = book.active
    sheet.title = "Versandfertig"
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    book.create_sheet("Zur Kontrolle").append(["Firma", "Person"])
    book.save(folder / name)


# ------------------------------------------------------------ blocklist

def test_the_blocklist_drops_like_the_old_chain(engine):
    a_firm(engine, "Gesperrt Muster", first="Anna")
    under = a_firm(engine, "Unter Muster", first="Bert")
    sql(engine, "UPDATE company SET website = 'https://www.shop.unter-"
                "muster.example/kontakt' WHERE firma_uid = :uid", uid=under)
    a_firm(engine, "Nicht Gesperrt Muster", first="Cora")
    a_firm(engine, "Optout Muster", first="Dora")
    mail = firm(engine, "Post Muster", "post-muster.example")
    ready(engine, mail)
    emil = head(engine, mail, "Emil", "Muster")
    address(engine, "emil@post-mail.example", mail, emil, status="valid",
            checked_by="reacher")
    context = exclusions.Context([
        {"domain": "gesperrt-muster.example", "email": ""},
        {"domain": "*.unter-muster.example", "email": ""},
        {"domain": "", "email": "Dora@Optout-Muster.example"},
        {"domain": "post-mail.example", "email": ""}])
    result = run(engine, context)
    assert sheets(result) == {
        "Anna Muster": ("dropped", "blocklist: domain"),
        "Bert Muster": ("dropped", "blocklist: domain"),
        "Cora Muster": ("send", ""),
        "Dora Muster": ("dropped", "blocklist: address"),
        "Emil Muster": ("dropped", "blocklist: domain of the address")}
    assert result.counts["dropped_blocklist"] == 4
    assert result.counts["sheet_send"] == 1
    assert result.freshness["blocklist_entries"] == 4


def test_the_lead_engines_own_blocklist_drops_too(engine):
    a_firm(engine, "Domain Muster", first="Anna")
    blocked(engine, "domain", "domain-muster.example")
    a_firm(engine, "Adresse Muster", first="Bert")
    blocked(engine, "email", "bert@adresse-muster.example")
    main = a_firm(engine, "Haupt Muster", first="Cora")
    part = firm(engine, "Teil Muster", "teil-muster.example",
                merged_into=main)
    blocked(engine, "company", part)
    a_firm(engine, "Frei Muster", first="Dora")
    assert sheets(run(engine)) == {
        "Anna Muster": ("dropped", "blocklist: domain"),
        "Bert Muster": ("dropped", "blocklist: address"),
        "Cora Muster": ("dropped", "blocklist: firm"),
        "Dora Muster": ("send", "")}


# ------------------------------------------------------------ Instantly

def test_unsubscribed_under_any_address_and_bounced_are_dropped(engine):
    uid = a_firm(engine, "Abmelde Muster", first="Anna")
    address(engine, "a.muster@abmelde-muster.example", uid,
            person_of(engine, uid), status="invalid")
    sent(engine, "a.muster@abmelde-muster.example", event="unsubscribed")
    a_firm(engine, "Bounce Muster", first="Bert")
    sent(engine, "bert@bounce-muster.example", event="bounced")
    a_firm(engine, "Gut Muster", first="Cora")
    result = run(engine)
    assert sheets(result) == {"Anna Muster": ("dropped", "unsubscribed"),
                              "Bert Muster": ("dropped", "bounced"),
                              "Cora Muster": ("send", "")}
    assert result.counts["dropped_unsubscribed"] == 1
    assert result.counts["dropped_bounced"] == 1


def test_whoever_was_written_to_goes_to_contacted(engine):
    a_firm(engine, "Gesendet Muster", first="Anna")
    sent(engine, "anna@gesendet-muster.example", campaign="c-7",
         at=days_ago(400))
    other = a_firm(engine, "Andere Muster", first="Bert")
    address(engine, "b.muster@andere-muster.example", other,
            person_of(engine, other), origin="history", status="invalid")
    sent(engine, "b.muster@andere-muster.example")
    a_firm(engine, "Alt Muster", first="Cora")
    context = exclusions.Context(
        [], contacted=frozenset({"cora@alt-muster.example"}))
    found = sheets(run(engine, context))
    assert found["Anna Muster"][0] == "contacted"
    assert found["Anna Muster"][1].startswith("Instantly: c-7, ")
    assert found["Bert Muster"][0] == "contacted"
    assert "b.muster@andere-muster.example" in found["Bert Muster"][1]
    assert found["Cora Muster"] == (
        "contacted", "Frühere Kampagne (cora@alt-muster.example)")


def test_the_freshness_of_what_was_read_is_kept(engine):
    a_firm(engine, "Frisch Muster")
    assert run(engine).freshness["instantly_read_at"] is None
    with engine.begin() as connection:
        instantly_history.note_read(connection, "test", {"leads": 3,
                                                         "note": "x"})
    assert run(engine).freshness["instantly_read_at"] is not None


# ---------------------------------------------------------------- lists

def test_an_earlier_export_moves_a_person_to_listed(engine):
    listed = a_firm(engine, "Liste Muster", first="Anna")
    an_export(engine, person_of(engine, listed))
    by_address = a_firm(engine, "Adresse Muster", first="Bert")
    an_export(engine, None, address="bert@adresse-muster.example")
    apart = a_firm(engine, "Neben Muster", first="Cora")
    an_export(engine, person_of(engine, apart), sheet="catch_all")
    found = sheets(run(engine))
    assert found["Anna Muster"][0] == "listed"
    assert found["Anna Muster"][1].startswith("Export Zona 30 IT (")
    assert found["Bert Muster"][0] == "listed"
    assert found["Cora Muster"] == ("send", "")


def test_a_list_written_again_keeps_its_people(engine):
    uid = a_firm(engine, "Wieder Muster", first="Anna")
    saved = one(engine, "INSERT INTO search (name, filters) VALUES "
                        "('Zona 30', '{}') RETURNING id")
    export = an_export(engine, person_of(engine, uid), search_id=saved)
    result = run(engine, search_id=saved)
    [row] = result.rows
    assert row.sheet == "send"
    assert row.hints == [f"Schon im Export Nr. {export} derselben Suche "
                         f"({days_ago(0):%d.%m.%Y})"]
    assert run(engine).rows[0].sheet == "listed"


def test_prozess_keeps_the_person_and_beratung_gives_them_up(engine):
    uid = a_firm(engine, "Beide Muster", industry="prozess", first="Anna")
    judged(engine, uid, "unternehmensberater", "yes")
    person = person_of(engine, uid)
    an_export(engine, person, name="Zona 30 Prozess", profile="prozess")
    [row] = run(engine, profile="unternehmensberater").rows
    assert (row.sheet, row.reason) == (
        "prozess", f"Prozess: Export Zona 30 Prozess ({days_ago(0):%d.%m.%Y})")

    sql(engine, "DELETE FROM export_row")
    an_export(engine, person, name="Zona 30 Beratung",
              profile="unternehmensberater")
    [row] = run(engine, profile="prozess").rows
    assert row.sheet == "send"
    assert row.hints[0].startswith("Auch auf einer Beratung-Liste (Export "
                                   "Zona 30 Beratung")


def test_the_lists_of_the_old_chain_count(engine, tmp_path):
    a_firm(engine, "Liste Muster", first="Anna")
    a_firm(engine, "Name Muster", first="Bert")
    berater = a_firm(engine, "Berater Muster", industry="unternehmensberater",
                     first="Cora")
    a_list(tmp_path, "IT-Liste-Emails-Zona30-FERTIG-20261001-1200.xlsx", [
        [1, "Liste Muster", "Dr. Anna Muster", "GF",
         "ANNA@liste-muster.example", "Frau Dr. Muster", "", "", "",
         "liste-muster.example"],
        [2, "Name Muster", "Bert Muster", "GF", "b.alt@name-muster.example",
         "Herr Muster", "", "", "", "https://www.name-muster.example/"]])
    a_list(tmp_path, "Prozess-Liste-Emails-Zonat-30-39-20261101-1200.xlsx", [
        [1, "Berater Muster", "Cora Muster", "GF",
         "cora@berater-muster.example", "Frau Muster", "", "", "",
         "berater-muster.example"]])
    (tmp_path / "IT-Liste-Emails-Zona30-ENTWURF.xlsx").write_bytes(b"nope")
    context = exclusions.load_context(tmp_path, blocklist=lambda d: [],
                                      contacted=lambda d: set())
    assert context.list_files == (
        "IT-Liste-Emails-Zona30-FERTIG-20261001-1200.xlsx",
        "Prozess-Liste-Emails-Zonat-30-39-20261101-1200.xlsx")
    found = sheets(run(engine, context))
    assert found["Anna Muster"] == (
        "listed", "Liste IT-Liste-Emails-Zona30-FERTIG-20261001-1200.xlsx")
    assert found["Bert Muster"][0] == "listed"
    [row] = run(engine, context, profile="unternehmensberater").rows
    assert (row.firma_uid, row.sheet) == (berater, "prozess")


# ------------------------------------------------- what cannot be read

def test_without_the_blocklist_no_list_is_written(tmp_path):
    def broken(daten_dir):
        raise OSError("the base of the blocklist does not answer")
    with pytest.raises(exclusions.ExclusionsRefused, match="blocklist"):
        exclusions.load_context(tmp_path, blocklist=broken,
                                contacted=lambda d: set())
    with pytest.raises(exclusions.ExclusionsRefused, match="campaigns"):
        exclusions.load_context(tmp_path, blocklist=lambda d: [],
                                contacted=broken)


def test_a_list_that_cannot_be_read_stops_the_export(tmp_path):
    (tmp_path / "IT-Liste-Emails-Zona30-FERTIG-20261001-1200.xlsx"
     ).write_bytes(b"not a workbook")
    with pytest.raises(exclusions.ExclusionsRefused, match="cannot be read"):
        exclusions.old_lists(tmp_path)
    a_list(tmp_path, "IT-Liste-Emails-Zona30-FERTIG-20261001-1200.xlsx",
           [[1, "Muster"]], header=["Nr", "Firma"])
    with pytest.raises(exclusions.ExclusionsRefused, match="E-Mail"):
        exclusions.old_lists(tmp_path)


def test_the_live_blocklist_is_read_with_the_old_chains_function(
        tmp_path, monkeypatch):
    import pipeline.config
    asked = []
    monkeypatch.setattr(pipeline.config, "lade_globale_sperrlisten_eintraege",
                        lambda daten_dir: asked.append(daten_dir) or [
                            {"domain": "x.example", "email": ""}])
    context = exclusions.load_context(tmp_path, contacted=lambda d: set())
    assert asked == [tmp_path]
    assert context.blocklist == [{"domain": "x.example", "email": ""}]


def test_without_runs_the_old_chain_is_not_asked(tmp_path, monkeypatch):
    import pipeline.dedupe

    def never(*args, **kwargs):
        raise AssertionError("asked")
    monkeypatch.setattr(pipeline.dedupe, "_bekannte_emails", never)
    assert exclusions.old_contacted(tmp_path) == set()


@pytest.mark.parametrize("name, key", [
    ("Dr. Anna Muster", "anna muster"),
    ("Prof. Dr.-Ing. Bert  Muster-Lang", "bert muster lang"),
    ("Herr Cora Muster", "cora muster"),
])
def test_names_are_compared_without_titles(name, key):
    assert exclusions.person_key(name) == key
