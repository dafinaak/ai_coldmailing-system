"""The Impressum pages from the archive (phase 4, step 2, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, step 2: an invented
archive - pages that are there, a page that is no page ("404"), a record
that does not unpack, refusals - and no request to the real one.
"""
from datetime import datetime, timezone
import gzip
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import discovery, impressum_fetch as fetch, pages
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

HTML = ("<html><body><h1>Impressum</h1><p>Beispiel GmbH<br>Lindenstraße 5<br>"
        "30159 Hannover</p><p>Geschäftsführer: Jörg Weiß</p></body></html>")


def record(html=HTML, status=b"200 OK"):
    http = (b"HTTP/1.1 " + status + b"\r\nContent-Type: text/html; "
            b"charset=utf-8\r\n\r\n" + html.encode("utf-8"))
    head = (b"WARC/1.0\r\nWARC-Type: response\r\nWARC-Target-URI: x\r\n"
            b"Content-Length: " + str(len(http)).encode() + b"\r\n\r\n")
    return gzip.compress(head + http + b"\r\n\r\n")


def place(domain, offset, kind="impressum"):
    return {"url": f"https://{domain}/{kind}", "crawl": "CC-MAIN-2026-47",
            "fetch_time": "2026-11-20T09:00:00+00:00",
            "warc_filename": "crawl-data/CC-MAIN-2026-47/x.warc.gz",
            "warc_record_offset": offset, "warc_record_length": 500,
            "digest": "sha1:X"}


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture
def archive(monkeypatch):
    """The invented archive: offset -> bytes, or an error to raise. Every
    request and every wait is kept."""
    class Archive:
        records, asked, waits = {}, [], []

        def fetch(self, filename, offset, length, *, session, pause,
                  max_tries):
            assert max_tries == 1
            self.asked.append(offset)
            answer = self.records[offset]
            if isinstance(answer, list):
                answer = answer.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    found = Archive()
    found.records, found.asked, found.waits = {}, [], []
    monkeypatch.setattr(fetch, "fetch", found.fetch)
    monkeypatch.setattr(fetch, "pause", found.waits.append)
    fetch.reset()
    yield found
    fetch.reset()


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def firm(engine, uid, domain, postcode=None, merged_into=None):
    sql(engine, "INSERT INTO company (firma_uid, kennung, domain, postcode, "
                "merged_into) VALUES (:uid, :uid, :domain, :postcode, "
                ":merged)", uid=uid, domain=domain, postcode=postcode,
        merged=merged_into)


def in_archive(engine, domain, impressum=None, kontakt=None):
    sql(engine, "INSERT INTO source_record (source, source_id, domain, raw) "
                "VALUES ('common_crawl', :domain, :domain, "
                "CAST(:raw AS jsonb))", domain=domain,
        raw=json.dumps({"impressum": impressum, "kontakt": kontakt}))


def candidate(engine, source, domain, postcode=None):
    sql(engine, "INSERT INTO source_record (source, source_id, domain, "
                "postcode, raw) VALUES (:source, :domain, :domain, "
                ":postcode, '{}')", source=source, domain=domain,
        postcode=postcode)


def run(engine, codes=None, again=False, seconds=None):
    with engine.begin() as connection:
        job, without = fetch.plan(connection, codes)
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, seconds=seconds,
        kind=fetch.KIND, again=again, sources=(fetch.SOURCE,),
        guard=fetch.guard, should_stop=fetch.refused)
    return report, without


# ---------------------------------------------------------------- targets

def test_the_targets_are_the_firms_and_the_candidates(engine):
    firm(engine, "f-000000000001", "alpha.de", postcode="30159")
    firm(engine, "f-000000000002", "beta.de", postcode="31134")
    firm(engine, "f-000000000003", "alt.de", merged_into="f-000000000001")
    candidate(engine, "osm", "gamma.de", postcode="30159")
    candidate(engine, "overture", "delta.de", postcode="80331")
    candidate(engine, "maps", "maps-only.de", postcode="30159")
    in_archive(engine, "alpha.de", impressum=place("alpha.de", 1))
    in_archive(engine, "gamma.de", kontakt=place("gamma.de", 2, "kontakt"))
    with engine.begin() as connection:
        found = dict(fetch.targets(connection))
        zone = dict(fetch.targets(connection, {"30159"}))
    assert sorted(found) == ["alpha.de", "beta.de", "delta.de", "gamma.de"]
    assert found["alpha.de"]["kind"] == "impressum"
    assert found["gamma.de"]["kind"] == "kontakt"
    assert found["beta.de"] is None
    assert sorted(zone) == ["alpha.de", "gamma.de"]


def test_the_plan_counts_before_anything_is_fetched(engine):
    for number in range(fetch.STEP + 5):
        domain = f"firma{number:03d}.de"
        firm(engine, f"f-{number:012x}", domain)
        in_archive(engine, domain, impressum=place(domain, number))
    firm(engine, "f-0000000fffff", "ohne-archiv.de")
    with engine.begin() as connection:
        job, without = fetch.plan(connection)
        again, _ = fetch.plan(connection)
    assert [len(payload["pages"]) for _, payload in job.steps] == [
        fetch.STEP, 5]
    assert without == ["ohne-archiv.de"]
    assert job.params["with_archive_page"] == fetch.STEP + 5
    assert job.params["without_archive_page"] == 1
    assert job.key == again.key and job.key.startswith("all-")


# ------------------------------------------------------------------ runs

def test_a_run_keeps_every_page_whole_at_one_a_second(engine, archive):
    for number, domain in enumerate(("alpha.de", "beta.de"), 1):
        firm(engine, f"f-00000000000{number}", domain)
        in_archive(engine, domain, impressum=place(domain, number))
        archive.records[number] = record()
    report, _ = run(engine)
    assert report["status"] == "done"
    assert report["others_unchanged"] is True
    assert report["counts"]["stored"] == 2
    assert archive.waits == [fetch.WAIT, fetch.WAIT]
    with engine.begin() as connection:
        page_id, page = pages.newest(connection, "alpha.de")
    assert page.html == HTML
    assert (page.origin, page.kind, page.warc_offset, page.crawl) == (
        "archive", "impressum", 1, "CC-MAIN-2026-47")


def test_a_page_stored_before_is_not_fetched_again(engine, archive):
    firm(engine, "f-000000000001", "alpha.de")
    in_archive(engine, "alpha.de", impressum=place("alpha.de", 1))
    archive.records[1] = record()
    run(engine)
    assert run(engine)[0]["already_done"] is True
    report, _ = run(engine, again=True)
    assert report["counts"]["stored_before"] == 1
    assert archive.asked == [1]
    assert sql(engine, "SELECT count(*) FROM page")[0][0] == 1


def test_a_page_that_is_no_page_and_a_broken_record_are_counted(engine,
                                                               archive):
    domains = ("alpha.de", "beta.de", "gamma.de", "delta.de")
    for number, domain in enumerate(domains, 1):
        firm(engine, f"f-00000000000{number}", domain)
        in_archive(engine, domain, impressum=place(domain, number))
    archive.records[1] = record(status=b"404 Not Found")
    archive.records[2] = b"this is no gzip"
    archive.records[3] = record(status=b"301 Moved Permanently")
    archive.records[4] = record()[:60]          # a record cut off
    report, _ = run(engine)
    assert report["status"] == "done"
    assert report["counts"]["not_a_page"] == 2
    assert report["counts"]["unreadable"] == 2
    assert sql(engine, "SELECT count(*) FROM page")[0][0] == 0


def test_a_refusal_is_waited_out(engine, archive):
    firm(engine, "f-000000000001", "alpha.de")
    in_archive(engine, "alpha.de", impressum=place("alpha.de", 1))
    archive.records[1] = [RuntimeError("HTTP 503"), record()]
    report, _ = run(engine)
    assert report["counts"]["stored"] == 1
    assert archive.waits == [fetch.WAIT_AFTER_REFUSAL, fetch.WAIT]


def test_three_refusals_stop_the_run_and_the_rest_waits(engine, archive):
    domains = [f"firma{number:03d}.de" for number in range(fetch.STEP + 1)]
    for number, domain in enumerate(domains):
        firm(engine, f"f-{number:012x}", domain)
        in_archive(engine, domain, impressum=place(domain, number))
        archive.records[number] = record()
    # The first step goes through; the second meets three refusals.
    archive.records[fetch.STEP] = [RuntimeError("HTTP 403")] * 3 + [record()]
    report, _ = run(engine)
    assert report["status"] == "running"
    assert fetch.refused()
    assert sql(engine, "SELECT count(*) FROM page")[0][0] == fetch.STEP
    assert archive.waits.count(fetch.WAIT_AFTER_REFUSAL) == 2
    # The next start, later, goes on where it stopped.
    fetch.reset()
    sql(engine, "UPDATE job_item SET not_before = now()")
    report, _ = run(engine)
    assert report["status"] == "done"
    assert report["resumed"] is True
    assert sql(engine, "SELECT count(*) FROM page")[0][0] == fetch.STEP + 1


def test_the_guard_sees_what_a_fetch_run_must_leave_alone(engine):
    firm(engine, "f-000000000001", "alpha.de")
    with engine.begin() as connection:
        before = fetch.guard(connection)
        pages.store(connection, pages.Page(
            domain="alpha.de", url="https://alpha.de/impressum",
            kind="impressum", origin="live", html=HTML,
            fetched_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
        assert fetch.guard(connection) == before
        connection.execute(sa.text("UPDATE company SET legal_name = 'X'"))
        after = fetch.guard(connection)
    assert [name for name in after if after[name] != before[name]] == [
        "company"]
