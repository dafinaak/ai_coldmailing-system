"""Phase 9, V4 and V2: the monthly refresh reads only what is new or
changed, and judges the firms only with the free stages (22.12.2026).

- a newer capture of a page whose text the archive's digest shows we have
  is not fetched again (lead_engine/pages.py, impressum_fetch.py);
- `read --only-new` reads only the pages without a reading of these rules
  (lead_engine/impressum_store.py);
- every row a reading of a source saw carries the moment, so a place no
  newer reading has keeps an older one (lead_engine/discovery.py);
- `classify --free-only` never asks the AI and needs no budget; what it
  leaves waits for Dafina's word (lead_engine/classify.py).

The archive, the AI and the firms are invented; nothing leaves the machine.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (classify, discovery, impressum_nlp, impressum_rules,
                         impressum_store, pages)
from tests import test_lead_engine_companies_command as companies
from tests import test_lead_engine_impressum_fetch as fetching
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_companies_command import (  # noqa: F401
    ai, reports, zone_30)
from tests.test_lead_engine_discovery import overture
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)
from tests.test_lead_engine_impressum_fetch import archive  # noqa: F401

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
DEC = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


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


# ------------------------------------------------- the same text again

def capture(domain, offset, crawl, digest):
    return {"url": f"https://{domain}/impressum", "crawl": crawl,
            "fetch_time": "2026-12-10T09:00:00+00:00",
            "warc_filename": f"crawl-data/{crawl}/x.warc.gz",
            "warc_record_offset": offset, "warc_record_length": 500,
            "digest": digest}


def newest_capture(engine, domain, place):
    """What the reading of a newer crawl leaves at the domain's row."""
    sql(engine, "UPDATE source_record SET raw = CAST(:raw AS jsonb) WHERE "
                "source = 'common_crawl' AND source_id = :domain",
        domain=domain, raw=json.dumps({"impressum": place, "kontakt": None}))


def archive_digests(engine):
    return sql(engine, "SELECT warc_offset, archive_digest FROM page "
                       "ORDER BY id")


def test_a_newer_capture_of_the_same_text_is_not_fetched(engine, archive):
    fetching.firm(engine, "f-000000000001", "alpha.de")
    fetching.in_archive(engine, "alpha.de", impressum=capture(
        "alpha.de", 1, "CC-MAIN-2026-47", "sha1:AAA"))
    archive.records[1] = fetching.record()
    assert fetching.run(engine)[0]["counts"]["stored"] == 1
    assert archive_digests(engine) == [(1, "sha1:AAA")]

    # The next crawl holds the same text at another place: not fetched.
    newest_capture(engine, "alpha.de", capture("alpha.de", 2,
                                               "CC-MAIN-2026-51",
                                               "sha1:AAA"))
    report, _ = fetching.run(engine)
    assert report["counts"]["same_text_before"] == 1
    assert archive.asked == [1]

    # A changed text is fetched, and kept beside the older one.
    newest_capture(engine, "alpha.de", capture("alpha.de", 3,
                                               "CC-MAIN-2026-51",
                                               "sha1:BBB"))
    archive.records[3] = fetching.record(fetching.HTML.replace(
        "Jörg Weiß", "Jörg Weiß, Anna Beispiel"))
    report, _ = fetching.run(engine)
    assert report["counts"]["stored"] == 1
    assert archive.asked == [1, 3]
    assert archive_digests(engine) == [(1, "sha1:AAA"), (3, "sha1:BBB")]


def test_a_page_fetched_before_phase_9_gets_its_digest_when_seen(engine,
                                                                 archive):
    fetching.firm(engine, "f-000000000001", "alpha.de")
    place = capture("alpha.de", 1, "CC-MAIN-2026-47", "sha1:AAA")
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain="alpha.de", url=place["url"], kind="impressum",
            origin="archive", html=fetching.HTML, fetched_at=NOV,
            crawl=place["crawl"], warc_filename=place["warc_filename"],
            warc_offset=1, warc_length=500))
    assert archive_digests(engine) == [(1, None)]
    fetching.in_archive(engine, "alpha.de", impressum=place)
    report, _ = fetching.run(engine)
    assert report["counts"]["stored_before"] == 1
    assert archive_digests(engine) == [(1, "sha1:AAA")]
    newest_capture(engine, "alpha.de", capture("alpha.de", 2,
                                               "CC-MAIN-2026-51",
                                               "sha1:AAA"))
    assert fetching.run(engine)[0]["counts"]["same_text_before"] == 1
    assert archive.asked == []


def test_the_same_text_stored_again_names_its_digest_once(engine):
    def store(offset, digest):
        with engine.begin() as connection:
            return pages.store(connection, pages.Page(
                domain="alpha.de", url="https://alpha.de/impressum",
                kind="impressum", origin="archive", html=fetching.HTML,
                fetched_at=NOV, crawl="CC-MAIN-2026-47",
                warc_filename="crawl-data/CC-MAIN-2026-47/x.warc.gz",
                warc_offset=offset, warc_length=500, archive_digest=digest))

    first, new = store(1, None)
    assert new
    assert store(2, "sha1:AAA") == (first, False)
    assert store(3, "sha1:ZZZ") == (first, False)
    # The first digest given stays: a stored page is never overwritten.
    assert archive_digests(engine) == [(1, "sha1:AAA")]
    with engine.begin() as connection:
        assert pages.same_text_in_archive(
            connection, "https://alpha.de/impressum", "impressum",
            "sha1:AAA")
        assert not pages.same_text_in_archive(
            connection, "https://alpha.de/impressum", "kontakt", "sha1:AAA")
        assert not pages.same_text_in_archive(
            connection, "https://alpha.de/impressum", "impressum", None)


# ------------------------------------------------------- --only-new

def impressum_page(name, line="Geschäftsführer: Jörg Weiß"):
    return (f"<html><body><h1>Impressum</h1><p>{name} GmbH<br>Lindenstraße "
            f"5<br>30159 Hannover</p><p>{line}</p></body></html>")


def a_firm_read(engine, number, domain, when=NOV):
    uid = f"f-00000000000{number}"
    sql(engine, "INSERT INTO company (firma_uid, kennung, domain) VALUES "
                "(:uid, :uid, :domain)", uid=uid, domain=domain)
    return read(engine, domain, impressum_page(domain), when)


def read(engine, domain, html, when):
    page = pages.Page(domain=domain, url=f"https://{domain}/impressum",
                      kind="impressum", origin="live", html=html,
                      fetched_at=when)
    with engine.begin() as connection:
        run_id = discovery.start_run(connection, impressum_store.SOURCE,
                                     f"test-{domain}-{when:%m%d}", {})
        page_id, _ = pages.store(connection, page)
        reading = impressum_rules.read(html, domain=domain)
        reading.nlp_version = impressum_nlp.version()
        impressum_store.write(connection, page_id, page, reading, run_id)
    return page_id


def planned(engine, only_new=True):
    with engine.begin() as connection:
        job = impressum_store.plan(connection, only_new=only_new)
    return job, sorted(domain for _, payload in job.steps
                       for domain in payload["domains"])


def test_only_the_pages_without_a_reading_of_these_rules_are_read(
        engine, monkeypatch):
    monkeypatch.setattr(impressum_nlp, "version", lambda: "nlp-test")
    for number, domain in enumerate(("alpha.de", "beta.de", "gamma.de",
                                     "delta.de"), 1):
        a_firm_read(engine, number, domain)
    job, domains = planned(engine)
    assert domains == []
    assert job.params["read_before"] == 4 and job.params["to_read"] == 0
    assert job.params["with_page"] == 4

    # alpha: a newer page with a changed text. beta: read with older
    # rules. gamma: with another NLP. delta: as it was.
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain="alpha.de", url="https://alpha.de/impressum",
            kind="impressum", origin="live",
            html=impressum_page("alpha.de", "Geschäftsführerin: Anna Neu"),
            fetched_at=DEC))
    sql(engine, "UPDATE source_record SET raw = jsonb_set(raw, "
                "'{reading,rules_version}', '\"rules-old\"') "
                "WHERE source = :source AND domain = 'beta.de'",
        source=impressum_store.SOURCE)
    sql(engine, "UPDATE source_record SET raw = jsonb_set(raw, "
                "'{reading,nlp_version}', '\"nlp-old\"') "
                "WHERE source = :source AND domain = 'gamma.de'",
        source=impressum_store.SOURCE)
    job, domains = planned(engine)
    assert domains == ["alpha.de", "beta.de", "gamma.de"]
    assert job.key.startswith(f"all-new-{impressum_rules.RULES_VERSION}-")
    assert (job.params["read_before"], job.params["to_read"],
            job.params["with_page"]) == (1, 3, 4)
    # Without --only-new every page is read again, as before.
    every, domains = planned(engine, only_new=False)
    assert domains == ["alpha.de", "beta.de", "delta.de", "gamma.de"]
    assert "only_new" not in every.params
    assert not every.key.startswith("all-new-")


# ------------------------------------------------------ last_seen_at

def test_every_row_a_reading_saw_carries_the_moment(engine):
    with engine.begin() as connection:
        run_id = discovery.start_run(connection, "overture", "2026-11-18.0",
                                     {})
        discovery.write(connection, [overture("ovt-1"),
                                     overture("ovt-2", domain="zweite.de")],
                        run_id)
    assert sql(engine, "SELECT count(*) FROM source_record WHERE "
                       "last_seen_at IS NULL")[0][0] == 0
    sql(engine, "UPDATE source_record SET last_seen_at = :at",
        at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    with engine.begin() as connection:
        newer = discovery.start_run(connection, "overture", "2026-12-17.0",
                                    {})
        discovery.write(connection, [overture("ovt-1")], newer)
    seen = dict(sql(engine, "SELECT source_id, last_seen_at FROM "
                            "source_record"))
    # Seen again, unchanged: the moment is new. Not seen: it keeps the old
    # one, and nothing is taken away.
    assert seen["ovt-1"] > datetime(2026, 6, 1, tzinfo=timezone.utc)
    assert seen["ovt-2"] == datetime(2026, 1, 1, tzinfo=timezone.utc)


# --------------------------------------------------- --free-only

def test_the_monthly_judging_never_asks_the_ai(url, reports, backups, ai):
    companies.run(reports, "profiles")
    companies.candidate(url)
    companies.run(reports, "create", "--zone", "30")
    code, report = companies.run(reports, "classify", "--all",
                                 "--free-only")
    assert code == companies.command.DONE
    assert report["free_only"] is True
    assert report["counts"][classify.WAITING_FOR_THE_AI] == 1
    assert ai.asked == []
    assert companies.count(url, "profile_result") == 0
    # With her word and a budget, the AI judges what waits.
    code, report = companies.run(reports, "classify", "--all",
                                 "--budget-usd", "0.5")
    assert code == companies.command.DONE
    assert report["counts"]["asked"] == 2


# ------------------------------------------- what V4 only counts

def test_places_a_newer_reading_no_longer_has_are_kept_and_counted(engine):
    from lead_engine import quality
    old_moment = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with engine.begin() as connection:
        older = discovery.start_run(connection, "overture", "2026-11-18.0",
                                    {})
        discovery.write(connection, [overture("ovt-1"),
                                     overture("ovt-2", domain="zweite.de")],
                        older)
    sql(engine, "UPDATE discovery_run SET status = 'done', started_at = "
                ":at, completed_at = :at WHERE id = :id", at=old_moment,
        id=older)
    sql(engine, "UPDATE source_record SET last_seen_at = :at", at=old_moment)
    with engine.connect() as connection:
        # The newest reading that is done saw both.
        assert quality.not_seen(connection) == {"overture": 0}
    with engine.begin() as connection:
        newer = discovery.start_run(connection, "overture", "2026-12-17.0",
                                    {})
        discovery.write(connection, [overture("ovt-1")], newer)
    with engine.connect() as connection:
        # Not done yet: the done reading before it still counts.
        assert quality.not_seen(connection) == {"overture": 0}
    sql(engine, "UPDATE discovery_run SET status = 'done', completed_at = "
                "now() WHERE id = :id", id=newer)
    with engine.connect() as connection:
        assert quality.not_seen(connection) == {"overture": 1}
    # Counted, and kept: nothing is taken away.
    assert sql(engine, "SELECT count(*) FROM source_record")[0][0] == 2


def test_a_reading_that_marked_nothing_is_not_counted(engine):
    from lead_engine import quality
    with engine.begin() as connection:
        run_id = discovery.start_run(connection, "overture", "2026-11-18.0",
                                     {})
        discovery.write(connection, [overture("ovt-1")], run_id)
    sql(engine, "UPDATE source_record SET last_seen_at = NULL")
    sql(engine, "UPDATE discovery_run SET status = 'done', completed_at = "
                "now()")
    with engine.connect() as connection:
        # Read before phase 9: what it saw is not known.
        assert quality.not_seen(connection) == {}


def test_a_firm_whose_page_changed_after_its_judgment_is_only_counted(
        engine):
    from lead_engine import profiles, quality
    from tests.lead_engine_people import firm, judged
    with engine.begin() as connection:
        profiles.ensure(connection)
    uid = firm(engine, "Geaendert Muster", "geaendert.example")
    other = firm(engine, "Gleich Muster", "gleich.example")

    def home(domain, text, at):
        with engine.begin() as connection:
            page_id, new = pages.store(connection, pages.Page(
                domain=domain, url=f"https://{domain}/", kind="home",
                origin="live", html=f"<html><body>{text}</body></html>",
                fetched_at=at))
        if new:
            sql(engine, "UPDATE page SET created_at = :at WHERE id = :id",
                at=at, id=page_id)
        return new

    before = datetime(2026, 11, 1, tzinfo=timezone.utc)
    after = datetime(2026, 12, 1, tzinfo=timezone.utc)
    home("geaendert.example", "alt", before)
    home("gleich.example", "gleich", before)
    industries = [row[0] for row in sql(
        engine, "SELECT DISTINCT key FROM industry_profile "
                "WHERE kind = 'industry'")]
    for profile in industries:
        judged(engine, uid, profile, "yes")
        judged(engine, other, profile, "yes")
    sql(engine, "UPDATE profile_result SET checked_at = :at",
        at=datetime(2026, 11, 15, tzinfo=timezone.utc))
    assert home("geaendert.example", "neu", after)          # changed
    assert not home("gleich.example", "gleich", after)      # the same
    with engine.connect() as connection:
        assert quality.changed_since_judgment(connection) == 1
    # Not judged again: the judgment of the newest version stays the only
    # one, and the free judging has nobody to judge for it.
    assert sql(engine, "SELECT count(*) FROM profile_result WHERE "
                       "firma_uid = :uid", uid=uid)[0][0] == len(industries)
    with engine.connect() as connection:
        assert connection.scalar(sa.text(quality._UNJUDGED)) == 0
