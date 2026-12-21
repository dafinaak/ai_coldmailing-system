"""Phase 3, step 2: Common Crawl's candidates from the index on disk
(lead_engine/discovery_cc.py).

The index files are written here, small, with the columns and types of
Common Crawl's index table and sorted by url_surtkey like the real ones. The
proofs the plan asks for: pages answering 200 and 404, redirects, Impressum
and Kontakt pages, a host with many pages, a host cut in two by the files,
three crawls in any order.
"""
from datetime import datetime, timezone
import hashlib
import json
import re
from urllib.parse import urlsplit

import duckdb
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from lead_engine import coverage, discovery, jobs
from lead_engine import discovery_cc as dcc
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

NOV, OCT, SEP = "CC-MAIN-2026-47", "CC-MAIN-2026-43", "CC-MAIN-2026-39"
UTC = timezone.utc

COLUMNS = [("url_surtkey", "VARCHAR"), ("url", "VARCHAR"),
           ("url_host_name", "VARCHAR"),
           ("url_host_registered_domain", "VARCHAR"),
           ("url_path", "VARCHAR"), ("url_query", "VARCHAR"),
           ("fetch_time", "TIMESTAMPTZ"), ("fetch_status", "SMALLINT"),
           ("content_digest", "VARCHAR"), ("content_mime_type", "VARCHAR"),
           ("warc_filename", "VARCHAR"), ("warc_record_offset", "INTEGER"),
           ("warc_record_length", "INTEGER"), ("crawl", "VARCHAR"),
           ("subset", "VARCHAR")]


def surt(url):
    """The key Common Crawl sorts by: 'https://www.firma.de:8443/x' ->
    'de,firma:8443)/x'."""
    parts = urlsplit(url)
    host = re.sub(r"^(www\d*\.)+", "", parts.hostname)
    key = ",".join(reversed(host.split(".")))
    if parts.port:
        key += f":{parts.port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"{key}){parts.path or '/'}{query}"


def hit(url, status=200, day=9, hour=12, offset=1000, crawl=NOV):
    """One row of the index: one fetch of the page at url."""
    parts = urlsplit(url)
    return {"url_surtkey": surt(url), "url": url,
            "url_host_name": parts.hostname,
            "url_host_registered_domain": ".".join(
                parts.hostname.split(".")[-2:]),
            "url_path": parts.path or "/", "url_query": parts.query or None,
            "fetch_time": f"2026-11-{day:02d}T{hour:02d}:00:00+00:00",
            "fetch_status": status,
            "content_digest": hashlib.sha1(
                f"{url}|{day}".encode()).hexdigest()[:32].upper(),
            "content_mime_type": "text/html",
            "warc_filename": f"crawl-data/{crawl}/segments/1/warc/"
                             f"CC-MAIN-{offset}.warc.gz",
            "warc_record_offset": offset, "warc_record_length": 2000,
            "crawl": crawl, "subset": "warc"}


def write_index(path, hits, columns=COLUMNS):
    con = duckdb.connect()
    con.execute("CREATE TABLE t ("
                + ", ".join(f"{name} {kind}" for name, kind in columns) + ")")
    for h in hits:
        con.execute("INSERT INTO t VALUES ("
                    + ", ".join(f"CAST(? AS {kind})" for _, kind in columns)
                    + ")", [h.get(name) for name, _ in columns])
    con.execute(f"COPY (SELECT * FROM t ORDER BY url_surtkey) TO '{path}' "
                f"(FORMAT parquet)")
    con.close()
    return path


def index(root, crawl, files, rows_said=None):
    """A crawl's folder as phase 0 leaves it: the files and de-files.json."""
    folder = root / crawl
    folder.mkdir(parents=True, exist_ok=True)
    listing = []
    for name, hits in files.items():
        write_index(folder / name, hits)
        listing.append({
            "url": f"https://data.commoncrawl.org/cc-index/table/cc-main/"
                   f"warc/crawl={crawl}/subset=warc/{name}",
            "rows": (rows_said or {}).get(name, len(hits))})
    (folder / dcc.LISTING).write_text(json.dumps(listing), encoding="utf-8")
    return root


def read(path, crawl=NOV):
    candidates, numbers = dcc.read_step({"crawl": crawl, "file": str(path)})
    found = {c.source_id: c for c in candidates}
    return found, numbers


def at(day, hour=12):
    return datetime(2026, 11, day, hour, tzinfo=UTC)


# ------------------------------------------------------ one index file

def test_a_host_becomes_a_candidate_with_its_best_pages(tmp_path):
    path = write_index(tmp_path / "part-1.parquet", [
        hit("https://www.firma.de/"),
        hit("https://firma.de/impressum", day=5, offset=10),
        hit("https://www.firma.de/impressum", day=9, offset=20),
        hit("https://firma.de/kontakt", day=7, offset=30),
        hit("https://firma.de/alt", status=404, day=8)])

    found, numbers = read(path)

    row = found["firma.de"]
    assert (row.source, row.domain) == ("common_crawl", "firma.de")
    assert row.url == "https://www.firma.de/impressum"        # the newest
    assert (row.crawl, row.fetched_at) == (NOV, at(9))
    impressum = row.raw["impressum"]
    assert impressum["warc_record_offset"] == 20
    assert impressum["warc_filename"].endswith("CC-MAIN-20.warc.gz")
    assert row.content_digest == impressum["digest"]
    assert row.raw["kontakt"]["url"] == "https://firma.de/kontakt"
    assert row.raw["seen"] == {f"{NOV}/part-1.parquet": {
        "pages": 5, "ok_pages": 4, "last_fetch": at(9).isoformat(),
        "impressum": True, "kontakt": True, "home": True}}
    assert row.raw["home"]["url"] == "https://www.firma.de/"
    assert row.raw["registered_domain"] == "firma.de"
    assert numbers == {"hosts": 1, "pages": 5, "kept": 1,
                       "with_impressum": 1, "with_kontakt": 1,
                       "with_home": 1,
                       "dropped": dict.fromkeys(dcc.DROP_REASONS, 0)}


def test_only_the_answer_200_makes_a_page(tmp_path):
    found, numbers = read(write_index(tmp_path / "p.parquet", [
        hit("https://kaputt.de/", status=404),
        hit("https://kaputt.de/impressum", status=301),
        hit("https://umzug.de/"),
        hit("https://umzug.de/impressum", status=301),
        hit("https://umzug.de/kontakt", status=404)]))

    assert list(found) == ["umzug.de"]
    row = found["umzug.de"]
    assert row.raw["impressum"] is None and row.raw["kontakt"] is None
    assert row.url is None
    assert numbers["dropped"]["no_ok_page"] == 1 and numbers["hosts"] == 2


def test_subdomains_stay_hosts_of_their_own_www_and_port_do_not(tmp_path):
    found, _ = read(write_index(tmp_path / "p.parquet", [
        hit("https://firma.jimdo.de/"),
        hit("https://andere.jimdo.de/impressum"),
        hit("https://www.firma.de/"),
        hit("https://firma.de:8443/impressum"),
        hit("http://firma.de/kontakt")]))

    assert sorted(found) == ["andere.jimdo.de", "firma.de", "firma.jimdo.de"]
    assert found["firma.jimdo.de"].raw["registered_domain"] == "jimdo.de"
    assert found["firma.de"].raw["seen"][f"{NOV}/p.parquet"]["pages"] == 3


def test_rows_of_other_tlds_at_the_edge_of_a_file_stay_out(tmp_path):
    found, numbers = read(write_index(tmp_path / "p.parquet", [
        hit("https://firma.dk/"), hit("https://firma.com/impressum"),
        hit("https://firma.de/"), hit("https://firma.eu/")]))
    assert list(found) == ["firma.de"]
    assert (numbers["hosts"], numbers["pages"]) == (1, 1)


def test_platform_hosts_are_counted_and_left_out(tmp_path):
    found, numbers = read(write_index(tmp_path / "p.parquet", [
        hit("https://www.gelbeseiten.de/gsbiz/1"),
        hit("https://www.dasoertliche.de/impressum"),
        hit("https://firma.de/")]))
    assert list(found) == ["firma.de"]
    assert numbers["dropped"]["platform"] == 2


@pytest.mark.parametrize("first, second", [
    ("https://firma.de/de/rechtliches/impressum", "https://firma.de/impressum"),
    ("https://firma.de/impressum", "https://firma.de/de/rechtliches/impressum"),
])
def test_of_two_copies_of_one_moment_the_shorter_address_wins(tmp_path,
                                                              first, second):
    found, _ = read(write_index(tmp_path / "p.parquet", [
        hit(first, offset=1), hit(second, offset=2)]))
    assert found["firma.de"].url == "https://firma.de/impressum"


@pytest.mark.parametrize("path", [
    "/impressum", "/Imprint.html", "/de/kontakt/", "/ueber-uns", "/about-us",
    "/team", "/", "/blog/beitrag"])
def test_the_page_kinds_are_the_ones_of_phase_0(tmp_path, path):
    found, _ = read(write_index(tmp_path / "p.parquet", [
        hit("https://firma.de/start"), hit(f"https://firma.de{path}")]))
    raw = found["firma.de"].raw
    kind = ("impressum" if raw["impressum"]
            else "kontakt" if raw["kontakt"] else None)
    assert kind == coverage.page_kind(path)


def test_a_file_without_the_needed_columns_is_refused(tmp_path):
    columns = [c for c in COLUMNS if c[0] != "content_digest"]
    path = write_index(tmp_path / "p.parquet", [hit("https://firma.de/")],
                       columns)
    with pytest.raises(dcc.CommonCrawlError, match="content_digest"):
        read(path)


# --------------------------------------------------------- the plan

def test_a_crawl_is_one_step_per_index_file(tmp_path):
    root = index(tmp_path, NOV, {
        "part-00001.parquet": [hit("https://a-firma.de/")],
        "part-00002.parquet": [hit("https://b-firma.de/"),
                               hit("https://b-firma.de/impressum")]})

    job = dcc.plan(NOV, root)

    assert (job.source, job.key) == ("common_crawl", NOV)
    assert [key for key, _ in job.steps] == ["part-00001.parquet",
                                             "part-00002.parquet"]
    assert job.steps[1][1] == {"crawl": NOV, "rows": 2, "file": str(
        root / NOV / "part-00002.parquet")}
    assert job.params["files"] == 2 and job.params["rows"] == 3


def test_a_missing_or_incomplete_index_file_stops_the_plan(tmp_path):
    root = index(tmp_path, NOV, {
        "part-00001.parquet": [hit("https://a-firma.de/")],
        "part-00002.parquet": [hit("https://b-firma.de/")]},
        rows_said={"part-00002.parquet": 7})
    (root / NOV / "part-00001.parquet").unlink()

    with pytest.raises(dcc.CommonCrawlError) as refused:
        dcc.plan(NOV, root)

    said = str(refused.value)
    assert "part-00001.parquet is not on disk" in said
    assert "part-00002.parquet has 1 rows, the archive said 7" in said
    assert "--fetch all" in said


@pytest.mark.parametrize("crawl, why", [
    (NOV, "not on this machine"),
    ("../../etc", "not the name of a crawl"),
])
def test_a_crawl_that_is_not_there_is_a_clear_error(tmp_path, crawl, why):
    with pytest.raises(dcc.CommonCrawlError, match=why):
        dcc.plan(crawl, tmp_path)


# ---------------------------------------------------- with the database

@pytest.fixture
def url(migrated_database):
    empty_the_tables(migrated_database)
    return migrated_database


def rows(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            return [tuple(row) for row in connection.execute(sa.text(
                "SELECT source_id, domain, url, crawl, fetched_at, "
                "content_digest, raw FROM source_record ORDER BY source_id"))]
    finally:
        engine.dispose()


def run(url, root, crawl):
    report = discovery.run_job(url, dcc.plan(crawl, root), make_backup=dict)
    assert report["status"] == "done", report
    return report


def test_a_host_cut_in_two_by_the_files_comes_together(url, tmp_path):
    root = index(tmp_path, NOV, {
        "part-00001.parquet": [hit("https://a-firma.de/"),
                               hit("https://firma.de/"),
                               hit("https://firma.de/impressum", day=5)],
        "part-00002.parquet": [hit("https://firma.de/kontakt", day=7),
                               hit("https://firma.de/zz", status=404),
                               hit("https://z-firma.de/")]})

    report = run(url, root, NOV)

    assert report["counts"]["kept"] == 4 and report["counts"]["inserted"] == 3
    firma = {row[0]: row for row in rows(url)}["firma.de"]
    raw = firma[6]
    assert sorted(raw["seen"]) == [f"{NOV}/part-00001.parquet",
                                   f"{NOV}/part-00002.parquet"]
    assert (raw["pages"], raw["ok_pages"]) == (4, 3)
    assert raw["impressum"]["url"] == "https://firma.de/impressum"
    assert raw["kontakt"]["url"] == "https://firma.de/kontakt"
    assert firma[2] == "https://firma.de/impressum"


def three_crawls(root):
    index(root, SEP, {"part-00009.parquet": [
        hit("https://firma.de/impressum", day=1, crawl=SEP),
        hit("https://nur-september.de/", day=1, crawl=SEP)]})
    index(root, OCT, {"part-00004.parquet": [
        hit("https://firma.de/", day=10, crawl=OCT),
        hit("https://firma.de/impressum", day=10, crawl=OCT, offset=7)]})
    index(root, NOV, {"part-00002.parquet": [
        hit("https://firma.de/kontakt", day=20),
        hit("https://neu.de/impressum", day=20)]})
    return root


@pytest.mark.parametrize("order", [(SEP, OCT, NOV), (NOV, SEP, OCT),
                                   (OCT, NOV, SEP)])
def test_three_crawls_in_any_order_give_the_same_rows(url, tmp_path, order):
    root = three_crawls(tmp_path)
    for crawl in (SEP, OCT, NOV):
        run(url, root, crawl)
    expected = rows(url)
    empty_the_tables(url)

    for crawl in order:
        run(url, root, crawl)

    assert rows(url) == expected
    firma = {row[0]: row for row in expected}["firma.de"]
    assert firma[3] == OCT                 # the newest Impressum is October's
    assert firma[6]["crawls"] == [SEP, OCT, NOV]
    assert firma[6]["kontakt"]["crawl"] == NOV
    assert sorted(row[0] for row in expected) == ["firma.de", "neu.de",
                                                  "nur-september.de"]


def test_a_crawl_read_again_changes_nothing(url, tmp_path):
    root = three_crawls(tmp_path)
    first = run(url, root, NOV)
    before = rows(url)

    again = discovery.run_job(url, dcc.plan(NOV, root), make_backup=dict)
    assert again["already_done"]

    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:          # as if it had failed
        connection.execute(sa.text(
            "UPDATE discovery_run SET status = 'failed' WHERE id = :id"),
            {"id": first["run_id"]})
    engine.dispose()
    anew = run(url, root, NOV)

    assert anew["run_id"] != first["run_id"]
    assert anew["counts"]["unchanged"] == 2
    assert anew["counts"]["inserted"] == anew["counts"]["updated"] == 0
    assert rows(url) == before


def test_a_run_cut_off_in_the_middle_ends_as_one_that_was_not(url, tmp_path):
    root = index(tmp_path, NOV, {
        "part-00001.parquet": [hit("https://firma.de/impressum", day=5)],
        "part-00002.parquet": [hit("https://firma.de/kontakt", day=7),
                               hit("https://z-firma.de/")]})
    run(url, root, NOV)
    whole = rows(url)
    empty_the_tables(url)

    job = dcc.plan(NOV, root)
    first = discovery.run_job(url, job, make_backup=dict, seconds=0)
    engine = sa.create_engine(url, poolclass=NullPool)
    with Session(engine) as session:          # one file, then it stops
        assert jobs.work_one(session, discovery.kind_of("common_crawl"),
                             f"run-{first['run_id']}") == "done"
    engine.dispose()
    second = discovery.run_job(url, job, make_backup=dict)

    assert second["resumed"] and second["status"] == "done"
    assert rows(url) == whole


def test_a_dry_run_counts_and_writes_nothing(url, tmp_path):
    root = three_crawls(tmp_path)
    report = discovery.dry_run(dcc.plan(NOV, root), dcc.read_step)
    assert report["counts"]["candidates"] == 2
    assert report["counts"]["with_impressum"] == 1
    assert rows(url) == []


# ------------------------------------------------ the home page (phase 5)

@pytest.mark.parametrize("path", ["/", "/index.html", "/de/", "/home",
                                  "/startseite/", "/en/index.php"])
def test_the_home_page_is_found_by_its_path(tmp_path, path):
    found, _ = read(write_index(tmp_path / "part-1.parquet", [
        hit(f"https://firma.de{path}"), hit("https://firma.de/leistungen")]))
    assert found["firma.de"].raw["home"]["url"] == f"https://firma.de{path}"


def test_the_home_page_is_kept_but_never_the_page_the_row_shows(tmp_path):
    found, numbers = read(write_index(tmp_path / "part-1.parquet", [
        hit("https://nur-start.de/", day=12, offset=77),
        hit("https://nur-start.de/alt", status=404)]))
    row = found["nur-start.de"]
    assert row.url is None and row.content_digest is None
    assert row.raw["impressum"] is None and row.raw["kontakt"] is None
    assert row.raw["home"]["warc_record_offset"] == 77
    assert numbers["with_home"] == 1 and numbers["with_impressum"] == 0


def test_a_later_reading_keeps_the_newest_home_page(tmp_path):
    old, _ = read(write_index(tmp_path / "part-1.parquet", [
        hit("https://firma.de/", day=3, offset=1)]))
    new, _ = read(write_index(tmp_path / "part-2.parquet", [
        hit("https://firma.de/index.php", day=8, offset=2)]))
    stored = {"raw": old["firma.de"].raw}
    both = discovery.merged(stored, new["firma.de"])
    assert both.raw["home"]["warc_record_offset"] == 2
    again = discovery.merged({"raw": both.raw}, old["firma.de"])
    assert again.raw["home"]["warc_record_offset"] == 2
