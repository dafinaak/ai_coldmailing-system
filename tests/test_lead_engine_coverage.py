"""Lead Engine, phase 0 step 0.1c: does the archive hold the firms we know?
(15.12.2026)

Zone 30 has 1,585 firms with a website; 403 of them are not .de (mostly
.com). The .de part of the index is on disk; the rest is looked up file by
file in the archive. Everything here runs on small local files.

What the tests guard:

  domains   - "https://www.Firma.de/x", "web.firma.de" and "firma.de" are one
              firm; two-part endings like .co.at stay whole;
  pages     - an Impressum or Kontakt page is known by its path; only an
              answer 200 counts, a 404 or a redirect is no page;
  newest    - for reading (0.1d) the newest good Impressum copy is taken,
              with the place of its record in the archive;
  lookup    - a domain outside .de is found in the right index file by the
              key range of the file, also when it lies across two files;
  rows      - the rows read for one domain are its own and its subdomains',
              never a neighbour's with a similar name;
  little    - a lookup reads only the part of an index file that holds the
              domain. At the archive that is about 1 MB instead of the
              whole file (about 600 MB): measured 15.12.2026, 0.9 s per
              lookup against about 60 s per file before.
"""
import http.server
import re
import threading
from pathlib import Path

import duckdb
import pytest

from lead_engine import cc_index
from lead_engine import coverage as cov


def test_registered_domain_from_urls_and_hosts():
    assert cov.registered_domain("https://www.Firma.de/impressum") == "firma.de"
    assert cov.registered_domain("web.brill-unternehmensmakler.de") == "brill-unternehmensmakler.de"
    assert cov.registered_domain("firma.co.at") == "firma.co.at"
    assert cov.registered_domain("shop.firma.co.at") == "firma.co.at"
    assert cov.registered_domain("") == ""


def test_page_kinds_by_path():
    assert cov.page_kind("/impressum.html") == "impressum"
    assert cov.page_kind("/de/Imprint/") == "impressum"
    assert cov.page_kind("/kontakt") == "kontakt"
    assert cov.page_kind("/ueber-uns/team") == "kontakt"
    assert cov.page_kind("/leistungen") is None


def test_the_key_range_of_a_domain_covers_its_subdomains():
    lo, hi = cov.surt_range("firma.com")
    assert lo <= "com,firma)/impressum" <= hi
    assert lo <= "com,firma,shop)/" <= hi
    assert not (lo <= "com,firmab)/" <= hi)


def _index(path, rows):
    values = ", ".join(
        f"('{key}', '{dom}', '{p}', {status}, TIMESTAMP '{when}', 'crawl/{n}.warc.gz', {n * 100}, 50)"
        for n, (key, dom, p, status, when) in enumerate(rows))
    duckdb.sql(f"""COPY (SELECT * FROM (VALUES {values}) t(url_surtkey,
        url_host_registered_domain, url_path, fetch_status, fetch_time,
        warc_filename, warc_record_offset, warc_record_length))
        TO '{path}' (FORMAT parquet)""")
    return str(path)


ROWS = [
    ("de,a)/", "a.de", "/", 200, "2026-11-01 10:00:00"),
    ("de,a)/impressum", "a.de", "/impressum", 200, "2026-11-02 10:00:00"),
    ("de,a)/impressum", "a.de", "/impressum", 200, "2026-11-20 10:00:00"),
    ("de,a)/impressum", "a.de", "/impressum", 404, "2026-11-25 10:00:00"),
    ("de,b)/impressum", "b.de", "/impressum", 404, "2026-11-03 10:00:00"),
    ("de,b)/kontakt", "b.de", "/kontakt", 200, "2026-11-03 11:00:00"),
    ("de,c)/", "c.de", "/", 301, "2026-11-04 10:00:00"),
]


def test_coverage_counts_pages_and_only_good_answers(tmp_path):
    files = [_index(tmp_path / "i.parquet", ROWS)]
    got = cov.archive_coverage(duckdb.connect(), files, ["a.de", "b.de", "c.de", "d.de"])
    assert got["a.de"]["pages"] == 4 and got["a.de"]["ok_pages"] == 3
    assert got["a.de"]["impressum"] is True and got["a.de"]["kontakt"] is False
    assert got["b.de"]["impressum"] is False and got["b.de"]["kontakt"] is True
    assert got["c.de"]["ok_pages"] == 0 and got["c.de"]["impressum"] is False
    assert "d.de" not in got


def test_the_newest_good_impressum_copy_is_taken(tmp_path):
    files = [_index(tmp_path / "i.parquet", ROWS)]
    got = cov.impressum_copies(duckdb.connect(), files, ["a.de", "b.de", "c.de"])
    assert set(got) == {"a.de"}
    assert got["a.de"]["warc_filename"] == "crawl/2.warc.gz"
    assert got["a.de"]["warc_record_offset"] == 200
    assert got["a.de"]["warc_record_length"] == 50
    assert got["a.de"]["url_path"] == "/impressum"


def test_a_domain_is_looked_up_in_the_files_whose_range_holds_it(tmp_path):
    a = _index(tmp_path / "a.parquet", [("com,aaa)/", "aaa.com", "/", 200, "2026-11-01 10:00:00"),
                                        ("com,firma)/x", "firma.com", "/x", 200, "2026-11-01 10:00:00")])
    b = _index(tmp_path / "b.parquet", [("com,firma,shop)/", "firma.com", "/", 200, "2026-11-01 10:00:00"),
                                        ("com,zzz)/", "zzz.com", "/", 200, "2026-11-01 10:00:00")])
    c = _index(tmp_path / "c.parquet", [("de,a)/", "a.de", "/", 200, "2026-11-01 10:00:00")])
    ranges = cc_index.file_ranges(duckdb.connect(), [a, b, c])
    assert [Path(r["file"]).name for r in ranges] == ["a.parquet", "b.parquet", "c.parquet"]
    found = cc_index.files_for_range(ranges, *cov.surt_range("firma.com"))
    assert [Path(f).name for f in found] == ["a.parquet", "b.parquet"]
    assert cc_index.files_for_range(ranges, *cov.surt_range("nix.org")) == []


def test_the_rows_of_one_domain_are_its_own_and_its_subdomains(tmp_path):
    when = "2026-11-01 10:00:00"
    path = _index(tmp_path / "com.parquet", [
        ("au,com,firma)/", "firma.com.au", "/", 200, when),
        ("com,afirma)/", "afirma.com", "/", 200, when),
        ("com,firma)/", "firma.com", "/", 200, when),
        ("com,firma)/impressum", "firma.com", "/impressum", 200, when),
        # a host under firma.com that counts as a domain of its own (as at a
        # web host that gives its customers subdomains): not firma.com's
        ("com,firma,kunde)/", "kunde.firma.com", "/", 200, when),
        ("com,firma,shop)/", "firma.com", "/", 200, when),
        ("com,firma-x)/", "firma-x.com", "/", 200, when),
        ("com,firmab)/", "firmab.com", "/", 200, when),
    ])
    rows = duckdb.connect().execute(
        cov.domain_rows_sql(path, "firma.com", "url_surtkey, url_path")).fetchall()
    assert sorted(rows) == [("com,firma)/", "/"), ("com,firma)/impressum", "/impressum"),
                            ("com,firma,shop)/", "/")]


def _sorted_index(path, groups=10, per_group=2000):
    """An index file shaped like Common Crawl's: sorted by url_surtkey, in
    many row groups. Every 50th host counts as a domain of its own under
    another one ('aaa.…', 'zzz.…'), so the domain column alone does not
    tell the reader where a domain lies - as in the real files."""
    con = duckdb.connect()
    con.execute("SET threads=1")
    host = "printf('g%02d-n%05d-%s', g, n, md5(concat(g, '-', n)))"
    con.execute(f"""
        COPY (SELECT CASE n % 100 WHEN 0 THEN 'com,' || {host} || ',aaa)/'
                                  WHEN 50 THEN 'com,' || {host} || ',zzz)/'
                                  ELSE 'com,' || {host} || ')/' END AS url_surtkey,
                     CASE n % 100 WHEN 0 THEN 'aaa.' || {host} || '.com'
                                  WHEN 50 THEN 'zzz.' || {host} || '.com'
                                  ELSE {host} || '.com' END AS url_host_registered_domain,
                     '/' AS url_path
              FROM range({groups}) a(g), range({per_group}) b(n)
              ORDER BY url_surtkey)
        TO '{path}' (FORMAT parquet, ROW_GROUP_SIZE {per_group})""")
    return con.execute(f"SELECT url_host_registered_domain FROM read_parquet('{path}') "
                       "WHERE url_surtkey LIKE 'com,g05-n01001-%'").fetchall()[0][0]


def _serve(path):
    """A small web server for one file that answers range requests, like
    the archive, and counts the bytes it sends."""
    data = Path(path).read_bytes()
    sent = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()

        def do_GET(self):
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            first = int(match[1]) if match else 0
            last = int(match[2]) if match and match[2] else len(data) - 1
            part = data[first:last + 1]
            sent.append(len(part))
            self.send_response(206 if match else 200)
            if match:
                self.send_header("Content-Range", f"bytes {first}-{first + len(part) - 1}/{len(data)}")
            self.send_header("Content-Length", str(len(part)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(part)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/index.parquet", len(data), sent


def test_a_lookup_reads_only_the_part_of_the_file_that_holds_the_domain(tmp_path):
    domain = _sorted_index(tmp_path / "index.parquet")
    server, url, size, sent = _serve(tmp_path / "index.parquet")
    try:
        con = duckdb.connect()
        try:
            con.execute("LOAD httpfs")
        except duckdb.Error:
            pytest.skip("DuckDB's httpfs extension is not installed")
        rows = con.execute(cov.domain_rows_sql(url, domain, "url_surtkey")).fetchall()
    finally:
        server.shutdown()
    assert [r[0].split(")")[0] for r in rows] == ["com," + domain.removesuffix(".com")]
    assert sum(sent) < size / 3, f"read {sum(sent)} of {size} bytes"


def test_rows_are_stored_once_and_a_failed_lookup_is_tried_again(tmp_path):
    when = "2026-11-01 10:00:00"
    a = _index(tmp_path / "a.parquet", [("com,aaa)/", "aaa.com", "/", 200, when),
                                        ("com,firma)/x", "firma.com", "/x", 200, when)])
    b = _index(tmp_path / "b.parquet", [("com,firma,shop)/", "firma.com", "/", 200, when),
                                        ("com,zzz)/", "zzz.com", "/", 200, when)])
    pairs = [(a, "aaa.com"), (a, "firma.com"), (b, "firma.com"),
             (str(tmp_path / "missing.parquet"), "nix.com")]
    con = duckdb.connect(str(tmp_path / "store.duckdb"))
    lines = []
    failed = cov.store_domain_rows(con, pairs, pause=lambda s: None, report=lines.append)
    assert failed == ["nix.com"]
    assert sorted(con.execute("SELECT url_host_registered_domain, url_path FROM rows").fetchall()) \
        == [("aaa.com", "/"), ("firma.com", "/"), ("firma.com", "/x")]
    assert con.execute("SELECT count(*) FROM done").fetchall()[0][0] == 3

    # the next run asks only the lookup that failed, and stores nothing twice
    lines.clear()
    failed = cov.store_domain_rows(con, pairs, pause=lambda s: None, report=lines.append)
    assert failed == ["nix.com"]
    assert lines[0].startswith("  [1/1] FAILED nix.com")
    assert con.execute("SELECT count(*) FROM rows").fetchall()[0][0] == 3


def test_the_lookups_slow_down_and_stop_when_the_archive_refuses(tmp_path):
    # Common Crawl asks its users to slow down at the first refusal ("403",
    # "503") instead of asking on. One refusal between good answers only
    # slows the run; three in a row stop it, and the rest waits for later.
    ok = _index(tmp_path / "2-ok.parquet",
                [("com,firma)/", "firma.com", "/", 200, "2026-11-01 10:00:00")])
    pairs = [(str(tmp_path / "1-gone.parquet"), "eins.com"), (ok, "firma.com"),
             (str(tmp_path / "3-gone.parquet"), "drei.com"),
             (str(tmp_path / "4-gone.parquet"), "vier.com"),
             (str(tmp_path / "5-gone.parquet"), "fuenf.com"),
             (str(tmp_path / "6-gone.parquet"), "sechs.com")]
    con = duckdb.connect()
    waits, lines = [], []
    missed = cov.store_domain_rows(con, pairs, pause=waits.append, wait=0.5,
                                   wait_after_failure=30, stop_after=3, report=lines.append)
    assert missed == ["drei.com", "eins.com", "fuenf.com", "sechs.com", "vier.com"]
    assert waits == [30, 0.5, 30, 30]
    assert any("STOPPED" in line for line in lines)
    assert not any("sechs.com" in line for line in lines)
    assert con.execute("SELECT domain FROM done").fetchall() == [("firma.com",)]


def test_several_crawls_count_as_one_when_any_has_the_page():
    nov = {"a.de": {"pages": 3, "ok_pages": 3, "impressum": False, "kontakt": True}}
    okt = {"a.de": {"pages": 2, "ok_pages": 2, "impressum": True, "kontakt": False},
           "b.de": {"pages": 1, "ok_pages": 1, "impressum": False, "kontakt": False}}
    both = cov.combine([nov, okt])
    assert both["a.de"] == {"pages": 5, "ok_pages": 5, "impressum": True, "kontakt": True}
    assert both["b.de"]["impressum"] is False
    assert nov["a.de"]["pages"] == 3      # the crawls' own numbers stay as they were
