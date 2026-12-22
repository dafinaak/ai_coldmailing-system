"""Phase 4, step 2: the Impressum pages from the archive (21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

Which domains (V1, recommendation c): now only those we need - the domains
of the active firms (the 45,304 of the old chain) and those of the OSM and
Overture candidates of the profiles (phase 3). The whole archive comes with
phase 5. A run may be held to the postcodes of one zone: the first real run
is zone 30 (step 9).

Where the page lies: phase 3 kept, for every host, the best Impressum page
of the archive - else the best Kontakt page - with its WARC file, offset and
length (source_record, source "common_crawl", raw["impressum"] and
raw["kontakt"]). This module fetches exactly those bytes, one record at a
time, and keeps the page whole in the table page (V3,
lead_engine/pages.py). A domain the archive does not have is left for the
live visit (V4, lead_engine/live_crawl.py).

The pace is that of the tools of phase 0 (lead_engine/cc_index.py, Brake):
one page a second; after a refusal a minute's wait; after three refusals in
a row the run stops by itself, and the steps that are left wait for the
next start. A record stored before is never fetched again.

Since phase 9 (docs/lead-engine-faza9-plan-2026-12-22.md, V4) a newer
capture is not fetched either when its text is one we have: Common Crawl
gives every record the digest of its content, and a page of the same
address and kind stored with that digest is the same text. Such a place is
counted as "same_text_before".

Nothing here reads a page's content: that is lead_engine/impressum_store.py.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
from itertools import batched
import json
import time
import zlib

import requests
from sqlalchemy import text

from lead_engine import cc_index, discovery, jobs, pages, warc
from lead_engine.models import Base

SOURCE = "impressum_fetch"
KIND = "impressum_fetch"
STEP = 20                    # pages per step: what a refusal can take back
WAIT = 1.0                   # one page a second
WAIT_AFTER_REFUSAL = 60.0
STOP_AFTER = 3
SECONDS_PER_PAGE = 1.4       # for the estimate: the wait and the fetch

# Taken from outside, so that the tests need no archive and no clock.
fetch = warc.fetch_record
pause = time.sleep

_state = {"refused": False}


class ArchiveRefused(RuntimeError):
    """The archive refused three times in a row: the run stops."""


def refused() -> bool:
    """Has the archive refused, in this run? Then no step is started."""
    return _state["refused"]


def reset():
    _state["refused"] = False


# The domains of phase 4 (V1, recommendation c), with the page phase 3 kept
# for each. One zone: the firms and candidates with one of its postcodes.
_TARGETS = """
WITH targets AS (
    SELECT domain FROM company
    WHERE merged_into IS NULL AND domain IS NOT NULL
      AND (CAST(:codes AS text[]) IS NULL
           OR postcode = ANY(CAST(:codes AS text[])))
    UNION
    SELECT domain FROM source_record
    WHERE source IN ('osm', 'overture') AND domain IS NOT NULL
      AND (CAST(:codes AS text[]) IS NULL
           OR postcode = ANY(CAST(:codes AS text[])))
)
SELECT t.domain, cc.raw -> 'impressum' AS impressum,
       cc.raw -> 'kontakt' AS kontakt
FROM targets t
LEFT JOIN source_record cc
       ON cc.source = 'common_crawl' AND cc.source_id = t.domain
ORDER BY t.domain
"""

_PLACE = ("url", "crawl", "fetch_time", "warc_filename",
          "warc_record_offset", "warc_record_length")


def targets(connection, codes=None) -> list[tuple]:
    """[(domain, place of its page in the archive or None)]."""
    found = []
    for domain, impressum, kontakt in connection.execute(
            text(_TARGETS), {"codes": sorted(codes) if codes else None}):
        page, kind = (impressum, "impressum") if impressum else (
            kontakt, "kontakt")
        place = None if not page else {
            "domain": domain, "kind": kind,
            **{name: page[name] for name in _PLACE},
            "digest": page.get("digest")}
        found.append((domain, place))
    return found


def plan(connection, codes=None, scope="all") -> tuple[discovery.Job, list]:
    """The fetch run of these targets, and the domains without a page in
    the archive (for the live visit)."""
    found = targets(connection, codes)
    places = [place for _, place in found if place]
    without = [domain for domain, place in found if not place]
    digest = hashlib.sha1(json.dumps(
        [(p["domain"], p["warc_filename"], p["warc_record_offset"])
         for p in places]).encode()).hexdigest()[:12]
    steps = [(f"pages-{number:05d}", {"pages": list(part)})
             for number, part in enumerate(batched(places, STEP), 1)]
    params = {"scope": scope, "targets": len(found),
              "with_archive_page": len(places),
              "without_archive_page": len(without),
              "estimated_hours": round(len(places) * SECONDS_PER_PAGE / 3600,
                                       1)}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params), without


_session = {}


def _http():
    if "http" not in _session:
        _session["http"] = requests.Session()
    return _session["http"]


@jobs.handler(KIND)
def fetch_step(session, item) -> dict:
    """Fetch the pages of one step and keep each whole. A refusal is tried
    again after a wait; the third in a row stops the run."""
    return dict(fetch_places(session.connection(), item.payload["pages"]))


def fetch_places(connection, places) -> Counter:
    """Fetch these places of the archive and keep each page whole, as the
    kind its place names: the Impressum pages here, the home pages of
    phase 5 (lead_engine/home_pages.py) the same way."""
    numbers = Counter(pages=len(places))
    brake = cc_index.Brake(WAIT, WAIT_AFTER_REFUSAL, STOP_AFTER)
    for place in places:
        digest = place.get("digest")
        if pages.in_archive_already(connection, place["warc_filename"],
                                    place["warc_record_offset"],
                                    place["kind"], digest):
            numbers["stored_before"] += 1
            continue
        if pages.same_text_in_archive(connection, place["url"], place["kind"],
                                      digest):
            numbers["same_text_before"] += 1
            continue
        while True:
            try:
                raw = fetch(place["warc_filename"],
                            place["warc_record_offset"],
                            place["warc_record_length"], session=_http(),
                            pause=pause, max_tries=1)
                break
            except (RuntimeError, requests.RequestException) as error:
                wait = brake.failed()
                if wait is None:
                    _state["refused"] = True
                    raise ArchiveRefused(
                        f"the archive refused {STOP_AFTER} times in a row; "
                        f"the run goes on at the next start ({error})"
                    ) from error
                pause(wait)
        pause(brake.ok())
        try:
            record = warc.parse_record(raw)
        except (OSError, EOFError, ValueError, zlib.error):
            numbers["unreadable"] += 1
            continue
        if record["status"] != 200 or not record["html"].strip():
            numbers["not_a_page"] += 1
            continue
        _, new = pages.store(connection, pages.Page(
            domain=place["domain"], url=place["url"], kind=place["kind"],
            origin="archive", html=record["html"].replace("\x00", ""),
            fetched_at=datetime.fromisoformat(place["fetch_time"]),
            http_status=record["status"], crawl=place["crawl"],
            warc_filename=place["warc_filename"],
            warc_offset=place["warc_record_offset"],
            warc_length=place["warc_record_length"], archive_digest=digest))
        numbers["stored" if new else "same_page"] += 1
    return numbers


def guard(connection) -> dict:
    """What a fetch run must leave as it is: everything but the pages (a
    page is only ever added, lead_engine/pages.py), its steps and its own
    runs."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("page", "job_item", "discovery_run")}
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)
