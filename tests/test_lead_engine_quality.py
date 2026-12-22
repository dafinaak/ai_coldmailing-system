"""Phase 9, V8: the numbers of a month - the 17 of part 15, the costs, the
use of the services - their snapshot with the changes of 20 % or more, and
what waits for Dafina's word (lead_engine/quality.py; 22.12.2026).

Every firm, head and address is invented; the domains end in ".example".
"""
from datetime import datetime, timedelta, timezone
import json

import pytest
import sqlalchemy as sa

from lead_engine import dashboard, pages, profiles, quality
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, engine, firm, head, judged, one, sql)
from tests.test_lead_engine_export import five  # noqa: F401
from tests.test_lead_engine_instantly_push import (  # noqa: F401
    approved, instantly, upload)

NOW = datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc)
IN_MONTH = NOW - timedelta(days=5)
BEFORE = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
PRICE = {"LEAD_ENGINE_DROPCONTACT_EUR_PER_CREDIT": "0.5"}


def seen_first(engine, uid, at):
    sql(engine, "UPDATE company SET first_seen = :at WHERE firma_uid = :uid",
        uid=uid, at=at)


def page(engine, domain, kind, at=IN_MONTH):
    with engine.begin() as connection:
        page_id, _ = pages.store(connection, pages.Page(
            domain=domain, url=f"https://{domain}/{kind}", kind=kind,
            origin="live", html=f"<html><body>{kind} {domain}</body></html>",
            fetched_at=at))
    return page_id


def reading(engine, number, domain, method, unsure, page_id, uid=None):
    sql(engine, "INSERT INTO source_record (source, source_id, firma_uid, "
                "domain, raw) VALUES ('impressum', :id, :uid, :domain, "
                "CAST(:raw AS jsonb))",
        id=f"reading-{number}", uid=uid, domain=domain,
        raw=json.dumps({"method": method, "page_id": page_id,
                        "reading": {"unsure": unsure}}))


def run(engine, source, counts, started, seconds, status="done"):
    sql(engine, "INSERT INTO discovery_run (source, status, counts, "
                "started_at, completed_at) VALUES (:source, :status, "
                "CAST(:counts AS jsonb), :started, :completed)",
        source=source, status=status, counts=json.dumps(counts),
        started=started,
        completed=(started + timedelta(seconds=seconds)
                   if status != "running" else None))


def answer(engine, kind, key, cost, at, status="done"):
    sql(engine, "INSERT INTO job_item (job_kind, job_key, item_key, status, "
                "result, finished_at) VALUES (:kind, 'run-1', :key, :status, "
                "CAST(:result AS jsonb), :at)",
        kind=kind, key=key, status=status, at=at,
        result=json.dumps({} if cost is None else {"cost_usd": cost}))


def check(engine, email, checker, at):
    sql(engine, "INSERT INTO email_check (email_id, mail_domain, checker, "
                "outcome, checked_at) VALUES (:email, 'alpha.example', "
                ":checker, 'valid', :at)", email=email, checker=checker, at=at)


@pytest.fixture
def month(engine):
    """A month of invented work."""
    alpha = firm(engine, "Alpha Beispiel GmbH", "alpha.example")
    beta = firm(engine, "Beta Beispiel GmbH", "beta.example")
    gamma = firm(engine, "Gamma Beispiel")
    copy = firm(engine, "Alpha Beispiel Kopie", "alpha-kopie.example",
                merged_into=alpha)
    sql(engine, "UPDATE company SET legal_name = 'Alpha Beispiel GmbH' "
                "WHERE firma_uid = :uid", uid=alpha)
    for uid, at in ((alpha, IN_MONTH), (beta, IN_MONTH), (gamma, BEFORE),
                    (copy, IN_MONTH)):
        seen_first(engine, uid, at)
    page(engine, "alpha.example", "impressum")
    page(engine, "alpha-kopie.example", "impressum")

    anna = head(engine, alpha, "Anna", "Alpha")
    head(engine, alpha, "Arno", "Alpha")
    head(engine, alpha, "Alt", "Alpha", left=True)
    head(engine, copy, "Kora", "Kopie")
    ben = head(engine, beta, "Ben", "Beta")
    valid = address(engine, "anna.alpha@alpha.example", alpha, anna,
                    origin="generated", status="valid", when=IN_MONTH,
                    checked_by="reacher")
    address(engine, "ben.beta@beta.example", beta, ben)
    address(engine, "info@alpha.example", alpha)

    reading(engine, 1, "alpha.example", "rules", [], 1, alpha)
    reading(engine, 2, "beta.example", "rules", ["head"], 2, beta)
    reading(engine, 3, "beta.example", "ai", [], 2, beta)

    run(engine, "impressum_fetch", {"stored": 6, "same_page": 2,
                                    "unreadable": 1, "not_a_page": 1,
                                    "same_text_before": 4}, IN_MONTH, 100)
    run(engine, "home_live", {"sites": 4, "visited_before": 1,
                              "home_stored": 2, "failed": 1}, IN_MONTH, 300)
    run(engine, "email_mx", {"domains": 5}, IN_MONTH, 10)
    run(engine, "common_crawl", {}, IN_MONTH, 50)
    run(engine, "impressum_fetch", {"stored": 100}, BEFORE, 100)
    run(engine, "home_fetch", {"stored": 100}, IN_MONTH, 0, "running")

    answer(engine, "impressum_ai", "a", 0.5, IN_MONTH)
    answer(engine, "classify", "b", 0.25, IN_MONTH)
    answer(engine, "classify", "c", 1.0, BEFORE)
    answer(engine, "classify", "d", None, IN_MONTH)
    answer(engine, "classify", "e", 3.0, IN_MONTH, "failed")

    for at in (IN_MONTH, IN_MONTH, BEFORE):
        check(engine, valid, "dropcontact", at)
    for _ in range(3):
        check(engine, valid, "reacher", IN_MONTH)

    run(engine, "email_instantly", {"contacts": 12}, IN_MONTH, 20)
    for hours in (1, 2):
        sql(engine, "INSERT INTO routine_run (name, status, started_at, "
                    "finished_at) VALUES ('instantly_status', 'done', :at, "
                    ":at)", at=IN_MONTH + timedelta(hours=hours))
    return {"alpha": alpha, "beta": beta, "gamma": gamma, "copy": copy}


def measured(engine, now=NOW, environ=PRICE):
    with engine.connect() as connection:
        return quality.measure(connection, now, environ, None)


# ------------------------------------------------------ the 17 numbers

def test_the_17_numbers_of_a_month(engine, month):
    found = measured(engine)
    assert found["month"] == "2027-01"
    assert len(quality.METRICS) == 17
    assert found["metrics"] == {
        "discovered_companies": 3,
        "companies_with_website": 2,
        "companies_with_impressum_page": 1,
        "companies_with_legal_details": 1,
        "companies_with_heads": 2,
        "heads_per_company": 2.0,
        "heads_with_personal_email_share": 0.5,
        "emails_by_origin": {"generated": 1, "published": 1},
        "emails_by_status": {"valid": 1, "unchecked": 1},
        "duplicate_rate": 0.25,
        "extraction_success_rate": 0.5,
        "crawling_success_rate": 0.7692,
        "average_run_seconds": {"common_crawl": 50.0, "email_instantly": 20.0,
                                "email_mx": 10.0, "home_live": 300.0,
                                "impressum_fetch": 100.0},
        "ai_calls_per_company": 1.0,
        "google_places_requests": 0,
        "cost_per_discovered_company": {"usd": 0.375, "eur": 0.5},
        "cost_per_usable_contact": {"usd": 0.75, "eur": 1.0},
        "new_companies": 2,
        "usable_contacts": 1,
        "new_usable_contacts": 1,
        # V4: nobody was judged, and no reading of a source marked a row.
        "companies_page_changed_since_judgment": 0,
        "records_not_seen": {},
    }
    assert {key for key, _ in quality.METRICS} <= set(found["metrics"])


def test_the_costs_never_mix_currencies(engine, month):
    found = measured(engine)
    assert found["costs"] == {
        "ai_usd": 0.75, "dropcontact_credits": 2, "google_places_usd": 0.0,
        "dropcontact_eur": 1.0, "total": {"usd": 0.75, "eur": 1.0},
        "eur_complete": False}
    with_server = measured(engine, environ={
        **PRICE, "LEAD_ENGINE_SERVER_EUR_PER_MONTH": "30"})["costs"]
    assert with_server["server_eur"] == 30.0
    assert with_server["total"] == {"usd": 0.75, "eur": 31.0}
    assert with_server["eur_complete"] is True
    # Credits without a price: the euros are not complete, and nothing is
    # made up.
    without = measured(engine, environ={})["costs"]
    assert "dropcontact_eur" not in without
    assert without["total"]["eur"] == 0 and without["eur_complete"] is False
    wrong = measured(engine, environ={
        "LEAD_ENGINE_DROPCONTACT_EUR_PER_CREDIT": "ein Euro"})["costs"]
    assert wrong["prices_not_numbers"] == [
        "LEAD_ENGINE_DROPCONTACT_EUR_PER_CREDIT"]


def test_the_use_of_the_services(engine, month):
    assert measured(engine)["usage"] == {
        "archive_pages_fetched": 10, "websites_visited": 3,
        "dns_domains_asked": 5, "common_crawl_runs": 1,
        "reacher_checks": 3, "instantly_whole_reads": 1,
        "instantly_status_looks": 2, "ai_calls": 2,
        "dropcontact_credits": 2, "google_places_requests": 0}


def test_an_empty_month_divides_by_nothing(engine):
    found = measured(engine)
    assert found["metrics"]["heads_per_company"] is None
    assert found["metrics"]["crawling_success_rate"] is None
    assert found["metrics"]["cost_per_discovered_company"] == {
        "usd": None, "eur": None}


# ----------------------------------------------------- the 20 % marks

def test_changes_of_20_percent_or_more_are_marked():
    before = {"metrics": {"a": 10, "b": 100, "c": 0, "d": {"x": 5},
                          "e": 0.25, "list": [1, 2]},
              "costs": {"eur_complete": True}}
    after = {"metrics": {"a": 12, "b": 81, "c": 3, "d": {"x": 5}, "e": 0.2,
                         "list": [9]},
             "costs": {"eur_complete": False}}
    assert quality.changes(before, after) == [
        {"number": "metrics.a", "before": 10, "now": 12, "change": 0.2},
        {"number": "metrics.c", "before": 0, "now": 3, "change": None},
        {"number": "metrics.e", "before": 0.25, "now": 0.2,
         "change": -0.2}]
    assert quality.changes(None, after) == []


def test_a_snapshot_marks_against_the_one_before(engine, month):
    with engine.begin() as connection:
        first = quality.snapshot(connection, None, NOW, PRICE, None)
    assert first["changes"] == []
    assert first["month"] == "2027-01"
    seen_first(engine, firm(engine, "Epsilon Beispiel GmbH",
                            "epsilon.example"), NOW)
    with engine.begin() as connection:
        run_id = connection.scalar(sa.text(
            "INSERT INTO refresh_run (key, kind) VALUES ('month-2027-01', "
            "'monthly') RETURNING id"))
        second = quality.snapshot(connection, run_id,
                                  NOW + timedelta(days=1), PRICE, None)
    marked = {change["number"]: change for change in second["changes"]}
    assert marked["metrics.discovered_companies"]["change"] == 0.3333
    assert marked["metrics.new_companies"]["change"] == 0.5
    assert marked["metrics.duplicate_rate"]["change"] == -0.2
    assert "metrics.companies_with_heads" not in marked
    kept = sql(engine, "SELECT refresh_run_id, usage->'changes' FROM "
                       "quality_snapshot ORDER BY id")
    assert [row[0] for row in kept] == [None, run_id]
    assert kept[1][1] == second["changes"]
    with engine.connect() as connection:
        shown = quality.months(connection)
    assert [(row["month"], row["id"]) for row in shown] == [
        ("2027-01", second["id"])]
    with engine.begin() as connection:
        february = quality.snapshot(connection, None,
                                    datetime(2027, 2, 2, tzinfo=timezone.utc),
                                    PRICE, None)
        assert [row["month"] for row in quality.months(connection)] == [
            "2027-02", "2027-01"]
    assert february["month"] == "2027-02"


# --------------------------------------------- waiting for her word

def waiting(engine, environ=PRICE):
    with engine.begin() as connection:
        return {item["key"]: item for item in quality.waiting_for_word(
            connection, environ, None)}


def test_what_waits_for_her_word_with_the_most_it_would_cost(engine, month):
    alpha, beta = month["alpha"], month["beta"]
    page(engine, "alpha.example", "home")
    page(engine, "beta.example", "home")
    for key in profiles.INDUSTRY:
        judged(engine, alpha, key, "yes" if key == "it" else "no")
    judged(engine, alpha, profiles.AUTOMATION, "yes")
    firm(engine, "Delta Beispiel GmbH", "delta.example")
    answer(engine, "impressum_ai", "f", 0.3, IN_MONTH)

    found = waiting(engine)
    assert [key for key in found] == ["impressum_ai", "classify_ai", "live",
                                      "dropcontact", "reacher", "upload"]
    # beta's reading is unsure, and the AI read it: nothing waits there.
    assert found["impressum_ai"]["count"] == 0
    reading(engine, 4, "alpha.example", "rules", ["role"], 7, alpha)
    found = waiting(engine)
    assert found["impressum_ai"]["count"] == 1
    assert found["impressum_ai"]["cost"] == {
        "usd_about": 0.4, "basis": "the average of the answers so far"}
    # beta has a home page and no judgment of the newest profiles.
    assert found["classify_ai"]["count"] == 1
    # The average of the two answers of the classification: 0.25 and 1.0.
    assert found["classify_ai"]["cost"]["usd_about"] == 0.62
    # delta has a website and no page at all; the copy is merged away.
    assert found["live"]["count"] == 1 and found["live"]["cost"] is None
    # Of alpha (ready) and the copy merged into it, Arno and Kora have no
    # address; Anna's was checked lately; Alt left.
    assert found["dropcontact"]["count"] == 2
    assert found["dropcontact"]["cost"] == {"credits_at_most": 2,
                                            "eur_at_most": 1.0}
    assert found["reacher"]["count"] == 1
    assert found["upload"]["count"] == 0
    for item in found.values():
        assert item["command"].startswith("werkzeuge/lead-engine-")
        assert "--dry-run" in item["command"] or item["key"] == "upload"
    said = json.dumps(found)
    for name in ("Anna", "Arno", "Ben", "Kora", "Alpha Beispiel"):
        assert name not in said


def test_an_item_that_cannot_be_counted_says_why_and_the_rest_go_on(
        engine, month, monkeypatch):
    def broken(connection):
        connection.execute(sa.text("SELECT * FROM no_such_table"))

    monkeypatch.setattr(dashboard, "ready_by_profile", broken)
    found = waiting(engine)
    assert found["dropcontact"]["count"] is None
    assert found["dropcontact"]["error"].startswith("ProgrammingError")
    assert found["reacher"]["count"] == 1
    assert found["upload"]["count"] == 0


def test_contacts_on_young_lists_wait_for_the_upload(engine, approved,
                                                    tmp_path, instantly):
    before = waiting(engine)["upload"]["count"]
    assert before > 0
    upload(engine, instantly, approved, tmp_path)
    uploaded = one(engine, "SELECT count(*) FROM instantly_push_row "
                           "WHERE outcome = 'uploaded'")
    assert waiting(engine)["upload"]["count"] == before - uploaded == 0


# --------------------------------------------------- the page "Quality"

def test_the_months_side_by_side_the_oldest_left():
    newest = {"month": "2027-01",
              "metrics": {"discovered_companies": 120, "zzz_new": 1,
                          "emails_by_origin": {"published": 4,
                                               "generated": 6},
                          "new_companies": 3},
              "costs": {"ai_usd": 0.0, "total": {"usd": 0.0}},
              # What the snapshot marked against a snapshot of its own
              # month is not what the page marks.
              "usage": {"ai_calls": 0, "changes": [
                  {"number": "metrics.zzz_new", "before": 9, "now": 1,
                   "change": -0.8889}], "waiting_for_word": []}}
    older = {"month": "2026-12",
             "metrics": {"discovered_companies": 100,
                         "heads_per_company": 1.5,
                         "emails_by_origin": {"published": 4}},
             "costs": {"ai_usd": 2.0, "total": {"usd": 2.0}},
             "usage": {"ai_calls": 5}}
    table = quality.side_by_side([newest, older])
    assert table["months"] == ["2026-12", "2027-01"]
    parts = {section["part"]: section["rows"] for section in
             table["sections"]}
    assert [section["title"] for section in table["sections"]] == [
        "Quality", "Costs", "Use of the services"]
    rows = {row["key"]: row for row in parts["metrics"]}
    assert list(rows) == [
        "discovered_companies", "heads_per_company",
        "emails_by_origin.generated", "emails_by_origin.published",
        "new_companies", "zzz_new"]
    assert rows["discovered_companies"]["values"] == [100, 120]
    assert rows["discovered_companies"]["marks"] == [None, {
        "number": "metrics.discovered_companies", "before": 100, "now": 120,
        "change": 0.2}]
    assert rows["emails_by_origin.generated"]["label"] == (
        "Personal addresses by origin · generated")
    assert rows["emails_by_origin.generated"]["values"] == [None, 6]
    assert rows["emails_by_origin.published"]["marks"] == [None, None]
    assert rows["heads_per_company"]["values"] == [1.5, None]
    assert rows["zzz_new"]["label"] == "zzz_new"
    assert rows["zzz_new"]["marks"] == [None, None]
    assert [(row["label"], row["values"], row["marks"][1]["change"])
            for row in parts["costs"]] == [
        ("AI (USD)", [2.0, 0.0], -1.0), ("Total · usd", [2.0, 0.0], -1.0)]
    assert [(row["key"], row["values"]) for row in parts["usage"]] == [
        ("ai_calls", [5, 0])]


def test_no_month_kept_gives_empty_sections():
    assert quality.side_by_side([]) == {"months": [], "sections": [
        {"part": "metrics", "title": "Quality", "rows": []},
        {"part": "costs", "title": "Costs", "rows": []},
        {"part": "usage", "title": "Use of the services", "rows": []}]}
