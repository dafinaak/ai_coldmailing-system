"""Geteilte Test-Fakes fuer HTTP-Antworten und -Sitzungen.

Historie: Diese beiden Klassen lebten in tests/test_apollo.py und wurden von
mehreren Testdateien importiert. Mit dem Entfernen der Apollo-Anbindung
(Kaskade Prospeo/Impressum ersetzt Apollo, 27.07.2026) sind sie hierher
umgezogen - unveraendert, damit die bestehenden Tests gleich bleiben."""


class FakeResponse:
    def __init__(self, status_code, payload, text=""):
        self.status_code, self._payload, self.text = status_code, payload, text
    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, antworten):
        self.antworten, self.aufrufe, self.urls = list(antworten), [], []
    def post(self, url, json=None, data=None, headers=None, timeout=None):
        # json ODER data (Formular-Feld, z. B. Overpass) - was gesetzt ist,
        # wird festgehalten; bestehende Tests bleiben unveraendert.
        self.aufrufe.append(json if json is not None else data)
        self.urls.append(url)
        antwort = self.antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort            # simuliert Netzwerk-Abrisse/Timeouts
        return antwort
    def get(self, url, params=None, headers=None, timeout=None):
        self.aufrufe.append(params)
        self.urls.append(url)
        return self.antworten.pop(0)


# ---------------------------------------------------------------------------
# For the tests of page visits (10.12.2026, pipeline.host_limiter). These two
# are not fakes: the error and the answer are the library's own objects, so a
# test cannot pass on a shape the library never produces.

def refused_connection():
    """A refused connection exactly as `requests` reports it: nobody listens
    on that port of this computer (127.0.0.1, no internet involved)."""
    import socket

    import requests

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    session = requests.Session()
    session.trust_env = False       # no proxy from the environment in between
    try:
        session.get(f"http://127.0.0.1:{port}/", timeout=5)
    except requests.ConnectionError as error:
        return error
    raise AssertionError(f"port {port} answered although nobody listens there")


def web_page(status=200, body="", headers=None):
    """An answer of `requests` itself, as a web server would have sent it."""
    import requests

    answer = requests.Response()
    answer.status_code = status
    answer._content = body.encode("utf-8")
    answer.encoding = "utf-8"
    answer.headers.update(headers or {})
    return answer
