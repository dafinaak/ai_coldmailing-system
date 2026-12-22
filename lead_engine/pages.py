"""The pages of the firms' websites, kept whole (phase 4, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (V3: the pages are kept, as she decided on 15.12.2026).

A page is stored once per address, text and kind: the same Impressum read
again, from the archive or live, is the same row; a changed text is a new
row, so the history of a firm's Impressum stays. The HTML is kept as UTF-8,
gzip-compressed, so that a new rule can read the page again without
visiting anybody.

Since phase 5 (docs/lead-engine-faza5-plan-2026-12-21.md, V6) the home page
is kept as well, as a kind of its own: it shows what a firm offers, for its
profile. It is never read as an Impressum: newest() gives only the
Impressum and Kontakt pages, newest_home() the home page.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import gzip
import hashlib
from typing import Optional

from sqlalchemy import text

from lead_engine import clean

KINDS = ("impressum", "kontakt", "home")
# The pages an Impressum is read from.
LEGAL_KINDS = ("impressum", "kontakt")
ORIGINS = ("archive", "live")


class PageRefused(ValueError):
    """A page that breaks a rule of the table is refused before writing."""


@dataclass(frozen=True)
class Page:
    """One page as it was read. Archive pages carry their place in the
    archive; a live page has none."""
    domain: str
    url: str
    kind: str
    origin: str
    html: str
    fetched_at: datetime
    http_status: int = 200
    crawl: Optional[str] = None
    warc_filename: Optional[str] = None
    warc_offset: Optional[int] = None
    warc_length: Optional[int] = None
    # Common Crawl's digest of the record, when the archive gave one
    # (phase 9, V4).
    archive_digest: Optional[str] = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise PageRefused(f"unknown kind of page {self.kind!r}")
        if self.origin not in ORIGINS:
            raise PageRefused(f"unknown origin {self.origin!r}")
        if not self.url:
            raise PageRefused("a page needs its address")
        if clean.domain(self.domain) != self.domain:
            raise PageRefused(f"{self.domain!r} is not a cleaned domain")
        if self.fetched_at.tzinfo is None:
            raise PageRefused("fetched_at needs a time zone")
        place = (self.crawl, self.warc_filename, self.warc_offset,
                 self.warc_length)
        if self.origin == "archive" and None in place:
            raise PageRefused("an archive page needs its crawl, file, "
                              "offset and length")


def digest(html: str) -> str:
    """"sha256:" and the SHA-256 of the HTML as UTF-8."""
    return "sha256:" + hashlib.sha256(html.encode("utf-8")).hexdigest()


def pack(html: str) -> bytes:
    """The HTML, compressed. mtime=0: the same text gives the same bytes."""
    return gzip.compress(html.encode("utf-8"), mtime=0)


def unpack(data: bytes) -> str:
    return gzip.decompress(data).decode("utf-8")


_INSERT = text("""
    INSERT INTO page (domain, url, kind, origin, crawl, warc_filename,
                      warc_offset, warc_length, http_status, content_digest,
                      html_gzip, html_bytes, fetched_at, archive_digest)
    VALUES (:domain, :url, :kind, :origin, :crawl, :warc_filename,
            :warc_offset, :warc_length, :http_status, :content_digest,
            :html_gzip, :html_bytes, :fetched_at, :archive_digest)
    ON CONFLICT (url, content_digest, kind) DO NOTHING
    RETURNING id""")

_FOUND = text("SELECT id FROM page WHERE url = :url "
              "AND content_digest = :content_digest AND kind = :kind")


def store(connection, page: Page) -> tuple[int, bool]:
    """(id, new) of the page's row. new is False when the same address
    with the same text was stored already as the same kind of page: then
    nothing is written."""
    encoded = page.html.encode("utf-8")
    values = {"domain": page.domain, "url": page.url, "kind": page.kind,
              "origin": page.origin, "crawl": page.crawl,
              "warc_filename": page.warc_filename,
              "warc_offset": page.warc_offset,
              "warc_length": page.warc_length,
              "http_status": page.http_status,
              "content_digest": digest(page.html),
              "html_gzip": pack(page.html), "html_bytes": len(encoded),
              "fetched_at": page.fetched_at,
              "archive_digest": page.archive_digest}
    new_id = connection.scalar(_INSERT, values)
    if new_id is not None:
        return new_id, True
    found = connection.scalar(_FOUND, values)
    if page.archive_digest:
        note_archive_digest(connection, found, page.archive_digest)
    return found, False


def note_archive_digest(connection, page_id, archive_digest) -> None:
    """Give a stored page the archive's digest it has none of yet: a page
    fetched before phase 9, or the same text found again at another place
    of the archive."""
    connection.execute(text(
        "UPDATE page SET archive_digest = :digest WHERE id = :id "
        "AND origin = 'archive' AND archive_digest IS NULL"),
        {"id": page_id, "digest": archive_digest})


def same_text_in_archive(connection, url, kind, archive_digest) -> bool:
    """Is the text the archive gives this digest stored already, for this
    address and kind (phase 9, V4)? Then a newer capture of it is not
    fetched: Common Crawl's digest is that of the record's content, and the
    same content read again gives the same page."""
    if not archive_digest:
        return False
    return connection.scalar(text(
        "SELECT EXISTS (SELECT 1 FROM page WHERE origin = 'archive' "
        "AND url = :url AND kind = :kind AND archive_digest = :digest)"),
        {"url": url, "kind": kind, "digest": archive_digest})


def in_archive_already(connection, warc_filename, warc_offset,
                       kind=None, archive_digest=None) -> bool:
    """Is this record of the archive stored already (as this kind of
    page, when one is given)? Then it is not fetched again. With the
    archive's digest of the record, a stored row that has none yet gets it
    (phase 9, V4)."""
    found = connection.scalar(text(
        "SELECT min(id) FROM page WHERE origin = 'archive' "
        "AND warc_filename = :file AND warc_offset = :offset "
        "AND (CAST(:kind AS text) IS NULL OR kind = :kind)"),
        {"file": warc_filename, "offset": warc_offset, "kind": kind})
    if found is not None and archive_digest:
        connection.execute(text(
            "UPDATE page SET archive_digest = :digest WHERE origin = "
            "'archive' AND warc_filename = :file AND warc_offset = :offset "
            "AND (CAST(:kind AS text) IS NULL OR kind = :kind) "
            "AND archive_digest IS NULL"),
            {"file": warc_filename, "offset": warc_offset, "kind": kind,
             "digest": archive_digest})
    return found is not None


_COLUMNS = ("id, domain, url, kind, origin, crawl, warc_filename, "
            "warc_offset, warc_length, http_status, content_digest, "
            "html_gzip, fetched_at")


def _row(row) -> tuple[int, Page]:
    return row.id, Page(
        domain=row.domain, url=row.url, kind=row.kind, origin=row.origin,
        html=unpack(row.html_gzip), fetched_at=row.fetched_at,
        http_status=row.http_status, crawl=row.crawl,
        warc_filename=row.warc_filename, warc_offset=row.warc_offset,
        warc_length=row.warc_length)


def load(connection, page_id) -> tuple[int, Page]:
    row = connection.execute(text(f"SELECT {_COLUMNS} FROM page "
                                  "WHERE id = :id"), {"id": page_id}).one()
    return _row(row)


def newest(connection, domain) -> Optional[tuple[int, Page]]:
    """The page to read for a domain: its newest Impressum, else its newest
    Kontakt page; None when there is neither. Never a home page."""
    row = connection.execute(text(
        f"SELECT {_COLUMNS} FROM page WHERE domain = :domain "
        "AND kind IN ('impressum', 'kontakt') "
        "ORDER BY kind = 'impressum' DESC, fetched_at DESC, id DESC "
        "LIMIT 1"), {"domain": domain}).first()
    return None if row is None else _row(row)


def newest_home(connection, domain) -> Optional[tuple[int, Page]]:
    """The newest home page of a domain, or None (phase 5)."""
    row = connection.execute(text(
        f"SELECT {_COLUMNS} FROM page WHERE domain = :domain "
        "AND kind = 'home' ORDER BY fetched_at DESC, id DESC LIMIT 1"),
        {"domain": domain}).first()
    return None if row is None else _row(row)
