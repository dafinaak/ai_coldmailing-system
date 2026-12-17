"""Reading one archived page from Common Crawl (Lead Engine, phase 0 step
0.1d; 15.12.2026).

The index gives a WARC file, an offset and a length. fetch_record asks for
exactly those bytes (a few KB) with one range request; parse_record turns
the record (a gzip member: WARC header, HTTP header, page) into status,
address and page text (HTML as str).
"""
from __future__ import annotations

import gzip
import re
import time
import zlib

import requests

from lead_engine.cc_index import BASE, RETRY_STATUS, USER_AGENT, WAITS


def fetch_record(filename: str, offset: int, length: int, *, session=None,
                 pause=time.sleep, max_tries: int = 6) -> bytes:
    """The record's bytes. RuntimeError on a hard error, after max_tries, or
    when the server ignores the range (the WARC file is ~1 GB: never read)."""
    session = session or requests.Session()
    url = BASE + filename
    headers = {"User-Agent": USER_AGENT, "Range": f"bytes={offset}-{offset + length - 1}"}
    for attempt in range(1, max_tries + 1):
        try:
            answer = session.get(url, headers=headers, timeout=60, stream=True)
        except (requests.ConnectionError, requests.Timeout):
            answer = None
        if answer is not None:
            try:
                if answer.status_code == 206:
                    content = answer.content
                    if len(content) == length:
                        return content
                elif answer.status_code == 200:
                    raise RuntimeError(f"{url}: the server ignored the range request")
                elif answer.status_code not in RETRY_STATUS:
                    raise RuntimeError(f"{url}: HTTP {answer.status_code}")
            finally:
                answer.close()
        if attempt < max_tries:
            pause(WAITS[min(attempt - 1, len(WAITS) - 1)])
    raise RuntimeError(f"{url}: gave up after {max_tries} tries")


def _headers(block: bytes) -> tuple[str, dict]:
    lines = block.decode("latin-1").split("\r\n")
    fields = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        if value:
            fields[name.strip().casefold()] = value.strip()
    return lines[0], fields


def _dechunk(body: bytes) -> bytes:
    out, pos = bytearray(), 0
    while True:
        end = body.index(b"\r\n", pos)
        size = int(body[pos:end].split(b";")[0], 16)
        if size == 0:
            return bytes(out)
        out += body[end + 2:end + 2 + size]
        pos = end + 2 + size + 2


def _charset(content_type: str, body: bytes) -> str | None:
    found = re.search(r"charset=([\w\-:]+)", content_type or "", re.I)
    if not found:
        found = re.search(rb"""<meta[^>]+charset=["']?([\w\-:]+)""", body[:4096], re.I)
        return found.group(1).decode("ascii", "ignore") if found else None
    return found.group(1)


def _decode(body: bytes, charset: str | None) -> str:
    if charset:
        try:
            return body.decode(charset.strip().strip("\"'"), errors="replace")
        except LookupError:
            pass
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


def parse_record(raw: bytes) -> dict:
    """{"status", "uri", "html"}; status None when the record is no HTTP
    response (then html is empty)."""
    data = gzip.decompress(raw)
    warc_head, _, rest = data.partition(b"\r\n\r\n")
    _, warc_fields = _headers(warc_head)
    page = {"status": None, "uri": warc_fields.get("warc-target-uri", ""), "html": ""}
    if warc_fields.get("warc-type") != "response":
        return page
    length = warc_fields.get("content-length")
    block = rest[:int(length)] if length and length.isdigit() else rest
    http_head, _, body = block.partition(b"\r\n\r\n")
    status_line, http_fields = _headers(http_head)
    parts = status_line.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return page
    page["status"] = int(parts[1])
    if "chunked" in http_fields.get("transfer-encoding", "").casefold():
        try:
            body = _dechunk(body)
        except ValueError:
            pass
    encoding = http_fields.get("content-encoding", "").casefold()
    if "gzip" in encoding and body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    elif "deflate" in encoding:
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass
    page["html"] = _decode(body, _charset(http_fields.get("content-type", ""), body))
    return page
