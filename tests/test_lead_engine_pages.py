"""The pages of the websites, kept whole (phase 4, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V3. Every firm and page
here is invented.
"""
from datetime import datetime, timedelta, timezone
import gzip
import re

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import pages
from lead_engine.pages import Page, PageRefused
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

UTC = timezone.utc
WHEN = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
HTML = ("<html><body><h1>Impressum</h1><p>Beispiel Systemhaus GmbH<br>"
        "Müllerstraße 5, 30159 Hannover</p><p>Geschäftsführer: "
        "Jörg Weiß</p></body></html>")


def archive_page(html=HTML, url="https://beispiel-systemhaus.de/impressum",
                 when=WHEN, offset=4711, kind="impressum",
                 domain="beispiel-systemhaus.de"):
    return Page(domain=domain, url=url, kind=kind, origin="archive",
                html=html, fetched_at=when, crawl="CC-MAIN-2026-47",
                warc_filename="crawl-data/CC-MAIN-2026-47/x.warc.gz",
                warc_offset=offset, warc_length=2048)


def live_page(html=HTML, url="https://beispiel-systemhaus.de/impressum",
              when=WHEN, kind="impressum"):
    return Page(domain="beispiel-systemhaus.de", url=url, kind=kind,
                origin="live", html=html, fetched_at=when)


# ------------------------------------------------------------ without a DB

def test_the_digest_has_the_shape_the_table_checks():
    value = pages.digest(HTML)
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", value)
    assert value == pages.digest(HTML)
    assert value != pages.digest(HTML + " ")


def test_a_packed_page_comes_back_exactly():
    packed = pages.pack(HTML)
    assert gzip.decompress(packed).decode("utf-8") == HTML
    assert pages.unpack(packed) == HTML
    assert len(packed) < len(HTML.encode("utf-8")) * 2


def test_the_same_text_packs_to_the_same_bytes():
    assert pages.pack(HTML) == pages.pack(HTML)


@pytest.mark.parametrize("change, reason", [
    ({"kind": "team"}, "unknown kind"),
    ({"origin": "cache"}, "unknown origin"),
    ({"url": ""}, "needs its address"),
    ({"domain": "www.beispiel-systemhaus.de"}, "not a cleaned domain"),
    ({"domain": "Beispiel-Systemhaus.de"}, "not a cleaned domain"),
    ({"fetched_at": datetime(2026, 11, 20, 9, 30)}, "time zone"),
    ({"warc_offset": None}, "needs its crawl"),
    ({"crawl": None}, "needs its crawl"),
])
def test_a_page_that_breaks_a_rule_is_refused_before_writing(change, reason):
    values = {"domain": "beispiel-systemhaus.de",
              "url": "https://beispiel-systemhaus.de/impressum",
              "kind": "impressum", "origin": "archive", "html": HTML,
              "fetched_at": WHEN, "crawl": "CC-MAIN-2026-47",
              "warc_filename": "x.warc.gz", "warc_offset": 1,
              "warc_length": 2, **change}
    with pytest.raises(PageRefused, match=reason):
        Page(**values)


def test_a_live_page_needs_no_place_in_the_archive():
    assert live_page().warc_filename is None


# ---------------------------------------------------------------- with a DB

@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    yield engine
    engine.dispose()


def count(connection):
    return connection.scalar(sa.text("SELECT count(*) FROM page"))


def test_a_page_is_stored_once(engine):
    with engine.begin() as connection:
        first, new = pages.store(connection, archive_page())
        again, new_again = pages.store(connection, archive_page())
        assert (new, new_again) == (True, False)
        assert again == first
        assert count(connection) == 1


def test_the_same_text_read_live_later_is_the_same_row(engine):
    with engine.begin() as connection:
        first, _ = pages.store(connection, archive_page())
        later, new = pages.store(connection, live_page(
            when=WHEN + timedelta(days=30)))
        assert (later, new) == (first, False)
        assert count(connection) == 1


def test_a_changed_text_is_a_new_row_and_the_old_one_stays(engine):
    changed = HTML.replace("Jörg Weiß", "Anna Beispiel")
    with engine.begin() as connection:
        old, _ = pages.store(connection, archive_page())
        new, is_new = pages.store(connection, live_page(
            html=changed, when=WHEN + timedelta(days=30)))
        assert is_new and new != old
        assert count(connection) == 2
        assert pages.load(connection, old)[1].html == HTML
        assert pages.load(connection, new)[1].html == changed


def test_a_stored_page_comes_back_exactly(engine):
    with engine.begin() as connection:
        page_id, _ = pages.store(connection, archive_page())
        loaded_id, loaded = pages.load(connection, page_id)
        row = connection.execute(sa.text(
            "SELECT html_bytes, content_digest FROM page")).one()
    assert loaded_id == page_id
    assert loaded == archive_page()
    assert row.html_bytes == len(HTML.encode("utf-8"))
    assert row.content_digest == pages.digest(HTML)


def test_the_newest_impressum_is_read_before_any_kontakt_page(engine):
    with engine.begin() as connection:
        pages.store(connection, archive_page(when=WHEN))
        newer, _ = pages.store(connection, archive_page(
            html=HTML + "<!-- neu -->", when=WHEN + timedelta(days=60),
            offset=9000))
        pages.store(connection, live_page(
            html="<p>Kontakt</p>", url="https://beispiel-systemhaus.de/kontakt",
            when=WHEN + timedelta(days=90), kind="kontakt"))
        found_id, found = pages.newest(connection, "beispiel-systemhaus.de")
    assert found_id == newer
    assert found.kind == "impressum"


def test_a_kontakt_page_is_read_when_there_is_no_impressum(engine):
    with engine.begin() as connection:
        kontakt, _ = pages.store(connection, live_page(
            html="<p>Kontakt</p>", url="https://beispiel-systemhaus.de/kontakt",
            kind="kontakt"))
        assert pages.newest(connection, "beispiel-systemhaus.de")[0] == kontakt
        assert pages.newest(connection, "andere-firma.de") is None


def test_an_archive_record_stored_already_is_known(engine):
    page = archive_page()
    with engine.begin() as connection:
        assert not pages.in_archive_already(
            connection, page.warc_filename, page.warc_offset)
        pages.store(connection, page)
        assert pages.in_archive_already(
            connection, page.warc_filename, page.warc_offset)
        assert not pages.in_archive_already(
            connection, page.warc_filename, page.warc_offset + 1)


_RAW = sa.text("""
    INSERT INTO page (domain, url, kind, origin, crawl, warc_filename,
                      warc_offset, warc_length, http_status, content_digest,
                      html_gzip, html_bytes, fetched_at)
    VALUES (:domain, 'https://x.de/impressum', 'impressum', :origin, :crawl,
            NULL, NULL, NULL, 200, :digest, '\\x00', 1, now())""")


@pytest.mark.parametrize("values, constraint", [
    ({"domain": "www.x.de", "origin": "live", "crawl": None,
      "digest": "sha256:" + "a" * 64}, "domain_is_clean"),
    ({"domain": "x.de", "origin": "archive", "crawl": "CC-MAIN-2026-47",
      "digest": "sha256:" + "a" * 64}, "archive_page_has_its_place"),
    ({"domain": "x.de", "origin": "live", "crawl": None,
      "digest": "md5:abc"}, "digest_shape"),
])
def test_the_table_itself_refuses_what_the_rules_forbid(engine, values,
                                                         constraint):
    with pytest.raises(sa.exc.IntegrityError, match=constraint):
        with engine.begin() as connection:
            connection.execute(_RAW, values)
