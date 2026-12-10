"""One polite queue per web server for the pages we visit ourselves.

Why this exists (01.12.2026): the list check visited 1,288 firm websites
16 at a time, with up to four requests per site inside a second. Strato's
shared hosting then refused us altogether (https: connection refused,
http: 503), and 76 firms that are alive came out as "page does not open".

What it does, for every request that goes through it:

- One request at a time per server, and at least MIN_GAP_SECONDS between
  the end of one request and the start of the next one to that server.
- "Server" means the network of the address, not the single address: the
  first three numbers of an IPv4 address (a /24), for IPv6-only names the
  /64. Measured on 10.12.2026: the 76 Strato sites sit on 37 different
  addresses of 81.169.145.x, and addresses that had seen two to four
  requests were refused like the rest. Strato counts the whole network, so
  a queue per address would still send it eight requests at once. A name
  that cannot be resolved queues under its own name.
- At most MAX_ACTIVE requests in flight overall. A request that waits in a
  server's queue is not in flight and takes no place from the others.
- A refused connection, a timeout, 429 and 503 get ATTEMPTS tries in all,
  with growing waits in between (RETRY_WAITS). The wait is put on the whole
  server: while it turns us away, nobody else knocks either. `Retry-After`
  is respected up to MAX_RETRY_AFTER; a server asking for more is not asked
  again (sooner we must not come, that long we do not wait).
- Anything else (a name that does not exist, a certificate error, 404, 500
  ...) is not tried again: it will not pass by waiting.

The numbers are Dafina's (10.12.2026): one active request per server, 1.5
seconds, 8 overall, two more tries. The waits and the Retry-After limit
are ours.

Callers keep their own request and their own reading of the answer:

    answer = host_limiter.shared().request(url, lambda: requests.get(url, ...))

`request` hands back the last answer or raises the last error, after all
tries. Never call the limiter from inside `send`: the server's queue is
held while `send` runs.
"""
from __future__ import annotations

import ipaddress
import socket
import threading
import time
from collections import Counter
from contextlib import contextmanager
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests

MIN_GAP_SECONDS = 1.5
MAX_ACTIVE = 8
ATTEMPTS = 3                    # the first try and two more
RETRY_WAITS = (5.0, 15.0)       # before the second and before the third try
MAX_RETRY_AFTER = 60.0
RETRY_STATUS = (429, 503)


def resolve_addresses(host: str) -> list[str]:
    """Every address the name points to; nothing when it cannot be resolved."""
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return [entry[4][0] for entry in found]


def _network(addresses) -> str | None:
    """The network that stands for the server. IPv4 wins over IPv6 and the
    lowest address is taken, so the answer depends neither on the order the
    name server gives nor on which address the connection uses in the end."""
    parsed = []
    for address in addresses:
        try:
            parsed.append(ipaddress.ip_address(str(address).split("%")[0]))
        except ValueError:
            continue
    for version, prefix in ((4, 24), (6, 64)):
        of_this_kind = sorted(a for a in parsed if a.version == version)
        if of_this_kind:
            return str(ipaddress.ip_network(f"{of_this_kind[0]}/{prefix}",
                                            strict=False))
    return None


def _host_of(url) -> str:
    """The host part, also of addresses `requests` itself would reject: what
    to make of those is the caller's business, the limiter only needs a
    queue to put them in."""
    text = str(url or "").strip()
    for candidate in (text, "//" + text):
        try:
            host = urlsplit(candidate).hostname
        except ValueError:
            host = None
        if host:
            return host.lower()
    return text.lower()


def _wrapped(error):
    """The error and everything inside it: `requests` and urllib3 put the
    real cause several layers down."""
    seen, waiting = set(), [error]
    while waiting:
        current = waiting.pop()
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        waiting += [current.__cause__, current.__context__,
                    getattr(current, "reason", None)]
        waiting += list(getattr(current, "args", ()))


def retry_reason(answer, error) -> str | None:
    """Why this try is worth repeating: "refused", "timeout", "429", "503".
    None when it is not."""
    if error is not None:
        layers = list(_wrapped(error))
        if any(isinstance(layer, ConnectionRefusedError) for layer in layers):
            return "refused"
        # Python's own TimeoutError and the two timeouts of `requests`, and
        # nothing of urllib3: there a refused connection and a name that
        # does not exist are filed under the timeouts as well
        # (NewConnectionError and NameResolutionError are both a
        # ConnectTimeoutError), and a firm that is gone would get three
        # tries.
        if any(isinstance(layer, (requests.exceptions.Timeout, TimeoutError))
               for layer in layers):
            return "timeout"
        return None
    status = getattr(answer, "status_code", None)
    return str(status) if status in RETRY_STATUS else None


def retry_after_seconds(answer, now: float) -> float | None:
    """What the server asks for in `Retry-After`, in seconds from now. The
    header holds either seconds or a date. None when absent or unreadable."""
    headers = getattr(answer, "headers", None)
    if not headers:
        return None
    try:
        value = headers.get("Retry-After")
    except AttributeError:
        return None
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, when.timestamp() - now)


class _Server:
    def __init__(self):
        self.lock = threading.Lock()        # held while a request is under way
        self.free_at = float("-inf")        # no new request before this moment
        self.visits = 0


class _Turn:
    """A request's place in the queue; `pause` is how long the server is
    left alone afterwards, when that is more than the usual gap."""

    def __init__(self):
        self.pause = 0.0


class HostLimiter:
    def __init__(self, min_gap=MIN_GAP_SECONDS, max_active=MAX_ACTIVE,
                 attempts=ATTEMPTS, waits=RETRY_WAITS,
                 max_retry_after=MAX_RETRY_AFTER, resolve=resolve_addresses,
                 clock=time.monotonic, sleep=time.sleep, wall_clock=time.time):
        self.min_gap = min_gap
        self.max_active = max_active
        self.attempts = attempts
        self.waits = tuple(waits)
        self.max_retry_after = max_retry_after
        self.resolve = resolve
        self.clock = clock
        self.sleep = sleep
        self.wall_clock = wall_clock
        self._in_flight = threading.BoundedSemaphore(max_active)
        self._guard = threading.Lock()      # the two tables and the counters
        self._servers: dict[str, _Server] = {}
        self._server_of_host: dict[str, str] = {}
        self._requests = self._tries = self._retried = 0
        self._recovered = self._gave_up = 0
        self._reasons: Counter = Counter()
        self._trouble: dict[str, Counter] = {}  # failed tries, server by server
        self._waited = 0.0

    # ------------------------------------------------------------ the queue

    def server(self, url) -> str:
        """The queue this address belongs to."""
        host = _host_of(url)
        with self._guard:
            known = self._server_of_host.get(host)
        if known is not None:
            return known
        key = _network([host])
        if key is None:
            try:
                key = _network(self.resolve(host))
            except Exception:       # noqa: BLE001 - a lookup that breaks must
                key = None          # never be the reason a page is not read
        with self._guard:
            return self._server_of_host.setdefault(host, key or f"name:{host}")

    @contextmanager
    def turn(self, url):
        """Wait for this address's server, then for a free place overall.
        The order matters: whoever queues for a busy server holds none of
        the places."""
        key = self.server(url)
        with self._guard:
            server = self._servers.setdefault(key, _Server())
        with server.lock:
            self._wait_until(server.free_at)
            with self._in_flight:
                with self._guard:
                    server.visits += 1
                turn = _Turn()
                try:
                    yield turn
                finally:
                    server.free_at = self.clock() + max(self.min_gap, turn.pause)

    def _wait_until(self, moment):
        while True:
            rest = moment - self.clock()
            if rest <= 0:
                return
            with self._guard:
                self._waited += rest
            self.sleep(rest)

    # --------------------------------------------------------- trying again

    def request(self, url, send):
        """Run `send()` when it is this address's turn. Hands back the last
        answer or raises the last error, after all the tries it was worth."""
        tries, reasons = 0, []
        while True:
            tries += 1
            with self.turn(url) as turn:
                answer = error = None
                try:
                    answer = send()
                except Exception as caught:     # noqa: BLE001 - sorted out
                    error = caught              # below, raised again at the end
                reason = retry_reason(answer, error)
                wait = self._wait_before_next_try(reason, tries, answer)
                if wait is not None:
                    turn.pause = wait
            if reason:
                reasons.append(reason)
            if wait is None:
                self._count(url, tries, reasons, still_in_trouble=bool(reason),
                            answered=error is None and not reason)
                if error is not None:
                    raise error
                return answer

    def _wait_before_next_try(self, reason, tries, answer):
        """Seconds to leave the server alone before the next try; None when
        there is no next try."""
        if reason is None or tries >= self.attempts:
            return None
        wait = self.waits[min(tries, len(self.waits)) - 1] if self.waits else 0.0
        asked = retry_after_seconds(answer, self.wall_clock())
        if asked is not None:
            if asked > self.max_retry_after:
                return None
            wait = max(wait, asked)
        return wait

    # ------------------------------------------------------------- counting

    def _count(self, url, tries, reasons, still_in_trouble, answered):
        key = self.server(url)      # known since the turn; takes the guard itself
        with self._guard:
            self._requests += 1
            self._tries += tries
            self._reasons.update(reasons)
            if reasons:
                self._trouble.setdefault(key, Counter()).update(reasons)
            if tries > 1:
                self._retried += 1
            if tries > 1 and answered:
                self._recovered += 1
            elif still_in_trouble or tries > 1:
                # Also the request that was tried again and then failed for
                # another, lasting reason: it did not answer either.
                self._gave_up += 1

    def stats(self) -> dict:
        """What happened so far, for the report of a run."""
        with self._guard:
            busiest = sorted(((key, server.visits)
                              for key, server in self._servers.items()),
                             key=lambda entry: (-entry[1], entry[0]))
            trouble = sorted(((key, dict(failed))
                              for key, failed in self._trouble.items()),
                             key=lambda entry: (-sum(entry[1].values()), entry[0]))
            return {
                "requests": self._requests,
                "tries": self._tries,
                "retried": self._retried,       # needed more than one try
                "recovered": self._recovered,   # ... and answered in the end
                # ... and did not answer; or still turned away with no try left
                "gave_up": self._gave_up,
                "reasons": dict(self._reasons),
                "trouble": trouble,             # the failed tries, by server
                "servers": len(self._servers),
                "busiest": busiest[:5],
                "waited_seconds": round(self._waited, 1),
            }


_shared = None
_shared_guard = threading.Lock()


def shared() -> HostLimiter:
    """The one limiter of this process. Every stage and every tool must use
    the same one: two limiters would each send their own request to the same
    server at the same moment."""
    global _shared
    with _shared_guard:
        if _shared is None:
            _shared = HostLimiter()
        return _shared
