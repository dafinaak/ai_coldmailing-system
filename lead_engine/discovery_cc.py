"""Phase 3, step 2: Common Crawl's candidates, from the index on disk
(20.12.2026).

Plan: docs/lead-engine-faza3-plan-2026-12-18.md, step 2, approved by Dafina
on 20.12.2026 with V1 (three crawls), V2 (.de only) and V4 (keep where the
Impressum lies; phase 4 reads it).

The index files that hold the .de pages were fetched in phase 0
(werkzeuge/lead-engine-cc-index.py --crawl X --fetch all) and lie in
laeufe/lead-engine/cc-index/<crawl>/, listed in de-files.json with the
number of rows the archive gave for each. Nothing is asked of the archive
here: DuckDB reads the files on disk. A run refuses to start while one of
them is missing or not whole.

A candidate is a host - a website such as firma.de or firma.jimdo.de - that
answered 200 at least once. www.firma.de and firma.de are one host, as are
firma.de and firma.de:8080 (lead_engine/clean.py); firma.jimdo.de and
andere.jimdo.de stay two. The host comes from url_surtkey, whose order the
files are sorted in; only keys under "de," are read, so the rows of the
neighbouring TLDs at the edges of a file stay out (V2).

With each host is kept, per index file, how many pages it had and whether
one of them was an Impressum, Kontakt or home page; and its best page of
each kind with where the record lies in the archive (V4). As in phase 0
(lead_engine/coverage.py): a page counts only with the answer 200, a 404 or
a redirect is no page; the kind comes from the path (impressum|imprint;
kontakt|contact|ueber-uns|uber-uns|about|team; the home page: the root, an
index file, home or startseite); the best page is the newest, then the one
with the shorter address. The home page was added in phase 5
(docs/lead-engine-faza5-plan-2026-12-21.md, V6): it shows what a firm
offers, for its profile; it is kept beside the others and is never the
page the row shows.

Hosts of platforms (Facebook and the like, directories) are no firm: they
are counted and left out.

One run per crawl, one step per index file. A host can lie in two
neighbouring files - the files are cut by key, not by host: each file adds
its own numbers to the host's row (lead_engine/discovery.py).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import duckdb

from lead_engine import cc_index, clean, coverage, discovery

SOURCE = "common_crawl"
PROJECT = Path(__file__).resolve().parent.parent
INDEX_DIR = PROJECT / "laeufe" / "lead-engine" / "cc-index"
LISTING = "de-files.json"
TLD = "de"
CRAWL_NAME = re.compile(r"^CC-MAIN-\d{4}-\d{2}$")
# The columns read. Phase 0 used all but url and content_digest, which
# belong to the same index table; a file without one of them is refused.
NEEDED = ("url_surtkey", "url", "url_host_registered_domain", "url_path",
          "fetch_status", "fetch_time", "content_digest", "warc_filename",
          "warc_record_offset", "warc_record_length")
DROP_REASONS = ("no_ok_page", "not_a_domain", "unclean_host", "platform")
FETCH_ROWS = 10_000
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# The host of a key: 'de,firma,www:8080)/impressum' -> 'firma.de'. The same
# steps as lead_engine/clean.domain: the port goes, the labels are turned
# round, leading "www." go, dots at the ends go.
_HOST = ("trim(regexp_replace(array_to_string(list_reverse(string_split("
         "split_part(split_part(url_surtkey, ')', 1), ':', 1), ',')), '.'), "
         "'^(www\\.)+', ''), '.')")

_HOSTS = f"""
WITH pages AS (
    SELECT {_HOST} AS host, url_host_registered_domain AS registered,
           url, fetch_status, epoch_ms(fetch_time) AS fetched_ms,
           warc_filename, warc_record_offset, warc_record_length,
           content_digest,
           CASE WHEN fetch_status = 200
                     AND regexp_matches(lower(url_path), '{coverage.IMPRESSUM}')
                THEN 'impressum'
                WHEN fetch_status = 200
                     AND regexp_matches(lower(url_path), '{coverage.KONTAKT}')
                THEN 'kontakt'
                WHEN fetch_status = 200
                     AND regexp_matches(lower(url_path), '{coverage.HOME}')
                THEN 'home' END AS kind
    FROM read_parquet(?)
    WHERE url_surtkey BETWEEN '{TLD},' AND '{TLD},~'
),
hosts AS (
    SELECT host, min(registered) AS registered, count(*) AS pages,
           count(*) FILTER (WHERE fetch_status = 200) AS ok_pages,
           max(fetched_ms) AS last_ms
    FROM pages GROUP BY host
),
best AS (
    SELECT * FROM (
        SELECT host, kind, url, fetched_ms, warc_filename,
               warc_record_offset, warc_record_length, content_digest,
               row_number() OVER (PARTITION BY host, kind
                                  ORDER BY fetched_ms DESC, length(url),
                                           url DESC) AS n
        FROM pages WHERE kind IS NOT NULL)
    WHERE n = 1
)
SELECT h.host, h.registered, h.pages, h.ok_pages, h.last_ms,
       i.url, i.fetched_ms, i.warc_filename, i.warc_record_offset,
       i.warc_record_length, i.content_digest,
       k.url, k.fetched_ms, k.warc_filename, k.warc_record_offset,
       k.warc_record_length, k.content_digest,
       m.url, m.fetched_ms, m.warc_filename, m.warc_record_offset,
       m.warc_record_length, m.content_digest
FROM hosts h
LEFT JOIN best i ON i.host = h.host AND i.kind = 'impressum'
LEFT JOIN best k ON k.host = h.host AND k.kind = 'kontakt'
LEFT JOIN best m ON m.host = h.host AND m.kind = 'home'
ORDER BY h.host
"""


class CommonCrawlError(discovery.DiscoveryRefused):
    """The index on disk cannot be read as it should. Said loudly - never an
    empty result."""


# -------------------------------------------------------------- the run

def _check_columns(con, path):
    cursor = con.execute("SELECT * FROM read_parquet(?) LIMIT 0", [str(path)])
    have = {column[0] for column in cursor.description}
    missing = [name for name in NEEDED if name not in have]
    if missing:
        raise CommonCrawlError(
            f"{Path(path).name} has no column(s) {', '.join(missing)}: is it "
            f"an index file of Common Crawl's index table?")


def plan(crawl, index_dir=INDEX_DIR) -> discovery.Job:
    """The run of one crawl: one step per .de index file on disk. Refused
    while a file is missing, or holds another number of rows than the
    archive said."""
    if not CRAWL_NAME.match(str(crawl)):
        raise CommonCrawlError(f"{crawl!r} is not the name of a crawl, such "
                               f"as CC-MAIN-2026-47")
    folder = Path(index_dir) / crawl
    listing = folder / LISTING
    fetch = (f"werkzeuge/lead-engine-cc-index.py --crawl {crawl} "
             f"--fetch all")
    if not listing.exists():
        raise CommonCrawlError(f"{listing} is missing: the .de index of "
                               f"{crawl} is not on this machine ({fetch})")
    listed = json.loads(listing.read_text(encoding="utf-8"))
    if not listed:
        raise CommonCrawlError(f"{listing} lists no files")
    steps, problems = [], []
    for entry in listed:
        path = folder / Path(entry["url"]).name
        if not path.exists():
            problems.append(f"{path.name} is not on disk")
            continue
        rows = cc_index.parquet_rows(path)
        if rows != entry["rows"]:
            problems.append(f"{path.name} has {rows:,} rows, the archive "
                            f"said {entry['rows']:,}")
            continue
        steps.append((path.name, {"crawl": crawl, "file": str(path),
                                  "rows": rows}))
    if problems:
        raise CommonCrawlError(
            f"{len(problems)} of the {len(listed)} .de index files of "
            f"{crawl} are not whole ({'; '.join(problems[:5])}); nothing is "
            f"read. {fetch} fetches what is missing.")
    con = duckdb.connect()
    try:
        _check_columns(con, steps[0][1]["file"])
    finally:
        con.close()
    return discovery.Job(SOURCE, crawl, steps, {
        "crawl": crawl, "tld": TLD, "files": len(steps),
        "rows": sum(payload["rows"] for _, payload in steps),
        "index_dir": str(folder)})


# ------------------------------------------------------- one index file

def _iso(ms) -> str:
    return (_EPOCH + timedelta(milliseconds=int(ms))).isoformat()


def _page(crawl, values):
    url, ms, warc, offset, length, digest = values
    if url is None:
        return None
    return {"url": url, "crawl": crawl, "fetch_time": _iso(ms),
            "warc_filename": warc, "warc_record_offset": int(offset),
            "warc_record_length": int(length), "digest": digest}


def _candidate(row, crawl, key, numbers):
    host, registered, pages, ok_pages, last_ms = row[:5]
    numbers["hosts"] += 1
    numbers["pages"] += int(pages)
    reason = None
    if not ok_pages:
        reason = "no_ok_page"
    elif clean.domain(host) is None:
        reason = "not_a_domain"
    elif clean.domain(host) != host:
        reason = "unclean_host"
    elif discovery.is_platform(host):
        reason = "platform"
    if reason:
        numbers["dropped"][reason] += 1
        return None
    impressum, kontakt = _page(crawl, row[5:11]), _page(crawl, row[11:17])
    home = _page(crawl, row[17:23])
    numbers["kept"] += 1
    numbers["with_impressum"] += impressum is not None
    numbers["with_kontakt"] += kontakt is not None
    numbers["with_home"] += home is not None
    seen = {key: {"pages": int(pages), "ok_pages": int(ok_pages),
                  "last_fetch": _iso(last_ms),
                  "impressum": impressum is not None,
                  "kontakt": kontakt is not None,
                  "home": home is not None}}
    return discovery.common_crawl_candidate(host, registered, seen,
                                            impressum, kontakt, home)


def _hosts(path, crawl, numbers):
    """The candidates of one index file, one after the other: the file is
    never in memory at once. numbers is filled as they come."""
    key = f"{crawl}/{Path(path).name}"
    con = duckdb.connect()
    try:
        _check_columns(con, path)
        cursor = con.execute(_HOSTS, [str(path)])
        while rows := cursor.fetchmany(FETCH_ROWS):
            for row in rows:
                candidate = _candidate(row, crawl, key, numbers)
                if candidate is not None:
                    yield candidate
    except duckdb.Error as error:
        raise CommonCrawlError(f"reading {path} failed: {error}") from error
    finally:
        con.close()


def read_step(payload) -> tuple:
    """One index file: its candidates (read while they are written) and the
    numbers, which are complete once the candidates are."""
    path = Path(payload["file"])
    if not path.exists():
        raise CommonCrawlError(f"{path} is not on disk any more")
    numbers = {"hosts": 0, "pages": 0, "kept": 0, "with_impressum": 0,
               "with_kontakt": 0, "with_home": 0,
               "dropped": dict.fromkeys(DROP_REASONS, 0)}
    return _hosts(path, payload["crawl"], numbers), numbers


step = discovery.register(SOURCE, read_step)
