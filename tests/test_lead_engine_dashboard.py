"""Phase 7: what the pages read and keep (lead_engine/dashboard.py,
lead_engine/saved.py; 21.12.2026).

What it promises: the overview counts at the moment it is asked and says
what is missing with the command that does it, never starting it; a firm is
shown once, with what its merged rows know; a page reads in a transaction
that cannot write; a saved search is never deleted, only put aside; only
the exclusions added by hand are taken out on the page. Every firm, person
and address here is invented; the domains end in ".example".
"""
import json

import pytest
import sqlalchemy as sa

from lead_engine import dashboard, saved, search
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, days_ago, engine, firm, head, one, ready, sent, sql)
from tests.test_lead_engine_search import a_firm, source

DIGEST = "sha256:" + "0" * 64


def a_page(engine, domain):
    sql(engine, "INSERT INTO page (domain, url, kind, origin, http_status, "
                "content_digest, html_gzip, html_bytes, fetched_at) VALUES "
                "(:domain, :url, 'impressum', 'live', 200, :digest, '\\x00', "
                "1, now())",
        domain=domain, url=f"https://{domain}/impressum", digest=DIGEST)


@pytest.fixture
def three(engine):
    names = {"good": a_firm(engine, "Gut Muster", first="Anna"),
             "stale": a_firm(engine, "Alt Muster", first="Bert",
                             when=days_ago(100))}
    names["headless"] = firm(engine, "Leer Muster", "leer-muster.example")
    ready(engine, names["headless"])
    names["part"] = firm(engine, "Teil Muster", "teil-muster.example",
                         merged_into=names["good"])
    source(engine, names["part"], "osm", "30159")
    a_page(engine, "teil-muster.example")
    sql(engine, "INSERT INTO job_item (job_kind, job_key, item_key, status, "
                "result) VALUES ('impressum_ai', 'run-1', 'a', 'done', "
                "CAST(:result AS jsonb))",
        result=json.dumps({"cost_usd": 0.0125}))
    return names


# ----------------------------------------------------------- overview

def test_the_overview_counts_now(engine, three):
    with dashboard.reading(engine) as connection:
        found = dashboard.overview(connection)
    assert found["firms"] == {"active": 3, "merged": 1, "with_site": 3,
                              "with_pages": 1, "with_heads": 2}
    assert found["ready"] == {"it": 3, "prozess": 0,
                              "unternehmensberater": 0}
    assert [(row["role_group"], row["active"]) for row in found["people"]
            ] == [("managing_director", 2)]
    assert found["emails"]["ready"] == 1
    assert found["emails"]["by_status"] == {"valid": 2}
    assert [(row["source"], row["firms"]) for row in found["sources"]] == [
        ("osm", 1)]
    assert [(row["job_kind"], float(row["usd"])) for row in found["ai"]] == [
        ("impressum_ai", 0.0125)]
    assert found["google_places"] == 0
    assert found["waiting"] == {"heads_without_ready_address": 1,
                                "ready_firms_without_head": 1,
                                "stale_addresses": 1}
    said = dict(found["missing"])
    assert said["1 ready firms without a head."].startswith(
        "python werkzeuge/lead-engine-impressum.py fetch")
    assert said["The history of Instantly was never read."] == (
        "python werkzeuge/lead-engine-emails.py instantly-history")


def test_an_empty_base_says_what_to_do_first(engine):
    with dashboard.reading(engine) as connection:
        found = dashboard.overview(connection)
    assert found["firms"]["active"] == 0
    assert found["missing"][0] == (
        "No firm is judged ready for a profile yet.",
        dashboard.COMMANDS["profiles"])


def test_a_page_cannot_write(engine):
    with pytest.raises(sa.exc.DBAPIError, match="read-only"):
        with dashboard.reading(engine) as connection:
            connection.execute(sa.text(
                "INSERT INTO search (name, filters) VALUES ('x', '{}')"))
    assert one(engine, "SELECT count(*) FROM search") == 0


# ---------------------------------------------------------------- firm

def test_a_firm_is_shown_once_with_its_merged_rows(engine, three):
    sent(engine, "anna@gut-muster.example", campaign="c-9")
    with dashboard.reading(engine) as connection:
        by_part = dashboard.firm(connection, three["part"])
        missing = dashboard.firm(connection, "f-nothing")
    assert missing is None
    assert by_part["firma_uid"] == three["good"]
    assert by_part["company"]["trading_name"] == "Gut Muster"
    assert [part["firma_uid"] for part in by_part["parts"]] == [
        three["part"]]
    assert [s["source"] for s in by_part["sources"]] == ["osm"]
    [person] = by_part["people"]
    assert person["full_name"] == "Anna Muster"
    assert [e["address"] for e in person["emails"]] == [
        "anna@gut-muster.example"]
    assert {(p["profile"], p["result"], p["current"])
            for p in by_part["profiles"]} == {
        ("it", "yes", True), ("not_automation_provider", "yes", True)}
    assert [(e["event"], e["campaign_id"]) for e in by_part["events"]] == [
        ("sent", "c-9")]


# ------------------------------------------------------ saved searches

def test_a_saved_search_is_put_aside_never_deleted(engine):
    filters = search.parse_filters({"profiles": ["it"],
                                    "region": {"mode": "prefix",
                                               "prefix": "30"}})
    with dashboard.writing(engine) as connection:
        first = saved.save(connection, "  Zona   30 ", filters, "dafina")
        with pytest.raises(saved.Refused, match="exists already"):
            saved.save(connection, "Zona 30", filters, "dafina")
        second = saved.save(connection, "Zona 31", filters, "dafina")
    with dashboard.writing(engine) as connection:
        saved.archive(connection, first)
        with pytest.raises(saved.Refused):
            saved.archive(connection, 999)
    with dashboard.reading(engine) as connection:
        active = saved.searches(connection)
        aside = saved.searches(connection, archived=True)
        kept = saved.one(connection, first)
    assert [row["id"] for row in active] == [second]
    assert [row["name"] for row in aside] == ["Zona 30"]
    assert search.parse_filters(kept["filters"]) == filters
    with dashboard.writing(engine) as connection:
        saved.archive(connection, first, back=True)
    assert one(engine, "SELECT count(*) FROM search "
                       "WHERE archived_at IS NULL") == 2


@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
def test_a_search_needs_a_plain_name(engine, name):
    filters = search.parse_filters({"profiles": ["it"]})
    with dashboard.writing(engine) as connection:
        with pytest.raises(saved.Refused):
            saved.save(connection, name, filters)


# ---------------------------------------------------------- exclusions

def test_only_what_was_added_by_hand_is_taken_out_here(engine):
    uid = a_firm(engine, "Haupt Muster")
    part = firm(engine, "Teil Muster", "teil-muster.example",
                merged_into=uid)
    sql(engine, "INSERT INTO suppression_list (kind, value, reason, source) "
                "VALUES ('domain', 'alt-muster.example', 'old', 'test')")
    with dashboard.writing(engine) as connection:
        domain = saved.add_exclusion(
            connection, "domain", "https://www.Neu-Muster.example/x",
            "asked not to be written to", "dafina")
        email = saved.add_exclusion(connection, "email",
                                    " Max@Neu-Muster.example ",
                                    "unsubscribed by phone", "dafina")
        company = saved.add_exclusion(connection, "company", part,
                                      "a customer already", "dafina")
        with pytest.raises(saved.Refused, match="already"):
            saved.add_exclusion(connection, "domain", "neu-muster.example",
                                "twice", "dafina")
    with dashboard.reading(engine) as connection:
        entries = {row["id"]: row for row in saved.exclusions(connection)}
    assert entries[domain]["value"] == "neu-muster.example"
    assert entries[email]["value"] == "max@neu-muster.example"
    assert entries[company]["value"] == uid
    assert entries[domain]["added_by"] == "dafina"
    assert entries[domain]["source"] == "manual"
    other = next(key for key, row in entries.items()
                 if row["source"] != "manual")
    with dashboard.writing(engine) as connection:
        with pytest.raises(saved.Refused, match="comes from test"):
            saved.remove_exclusion(connection, other)
        assert saved.remove_exclusion(connection, email)["value"] == (
            "max@neu-muster.example")
    assert one(engine, "SELECT count(*) FROM suppression_list") == 3


@pytest.mark.parametrize("kind, value, words", [
    ("email", "not-an-address", "not an address"),
    ("email", "a@b", "not an address"),
    ("domain", "localhost", "not a domain"),
    ("company", "f-nobody", "no firm"),
    ("phone", "123", "unknown kind"),
])
def test_an_exclusion_must_be_readable(engine, kind, value, words):
    with dashboard.writing(engine) as connection:
        with pytest.raises(saved.Refused, match=words):
            saved.add_exclusion(connection, kind, value, "why", "dafina")
        with pytest.raises(saved.Refused, match="why"):
            saved.add_exclusion(connection, "domain", "x.example", " ",
                                "dafina")
