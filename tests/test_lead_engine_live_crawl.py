"""What the live visit brings, into the database (phase 4, step 3,
21.12.2026; lead_engine/live_crawl.py).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V4. The visit and the
browser are invented here (the real visit: test_lead_engine_live_spider.py).

What it promises: only websites the archive has no page of are visited;
every website that waits stands in crawl_job from the start of the run; a
website is never visited twice; what was skipped or failed says why; a page
without text is shown by the browser; a run during which no website answers
stops and notes nothing; everything else stays as it was.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import discovery, live_crawl, pages
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_impressum_fetch import place

WHEN = "2026-12-21T10:00:00+00:00"
IMPRESSUM = ("<html><body><h1>Impressum</h1><p>Beispiel GmbH<br>"
             "Lindenstraße 5<br>30159 Hannover</p><p>Geschäftsführer: Jörg "
             "Weiß</p><p>Amtsgericht Hannover HRB 123456</p><p>Telefon: "
             "0511 123456</p><p>" + "Haftung für Inhalte. " * 10
             + "</p></body></html>")
EMPTY = "<html><body><div id='app'></div><script>x()</script></body></html>"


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


def firm(engine, number, domain, archive=False, postcode="30159"):
    uid = f"f-{number:012x}"
    sql(engine, "INSERT INTO company (firma_uid, kennung, domain, postcode) "
                "VALUES (:uid, :uid, :domain, :postcode)", uid=uid,
        domain=domain, postcode=postcode)
    if archive:
        sql(engine, "INSERT INTO source_record (source, source_id, domain, "
                    "raw) VALUES ('common_crawl', :domain, :domain, "
                    "CAST(:raw AS jsonb))", domain=domain,
            raw=json.dumps({"impressum": place(domain, number)}))


class Web:
    """The invented websites: domain -> the visit's answer. Every visit and
    every browser call is kept."""

    def __init__(self):
        self.answers, self.visits, self.rendered = {}, [], []
        self.shown = {}

    def crawl(self, targets, settings):
        self.visits.append([target["domain"] for target in targets])
        assert settings["user_agent"] == live_crawl.user_agent()
        return [{"domain": target["domain"],
                 **self.answers.get(target["domain"], {
                     "status": "failed", "reason": "DNS lookup failed"})}
                for target in targets]

    def render(self, url, agent):
        self.rendered.append(url)
        return self.shown.get(url)


@pytest.fixture
def web(monkeypatch):
    found = Web()
    monkeypatch.setattr(live_crawl, "crawl", found.crawl)
    monkeypatch.setattr(live_crawl, "render", found.render)
    monkeypatch.setattr(live_crawl, "pause", lambda seconds: None)
    live_crawl.reset()
    yield found
    live_crawl.reset()


def page_answer(domain, html=IMPRESSUM, kind="impressum", status="page"):
    return {"status": status, "url": f"https://{domain}/impressum",
            "kind": kind, "html": html, "http_status": 200,
            "fetched_at": WHEN}


def run(engine, again=False, codes=None, seconds=None):
    with engine.begin() as connection:
        job = live_crawl.plan(connection, codes)
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, kind=live_crawl.KIND,
        sources=(live_crawl.SOURCE,), guard=live_crawl.guard,
        should_stop=live_crawl.offline, prepare=live_crawl.prepare,
        again=again, seconds=seconds)
    return report, job


def newest(engine, domain):
    with engine.connect() as connection:
        return pages.newest(connection, domain)


def crawl_jobs(engine):
    return {row.domain: row for row in sql(
        engine, "SELECT domain, status, retries, http_status, last_error, "
                "content_digest, not_before, crawled_at FROM crawl_job")}


# ---------------------------------------------------------------- runs

def test_only_websites_without_an_archive_page_are_visited(engine, web):
    firm(engine, 1, "archiv.de", archive=True)
    firm(engine, 2, "live.de")
    firm(engine, 3, "anderswo.de", postcode="80331")
    with engine.begin() as connection:
        job = live_crawl.plan(connection, {"30159"}, scope="zone-30")
    assert [payload["domains"] for _, payload in job.steps] == [["live.de"]]
    assert job.params["without_archive_page"] == 1
    assert job.key.startswith("zone-30-")


def test_a_page_is_kept_whole_and_its_website_noted_as_done(engine, web):
    firm(engine, 1, "alpha.de")
    web.answers["alpha.de"] = page_answer("alpha.de")
    report, _ = run(engine)
    assert report["status"] == "done" and report["others_unchanged"]
    assert report["counts"]["stored"] == 1
    _, kept = newest(engine, "alpha.de")
    assert (kept.origin, kept.kind, kept.html) == ("live", "impressum",
                                                   IMPRESSUM)
    assert kept.fetched_at == datetime(2026, 12, 21, 10,
                                       tzinfo=timezone.utc)
    job = crawl_jobs(engine)["alpha.de"]
    assert (job.status, job.http_status, job.content_digest) == (
        "done", 200, pages.digest(IMPRESSUM))


def test_every_website_waits_in_crawl_job_from_the_start(engine, web,
                                                         monkeypatch):
    for number, domain in enumerate(("a.de", "b.de"), 1):
        firm(engine, number, domain)
        web.answers[domain] = page_answer(domain)
    seen = []

    def crawl(targets, settings):
        seen.append({row.domain: row.status
                     for row in crawl_jobs(engine).values()})
        return web.crawl(targets, settings)
    monkeypatch.setattr(live_crawl, "crawl", crawl)
    monkeypatch.setattr(live_crawl, "STEP", 1)
    run(engine)
    assert seen == [{"a.de": "pending", "b.de": "pending"},
                    {"a.de": "done", "b.de": "pending"}]


def test_a_website_is_never_visited_twice(engine, web):
    firm(engine, 1, "alpha.de")
    web.answers["alpha.de"] = page_answer("alpha.de")
    run(engine)
    second, _ = run(engine)
    assert second["already_done"]
    again, _ = run(engine, again=True)
    assert again["status"] == "done" and again["others_unchanged"]
    assert again["counts"]["visited_before"] == 1
    assert web.visits == [["alpha.de"]]


def test_skipped_and_failed_websites_say_why(engine, web):
    for number, domain in enumerate(("robots.de", "weg.de", "tot.de"), 1):
        firm(engine, number, domain)
    web.answers["robots.de"] = {"status": "skipped",
                                "reason": "robots.txt forbids the home page"}
    web.answers["weg.de"] = {"status": "skipped",
                             "reason": "sends us to another site: x.com"}
    report, _ = run(engine)
    counts = report["counts"]
    assert (counts["skipped"], counts["failed"]) == (2, 1)
    assert counts["skipped: robots.txt forbids it"] == 1
    assert counts["skipped: sends us to another site"] == 1
    assert counts["failed: the name does not resolve"] == 1
    jobs = crawl_jobs(engine)
    assert jobs["robots.de"].status == "skipped"
    assert (jobs["tot.de"].status, jobs["tot.de"].retries) == ("failed", 1)
    assert jobs["tot.de"].not_before > datetime.now(timezone.utc)
    assert not sql(engine, "SELECT * FROM page")


def test_a_failed_website_is_tried_again_after_a_day_three_times_at_most(
        engine, web):
    firm(engine, 1, "tot.de")
    run(engine)
    run(engine, again=True)
    assert web.visits == [["tot.de"]]            # not before a day
    for tries in (2, 3):
        sql(engine, "UPDATE crawl_job SET not_before = now() - interval "
                    "'1 minute'")
        run(engine, again=True)
        assert crawl_jobs(engine)["tot.de"].retries == tries
    sql(engine, "UPDATE crawl_job SET not_before = now() - interval "
                "'1 minute'")
    run(engine, again=True)
    assert len(web.visits) == 3


def test_a_page_without_text_is_shown_by_the_browser(engine, web):
    firm(engine, 1, "app.de")
    firm(engine, 2, "kaputt.de")
    web.answers["app.de"] = page_answer("app.de", html=EMPTY)
    web.answers["kaputt.de"] = page_answer("kaputt.de", html=EMPTY)
    web.shown["https://app.de/impressum"] = IMPRESSUM
    report, _ = run(engine)
    assert web.rendered == ["https://app.de/impressum",
                            "https://kaputt.de/impressum"]
    assert (report["counts"]["rendered"],
            report["counts"]["render_failed"]) == (1, 1)
    assert newest(engine, "app.de")[1].html == IMPRESSUM
    assert newest(engine, "kaputt.de")[1].html == EMPTY


def test_a_page_with_text_needs_no_browser(engine, web):
    firm(engine, 1, "alpha.de")
    web.answers["alpha.de"] = page_answer("alpha.de")
    run(engine)
    assert web.rendered == []


def test_a_home_page_is_kept_only_when_it_is_the_impressum(engine, web):
    firm(engine, 1, "einseiter.de")
    firm(engine, 2, "werbung.de")
    web.answers["einseiter.de"] = page_answer("einseiter.de",
                                              status="home")
    web.answers["werbung.de"] = page_answer(
        "werbung.de", status="home", html="<html><body><h1>Willkommen bei "
        "uns</h1><p>" + "Wir machen IT für Sie. " * 20
        + "</p></body></html>")
    report, _ = run(engine)
    assert report["counts"]["home_is_impressum"] == 1
    assert report["counts"]["skipped: no Impressum found"] == 1
    assert newest(engine, "einseiter.de") is not None
    assert newest(engine, "werbung.de") is None
    assert crawl_jobs(engine)["werbung.de"].status == "skipped"


def test_when_no_website_answers_the_run_stops_and_notes_nothing(engine,
                                                                 web):
    for number in range(1, 7):
        firm(engine, number, f"site{number}.de")
    report, _ = run(engine)
    assert report["status"] == "running"
    assert live_crawl.offline()
    assert {row.status for row in crawl_jobs(engine).values()} == {
        "pending"}
    live_crawl.reset()
    for number in range(1, 7):
        web.answers[f"site{number}.de"] = page_answer(f"site{number}.de")
    sql(engine, "UPDATE job_item SET not_before = now()")   # the wait over
    report, _ = run(engine)
    assert report["status"] == "done" and report["resumed"]


def test_the_guard_sees_everything_but_the_visits_own(engine, web):
    firm(engine, 1, "alpha.de", archive=True)
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain="alpha.de", url="https://alpha.de/impressum",
            kind="impressum", origin="archive", html=IMPRESSUM,
            fetched_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            crawl="CC-MAIN-2026-47", warc_filename="x.warc.gz",
            warc_offset=1, warc_length=10))
        before = live_crawl.guard(connection)
        connection.execute(sa.text(
            "INSERT INTO crawl_job (domain, url) VALUES ('b.de', "
            "'https://b.de/')"))
        assert live_crawl.guard(connection) == before
        connection.execute(sa.text("UPDATE page SET http_status = 203"))
        assert live_crawl.guard(connection)["page"] != before["page"]
        connection.execute(sa.text("UPDATE company SET city = 'X'"))
        assert live_crawl.guard(connection)["company"] != before["company"]


def test_the_user_agent_can_be_named_by_dafina(monkeypatch):
    monkeypatch.delenv("LEAD_ENGINE_CRAWL_USER_AGENT", raising=False)
    assert live_crawl.user_agent() == live_crawl.USER_AGENT
    monkeypatch.setenv("LEAD_ENGINE_CRAWL_USER_AGENT", "Beispiel-Bot/1.0")
    assert live_crawl.user_agent() == "Beispiel-Bot/1.0"


# ------------------------------------------- the home page (phase 5, V6)

HOME = ("<html><body><h1>Willkommen</h1><p>" + "IT-Betreuung für Firmen. "
        * 20 + "</p></body></html>")


def newest_home(engine, domain):
    with engine.connect() as connection:
        return pages.newest_home(connection, domain)


def test_the_home_page_the_visit_opened_is_kept_as_home(engine, web):
    firm(engine, 1, "alpha.de")
    web.answers["alpha.de"] = {**page_answer("alpha.de"), "home": {
        "url": "https://alpha.de/", "html": HOME, "http_status": 200,
        "fetched_at": WHEN}}
    report, _ = run(engine)
    assert report["counts"]["home_stored"] == 1 and report["others_unchanged"]
    _, home = newest_home(engine, "alpha.de")
    assert (home.kind, home.origin, home.url, home.html) == (
        "home", "live", "https://alpha.de/", HOME)
    assert newest(engine, "alpha.de")[1].kind == "impressum"
    assert web.rendered == []


def test_a_one_page_website_keeps_its_page_as_impressum_and_as_home(engine,
                                                                    web):
    firm(engine, 1, "einseiter.de")
    web.answers["einseiter.de"] = page_answer("einseiter.de", status="home")
    run(engine)
    kinds = sorted(row.kind for row in sql(
        engine, "SELECT kind FROM page WHERE domain = 'einseiter.de'"))
    assert kinds == ["home", "impressum"]
    assert newest(engine, "einseiter.de")[1].kind == "impressum"
    assert newest_home(engine, "einseiter.de")[1].html == IMPRESSUM


def test_a_home_page_without_text_is_shown_by_the_browser(engine, web):
    firm(engine, 1, "app.de")
    web.answers["app.de"] = {**page_answer("app.de"), "home": {
        "url": "https://app.de/", "html": EMPTY, "http_status": 200,
        "fetched_at": WHEN}}
    web.shown["https://app.de/"] = HOME
    report, _ = run(engine)
    assert web.rendered == ["https://app.de/"]
    assert report["counts"]["home_rendered"] == 1
    assert newest_home(engine, "app.de")[1].html == HOME


def test_a_live_home_page_does_not_count_as_a_visit_for_the_impressum(
        engine, web):
    firm(engine, 1, "alpha.de")
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain="alpha.de", url="https://alpha.de/", kind="home",
            origin="live", html=HOME,
            fetched_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
    web.answers["alpha.de"] = page_answer("alpha.de")
    report, _ = run(engine)
    assert web.visits == [["alpha.de"]]
    assert report["counts"]["stored"] == 1
