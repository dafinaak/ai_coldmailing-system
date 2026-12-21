"""The home pages of the firms that wait for a judgment, and of the firms
the old chain judged (phase 5, step 3).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V6: an invented archive
and an invented web - no request to the real ones.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (discovery, home_pages, impressum_fetch, live_crawl,
                         pages, profiles)
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_impressum_fetch import (  # noqa: F401
    archive, place, record)

WHEN = "2026-12-21T09:00:00+00:00"
HOME = ("<html><body><h1>Beispiel Systemhaus</h1><p>Wir betreuen die IT "
        "von Firmen in Hannover: Netzwerke, Server und Arbeitsplätze.</p>"
        "</body></html>")


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def web(monkeypatch):
    class Web:
        answers, visits = {}, []

        def crawl(self, targets, settings):
            self.visits.append([(t["domain"], t.get("only_home"))
                                for t in targets])
            return [{"domain": t["domain"], **self.answers.get(
                t["domain"], {"status": "failed",
                              "reason": "DNS lookup failed"})}
                    for t in targets]
    found = Web()
    found.answers, found.visits = {}, []
    monkeypatch.setattr(live_crawl, "crawl", found.crawl)
    monkeypatch.setattr(live_crawl, "render", lambda url, agent: None)
    monkeypatch.setattr(live_crawl, "pause", lambda seconds: None)
    live_crawl.reset()
    yield found
    live_crawl.reset()


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def firm(engine, number, domain, name="Beispiel Systemhaus", postcode="30159",
         judged=None):
    uid = f"f-{number:012x}"
    sql(engine, "INSERT INTO company (firma_uid, kennung, domain, "
                "trading_name, postcode) VALUES (:uid, :domain, :domain, "
                ":name, :postcode)", uid=uid, domain=domain, name=name,
        postcode=postcode)
    sql(engine, "INSERT INTO source_record (source, source_id, firma_uid, "
                "domain, postcode, raw) VALUES ('osm', :id, :uid, :domain, "
                ":postcode, CAST(:raw AS jsonb))", id=f"node/{number}",
        uid=uid, domain=domain, postcode=postcode,
        raw=json.dumps({"name": name, "profiles": {"it": "office=it"}}))
    if judged:
        sql(engine, "INSERT INTO profile_result (firma_uid, profile, result, "
                    "method) VALUES (:uid, 'it', :result, 'history')",
            uid=uid, result=judged)
    return uid


def in_archive(engine, domain, offset):
    sql(engine, "INSERT INTO source_record (source, source_id, domain, raw) "
                "VALUES ('common_crawl', :domain, :domain, "
                "CAST(:raw AS jsonb))", domain=domain,
        raw=json.dumps({"home": {**place(domain, offset, "home"),
                                 "url": f"https://{domain}/"}}))


def homes(engine):
    return {row.domain: (row.origin, row.url) for row in sql(
        engine, "SELECT domain, origin, url FROM page WHERE kind = 'home'")}


def run(engine, job, kind, guard, should_stop, prepare=None):
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, kind=kind, sources=(kind,),
        guard=guard, should_stop=should_stop, prepare=prepare)
    assert report["others_unchanged"], report
    return report


def fetch_from_archive(engine, codes=None):
    with engine.begin() as connection:
        job, without = home_pages.plan_archive(connection, codes)
    return run(engine, job, home_pages.ARCHIVE, home_pages.archive_guard,
               impressum_fetch.refused), without, job


def visit_live(engine, codes=None):
    with engine.begin() as connection:
        job = home_pages.plan_live(connection, codes)
    return run(engine, job, home_pages.LIVE, home_pages.live_guard,
               live_crawl.offline, home_pages.prepare_live), job


# -------------------------------------------------------------- targets

def test_who_needs_a_home_page_and_why(engine):
    firm(engine, 1, "neu.de")
    firm(engine, 2, "alt.de", judged="no")             # the old chain's
    firm(engine, 3, "nord.de", name="Nord IT Niederlassung Hannover")
    firm(engine, 4, "zone.de", postcode="80331")
    with engine.begin() as connection:
        found = home_pages.targets(connection)
        zone = home_pages.targets(connection, {"30159"})
        empty = home_pages.targets(connection, {"99999"})
        no_codes = home_pages.targets(connection, set())
    assert sorted((domain, why) for domain, _, why in found) == [
        ("alt.de", "measuring"), ("neu.de", "judging"),
        ("zone.de", "judging")]
    assert sorted((domain, why) for domain, _, why in zone) == [
        ("alt.de", "measuring"), ("neu.de", "judging")]
    assert empty == [] and no_codes == []          # not every zone's


def test_the_old_chains_firms_get_a_page_from_the_archive_only(
        engine, archive, web):
    uid = firm(engine, 1, "alt.de", judged="yes")
    sql(engine, "INSERT INTO profile_result (firma_uid, profile, result, "
                "method) VALUES (:uid, :profile, 'yes', 'history')",
        uid=uid, profile=profiles.AUTOMATION)        # nothing left to judge
    firm(engine, 2, "alt-ohne.de", judged="no")
    in_archive(engine, "alt.de", 400)
    archive.records[400] = record(HOME)
    report, without, job = fetch_from_archive(engine)
    assert report["status"] == "done"
    assert (job.params["for_measuring"], job.params["for_judging"]) == (2, 0)
    assert job.params["without_archive_page_for_judging"] == 0
    assert without == ["alt-ohne.de"]
    assert homes(engine) == {"alt.de": ("archive", "https://alt.de/")}
    with engine.begin() as connection:
        live = home_pages.plan_live(connection)
    assert live.steps == [] and live.params["without_archive_page"] == 0


def test_a_firm_with_a_home_page_needs_none(engine):
    firm(engine, 1, "neu.de")
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain="neu.de", url="https://neu.de/", kind="home",
            origin="live", html=HOME,
            fetched_at=datetime.fromisoformat(WHEN)))
        assert home_pages.targets(connection) == []


# -------------------------------------------------------------- archive

def test_the_home_page_comes_from_the_archive(engine, archive):
    firm(engine, 1, "neu.de")
    firm(engine, 2, "ohne.de")
    in_archive(engine, "neu.de", 100)
    archive.records[100] = record(HOME)
    report, without, job = fetch_from_archive(engine)
    assert report["status"] == "done"
    assert report["counts"]["stored"] == 1
    assert without == ["ohne.de"]
    assert job.params["with_archive_page"] == 1
    assert homes(engine) == {"neu.de": ("archive", "https://neu.de/")}
    assert archive.waits                          # one page a second
    again, _, _ = fetch_from_archive(engine)
    assert again.get("already_done") or again["counts"].get("pages", 0) == 0


def test_an_archive_refusing_three_times_stops_the_run(engine, archive):
    for number in range(3):
        firm(engine, number + 1, f"firma{number}.de")
        in_archive(engine, f"firma{number}.de", 200 + number)
        archive.records[200 + number] = RuntimeError("503")
    report, _, _ = fetch_from_archive(engine)
    assert report["status"] != "done"
    assert impressum_fetch.refused()
    assert homes(engine) == {}


# ----------------------------------------------------------------- live

def test_live_only_the_home_page_and_only_where_the_archive_has_none(
        engine, archive, web):
    firm(engine, 1, "neu.de")
    firm(engine, 2, "archiv.de")
    in_archive(engine, "archiv.de", 300)
    web.answers["neu.de"] = {"status": "page", "kind": "home",
                             "url": "https://neu.de/", "html": HOME,
                             "http_status": 200, "fetched_at": WHEN}
    report, job = visit_live(engine)
    assert report["status"] == "done"
    assert web.visits == [[("neu.de", True)]]
    assert homes(engine) == {"neu.de": ("live", "https://neu.de/")}
    assert report["counts"]["home_stored"] == 1
    jobs = sql(engine, "SELECT domain, kind, status FROM crawl_job")
    assert [(row.domain, row.kind, row.status) for row in jobs] == [
        ("neu.de", "home", "done")]


def test_a_failed_visit_is_noted_and_tried_later(engine, web):
    firm(engine, 1, "neu.de")
    report, _ = visit_live(engine)
    assert report["counts"]["failed"] == 1
    row, = sql(engine, "SELECT status, retries, not_before FROM crawl_job")
    assert (row.status, row.retries) == ("failed", 1)
    assert row.not_before is not None
    assert homes(engine) == {}


def test_the_home_visit_leaves_the_impressum_visit_alone(engine, web):
    firm(engine, 1, "neu.de")
    with engine.begin() as connection:
        live_crawl.note_waiting(connection, ["neu.de"])     # the Impressum
    web.answers["neu.de"] = {"status": "page", "kind": "home",
                             "url": "https://neu.de/", "html": HOME,
                             "http_status": 200, "fetched_at": WHEN}
    visit_live(engine)
    found = {row.kind: row.status for row in sql(
        engine, "SELECT kind, status FROM crawl_job")}
    assert found == {"impressum": "pending", "home": "done"}
