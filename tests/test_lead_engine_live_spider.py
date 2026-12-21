"""The visit of the websites (phase 4, step 3, 21.12.2026;
lead_engine/live_spider.py through lead_engine/live_crawl.py's process).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, step 3: small web servers
on this machine, started by the tests. No real website is visited.

What it promises: robots.txt first, and what it forbids is not asked for;
one request at a time per website, with the pause between; the tool's name
in every request; the Impressum found by its link, by /impressum, or by the
Kontakt link; a website that sends us elsewhere is left alone; a website
without an answer says why.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time

import pytest
from scrapy.http import HtmlResponse

from lead_engine import live_crawl, live_spider

AGENT = "LeadEngine-Test/1.0 (a test)"
SETTINGS = {"user_agent": AGENT, "delay": 0.3, "timeout": 5,
            "max_bytes": 1024 * 1024, "close_after": 60}
ROBOTS_ALL = "User-agent: *\nAllow: /\n"


class Site:
    """A small website: path -> (status, headers, body). Every request is
    kept: (path, user agent, start, end)."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                start = time.monotonic()
                status, headers, body = site.pages.get(
                    self.path, (404, {}, "<html><body>nicht da</body></html>"))
                time.sleep(0.05)          # the server works a little
                data = body.encode("utf-8")
                self.send_response(status)
                headers = {"Content-Type": "text/html; charset=utf-8",
                           **headers}
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                site.asked.append((self.path, self.headers.get("User-Agent"),
                                   start, time.monotonic()))

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}/"

    def paths(self):
        return [path for path, *_ in self.asked]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def sites():
    made = []

    def make(pages):
        site = Site(pages)
        made.append(site)
        return site
    yield make
    for site in made:
        site.close()


def html(body):
    return f"<html><body>{body}</body></html>"


IMPRESSUM = html("<h1>Impressum</h1><p>Beispiel GmbH</p>"
                 "<p>Geschäftsführer: Jörg Weiß</p>")


def visit(*targets):
    found = live_crawl._crawl(
        [{"domain": domain, "starts": starts} for domain, starts in targets],
        SETTINGS)
    return {answer["domain"]: answer for answer in found}


# ------------------------------------------------------------ the visit

def test_the_impressum_is_found_by_its_link(sites):
    site = sites({"/robots.txt": (200, {"Content-Type": "text/plain"},
                                  ROBOTS_ALL),
                  "/": (200, {}, html('<a href="/rechtliches">Impressum</a>'
                                      '<a href="/kontakt">Kontakt</a>')),
                  "/rechtliches": (200, {}, IMPRESSUM)})
    answer = visit(("alpha.de", [site.url]))["alpha.de"]
    assert answer["status"] == "page" and answer["kind"] == "impressum"
    assert answer["url"] == site.url + "rechtliches"
    assert "Jörg Weiß" in answer["html"]
    assert site.paths() == ["/robots.txt", "/", "/rechtliches"]


def test_one_request_at_a_time_with_the_pause_and_the_tools_name(sites):
    site = sites({"/": (200, {}, html('<a href="/impressum">Impressum</a>')),
                  "/impressum": (200, {}, IMPRESSUM)})
    visit(("alpha.de", [site.url]))
    assert {agent for _, agent, _, _ in site.asked} == {AGENT}
    times = sorted((start, end) for _, _, start, end in site.asked)
    for (_, end), (start, _) in zip(times, times[1:]):
        assert start >= end                          # never two at once
    starts = [start for start, _ in times]
    assert all(b - a >= 0.25 for a, b in zip(starts, starts[1:]))


def test_what_robots_txt_forbids_is_not_asked_for(sites):
    closed = sites({"/robots.txt": (200, {"Content-Type": "text/plain"},
                                    "User-agent: *\nDisallow: /\n")})
    partly = sites({"/robots.txt": (200, {"Content-Type": "text/plain"},
                                    "User-agent: *\nDisallow: /impressum\n"),
                    "/": (200, {}, html('<a href="/impressum">Impressum'
                                        '</a>')),
                    "/impressum": (200, {}, IMPRESSUM)})
    answers = visit(("closed.de", [closed.url]), ("partly.de", [partly.url]))
    assert answers["closed.de"]["status"] == "skipped"
    assert answers["closed.de"]["reason"].startswith("robots.txt")
    assert closed.paths() == ["/robots.txt"]
    assert answers["partly.de"]["status"] == "home"
    assert "/impressum" not in partly.paths()


def test_without_a_link_impressum_is_tried_then_kontakt(sites):
    guessed = sites({"/": (200, {}, html("<p>Willkommen</p>")),
                     "/impressum": (200, {}, IMPRESSUM)})
    kontakt = sites({"/": (200, {}, html('<a href="/kontakt.html">Kontakt'
                                         '</a>')),
                     "/kontakt.html": (200, {}, html("<p>Kontakt</p>"))})
    answers = visit(("guessed.de", [guessed.url]),
                    ("kontakt.de", [kontakt.url]))
    assert (answers["guessed.de"]["status"],
            answers["guessed.de"]["kind"]) == ("page", "impressum")
    assert (answers["kontakt.de"]["status"],
            answers["kontakt.de"]["kind"]) == ("page", "kontakt")
    assert kontakt.paths()[-2:] == ["/impressum", "/kontakt.html"]


def test_a_site_without_an_impressum_gives_its_home_page(sites):
    site = sites({"/": (200, {}, html("<h1>Impressum</h1><p>Weiß IT</p>"))})
    answer = visit(("alpha.de", [site.url]))["alpha.de"]
    assert answer["status"] == "home" and answer["url"] == site.url
    assert "Weiß IT" in answer["html"]


def test_a_site_that_sends_us_elsewhere_is_left_alone(sites):
    other = sites({"/": (200, {}, IMPRESSUM)})
    site = sites({"/": (301, {"Location": other.url.replace(
        "127.0.0.1", "localhost")}, "")})
    answer = visit(("alpha.de", [site.url]))["alpha.de"]
    assert answer["status"] == "skipped"
    assert answer["reason"] == "sends us to another site: localhost"


def test_a_site_that_does_not_answer_is_tried_by_its_second_address(sites):
    site = sites({"/": (200, {}, html('<a href="/impressum">Impressum</a>')),
                  "/impressum": (200, {}, IMPRESSUM)})
    answers = visit(("alpha.de", ["http://127.0.0.1:1/", site.url]),
                    ("dead.de", ["http://127.0.0.1:1/",
                                 "http://127.0.0.1:2/"]))
    assert answers["alpha.de"]["status"] == "page"
    assert answers["dead.de"]["status"] == "failed"
    assert "refused" in answers["dead.de"]["reason"]


def test_a_link_to_another_site_or_a_file_is_no_impressum():
    response = HtmlResponse(
        "https://beispiel.de/", encoding="utf-8", body=html(
            '<a href="https://andere.de/impressum">Impressum</a>'
            '<a href="/impressum.pdf">Impressum (PDF)</a>'
            '<a href="mailto:info@beispiel.de">Kontakt</a>'
            '<a href="https://www.beispiel.de/kontakt">Schreiben Sie uns</a>'
            '<a href="/de/legal-notice">Rechtliches</a>'
            '<a href="https://shop.beispiel.de/imprint">Imprint</a>'
        ).encode("utf-8"))
    assert live_spider.links(response, "beispiel.de") == [
        ("https://shop.beispiel.de/imprint", "impressum"),
        ("https://beispiel.de/de/legal-notice", "impressum"),
        ("https://www.beispiel.de/kontakt", "kontakt")]


@pytest.mark.parametrize("url, site, same", [
    ("https://beispiel.de/x", "beispiel.de", True),
    ("https://www.beispiel.de/", "beispiel.de", True),
    ("https://beispiel.de/", "www.beispiel.de", True),
    ("https://shop.beispiel.de/", "beispiel.de", True),
    ("https://beispiel.de.evil.com/", "beispiel.de", False),
    ("https://anderes-beispiel.de/", "beispiel.de", False)])
def test_what_counts_as_the_same_website(url, site, same):
    assert live_spider.same_site(url, site) is same


# ------------------------------------------- the home page (phase 5, V6)

def test_the_impressum_answer_brings_the_home_page_it_was_found_from(sites):
    site = sites({"/": (200, {}, html('<p>Willkommen</p>'
                                      '<a href="/impressum">Impressum</a>')),
                  "/impressum": (200, {}, IMPRESSUM)})
    answer = visit(("alpha.de", [site.url]))["alpha.de"]
    assert answer["status"] == "page" and answer["kind"] == "impressum"
    assert answer["home"]["url"] == site.url
    assert "Willkommen" in answer["home"]["html"]
    assert answer["home"]["http_status"] == 200


def test_only_home_asks_for_nothing_after_the_home_page(sites):
    site = sites({"/robots.txt": (200, {"Content-Type": "text/plain"},
                                  ROBOTS_ALL),
                  "/": (200, {}, html('<p>Willkommen</p>'
                                      '<a href="/impressum">Impressum</a>')),
                  "/impressum": (200, {}, IMPRESSUM)})
    found = live_crawl._crawl([{"domain": "alpha.de", "starts": [site.url],
                                "only_home": True}], SETTINGS)
    (answer,) = found
    assert (answer["status"], answer["kind"]) == ("page", "home")
    assert answer["url"] == site.url and "Willkommen" in answer["html"]
    assert site.paths() == ["/robots.txt", "/"]
