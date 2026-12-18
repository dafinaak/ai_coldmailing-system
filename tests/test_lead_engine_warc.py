"""Lead Engine, phase 0 step 0.1d: reading one archived page from Common
Crawl (15.12.2026).

The index says where a page lies: a WARC file, an offset and a length. One
range request fetches exactly that record (a few KB), never the WARC file
itself (about 1 GB). The record is a gzip member holding the WARC header,
the HTTP header and the page.

What the tests guard:

  record    - status, address and page are read from the record; a record
              that is no response (a request) says so instead of guessing;
  text      - umlauts survive pages in old encodings (Latin-1, Windows-1252,
              also when only the meta tag names it);
  body      - a chunked body is joined, a gzip body is unpacked, a body the
              crawler already unpacked is left alone;
  fetching  - exactly the record's bytes are asked for; "503" means wait and
              try again; a server that ignores the range is never read.
"""
import gzip

import pytest

from lead_engine import warc

HTML = "<html><body><h1>Impressum</h1><p>Müller GmbH, 30159 Hannover</p></body></html>"


def record(http: bytes, warc_type: bytes = b"response",
           uri: bytes = b"https://firma.de/impressum") -> bytes:
    head = (b"WARC/1.0\r\nWARC-Type: " + warc_type + b"\r\nWARC-Target-URI: " + uri
            + b"\r\nContent-Length: " + str(len(http)).encode() + b"\r\n\r\n")
    return gzip.compress(head + http + b"\r\n\r\n")


def test_reads_status_address_and_page():
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        + HTML.encode("utf-8")))
    assert page["status"] == 200
    assert page["uri"] == "https://firma.de/impressum"
    assert page["html"] == HTML


def test_latin1_pages_keep_their_umlauts():
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=ISO-8859-1\r\n\r\n"
        + HTML.encode("latin-1")))
    assert "Müller" in page["html"]


def test_the_meta_tag_names_the_encoding_when_the_header_does_not():
    html = '<html><head><meta charset="windows-1252"></head><body>Müller – Inhaber</body></html>'
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n" + html.encode("cp1252")))
    assert "Müller – Inhaber" in page["html"]


def test_a_chunked_body_is_joined():
    body = HTML.encode()
    chunked = (b"a\r\n" + body[:10] + b"\r\n" + format(len(body) - 10, "x").encode()
               + b"\r\n" + body[10:] + b"\r\n0\r\n\r\n")
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n" + chunked))
    assert page["html"] == HTML


def test_a_gzip_body_is_unpacked():
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n" + gzip.compress(HTML.encode())))
    assert page["html"] == HTML


def test_a_body_the_crawler_already_unpacked_is_left_alone():
    page = warc.parse_record(record(
        b"HTTP/1.1 200 OK\r\nX-Crawler-Content-Encoding: gzip\r\n"
        b"X-Crawler-Transfer-Encoding: chunked\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n" + HTML.encode()))
    assert page["html"] == HTML


def test_a_record_that_is_no_response_says_so():
    page = warc.parse_record(record(b"GET / HTTP/1.1\r\nHost: firma.de\r\n\r\n",
                                    warc_type=b"request"))
    assert page["status"] is None
    assert page["html"] == ""


class Answer:
    def __init__(self, status, content=b""):
        self.status_code = status
        self.content = content

    def close(self):
        pass


class Session:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def get(self, url, headers=None, timeout=None, stream=False):
        self.calls.append({"url": url, **(headers or {})})
        return self.answers.pop(0)


def test_fetch_asks_for_exactly_the_record_and_waits_on_503():
    data = b"x" * 50
    session = Session([Answer(503), Answer(206, data)])
    waits = []
    got = warc.fetch_record("crawl-data/a.warc.gz", 1000, 50, session=session,
                            pause=waits.append)
    assert got == data
    assert session.calls[-1]["Range"] == "bytes=1000-1049"
    assert session.calls[-1]["url"].endswith("/crawl-data/a.warc.gz")
    assert len(waits) == 1


def test_a_server_that_ignores_the_range_is_never_read():
    session = Session([Answer(200, b"whole file")])
    with pytest.raises(RuntimeError, match="range"):
        warc.fetch_record("crawl-data/a.warc.gz", 0, 10, session=session, pause=lambda s: None)


def test_a_missing_record_stops_at_once():
    session = Session([Answer(404)])
    with pytest.raises(RuntimeError, match="404"):
        warc.fetch_record("crawl-data/a.warc.gz", 0, 10, session=session, pause=lambda s: None)
    assert len(session.calls) == 1
