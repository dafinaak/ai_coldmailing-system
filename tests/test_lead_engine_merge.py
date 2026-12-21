"""Firms merged on strong evidence, and taken apart (phase 5, step 5).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V3; AGENTS.md, "Identiteti
i firmës", 15.12.2026. Every firm here is invented.

What the tests guard (the proofs of step 5):

- two KGs with the same general partner are not merged;
- the older firm stays the primary;
- undoing gives back the database as it was (counted before and after);
- nothing is moved;
- a pair a person undid or rejected is never merged again by the machine.
"""
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (discovery, impressum_rules, impressum_store, merge,
                         pages)
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
A, B, C = "f-00000000000a", "f-00000000000b", "f-00000000000c"


def impressum(firm, register="Amtsgericht Hannover HRB 123456",
              street="Lindenstraße 5", place="30159 Hannover", extra=""):
    return (f"<html><body><h1>Impressum</h1><p>{firm}<br>{street}<br>"
            f"{place}</p><p>Geschäftsführer: Jörg Weiß</p>{extra}"
            f"<p>{register}</p></body></html>")


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    yield engine
    engine.dispose()


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def firm(engine, uid, domain, days_ago, **fields):
    names = ", ".join(["firma_uid", "kennung", "domain", "first_seen",
                       *fields])
    marks = ", ".join([":uid", ":kennung", ":domain", ":seen",
                       *(f":{name}" for name in fields)])
    sql(engine, f"INSERT INTO company ({names}) VALUES ({marks})", uid=uid,
        kennung=domain or uid, domain=domain,
        seen=NOV - timedelta(days=days_ago), **fields)


def read(engine, domain, html):
    page = pages.Page(domain=domain, url=f"https://{domain}/impressum",
                      kind="impressum", origin="live", html=html,
                      fetched_at=NOV)
    with engine.begin() as connection:
        run = discovery.start_run(connection, impressum_store.SOURCE,
                                  f"test-{domain}", {})
        page_id, _ = pages.store(connection, page)
        impressum_store.write(connection, page_id, page,
                              impressum_rules.read(html, domain=domain), run)


def apply(engine):
    with engine.begin() as connection:
        return merge.apply(connection)


def plan(engine):
    with engine.begin() as connection:
        return merge.plan(connection)


def merged_into(engine):
    return dict(sql(engine, "SELECT firma_uid, merged_into FROM company"))


def merges(engine):
    return sql(engine, "SELECT * FROM company_merge ORDER BY id")


def two_gmbh_sites(engine):
    """One GmbH with two websites: the older one was seen first."""
    firm(engine, A, "beispiel-it.de", days_ago=10)
    firm(engine, B, "beispiel-it-hannover.de", days_ago=300)
    read(engine, "beispiel-it.de", impressum("Beispiel IT GmbH"))
    read(engine, "beispiel-it-hannover.de", impressum("Beispiel IT GmbH"))


# ------------------------------------------------------------------ keys

@pytest.mark.parametrize("one, other", [
    ("Amtsgericht Hannover", "AG Hannover"),
    ("Amtsgericht Hannover", "Registergericht: Amtsgericht Hannover"),
    ("Amtsgericht Charlottenburg (Berlin)", "Amtsgericht Berlin-Charlottenburg"),
    ("Amtsgericht Charlottenburg", "Amtsgericht Berlin (Charlottenburg)"),
    ("Amtsgericht Düsseldorf", "Amtsgericht Duesseldorf"),
])
def test_one_court_written_two_ways_is_one_court(one, other):
    assert merge.court_key(one) == merge.court_key(other)


def test_the_keys_stay_strict():
    assert merge.court_key("Amtsgericht Hannover") != merge.court_key(
        "Amtsgericht Hildesheim")
    assert merge.court_key("Amtsgericht") is None
    assert merge.number_key("HRB 12345 B") == "HRB12345B"
    assert merge.number_key("HRB 12345") != merge.number_key("HRB 12345 B")


@pytest.mark.parametrize("number, form, fitting", [
    ("HRB 1", "GmbH", True), ("HRB 1", "UG (haftungsbeschränkt)", True),
    ("HRB 1", "AG", True), ("HRA 1", "GmbH & Co. KG", True),
    ("HRA 1", "e.K.", True), ("PR 1", "PartG mbB", True),
    ("GnR 1", "eG", True),
    ("HRB 1", "GmbH & Co. KG", False), ("HRB 1", "KG", False),
    ("HRA 1", "GmbH", False), ("HRB 1", None, False),
])
def test_the_kind_of_register_has_to_fit_the_legal_form(number, form,
                                                        fitting):
    assert merge.fits(number, form) is fitting


# -------------------------------------------------------------- register

def test_one_gmbh_with_two_websites_becomes_one_firm(engine):
    two_gmbh_sites(engine)
    assert apply(engine) == {"merge_register": 1}
    assert merged_into(engine) == {A: B, B: None}      # B was seen first
    row, = merges(engine)
    assert (row.primary_uid, row.merged_uid, row.status, row.evidence_kind,
            row.decided_by) == (B, A, "merged", "register", "auto")
    assert row.decided_at is not None
    assert row.evidence["number_key"] == "HRB123456"
    assert row.evidence["merged_by"] == "auto"
    assert {r["domain"] for r in row.evidence["readings"]} == {
        "beispiel-it.de", "beispiel-it-hannover.de"}
    with engine.begin() as connection:
        assert merge.chain(connection) == {A: B, B: B}


def test_two_kgs_with_the_same_general_partner_are_only_proposed(engine):
    partner = ("Persönlich haftende Gesellschafterin: Beispiel Verwaltungs "
               "GmbH, Amtsgericht Hannover HRB 5678")
    firm(engine, A, "alpha-kg.de", days_ago=10)
    firm(engine, B, "beta-kg.de", days_ago=20)
    read(engine, "alpha-kg.de", impressum(
        "Alpha Beispiel GmbH & Co. KG", register=partner))
    read(engine, "beta-kg.de", impressum(
        "Beta Beispiel GmbH & Co. KG", register=partner))
    found = plan(engine)
    assert [a["action"] for a in found] == ["propose"]
    assert apply(engine) == {"propose_register": 1}
    assert merged_into(engine) == {A: None, B: None}
    row, = merges(engine)
    assert (row.status, row.decided_at) == ("proposed", None)
    assert row.evidence["rule"] == merge.NOT_FITTING
    assert apply(engine) == {"waiting_register": 1}
    assert len(merges(engine)) == 1


def test_the_same_number_at_another_court_is_no_evidence(engine):
    firm(engine, A, "alpha.de", days_ago=10)
    firm(engine, B, "beta.de", days_ago=20)
    read(engine, "alpha.de", impressum("Alpha GmbH"))
    read(engine, "beta.de", impressum(
        "Beta GmbH", register="Amtsgericht Hildesheim HRB 123456"))
    assert plan(engine) == [] and apply(engine) == {}


def test_a_page_not_sure_of_its_firm_is_no_evidence(engine):
    firm(engine, A, "alpha.de", days_ago=10)
    firm(engine, B, "beta.de", days_ago=20)
    read(engine, "alpha.de", impressum("Alpha GmbH"))
    read(engine, "beta.de", impressum(
        "Alpha GmbH", extra="<p>Andere Beispiel Consulting GmbH<br>"
                            "Geschäftsführer: Peter Anders</p>"))
    assert plan(engine) == [] and merged_into(engine) == {A: None, B: None}


def test_a_firm_merged_before_counts_through_its_primary(engine):
    two_gmbh_sites(engine)
    firm(engine, C, "beispiel-it-hamburg.de", days_ago=400)
    sql(engine, "UPDATE company SET merged_into = :c WHERE firma_uid = :b",
        c=C, b=B)
    apply(engine)
    assert merged_into(engine) == {A: C, B: C, C: None}
    row, = merges(engine)
    assert (row.primary_uid, row.merged_uid) == (C, A)


# ---------------------------------------------------------------- domain

def test_a_firm_without_a_domain_whose_website_is_another_firms(engine):
    firm(engine, A, None, days_ago=300, website="https://www.beispiel.de/x")
    firm(engine, B, "beispiel.de", days_ago=5)
    assert apply(engine) == {"merge_domain": 1}
    assert merged_into(engine) == {A: None, B: A}
    row, = merges(engine)
    assert row.evidence["domain"] == "beispiel.de"
    assert sql(engine, "SELECT domain FROM company WHERE firma_uid = :a",
               a=A)[0][0] is None          # nothing is moved, not the domain


def test_a_platform_website_is_no_evidence(engine):
    firm(engine, A, None, days_ago=300,
         website="https://www.facebook.com/beispiel")
    firm(engine, B, "facebook.com", days_ago=5)
    assert plan(engine) == []


def test_a_domain_only_a_source_row_shows_is_only_proposed(engine):
    firm(engine, A, None, days_ago=300)
    firm(engine, B, "beispiel.de", days_ago=5)
    sql(engine, "INSERT INTO source_record (source, source_id, firma_uid, "
                "domain, raw) VALUES ('history', 'h-1', :a, 'beispiel.de', "
                "'{}')", a=A)
    assert apply(engine) == {"propose_domain": 1}
    assert merged_into(engine) == {A: None, B: None}


# ------------------------------------------------------ nothing is moved

def test_nothing_is_moved(engine):
    two_gmbh_sites(engine)        # the readings wrote the heads of both
    tables = ("person", "source_record", "email", "profile_result", "page")
    before = {t: sql(engine, f"SELECT * FROM {t} ORDER BY 1") for t in tables}
    assert {row.firma_uid for row in before["person"]} == {A, B}
    apply(engine)
    assert {t: sql(engine, f"SELECT * FROM {t} ORDER BY 1")
            for t in tables} == before


def test_a_second_run_changes_nothing(engine):
    two_gmbh_sites(engine)
    apply(engine)
    before = (merged_into(engine), merges(engine))
    assert apply(engine) == {"one_firm_register": 1}
    assert (merged_into(engine), merges(engine)) == before


# ---------------------------------------------------------------- undo

def test_undoing_gives_back_the_database_as_it_was(engine):
    two_gmbh_sites(engine)
    companies_before = sql(engine, "SELECT * FROM company ORDER BY 1")
    apply(engine)
    row, = merges(engine)
    with engine.begin() as connection:
        assert merge.undo(connection, row.id, "Dafina", "two firms") == {
            "merge_id": row.id, "primary": B, "active_again": A}
    assert sql(engine, "SELECT * FROM company ORDER BY 1") == companies_before
    undone, = merges(engine)
    assert (undone.status, undone.decided_by, undone.undone_reason) == (
        "undone", "Dafina", "two firms")
    assert undone.undone_at is not None
    assert undone.evidence["merged_by"] == "auto"


def test_a_pair_a_person_undid_is_never_merged_again(engine):
    two_gmbh_sites(engine)
    apply(engine)
    with engine.begin() as connection:
        merge.undo(connection, merges(engine)[0].id, "Dafina", "two firms")
    assert apply(engine) == {"held_back_register": 1}
    assert merged_into(engine) == {A: None, B: None}


def test_undoing_needs_who_and_why_and_a_merge_in_force(engine):
    two_gmbh_sites(engine)
    apply(engine)
    merge_id = merges(engine)[0].id
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="who does it and why"):
        merge.undo(connection, merge_id, "Dafina", " ")
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="no merge"):
        merge.undo(connection, merge_id + 99, "Dafina", "x")
    with engine.begin() as connection:
        merge.undo(connection, merge_id, "Dafina", "x")
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="undone, not in force"):
        merge.undo(connection, merge_id, "Dafina", "x")


# ---------------------------------------------------------------- guard

def test_a_run_that_changes_more_than_its_merges_writes_nothing(
        engine, monkeypatch):
    two_gmbh_sites(engine)
    write = merge._write_merge

    def also_a_field(connection, *args, **kwargs):
        connection.execute(sa.text(
            "UPDATE company SET trading_name = 'Anders' WHERE firma_uid = "
            ":b"), {"b": B})
        return write(connection, *args, **kwargs)
    monkeypatch.setattr(merge, "_write_merge", also_a_field)
    with pytest.raises(merge.MergeRefused, match="own fields"):
        apply(engine)
    assert merged_into(engine) == {A: None, B: None}
    assert merges(engine) == []
