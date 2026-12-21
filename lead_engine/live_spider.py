"""The visit of the websites themselves (phase 4, step 3, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V4, approved by Dafina on
21.12.2026. This is the part that goes out to the websites; what it brings
is kept by lead_engine/live_crawl.py, which starts it as a process of its
own for every step: Scrapy's engine starts only once in a process.

For every website: its robots.txt first (a page it forbids is not asked
for), then the home page, then the Impressum - the link the home page shows
for it, else /impressum, else the Kontakt link. One request at a time per
website, with a fixed pause between two; the name of the tool stands in
every request. No cookies, no forms, nothing but these few pages.

Input on stdin, one JSON object: {"targets": [{"domain", "starts": [urls],
"only_home": bool}], "settings": {"user_agent", "delay", "timeout",
"max_bytes", "close_after"}}. Output on stdout: one JSON line per target,
nothing else.

    status page     the Impressum (or Kontakt) page: url, kind, html ...,
                    and the home page it was found from (home: url, html,
                    http_status, fetched_at). With only_home (phase 5,
                    lead_engine/home_pages.py): the home page itself, kind
                    "home" - nothing after it is asked for
    status home     no Impressum page answered: the home page, for
                    live_crawl.py to judge
    status skipped  robots.txt forbids it, the site sends us to another
                    site, or it is no web page
    status failed   no answer (the reason)
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sys
from urllib.parse import urlsplit

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse
from scrapy.spidermiddlewares.httperror import HttpError

IMPRESSUM = re.compile(r"impressum|imprint|legal[\s_-]?notice|"
                       r"anbieterkennzeichnung|rechtliche[\s_-]hinweise", re.I)
KONTAKT = re.compile(r"kontakt|contact", re.I)
_NOT_PAGES = re.compile(r"^(?:mailto|tel|javascript|data|fax|sms):", re.I)
_FILES = re.compile(r"\.(?:pdf|jpe?g|png|gif|svg|webp|zip|docx?|xlsx?)$",
                    re.I)


def _host(url) -> str:
    return (urlsplit(url).hostname or "").lower()


def same_site(url, site) -> bool:
    """The website itself: the same host, with or without www., or one of
    its own subdomains."""
    host, site = _host(url), site.removeprefix("www.")
    return host == site or host.endswith("." + site)


def links(response, site) -> list[tuple[str, str]]:
    """(url, kind) of the Impressum and Kontakt links of a page, best
    first: the Impressum named in the link's text, then in its address,
    then the same for Kontakt. Only links to the website itself."""
    found = []
    for number, anchor in enumerate(response.css("a[href]")):
        href = (anchor.attrib.get("href") or "").strip()
        if not href or href.startswith("#") or _NOT_PAGES.match(href):
            continue
        url = response.urljoin(href).split("#")[0]
        if (not url.startswith(("http://", "https://"))
                or not same_site(url, site)
                or _FILES.search(urlsplit(url).path)):
            continue
        words = " ".join(" ".join(anchor.css("::text").getall()).split())
        title = anchor.attrib.get("title") or ""
        if IMPRESSUM.search(words) or IMPRESSUM.search(title):
            found.append((0, number, url, "impressum"))
        elif IMPRESSUM.search(href):
            found.append((1, number, url, "impressum"))
        elif KONTAKT.search(words) or KONTAKT.search(title):
            found.append((2, number, url, "kontakt"))
        elif KONTAKT.search(href):
            found.append((3, number, url, "kontakt"))
    found.sort()
    seen, best = set(), []
    for _, _, url, kind in found:
        if url not in seen:
            seen.add(url)
            best.append((url, kind))
    return best


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ImpressumSpider(scrapy.Spider):
    name = "impressum"

    def __init__(self, targets, results, **kwargs):
        super().__init__(**kwargs)
        self.targets = targets
        self.results = results

    async def start(self):
        for target in self.targets:
            yield self._home(target, 0)

    # the home page
    def _home(self, target, attempt):
        return scrapy.Request(
            target["starts"][attempt], callback=self.home,
            errback=self.home_failed, dont_filter=True,
            cb_kwargs={"target": target, "attempt": attempt})

    def home(self, response, target, attempt):
        site = _host(target["starts"][0])
        if not same_site(response.url, site):
            return self._done(target, "skipped", reason=(
                f"sends us to another site: {_host(response.url)}"))
        if not isinstance(response, HtmlResponse):
            return self._done(target, "skipped", reason="no web page")
        if target.get("only_home"):
            return self._done(target, "page", url=response.url, kind="home",
                              html=response.text,
                              http_status=response.status, fetched_at=_now())
        candidates = links(response, site)
        impressum = [c for c in candidates if c[1] == "impressum"][:1]
        kontakt = [c for c in candidates if c[1] == "kontakt"][:1]
        guess = (response.urljoin("/impressum"), "impressum")
        queue = impressum + ([guess] if guess[0] not in {
            url for url, _ in impressum} else []) + kontakt
        home = {"url": response.url, "html": response.text,
                "http_status": response.status, "fetched_at": _now()}
        return self._next(target, queue, home)

    def home_failed(self, failure):
        # Scrapy gives an errback only the failure; the rest rides along.
        target = failure.request.cb_kwargs["target"]
        attempt = failure.request.cb_kwargs["attempt"]
        if failure.check(IgnoreRequest) and "robots" in str(failure.value):
            return self._done(target, "skipped", reason="robots.txt forbids "
                                                        "the home page")
        if attempt + 1 < len(target["starts"]):
            return self._home(target, attempt + 1)
        return self._done(target, "failed", reason=_reason(failure))

    # the Impressum, else the next candidate, else the home page
    def _next(self, target, queue, home):
        if not queue:
            return self._done(target, "home", **home, kind="impressum")
        (url, kind), rest = queue[0], queue[1:]
        return scrapy.Request(
            url, callback=self.impressum, errback=self.impressum_failed,
            cb_kwargs={"target": target, "kind": kind, "queue": rest,
                       "home": home})

    def impressum(self, response, target, kind, queue, home):
        site = _host(target["starts"][0])
        if (not isinstance(response, HtmlResponse)
                or not same_site(response.url, site)):
            return self._next(target, queue, home)
        return self._done(target, "page", url=response.url, kind=kind,
                          html=response.text, http_status=response.status,
                          fetched_at=_now(), home_url=home["url"], home=home)

    def impressum_failed(self, failure):
        asked = failure.request.cb_kwargs
        return self._next(asked["target"], asked["queue"], asked["home"])

    def _done(self, target, status, **found):
        self.results[target["domain"]] = {"domain": target["domain"],
                                          "status": status, **found}
        return None

    def closed(self, reason):
        for target in self.targets:
            self.results.setdefault(target["domain"], {
                "domain": target["domain"], "status": "failed",
                "reason": f"not finished when the step ended ({reason})"})


def _reason(failure) -> str:
    if failure.check(HttpError):
        return f"HTTP {failure.value.response.status}"
    text = str(failure.value).strip() or failure.type.__name__
    return " ".join(text.split())[:300]


def scrapy_settings(settings) -> dict:
    return {
        "USER_AGENT": settings["user_agent"],
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 16,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": settings["delay"],
        "DOWNLOAD_DELAY_JITTER": 0,
        "DOWNLOAD_TIMEOUT": settings["timeout"],
        "DOWNLOAD_MAXSIZE": settings["max_bytes"],
        "DOWNLOAD_WARNSIZE": 0,
        "RETRY_TIMES": 1,
        "REDIRECT_MAX_TIMES": 5,
        "COOKIES_ENABLED": False,
        "TELNETCONSOLE_ENABLED": False,
        "REMOTE_CONTROL_ENABLED": False,
        "MEMUSAGE_ENABLED": False,
        "CLOSESPIDER_TIMEOUT": settings["close_after"],
        # A website that does not answer is an answer here, not an error:
        # it stands in the result. Only what breaks the visit is logged.
        "LOG_LEVEL": "CRITICAL",
    }


def run(targets, settings) -> list[dict]:
    """Visit the targets; one answer per target, in their order."""
    results = {}
    process = CrawlerProcess(scrapy_settings(settings))
    process.crawl(ImpressumSpider, targets=targets, results=results)
    process.start()
    return [results[target["domain"]] for target in targets]


def main() -> int:
    asked = json.loads(sys.stdin.read())
    for result in run(asked["targets"], asked["settings"]):
        sys.stdout.write(json.dumps(result) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
