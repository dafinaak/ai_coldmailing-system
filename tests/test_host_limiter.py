"""One request at a time per web server, a pause in between, and a second
and a third try when the server only turned us away for the moment.

Why (01.12.2026): the list check visited 1,288 firm websites 16 at a time,
with up to four requests per site inside a second. Strato's shared hosting
(81.169.145.x) then refused us altogether, and 76 live firms came out as
"page does not open". Those 76 sites sit on 37 different addresses of that
one network, and addresses that had seen two requests were refused like the
rest. So the queue is per network, not per single address.

Dafina's numbers (10.12.2026): one active request per server, at least 1.5
seconds between two requests to the same server, 8 in flight overall, and
two more tries after a refused connection, a timeout, 429 or 503.

No test here needs the internet. Where a real connection is the point (what
does `requests` raise when a port is closed?), the other end is a socket on
this computer, 127.0.0.1.
"""
import socket
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from pipeline import host_limiter
from pipeline.host_limiter import HostLimiter
from tests.fakes import refused_connection

# Three made-up firms. Two share Strato's network, on different addresses.
NAMES = {
    "a-strato.de": ["81.169.145.10"],
    "b-strato.de": ["81.169.145.99"],
    "elsewhere.de": ["85.13.140.7"],
    "v6-a.de": ["2a01:238:20a:202:1::1"],
    "v6-b.de": ["2a01:238:20a:202:ffff::9"],
    "v6-elsewhere.de": ["2a01:238:20b:1::1"],
    "both-kinds.de": ["2a01:238:20a:202:1::7", "81.169.145.200"],
}


class Clock:
    """Time that only moves when somebody sleeps or a page takes its time."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Answer:
    def __init__(self, status=200, headers=None):
        self.status_code = status
        self.headers = headers or {}


class Page:
    """Answers as scripted, one entry per try (the last one repeats), and
    notes when it was asked."""

    def __init__(self, clock, *answers, lasts=0.0):
        self.clock, self.answers, self.lasts = clock, list(answers), lasts
        self.asked_at = []

    def __call__(self):
        self.asked_at.append(self.clock.now)
        self.clock.now += self.lasts
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer


def limiter_with(clock, names=NAMES, **settings):
    return HostLimiter(resolve=lambda host: names.get(host, []),
                       clock=clock, sleep=clock.sleep, **settings)


def outcome(limiter, url, page):
    """What the caller gets in the end: the answer, or the error raised."""
    try:
        return limiter.request(url, page)
    except Exception as error:      # noqa: BLE001 - the error is the result
        return error


def run_together(*jobs, patience=15):
    """Run the jobs in threads; an error inside one fails the test instead
    of vanishing with its thread."""
    errors = []

    def guarded(job):
        try:
            job()
        except BaseException as error:      # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=guarded, args=(job,), daemon=True)
               for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(patience)
    assert not any(thread.is_alive() for thread in threads), "a request hangs"
    if errors:
        raise errors[0]


@pytest.fixture(scope="module")
def refused():
    """A refused connection exactly as `requests` reports it."""
    return refused_connection()


# ---------------------------------------------------------------- the pause

def test_second_request_to_the_same_server_waits_for_the_pause():
    clock = Clock()
    limiter = limiter_with(clock)
    first, second = Page(clock, Answer()), Page(clock, Answer())

    limiter.request("https://a-strato.de/", first)
    limiter.request("https://a-strato.de/impressum", second)

    assert second.asked_at[0] - first.asked_at[0] >= 1.5


def test_pause_counts_from_the_end_of_the_request_before():
    """A page that took four seconds to answer: the next request leaves 1.5
    seconds after the answer, not 1.5 seconds after the question."""
    clock = Clock()
    limiter = limiter_with(clock)
    slow, following = Page(clock, Answer(), lasts=4.0), Page(clock, Answer())

    limiter.request("https://a-strato.de/", slow)
    limiter.request("https://a-strato.de/", following)

    assert following.asked_at[0] >= 4.0 + 1.5


def test_two_firms_on_one_network_wait_for_each_other():
    """The Strato case: different names, different addresses, one network."""
    clock = Clock()
    limiter = limiter_with(clock)
    one, other = Page(clock, Answer()), Page(clock, Answer())

    limiter.request("https://a-strato.de/", one)
    limiter.request("https://b-strato.de/", other)

    assert other.asked_at[0] >= 1.5
    assert limiter.server("https://a-strato.de/") == limiter.server("https://b-strato.de/")


def test_firm_on_another_network_does_not_wait():
    clock = Clock()
    limiter = limiter_with(clock)
    one, other = Page(clock, Answer()), Page(clock, Answer())

    limiter.request("https://a-strato.de/", one)
    limiter.request("https://elsewhere.de/", other)

    assert other.asked_at[0] == 0.0


def test_ipv6_names_queue_by_their_network():
    clock = Clock()
    limiter = limiter_with(clock)
    pages = [Page(clock, Answer()) for _ in range(3)]

    limiter.request("https://v6-a.de/", pages[0])
    limiter.request("https://v6-elsewhere.de/", pages[1])
    limiter.request("https://v6-b.de/", pages[2])

    assert pages[1].asked_at[0] == 0.0
    assert pages[2].asked_at[0] >= 1.5


def test_name_with_both_kinds_of_address_queues_with_its_ipv4_network():
    """Which address the connection takes in the end is not ours to choose;
    the queue must not depend on it."""
    limiter = limiter_with(Clock())

    assert limiter.server("https://both-kinds.de/") == limiter.server("https://a-strato.de/")


def test_name_that_cannot_be_resolved_gets_a_queue_of_its_own():
    clock = Clock()
    limiter = limiter_with(clock)
    pages = [Page(clock, Answer()) for _ in range(3)]

    limiter.request("https://gone-one.de/", pages[0])
    limiter.request("https://gone-two.de/", pages[1])
    limiter.request("https://gone-one.de/", pages[2])

    assert pages[1].asked_at[0] == 0.0
    assert pages[2].asked_at[0] >= 1.5


def test_address_in_the_url_needs_no_lookup():
    clock = Clock()
    asked = []
    limiter = HostLimiter(resolve=lambda host: asked.append(host) or [],
                          clock=clock, sleep=clock.sleep)
    one, other = Page(clock, Answer()), Page(clock, Answer())

    limiter.request("http://81.169.145.20/", one)
    limiter.request("http://81.169.145.77:8080/seite", other)

    assert asked == []
    assert other.asked_at[0] >= 1.5


def test_each_name_is_looked_up_once():
    clock = Clock()
    asked = []

    def resolve(host):
        asked.append(host)
        return NAMES[host]

    limiter = HostLimiter(resolve=resolve, clock=clock, sleep=clock.sleep)
    for path in ("", "impressum", "kontakt"):
        limiter.request(f"https://a-strato.de/{path}", Page(clock, Answer()))

    assert asked == ["a-strato.de"]


@pytest.mark.parametrize("url", ["firma.de/impressum", "", "http://",
                                 "https://[kaputt", "mailto:chef@firma.de"])
def test_odd_address_is_handed_on_not_swallowed(url):
    """What `requests` makes of a broken address is the caller's business,
    as before. The limiter must not fail on it first."""
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, Answer(200))

    assert limiter.request(url, page).status_code == 200
    assert len(page.asked_at) == 1


# ---------------------------------------------------- several at the same time

def test_never_two_requests_at_once_on_one_server():
    limiter = HostLimiter(min_gap=0.0, resolve=lambda host: ["81.169.145.10"])
    guard = threading.Lock()
    inside = {"now": 0, "most": 0}

    def page():
        with guard:
            inside["now"] += 1
            inside["most"] = max(inside["most"], inside["now"])
        time.sleep(0.02)
        with guard:
            inside["now"] -= 1
        return Answer()

    run_together(*[
        (lambda n=n: limiter.request(f"https://firma{n}.de/", page))
        for n in range(6)])

    assert inside["most"] == 1


def test_pause_holds_between_threads_too():
    pause = 0.05
    limiter = HostLimiter(min_gap=pause, resolve=lambda host: ["81.169.145.10"])
    guard = threading.Lock()
    spans = []

    def page():
        start = time.monotonic()
        time.sleep(0.01)
        with guard:
            spans.append((start, time.monotonic()))
        return Answer()

    run_together(*[
        (lambda n=n: limiter.request(f"https://firma{n}.de/", page))
        for n in range(5)])

    spans.sort()
    gaps = [later[0] - earlier[1] for earlier, later in zip(spans, spans[1:])]
    assert len(spans) == 5 and min(gaps) >= pause, gaps


def test_different_servers_are_visited_at_the_same_time():
    """Each page only answers once it has seen the other one being asked.
    Were the two servers queued behind each other, neither would."""
    limiter = HostLimiter(min_gap=0.0, resolve=lambda host: NAMES[host])
    asked = {"a": threading.Event(), "e": threading.Event()}
    met = []

    def page(mine, other):
        def ask():
            asked[mine].set()
            met.append(asked[other].wait(5))
            return Answer()
        return ask

    run_together(
        lambda: limiter.request("https://a-strato.de/", page("a", "e")),
        lambda: limiter.request("https://elsewhere.de/", page("e", "a")))

    assert met == [True, True]


def test_at_most_eight_requests_are_in_flight_overall():
    """Twelve different servers, all slow: eight are asked, four wait."""
    limiter = HostLimiter(min_gap=0.0, resolve=lambda host: [])
    assert limiter.max_active == 8
    guard = threading.Lock()
    started = []
    release = threading.Event()

    def page(number):
        def ask():
            with guard:
                started.append(number)
            release.wait(10)
            return Answer()
        return ask

    def check_then_release():
        deadline = time.monotonic() + 5
        while len(started) < 8 and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.3)             # a ninth one would slip in now
        with guard:
            in_flight = len(started)
        release.set()
        assert in_flight == 8

    run_together(check_then_release, *[
        (lambda n=n: limiter.request(f"https://firma{n}.de/", page(n)))
        for n in range(12)])

    assert len(started) == 12


def test_waiting_for_a_busy_server_takes_no_place_from_the_others():
    """Two places overall. One is taken by a slow page at Strato. A second
    Strato page queues behind it. A page elsewhere must still get through:
    queueing for a server is not being in flight."""
    limiter = HostLimiter(min_gap=0.0, max_active=2,
                          resolve=lambda host: NAMES[host])
    slow_is_asked, release, elsewhere_done = (threading.Event() for _ in range(3))
    seen = {}

    def slow():
        slow_is_asked.set()
        release.wait(10)
        return Answer()

    def elsewhere():
        elsewhere_done.set()
        return Answer()

    def conductor():
        assert slow_is_asked.wait(5)
        queued = threading.Thread(
            target=limiter.request, args=("https://b-strato.de/", Answer),
            daemon=True)
        queued.start()
        time.sleep(0.2)             # let it reach Strato's queue
        other = threading.Thread(
            target=limiter.request, args=("https://elsewhere.de/", elsewhere),
            daemon=True)
        other.start()
        seen["elsewhere got through"] = elsewhere_done.wait(3)
        release.set()
        queued.join(5)
        other.join(5)

    run_together(lambda: limiter.request("https://a-strato.de/", slow), conductor)

    assert seen["elsewhere got through"] is True


# ------------------------------------------------------------- trying again

TRANSIENT = ["refused", "connect timeout", "read timeout", "429", "503"]


def failure(kind, refused):
    return {"refused": refused,
            "connect timeout": requests.exceptions.ConnectTimeout("timed out"),
            "read timeout": requests.exceptions.ReadTimeout("timed out"),
            "429": Answer(429),
            "503": Answer(503)}[kind]


@pytest.mark.parametrize("kind", TRANSIENT)
def test_page_counts_as_unreachable_only_after_three_tries(kind, refused):
    clock = Clock()
    limiter = limiter_with(clock)
    last_word = failure(kind, refused)
    page = Page(clock, last_word)

    result = outcome(limiter, "https://a-strato.de/", page)

    assert len(page.asked_at) == 3
    assert result is last_word       # the caller sees the real failure


@pytest.mark.parametrize("kind", TRANSIENT)
def test_page_that_answers_on_the_third_try_is_open(kind, refused):
    clock = Clock()
    limiter = limiter_with(clock)
    trouble = failure(kind, refused)
    page = Page(clock, trouble, trouble, Answer(200))

    result = outcome(limiter, "https://a-strato.de/", page)

    assert getattr(result, "status_code", None) == 200
    assert len(page.asked_at) == 3


# Errors written by hand. What the library really raises for a name that
# does not exist and for a dropped connection is checked further down,
# against the library itself.
LASTING = {
    "certificate": requests.exceptions.SSLError("certificate verify failed"),
    # Not on Dafina's list of 10.12.2026 (refused, timeout, 429, 503).
    "connection reset": requests.exceptions.ConnectionError(
        ConnectionResetError(54, "Connection reset by peer")),
    "any other error": OSError("Name oder Dienst nicht bekannt"),
    "403": Answer(403),
    "404": Answer(404),
    "500": Answer(500),
    "502": Answer(502),
}


@pytest.mark.parametrize("kind", sorted(LASTING))
def test_trouble_that_will_not_pass_is_not_asked_again(kind):
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, LASTING[kind])

    result = outcome(limiter, "https://a-strato.de/", page)

    assert len(page.asked_at) == 1
    assert result is LASTING[kind]


def test_page_that_opens_is_asked_once():
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, Answer(200))

    limiter.request("https://a-strato.de/", page)

    assert len(page.asked_at) == 1


def test_waits_between_the_tries_grow(refused):
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, refused)

    outcome(limiter, "https://a-strato.de/", page)

    first_wait = page.asked_at[1] - page.asked_at[0]
    second_wait = page.asked_at[2] - page.asked_at[1]
    assert 1.5 < first_wait < second_wait


def test_server_gets_the_time_it_asks_for():
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, Answer(429, {"Retry-After": "30"}), Answer(200))

    result = limiter.request("https://a-strato.de/", page)

    assert result.status_code == 200
    assert page.asked_at[1] >= 30


def test_short_retry_after_does_not_shorten_our_own_wait():
    clock = Clock()
    limiter = limiter_with(clock)
    patient = Page(clock, Answer(503), Answer(200))
    limiter.request("https://elsewhere.de/", patient)
    own_wait = patient.asked_at[1]

    page = Page(clock, Answer(503, {"Retry-After": "1"}), Answer(200))
    start = clock.now
    limiter.request("https://a-strato.de/", page)

    assert page.asked_at[1] - start >= own_wait > 1


def test_retry_after_given_as_a_date_is_understood():
    clock = Clock()
    today = 1_800_000_000.0
    limiter = limiter_with(clock, wall_clock=lambda: today)
    in_forty_seconds = formatdate(today + 40, usegmt=True)
    page = Page(clock, Answer(503, {"Retry-After": in_forty_seconds}), Answer(200))

    limiter.request("https://a-strato.de/", page)

    assert 40 <= page.asked_at[1] < 60


def test_unreadable_retry_after_leaves_our_own_wait():
    clock = Clock()
    limiter = limiter_with(clock)
    page = Page(clock, Answer(503, {"Retry-After": "bald"}), Answer(200))

    result = limiter.request("https://a-strato.de/", page)

    assert result.status_code == 200
    assert 1.5 < page.asked_at[1] < 60


def test_server_asking_for_more_than_a_minute_is_not_asked_again():
    """Earlier than it says we must not come, and an hour we do not wait."""
    clock = Clock()
    limiter = limiter_with(clock)
    come_back_in_an_hour = Answer(503, {"Retry-After": "3600"})
    page = Page(clock, come_back_in_an_hour)

    result = limiter.request("https://a-strato.de/", page)

    assert len(page.asked_at) == 1
    assert result is come_back_in_an_hour
    assert clock.now < 60


def test_while_a_refused_page_waits_the_whole_server_is_left_alone(refused):
    """Strato refuses a.de. A request for b.de, same network, arriving right
    then must hold back as long as a.de does."""
    wait = 0.3
    limiter = HostLimiter(min_gap=0.0, waits=(wait, wait),
                          resolve=lambda host: NAMES[host])
    refused_at, b_asked_at = [], []
    go_b = threading.Event()

    def a_page():
        if not refused_at:
            refused_at.append(time.monotonic())
            go_b.set()
            raise refused
        return Answer(200)

    def b_page():
        b_asked_at.append(time.monotonic())
        return Answer(200)

    def b_job():
        assert go_b.wait(5)
        limiter.request("https://b-strato.de/", b_page)

    run_together(lambda: limiter.request("https://a-strato.de/", a_page), b_job)

    assert b_asked_at[0] - refused_at[0] >= wait


def test_limiter_keeps_count_of_what_happened(refused):
    clock = Clock()
    limiter = limiter_with(clock)

    limiter.request("https://elsewhere.de/", Page(clock, Answer(200)))
    limiter.request("https://a-strato.de/", Page(clock, Answer(503), Answer(200)))
    outcome(limiter, "https://b-strato.de/", Page(clock, refused))

    counts = limiter.stats()
    assert counts["requests"] == 3
    assert counts["tries"] == 1 + 2 + 3
    assert counts["retried"] == 2          # requests that needed more than one try
    assert counts["recovered"] == 1        # ... and opened in the end
    assert counts["gave_up"] == 1          # ... and did not
    assert counts["reasons"] == {"503": 1, "refused": 3}
    assert counts["servers"] == 2
    assert counts["busiest"][0] == (limiter.server("https://a-strato.de/"), 5)
    assert counts["waited_seconds"] > 0


def test_request_that_fails_for_good_after_a_retry_did_not_recover():
    """diginet.de, 10.12.2026: silence at the first try, another network
    error at the second. The count called that "answered after a retry"."""
    clock = Clock()
    limiter = limiter_with(clock)
    for_good = requests.exceptions.ConnectionError(OSError(65, "No route to host"))
    page = Page(clock, requests.exceptions.ConnectTimeout("timed out"), for_good)

    result = outcome(limiter, "https://a-strato.de/", page)

    counts = limiter.stats()
    assert result is for_good and len(page.asked_at) == 2
    assert counts["retried"] == 1
    assert counts["recovered"] == 0
    assert counts["gave_up"] == 1


def test_limiter_tells_at_which_server_the_tries_failed(refused):
    """After 01.12.2026 it took a search by hand to see that 76 of the 97
    closed pages sat at Strato. The count names the servers itself, the one
    with the most failed tries first."""
    clock = Clock()
    limiter = limiter_with(clock)

    limiter.request("https://a-strato.de/", Page(clock, Answer(503), Answer(200)))
    outcome(limiter, "https://b-strato.de/", Page(clock, refused))
    outcome(limiter, "https://v6-a.de/",
            Page(clock, requests.exceptions.ReadTimeout("timed out")))
    limiter.request("https://elsewhere.de/", Page(clock, Answer(200)))

    # By failed tries, not by name: "2a01:..." would sort before "81.169...".
    assert limiter.stats()["trouble"] == [
        (limiter.server("https://a-strato.de/"), {"503": 1, "refused": 3}),
        (limiter.server("https://v6-a.de/"), {"timeout": 3}),
    ]


def test_turn_alone_queues_without_trying_again():
    """For the browser that renders a page: it takes its place in the
    server's queue, but nobody repeats a browser run."""
    clock = Clock()
    limiter = limiter_with(clock)
    limiter.request("https://a-strato.de/", Page(clock, Answer()))

    with limiter.turn("https://b-strato.de/impressum"):
        entered_at = clock.now

    assert entered_at >= 1.5


# ----------------------------------------------- the one limiter of a process

def test_production_limiter_carries_the_numbers_dafina_set(monkeypatch):
    monkeypatch.setattr(host_limiter, "_shared", None)

    limiter = host_limiter.shared()

    assert limiter is host_limiter.shared()
    assert limiter.min_gap == 1.5
    assert limiter.max_active == 8
    assert limiter.attempts == 3                     # the first try and two more
    assert len(limiter.waits) == 2
    assert limiter.min_gap < limiter.waits[0] < limiter.waits[1]
    assert limiter.resolve is host_limiter.resolve_addresses


def test_tests_never_wait_and_never_ask_a_name_server():
    """What every other test of the project gets (tests/conftest.py): the
    queues and the tries stay, the waiting and the name lookups do not."""
    limiter = host_limiter.shared()

    assert limiter.min_gap == 0
    assert set(limiter.waits) == {0}
    assert limiter.resolve("a-strato.de") == []
    assert limiter.attempts == 3


# -------------------------------------- against the real library, on this computer

@pytest.fixture
def local_site():
    """A real web server on this computer only. Yields its address and the
    list of answers it will give: (status, headers, body), last one repeats."""
    answers = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, headers, body = (answers.pop(0) if len(answers) > 1
                                     else answers[0])
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/", answers
    server.shutdown()
    server.server_close()


def direct():
    session = requests.Session()
    session.trust_env = False      # no proxy from the environment in between
    return session


def test_real_refused_connection_gets_its_three_tries():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{probe.getsockname()[1]}/"
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get(url, timeout=5)

    with pytest.raises(requests.ConnectionError):
        limiter.request(url, send)

    assert len(tries) == 3


def test_real_timeout_gets_its_three_tries():
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(5)                # takes the connection, never answers
    url = f"http://127.0.0.1:{silent.getsockname()[1]}/"
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get(url, timeout=0.2)

    try:
        with pytest.raises(requests.Timeout):
            limiter.request(url, send)
    finally:
        silent.close()

    assert len(tries) == 3


def test_real_name_that_does_not_exist_is_asked_once(monkeypatch):
    """Only the computer's own name lookup is made to fail here; what
    `requests` builds from that failure is the real thing. In the library a
    failed lookup is filed under its connect timeouts (urllib3:
    NameResolutionError is a ConnectTimeoutError), which is exactly how a
    firm that no longer exists would get three tries."""
    def no_such_name(*args, **kwargs):
        raise socket.gaierror(8, "nodename nor servname provided, or not known")

    monkeypatch.setattr(socket, "getaddrinfo", no_such_name)
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get("http://gibt-es-nicht.invalid/", timeout=5)

    with pytest.raises(requests.ConnectionError):
        limiter.request("http://gibt-es-nicht.invalid/", send)

    assert len(tries) == 1
    assert limiter.stats()["reasons"] == {}


def test_real_dropped_connection_is_asked_once():
    """The server takes the connection and hangs up without a word. Not on
    Dafina's list of 10.12.2026 (refused, timeout, 429, 503), so one try."""
    door = socket.socket()
    door.bind(("127.0.0.1", 0))
    door.listen(5)
    url = f"http://127.0.0.1:{door.getsockname()[1]}/"

    def hang_up():
        while True:
            try:
                visitor, _ = door.accept()
            except OSError:
                return
            visitor.close()

    threading.Thread(target=hang_up, daemon=True).start()
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get(url, timeout=5)

    try:
        with pytest.raises(requests.ConnectionError):
            limiter.request(url, send)
    finally:
        door.close()

    assert len(tries) == 1


def test_real_503_with_retry_after_is_waited_for_and_then_read(local_site):
    url, answers = local_site
    answers += [(503, {"Retry-After": "7"}, b""), (200, {}, b"Impressum")]
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get(url, timeout=5)

    answer = limiter.request(url, send)

    assert (answer.status_code, answer.text) == (200, "Impressum")
    assert len(tries) == 2 and tries[1] >= 7


def test_real_404_is_asked_once(local_site):
    url, answers = local_site
    answers += [(404, {}, b"")]
    clock = Clock()
    limiter = limiter_with(clock)
    tries = []

    def send():
        tries.append(clock.now)
        return direct().get(url, timeout=5)

    assert limiter.request(url, send).status_code == 404
    assert len(tries) == 1
