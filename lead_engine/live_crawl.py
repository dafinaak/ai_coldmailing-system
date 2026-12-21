"""The Impressum from the website itself (phase 4, step 3, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V4, approved by Dafina on
21.12.2026:

- the archive comes first: a website is visited only when Common Crawl has
  no Impressum or Kontakt page of it (phase 3);
- one request at a time per website, with a pause; robots.txt is obeyed;
  the name of the tool stands in every request (USER_AGENT, or
  LEAD_ENGINE_CRAWL_USER_AGENT: which name and which contact the websites
  see, Dafina decides before the first visit);
- Playwright only for a page that shows (almost) no text without
  JavaScript;
- every website that waits stands in crawl_job;
- the first visit is small (zone 30), and every visit starts only with
  Dafina's word. Without --zone the command refuses unless --all is given.

The visit itself is lead_engine/live_spider.py, started as a process of its
own for every step (Scrapy's engine starts only once in a process). What it
brings is kept here, in the step's transaction: the page whole in the table
page (origin "live"), and the website's state in crawl_job:

    done      a page was kept
    skipped   robots.txt forbids it, the site sends us to another site, it
              is no web page, or it has no Impressum we could find
    failed    no answer; tried again by a later run (--again) after a day,
              three times at most

A page is never visited twice: a website with a page from its own site, or
done or skipped in crawl_job, is left alone, also with --again. Reading the
pages is the read run (lead_engine/impressum_store.py).

Phase 5 (docs/lead-engine-faza5-plan-2026-12-21.md, V6): the home page the
visit opens anyway, to find the Impressum, is kept too, as a page of kind
"home" - it shows what the firm offers, for its profile. A website whose
Impressum came from the archive, and whose home page the archive does not
have, is visited for its home page alone (lead_engine/home_pages.py), with
its own row in crawl_job (kind "home"). Both use what is here.

Nothing here pays for anything, and nothing is sent but the requests for
these pages.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
from itertools import batched
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, impressum_fetch, impressum_rules, jobs
from lead_engine import pages
from lead_engine.models import Base

SOURCE = KIND = "impressum_live"
PROJECT = Path(__file__).resolve().parent.parent
STEP = 25                    # websites per step, one process each
DELAY = 1.0                  # seconds between two requests to one website
TIMEOUT = 20                 # seconds for one request
MAX_BYTES = 3 * 1024 * 1024  # a larger page is not taken
CLOSE_AFTER = 600            # seconds a step may visit at most
STEP_SECONDS = 900           # the step's process is stopped after that
MAX_TRIES = 3
TRY_AGAIN_AFTER = timedelta(days=1)
REQUESTS_PER_SITE = 4        # robots.txt, home, Impressum, perhaps one
                             # more: an estimate, measured in zone 30
JS_TEXT = 200                # less visible text than that: JavaScript
USER_AGENT = ("LeadEngine/1.0 (reads only the Impressum and the home page; "
              "obeys robots.txt)")
_IMPRESSUM_WORDS = re.compile(r"\bimpressum\b|angaben\s+gem(?:ä|ae)(?:ß|ss)"
                              r"\s+§", re.I)


class LiveCrawlFailed(RuntimeError):
    """The visit of a step broke off, or this machine seems offline."""


def user_agent() -> str:
    return os.environ.get("LEAD_ENGINE_CRAWL_USER_AGENT") or USER_AGENT


def start_urls(domain) -> list[str]:
    return [f"https://{domain}/", f"http://{domain}/"]


def _job_url(domain) -> str:
    return f"https://{domain}/"


# ---------------------------------------------------------- the plan

def plan(connection, codes=None, scope="all") -> discovery.Job:
    """The live run: the websites of V1 of which the archive has no page.
    Which of them were visited already is decided per step, so that the
    run stays the same run."""
    found = impressum_fetch.targets(connection, codes)
    domains = sorted({domain for domain, place in found if not place})
    digest = hashlib.sha1(json.dumps(domains).encode()).hexdigest()[:12]
    steps = [(f"sites-{number:05d}", {"domains": list(part)})
             for number, part in enumerate(batched(domains, STEP), 1)]
    params = {"scope": scope, "targets": len(found),
              "without_archive_page": len(domains),
              "estimated_requests": len(domains) * REQUESTS_PER_SITE,
              "user_agent": user_agent()}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params)


def waiting(connection, domains, kind="impressum") -> dict:
    """How many of these websites wait, and how many were visited, for this
    kind of visit."""
    rows = connection.execute(text(
        "SELECT status, count(*) AS n FROM crawl_job "
        "WHERE url = ANY(CAST(:urls AS text[])) AND kind = :kind "
        "GROUP BY status"),
        {"urls": [_job_url(domain) for domain in domains],
         "kind": kind}).all()
    found = {row.status: row.n for row in rows}
    found["not_noted_yet"] = len(domains) - sum(found.values())
    return found


def note_waiting(connection, domains, kind="impressum") -> None:
    """Every website is noted in crawl_job as waiting for this kind of
    visit; one noted before keeps its state."""
    connection.execute(text(
        "INSERT INTO crawl_job (domain, url, kind) "
        "SELECT domain, 'https://' || domain || '/', :kind "
        "FROM unnest(CAST(:domains AS text[])) AS domain "
        "ON CONFLICT (url, kind) DO NOTHING"),
        {"domains": list(domains), "kind": kind})


def prepare(connection, job, run_id) -> None:
    """Every website of the run is noted in crawl_job as waiting; one noted
    before keeps its state."""
    note_waiting(connection, [domain for _, payload in job.steps
                              for domain in payload["domains"]])


# --------------------------------------------------- the visit and the page

def _crawl(targets, settings) -> list[dict]:
    """The step's visit, in a process of its own (lead_engine/
    live_spider.py)."""
    try:
        done = subprocess.run(
            [sys.executable, "-m", "lead_engine.live_spider"],
            input=json.dumps({"targets": targets, "settings": settings}),
            capture_output=True, text=True, encoding="utf-8",
            timeout=STEP_SECONDS, cwd=PROJECT)
    except subprocess.TimeoutExpired as error:
        raise LiveCrawlFailed(f"the visit did not end within "
                              f"{STEP_SECONDS} s") from error
    if done.returncode != 0:
        tail = " ".join(done.stderr.strip().splitlines()[-3:])[-500:]
        raise LiveCrawlFailed(f"the visit broke off ({done.returncode}): "
                              f"{tail}")
    return [json.loads(line) for line in done.stdout.splitlines()
            if line.strip()]


def _render(url, agent) -> Optional[str]:
    """The page as a browser shows it, JavaScript run; None when it does
    not come. Pictures, films and fonts are not loaded."""
    from playwright.sync_api import Error, sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(user_agent=agent)
            context.route("**/*", lambda route: route.abort()
                          if route.request.resource_type in (
                              "image", "media", "font")
                          else route.continue_())
            page = context.new_page()
            page.goto(url, wait_until="networkidle", timeout=30_000)
            return page.content()
        except Error:
            return None
        finally:
            browser.close()


def renderer_ready() -> Optional[str]:
    """None when Playwright and its browser are there; else what is
    missing, and how to install it."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return ("Playwright is not installed; install it with: .venv/bin/"
                "python -m pip install -r requirements-lead-engine.txt")
    try:
        with sync_playwright() as playwright:
            playwright.chromium.launch(headless=True).close()
    except Error as error:
        return (f"Playwright's browser does not start ({str(error)[:200]}); "
                f"install it with: .venv/bin/python -m playwright install "
                f"chromium-headless-shell")
    return None


# Swapped in the tests: no website and no browser is visited there.
crawl = _crawl
render = _render
pause = time.sleep


def _settings() -> dict:
    return {"user_agent": user_agent(), "delay": DELAY, "timeout": TIMEOUT,
            "max_bytes": MAX_BYTES, "close_after": CLOSE_AFTER}


def needs_javascript(html) -> bool:
    return len(impressum_rules.visible_text(html)) < JS_TEXT


def home_is_impressum(html, domain) -> bool:
    """A website of one page: its Impressum stands on the home page."""
    if not _IMPRESSUM_WORDS.search(impressum_rules.visible_text(html)):
        return False
    unsure = impressum_rules.read(html, domain).unsure
    return (impressum_rules.NOT_IMPRESSUM not in unsure
            and impressum_rules.SHORT not in unsure)


# A website waits for a visit of its kind, and has no live page of that
# kind yet: the Impressum visit looks at the Impressum and Kontakt pages,
# the home visit at the home page.
_DUE = """
SELECT c.status FROM crawl_job c
WHERE c.url = :url AND c.kind = :kind
  AND (c.status = 'pending'
       OR (c.status = 'failed' AND c.retries < :tries
           AND (c.not_before IS NULL OR c.not_before <= now())))
  AND NOT EXISTS (SELECT 1 FROM page p
                  WHERE p.domain = c.domain AND p.origin = 'live'
                    AND (p.kind = 'home') = (c.kind = 'home'))
"""

_NOTE = """
UPDATE crawl_job SET status = :status, http_status = :http_status,
    last_error = :reason, crawled_at = now(), content_digest = :digest,
    retries = retries + CAST(:failed AS integer), not_before = :not_before,
    updated_at = now()
WHERE url = :url AND kind = :kind
"""


def note(connection, domain, status, *, kind="impressum", reason=None,
         http_status=None, digest=None):
    """What a visit of this kind brought, into the website's crawl_job."""
    failed = status == "failed"
    connection.execute(text(_NOTE), {
        "url": _job_url(domain), "kind": kind, "status": status,
        "reason": reason, "http_status": http_status, "digest": digest,
        "failed": int(failed),
        "not_before": (datetime.now(timezone.utc) + TRY_AGAIN_AFTER
                       if failed else None)})



def due(connection, domains, kind="impressum") -> list:
    """The websites of these that wait for a visit of this kind now."""
    return [domain for domain in domains if connection.execute(text(_DUE), {
        "url": _job_url(domain), "tries": MAX_TRIES, "kind": kind}).first()]


def keep_home(connection, domain, home, numbers, rendered=False):
    """The home page a visit brought, kept whole as kind "home" (phase 5).
    A page with (almost) no text without JavaScript is shown by the browser
    first, unless that was done already."""
    html = home["html"]
    if not rendered and needs_javascript(html):
        pause(DELAY)
        shown = render(home["url"], user_agent())
        numbers["home_rendered" if shown else "home_render_failed"] += 1
        html = shown or html
    page = pages.Page(
        domain=domain, url=home["url"], kind="home", origin="live",
        html=html.replace("\x00", ""),
        fetched_at=datetime.fromisoformat(home["fetched_at"]),
        http_status=home.get("http_status") or 200)
    _, new = pages.store(connection, page)
    numbers["home_stored" if new else "home_same_page"] += 1
    return page


def _keep(connection, domain, found, numbers):
    """What the visit brought for one website, into page and crawl_job."""
    status = found["status"]
    if status in ("skipped", "failed"):
        numbers[status] += 1
        numbers[f"{status}: {_kind_of(found.get('reason', ''))}"] += 1
        note(connection, domain, status, reason=found.get("reason"))
        return
    html = found["html"]
    rendered = False
    if needs_javascript(html):
        pause(DELAY)
        shown = render(found["url"], user_agent())
        numbers["rendered" if shown else "render_failed"] += 1
        html = shown or html
        rendered = True
    kind = found.get("kind", "impressum")
    if status == "home":
        keep_home(connection, domain, {**found, "html": html}, numbers,
                  rendered=rendered)
        if not home_is_impressum(html, domain):
            numbers["skipped"] += 1
            numbers["skipped: no Impressum found"] += 1
            note(connection, domain, "skipped",
                 reason="no Impressum found", http_status=found.get(
                     "http_status"))
            return
        numbers["home_is_impressum"] += 1
    elif found.get("home"):
        keep_home(connection, domain, found["home"], numbers)
    page = pages.Page(
        domain=domain, url=found["url"], kind=kind, origin="live",
        html=html.replace("\x00", ""),
        fetched_at=datetime.fromisoformat(found["fetched_at"]),
        http_status=found.get("http_status") or 200)
    _, new = pages.store(connection, page)
    numbers["stored" if new else "same_page"] += 1
    numbers[f"kind: {kind}"] += 1
    note(connection, domain, "done", http_status=page.http_status,
         digest=pages.digest(page.html))


def _kind_of(reason) -> str:
    """The reason of a skip or a failure, without the website's details."""
    if reason.startswith("sends us to another site"):
        return "sends us to another site"
    if reason.startswith("HTTP "):
        return reason
    if reason.startswith("robots.txt"):
        return "robots.txt forbids it"
    if reason.startswith("not finished"):
        return "not finished in the step"
    if "DNS" in reason or "resolve" in reason.lower():
        return "the name does not resolve"
    if "refused" in reason.lower():
        return "connection refused"
    if "timed out" in reason.lower() or "timeout" in reason.lower():
        return "no answer in time"
    return reason[:60] or "unknown"


@jobs.handler(KIND)
def live_step(session, item) -> dict:
    """Visit the websites of one step that still wait, and keep what they
    give. When none of at least five websites answers, this machine is
    taken as offline: nothing is noted, and the run stops."""
    connection = session.connection()
    domains = item.payload["domains"]
    numbers = Counter(sites=len(domains))
    waiting_now = due(connection, domains)
    numbers["visited_before"] = len(domains) - len(waiting_now)
    if not waiting_now:
        return dict(numbers)
    answers = visit(waiting_now)
    for domain in waiting_now:
        _keep(connection, domain, answers.get(domain) or {
            "status": "failed", "reason": "the visit gave no answer"},
              numbers)
    return dict(numbers)


def visit(domains, only_home=False) -> dict:
    """{domain: what the visit brought} for these websites. When none of at
    least five answers, this machine is taken as offline: the run stops."""
    targets = [{"domain": domain, "starts": start_urls(domain),
                **({"only_home": True} if only_home else {})}
               for domain in domains]
    answers = {found["domain"]: found for found in crawl(targets,
                                                         _settings())}
    if len(domains) >= 5 and all(answers.get(domain, {}).get("status") ==
                                 "failed" for domain in domains):
        _state["offline"] = True
        raise LiveCrawlFailed(f"none of {len(domains)} websites answered: "
                              f"is this machine online? The run goes on at "
                              f"the next start")
    return answers


_state = {"offline": False}


def offline() -> bool:
    return _state["offline"]


def reset() -> None:
    _state["offline"] = False


def guard(connection) -> dict:
    """What a live run must leave as it is: everything but the pages (only
    ever added), crawl_job, its steps and its own runs."""
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in ("page", "crawl_job", "job_item",
                                   "discovery_run")}
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    parts["page"] = "(SELECT * FROM page WHERE origin <> 'live')"
    return discovery.checksum(connection, parts)
