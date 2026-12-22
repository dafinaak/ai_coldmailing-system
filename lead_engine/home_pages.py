"""Phase 5, V6: the home pages of the firms that wait for a judgment, and of
the firms the old chain judged.

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

Which firms, each without a home page stored yet:
- "judging": a judgment is left that needs a page (lead_engine/classify.py),
  not a pair the hard rules decide;
- "measuring": the old chain judged it yes or no. Its page is never judged
  again here: the threshold of the first stage is measured on it, and the
  comparison with the AI is made on it (V9), so without these pages
  neither can be made.
One domain a firm: its own, else the first of its merged firms the archive
has a home page of.

From the archive first: phase 3 kept, for every host, the place of its home
page (common_crawl raw["home"], lead_engine/discovery_cc.py). It is fetched
as phase 4 fetches the Impressum (impressum_fetch.fetch_places): one page a
second, a minute's wait after a refusal, the run stops after three in a
row, a record stored before is never fetched again; kept whole as kind
"home".

Live only for the firms waiting for a judgment the archive has no home page
of - the measuring makes do with the archive - and only with Dafina's word
(V4 of phase 4): the visit reads robots.txt and the home page,
nothing more (live_crawl.visit(only_home=True)), at the pace of phase 4; a
page without text is shown by the browser. Each website is noted in
crawl_job with kind "home": a visit that failed is tried again a day later,
three times at most.
"""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import batched
import json

from sqlalchemy import text

from lead_engine import (classify, discovery, impressum_fetch, jobs,
                         live_crawl, pages, profiles)
from lead_engine.models import Base

ARCHIVE = "home_fetch"
LIVE = "home_live"
REQUESTS_PER_SITE = 2        # robots.txt and the home page
_PLACE = ("url", "crawl", "fetch_time", "warc_filename",
          "warc_record_offset", "warc_record_length")

_CC = """
SELECT source_id AS domain, raw->'home' AS home FROM source_record
WHERE source = 'common_crawl' AND source_id = ANY(CAST(:domains AS text[]))
"""


JUDGING = "judging"
MEASURING = "measuring"


def targets(connection, codes=None) -> list[tuple]:
    """[(domain, place of its home page in the archive or None, why)], why
    being JUDGING or MEASURING (see above)."""
    current = classify._current_or_refuse(connection)
    uids = (classify.in_zone(connection, codes)
            if codes is not None else None)
    groups = classify.facts_of(connection, uids, with_text=False)
    results = classify.results_of(connection, uids)
    judged = {uid for uid, _, _ in classify.history_judged(
        connection, profiles.INDUSTRY, uids)}
    needing = []
    for uid, group in sorted(groups.items()):
        if group["home"] is not None or not group["domains"]:
            continue
        todo = classify.pending(group, results.get(uid, {}), current)
        if todo["automation"] or any(
                not classify.hard_no(current[key], group)
                for key in todo["industry"]):
            needing.append((group["domains"], JUDGING))
        elif uid in judged:
            needing.append((group["domains"], MEASURING))
    places = {row.domain: row.home for row in connection.execute(
        text(_CC), {"domains": sorted({d for ds, _ in needing for d in ds})})
        if isinstance(row.home, dict)}
    found = []
    for domains, why in needing:
        domain = next((d for d in domains if d in places), None)
        if domain is None:
            found.append((domains[0], None, why))
            continue
        found.append((domain, {"domain": domain, "kind": "home",
                               **{name: places[domain][name]
                                  for name in _PLACE},
                               "digest": places[domain].get("digest")}, why))
    return found


# --------------------------------------------------------- the archive

def plan_archive(connection, codes=None,
                 scope="all") -> tuple[discovery.Job, list]:
    """The archive run, and the domains without a home page there."""
    found = targets(connection, codes)
    places = [place for _, place, _ in found if place]
    without = [domain for domain, place, _ in found if not place]
    digest = hashlib.sha1(json.dumps(
        [(p["domain"], p["warc_filename"], p["warc_record_offset"])
         for p in places]).encode()).hexdigest()[:12]
    steps = [(f"pages-{number:05d}", {"pages": list(part)})
             for number, part in enumerate(
                 batched(places, impressum_fetch.STEP), 1)]
    reasons = Counter(why for _, _, why in found)
    params = {"scope": scope, "firms_needing_a_page": len(found),
              "for_judging": reasons[JUDGING],
              "for_measuring": reasons[MEASURING],
              "with_archive_page": len(places),
              "without_archive_page": len(without),
              "without_archive_page_for_judging": sum(
                  1 for _, place, why in found
                  if not place and why == JUDGING),
              "estimated_hours": round(
                  len(places) * impressum_fetch.SECONDS_PER_PAGE / 3600, 1)}
    return discovery.Job(ARCHIVE, f"{scope}-{digest}", steps, params), without


@jobs.handler(ARCHIVE)
def archive_step(session, item) -> dict:
    """Fetch the home pages of one step, as phase 4 fetches its pages."""
    return dict(impressum_fetch.fetch_places(session.connection(),
                                             item.payload["pages"]))


def archive_guard(connection) -> dict:
    """What an archive run must leave as it is: everything but the pages
    (a page is only ever added), its steps and its own runs."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("page", "job_item", "discovery_run")}
    parts["page"] = "(SELECT * FROM page WHERE kind <> 'home')"
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{ARCHIVE}')")
    return discovery.checksum(connection, parts)


# ---------------------------------------------------------------- live

def plan_live(connection, codes=None, scope="all") -> discovery.Job:
    """The live run: the websites of the firms waiting for a judgment the
    archive has no home page of. Which of them were visited already is
    decided per step."""
    domains = sorted({domain for domain, place, why
                      in targets(connection, codes)
                      if not place and why == JUDGING})
    digest = hashlib.sha1(json.dumps(domains).encode()).hexdigest()[:12]
    steps = [(f"sites-{number:05d}", {"domains": list(part)})
             for number, part in enumerate(batched(domains,
                                                   live_crawl.STEP), 1)]
    params = {"scope": scope, "without_archive_page": len(domains),
              "estimated_requests": len(domains) * REQUESTS_PER_SITE,
              "user_agent": live_crawl.user_agent()}
    return discovery.Job(LIVE, f"{scope}-{digest}", steps, params)


def prepare_live(connection, job, run_id) -> None:
    """Every website of the run is noted in crawl_job as waiting for its
    home page; one noted before keeps its state."""
    live_crawl.note_waiting(connection, [domain for _, payload in job.steps
                                         for domain in payload["domains"]],
                            kind="home")


def keep(connection, domain, found, numbers) -> None:
    """What the visit brought for one website, into page and crawl_job."""
    status = found["status"]
    if status != "page":
        status = status if status in ("skipped", "failed") else "failed"
        numbers[status] += 1
        numbers[f"{status}: {live_crawl._kind_of(found.get('reason', ''))}"
                ] += 1
        live_crawl.note(connection, domain, status, kind="home",
                        reason=found.get("reason"))
        return
    page = live_crawl.keep_home(connection, domain, found, numbers)
    live_crawl.note(connection, domain, "done", kind="home",
                    http_status=page.http_status,
                    digest=pages.digest(page.html))


@jobs.handler(LIVE)
def live_step(session, item) -> dict:
    """Visit the home pages of one step that still wait, and keep them."""
    connection = session.connection()
    domains = item.payload["domains"]
    numbers = Counter(sites=len(domains))
    waiting_now = live_crawl.due(connection, domains, kind="home")
    numbers["visited_before"] = len(domains) - len(waiting_now)
    if not waiting_now:
        return dict(numbers)
    answers = live_crawl.visit(waiting_now, only_home=True)
    for domain in waiting_now:
        keep(connection, domain, answers.get(domain) or {
            "status": "failed", "reason": "the visit gave no answer"},
             numbers)
    return dict(numbers)


def live_guard(connection) -> dict:
    """What a live run must leave as it is: everything but the live home
    pages (only ever added), crawl_job, its steps and its own runs."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("page", "crawl_job", "job_item",
                                   "discovery_run")}
    parts["page"] = ("(SELECT * FROM page WHERE NOT (origin = 'live' "
                     "AND kind = 'home'))")
    parts["crawl_job"] = "(SELECT * FROM crawl_job WHERE kind <> 'home')"
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{LIVE}')")
    return discovery.checksum(connection, parts)


def waiting(connection, domains) -> dict:
    return live_crawl.waiting(connection, domains, kind="home")

