"""Every place that visits a firm's website goes through the one limiter.

The limiter itself is proven in tests/test_host_limiter.py. Here: who uses
it. Four places open firm pages on their own (found 10.12.2026 by reading
every web request in pipeline/ and werkzeuge/):

- pipeline/website.py `fetch_text`: the page text for the profile and the
  automation check, the offer, the interface. Used by the zone run, by
  pipeline.automation_klassifikation, pipeline.offer, pipeline.__main__ and
  the web routes.
- pipeline/sources/impressum.py: up to seven addresses per firm, plus the
  browser for pages that only show with JavaScript.
- werkzeuge/listen-pruefung.py: the tool that got us refused on 01.12.2026.
- werkzeuge/audit-not-automation.py: start page plus up to six subpages per
  firm, ten firms at a time.

And what the three tries mean for each of them: a page is given up, or
called "does not open", only after the last try.
"""
import importlib.util
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import openpyxl
import pytest
import requests

from pipeline import host_limiter, website
from pipeline.host_limiter import HostLimiter
from pipeline.sources.impressum import ImpressumQuelle
from tests.fakes import refused_connection, web_page

PROJECT = Path(__file__).resolve().parent.parent

IMPRESSUM = ("<html><body>" + "Impressum Geschäftsführer Max Muster. " * 20
             + "</body></html>")


class Recording(HostLimiter):
    """The limiter every test gets (no waiting, no name lookups), which
    also notes each visit it lets through."""

    def __init__(self):
        super().__init__(min_gap=0, waits=(0, 0), resolve=lambda host: [])
        self.visits = []

    @contextmanager
    def turn(self, url):
        with super().turn(url) as turn:
            self.visits.append(url)
            yield turn


@pytest.fixture
def limiter(monkeypatch):
    recording = Recording()
    monkeypatch.setattr(host_limiter, "_shared", recording)
    return recording


@pytest.fixture(scope="module")
def refused():
    return refused_connection()


class Web:
    """The internet of a test: `answer(method, url)` says what comes back
    (an answer, or an error to raise); every request is noted."""

    def __init__(self, monkeypatch, answer):
        self.answer, self.asked = answer, []
        self._guard = threading.Lock()
        monkeypatch.setattr(requests, "get", self._method("get"))
        monkeypatch.setattr(requests, "head", self._method("head"))

    def _method(self, method):
        def ask(url, **options):
            with self._guard:
                self.asked.append((method, url))
                result = self.answer(method, url)
            if isinstance(result, BaseException):
                raise result
            return result
        return ask


def in_turn(*answers):
    """One answer per request, in this order; the last one repeats."""
    left = list(answers)
    return lambda method, url: left.pop(0) if len(left) > 1 else left[0]


def tool(name):
    path = PROJECT / "werkzeuge" / name
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_").removesuffix(".py") + "_visits", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------- pipeline/website.py

def test_page_text_takes_its_turn_at_the_limiter(limiter, monkeypatch):
    Web(monkeypatch, in_turn(web_page(200, "<p>Wir betreuen Ihre IT.</p>")))

    assert website.fetch_text("https://firma.example/") == "Wir betreuen Ihre IT."
    assert limiter.visits == ["https://firma.example/"]


def test_page_text_is_read_when_the_server_answers_on_the_second_try(
        limiter, monkeypatch):
    web = Web(monkeypatch, in_turn(
        web_page(503), web_page(200, "<p>Wir betreuen Ihre IT.</p>")))

    assert website.fetch_text("https://firma.example/") == "Wir betreuen Ihre IT."
    assert len(web.asked) == 2


def test_page_text_stays_empty_only_after_three_refusals(
        limiter, monkeypatch, refused):
    web = Web(monkeypatch, in_turn(refused))

    assert website.fetch_text("https://firma.example/") == ""
    assert len(web.asked) == 3


def test_missing_page_is_asked_for_once(limiter, monkeypatch):
    web = Web(monkeypatch, in_turn(web_page(404)))

    assert website.fetch_text("https://firma.example/weg") == ""
    assert len(web.asked) == 1


def test_no_address_no_visit(limiter, monkeypatch):
    web = Web(monkeypatch, in_turn(web_page(200, "<p>Text</p>")))

    assert website.fetch_text("") == ""
    assert web.asked == [] and limiter.visits == []


# ------------------------------------------ pipeline/sources/impressum.py

class Site:
    """A firm's server as the Impressum reader asks it: an answer per
    address (several: one per request, the last repeats), 404 elsewhere."""

    def __init__(self, pages=None, everywhere=None):
        self.pages = {url: list(answers) for url, answers in (pages or {}).items()}
        self.everywhere = everywhere
        self.asked = []

    def get(self, url, headers=None, timeout=None):
        self.asked.append(url)
        answers = self.pages.get(url)
        if answers:
            result = answers.pop(0) if len(answers) > 1 else answers[0]
        else:
            result = self.everywhere if self.everywhere is not None else web_page(404)
        if isinstance(result, BaseException):
            raise result
        return result


def test_impressum_page_takes_its_turn_at_the_limiter(limiter):
    site = Site({"https://firma.example/impressum": [web_page(200, IMPRESSUM)]})
    reader = ImpressumQuelle(ki=None, session=site, renderer=lambda url: None)

    assert "Max Muster" in reader.impressum_text("https://firma.example")
    assert limiter.visits == ["https://firma.example/impressum"]


def test_impressum_is_read_when_the_server_answers_on_the_second_try(
        limiter, refused):
    site = Site({"https://firma.example/impressum":
                 [refused, web_page(200, IMPRESSUM)]})
    reader = ImpressumQuelle(ki=None, session=site, renderer=lambda url: None)

    text = reader.impressum_text("https://firma.example")

    assert text and "Max Muster" in text
    assert site.asked == ["https://firma.example/impressum"] * 2


def test_impressum_is_read_after_a_503(limiter):
    site = Site({"https://firma.example/impressum":
                 [web_page(503), web_page(200, IMPRESSUM)]})
    reader = ImpressumQuelle(ki=None, session=site, renderer=lambda url: None)

    text = reader.impressum_text("https://firma.example")

    assert text and "Max Muster" in text
    assert site.asked == ["https://firma.example/impressum"] * 2


def test_silent_server_is_given_up_after_three_tries_at_two_addresses(limiter):
    """The rule of 14.08.2026 stays: two addresses in a row without any
    answer, and the firm is given up. New: each of the two gets its three
    tries first."""
    site = Site(everywhere=requests.exceptions.ConnectTimeout("timed out"))
    reader = ImpressumQuelle(ki=None, session=site, renderer=lambda url: None)

    assert reader.impressum_text("https://firma.example") is None
    assert Counter(site.asked) == {"https://firma.example/impressum": 3,
                                   "https://firma.example/impressum/": 3}


def test_browser_takes_its_turn_at_the_limiter_too(limiter):
    """A page that only shows with JavaScript is opened a second time, by
    the browser. That is one more visit to the same server."""
    shell = web_page(200, "<html><body>Impressum</body></html>")
    site = Site(everywhere=shell)
    turns_when_rendering = []

    def browser(url):
        turns_when_rendering.append((url, limiter.visits.count(url)))
        return None

    reader = ImpressumQuelle(ki=None, session=site, renderer=browser)
    reader.impressum_text("https://firma.example")

    assert turns_when_rendering, "the browser was never used"
    # One turn for the plain request before, one for the browser now.
    assert all(turns == 2 for url, turns in turns_when_rendering), turns_when_rendering


# -------------------------------------------- werkzeuge/listen-pruefung.py

def test_list_check_takes_its_turn_at_the_limiter(limiter, monkeypatch):
    check = tool("listen-pruefung.py")
    Web(monkeypatch, in_turn(web_page(200)))

    assert check.faqja_hapet("https://www.firma.example/") == ("OK", "200")
    assert limiter.visits == ["https://firma.example"]


def test_page_refused_twice_and_open_on_the_third_try_is_fine(
        limiter, monkeypatch, refused):
    """The Strato case of 01.12.2026: the firm is alive, the server turned
    us away for a moment."""
    check = tool("listen-pruefung.py")
    web = Web(monkeypatch, in_turn(refused, refused, web_page(200)))

    assert check.faqja_hapet("https://firma.example") == ("OK", "200")
    assert web.asked == [("head", "https://firma.example")] * 3


def test_page_does_not_open_only_after_every_way_had_three_tries(
        limiter, monkeypatch, refused):
    check = tool("listen-pruefung.py")
    web = Web(monkeypatch, in_turn(refused))

    assert check.faqja_hapet("https://firma.example") == ("NUK HAPET", "ConnectionError")
    assert Counter(web.asked) == {("head", "https://firma.example"): 3,
                                  ("get", "https://firma.example"): 3,
                                  ("head", "http://firma.example"): 3,
                                  ("get", "http://firma.example"): 3}


def test_firm_whose_name_is_gone_is_asked_once_per_way(limiter, monkeypatch):
    check = tool("listen-pruefung.py")
    gone = requests.exceptions.ConnectionError("Failed to resolve 'firma.example'")
    web = Web(monkeypatch, in_turn(gone))

    assert check.faqja_hapet("https://firma.example") == ("NUK HAPET", "ConnectionError")
    assert len(web.asked) == 4


def test_503_is_a_problem_only_after_three_tries(limiter, monkeypatch):
    check = tool("listen-pruefung.py")
    web = Web(monkeypatch, in_turn(web_page(503)))

    assert check.faqja_hapet("https://firma.example") == ("PROBLEM", "HTTP 503")
    assert web.asked == [("head", "https://firma.example")] * 3


def test_503_that_passes_is_no_finding(limiter, monkeypatch):
    check = tool("listen-pruefung.py")
    Web(monkeypatch, in_turn(web_page(503), web_page(200)))

    assert check.faqja_hapet("https://firma.example") == ("OK", "200")


def list_with_two_firms(folder):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Nr", "Firma", "Person", "Position", "E-Mail", "Anrede",
                  "Hinweis", "Telefon (Person)", "Telefon (Firma)", "Webseite",
                  "PLZ", "Ort"])
    for number, name in enumerate(("stockt", "laeuft"), 1):
        sheet.append([number, f"{name} GmbH", "Anna Alt", "", f"a@{name}.example",
                      "Frau Alt", "", "0211 123456", "", f"https://{name}.example",
                      "40210", "Düsseldorf"])
    book.save(folder / "IT-Liste-Emails-Zona40-FERTIG-20261210-1000.xlsx")


def test_list_check_shows_how_far_it_is(limiter, monkeypatch, tmp_path, capsys):
    """With the queues a run takes minutes instead of seconds. Without a
    line now and then nobody can tell a slow run from a stuck one."""
    check = tool("listen-pruefung.py")
    check.PROJEKT = tmp_path
    check.HAPI_I_PROGRESIT = 1
    list_with_two_firms(tmp_path)
    Web(monkeypatch, in_turn(web_page(200)))

    check.main()

    printed = capsys.readouterr().out
    assert "1/2 faqe" in printed and "2/2 faqe" in printed


def test_list_check_says_how_many_requests_it_had_to_repeat(
        limiter, monkeypatch, tmp_path, capsys):
    """Dafina's question after every run: how many requests were repeated,
    and how long did it take."""
    check = tool("listen-pruefung.py")
    check.PROJEKT = tmp_path
    list_with_two_firms(tmp_path)
    first_time = {"https://stockt.example"}

    def answer(method, url):
        if url in first_time:
            first_time.discard(url)
            return web_page(503)
        return web_page(200)

    Web(monkeypatch, answer)

    check.main()

    printed = capsys.readouterr().out
    assert "Kerkesa: 2 | te riprovuara: 1 | tentime gjithsej: 3" in printed
    assert "moren pergjigje pas riprovimit: 1" in printed
    assert "zgjati" in printed


def test_list_check_says_at_which_server_the_tries_failed(
        limiter, monkeypatch, tmp_path, capsys):
    """On 01.12.2026 it took a search by hand to find that the refused pages
    sat at one hoster. The run names the servers itself."""
    check = tool("listen-pruefung.py")
    check.PROJEKT = tmp_path
    list_with_two_firms(tmp_path)
    Web(monkeypatch,
        lambda method, url: web_page(503 if "stockt" in url else 200))

    check.main()

    printed = capsys.readouterr().out
    assert "Ku deshtuan tentimet: name:stockt.example (503 x3)" in printed


# ---------------------------------------- werkzeuge/audit-not-automation.py

def test_audit_tool_takes_its_turn_at_the_limiter(limiter, monkeypatch):
    audit = tool("audit-not-automation.py")
    Web(monkeypatch, in_turn(web_page(200, "<p>Unsere Leistungen</p>")))

    html, text = audit.hole("https://firma.example/leistungen")

    assert text == "Unsere Leistungen"
    assert limiter.visits == ["https://firma.example/leistungen"]


def test_audit_tool_reads_the_page_after_a_503(limiter, monkeypatch):
    audit = tool("audit-not-automation.py")
    Web(monkeypatch, in_turn(web_page(503), web_page(200, "<p>Unsere Leistungen</p>")))

    assert audit.hole("https://firma.example/")[1] == "Unsere Leistungen"
