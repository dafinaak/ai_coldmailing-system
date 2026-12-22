"""Phase 9, V3 and V5: what is new at the free sources, the download of
Geofabrik's file, and which files may go (lead_engine/releases.py;
22.12.2026).

What it promises: a crawl not read yet is found and one read is passed
over; with none read, only the newest is read; a download that is cut off
goes on where it stopped; a file that does not match Geofabrik's md5 is
taken away and never gets its name; a source that cannot be asked is said
so and the others are still asked; only the index files of crawls read,
beyond the newest three, and the files of OSM older than the newest may
go.

Every source here is invented: nothing leaves this machine.
"""
from datetime import datetime, timezone
import hashlib

import pytest
import requests

from lead_engine import releases
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import engine, sql  # noqa: F401
from tests.test_lead_engine_cc_index import DATA, FakeServer

MD5 = hashlib.md5(DATA).hexdigest()
LAST_MODIFIED = {"Last-Modified": "Mon, 21 Dec 2026 20:14:02 GMT"}


def read_crawl(engine, crawl, status="done"):
    sql(engine, "INSERT INTO discovery_run (source, status, params, "
                "completed_at) VALUES ('common_crawl', :status, "
                "CAST(:params AS jsonb), CASE WHEN :status = 'running' "
                "THEN NULL ELSE now() END)",
        status=status, params=f'{{"key": "{crawl}"}}')


def collinfo(*names):
    return lambda url: [{"id": name, "name": name} for name in names]


# ------------------------------------------------------- Common Crawl

def test_the_crawls_listed_are_the_crawls_of_the_archive_oldest_first():
    found = releases.crawls_available(collinfo(
        "CC-MAIN-2026-47", "CC-MAIN-2026-43", "CC-NEWS-2026-12",
        "CC-MAIN-2026-51"))
    assert found == ["CC-MAIN-2026-43", "CC-MAIN-2026-47", "CC-MAIN-2026-51"]


def test_a_new_crawl_is_found_and_one_read_is_passed_over():
    available = ["CC-MAIN-2026-43", "CC-MAIN-2026-47", "CC-MAIN-2026-51"]
    assert releases.crawls_to_read(available, ["CC-MAIN-2026-47"]) == [
        "CC-MAIN-2026-51"]
    assert releases.crawls_to_read(available, ["CC-MAIN-2026-51"]) == []
    # Two published since the last one read: both.
    assert releases.crawls_to_read(available, ["CC-MAIN-2026-43"]) == [
        "CC-MAIN-2026-47", "CC-MAIN-2026-51"]


def test_with_no_crawl_read_only_the_newest_is_read():
    assert releases.crawls_to_read(
        ["CC-MAIN-2026-43", "CC-MAIN-2026-47"], []) == ["CC-MAIN-2026-47"]
    assert releases.crawls_to_read([], []) == []


def test_only_a_reading_that_is_done_counts_as_read(engine):
    read_crawl(engine, "CC-MAIN-2026-43")
    read_crawl(engine, "CC-MAIN-2026-47", status="running")
    with engine.connect() as connection:
        assert releases.crawls_read(connection) == ["CC-MAIN-2026-43"]


# ---------------------------------------------------------------- look

def test_look_says_what_is_new_at_every_source(engine, tmp_path):
    read_crawl(engine, "CC-MAIN-2026-47")
    sql(engine, "INSERT INTO discovery_run (source, status, params, "
                "completed_at) VALUES ('overture', 'done', "
                "'{\"key\": \"2026-11-19.0\"}', now())")

    def overture(url):
        if url.endswith("catalog.json"):
            return {"latest": "2026-12-17.0", "links": [
                {"rel": "child", "href": "./2026-12-17.0/catalog.json"},
                {"rel": "child", "href": "./2026-11-19.0/catalog.json"}]}
        raise AssertionError(url)

    with engine.connect() as connection:
        found = releases.look(
            connection, get=collinfo("CC-MAIN-2026-47", "CC-MAIN-2026-51"),
            ask_head=lambda url: LAST_MODIFIED, overture_get=overture,
            osm_folder=tmp_path)
    assert found["common_crawl"] == {"newest": "CC-MAIN-2026-51",
                                     "newest_read": "CC-MAIN-2026-47",
                                     "to_read": ["CC-MAIN-2026-51"]}
    assert found["overture"] == {"newest": "2026-12-17.0",
                                 "read_before": False}
    assert found["osm"]["day"] == "2026-12-21"
    assert found["osm"]["file"].endswith("germany-20261221.osm.pbf")
    assert found["osm"]["on_disk"] is False
    assert releases.asked(found) == 3


def test_a_source_that_cannot_be_asked_is_said_and_the_others_answer(
        engine, tmp_path):
    def down(url):
        raise requests.ConnectionError("no route to host")

    with engine.connect() as connection:
        found = releases.look(
            connection, get=down, ask_head=lambda url: LAST_MODIFIED,
            overture_get=down, osm_folder=tmp_path)
    assert found["common_crawl"]["to_read"] == []
    assert found["common_crawl"]["error"].startswith("ConnectionError")
    assert "error" in found["overture"]
    assert found["osm"]["day"] == "2026-12-21"
    assert releases.asked(found) == 1


def test_an_answer_without_a_date_is_no_date():
    with pytest.raises(releases.ReleaseError):
        releases.osm_day({"Content-Length": "5"})
    assert releases.osm_day({"last-modified": "Mon, 21 Dec 2026 20:14:02 "
                                              "GMT"}) == datetime(
        2026, 12, 21, 20, 14, 2, tzinfo=timezone.utc)


# ------------------------------------------------------- the download

def test_a_download_that_is_cut_off_goes_on_where_it_stopped(tmp_path):
    dest = tmp_path / "germany-20261221.osm.pbf"

    def once(url, path, session=None, pause=None):
        return releases.cc_index.download(url, path, session=session,
                                          pause=pause, max_tries=1)

    with pytest.raises(RuntimeError):
        releases.download_osm(dest, md5_text=f"{MD5}  germany.osm.pbf",
                              download=once,
                              session=FakeServer(["drop@3072"]),
                              pause=lambda seconds: None)
    assert not dest.exists()
    part = tmp_path / "germany-20261221.osm.pbf.download.part"
    assert part.stat().st_size == 3072

    server = FakeServer(["ok"])
    fetched = releases.download_osm(
        dest, md5_text=f"{MD5}  germany.osm.pbf", download=once,
        session=server, pause=lambda seconds: None)
    assert server.calls[0]["Range"] == "bytes=3072-"
    assert dest.read_bytes() == DATA
    assert fetched["md5"] == MD5
    assert not part.exists()


def test_a_file_that_does_not_match_its_md5_is_taken_away(tmp_path):
    dest = tmp_path / "germany-20261221.osm.pbf"
    with pytest.raises(releases.ReleaseError, match="md5"):
        releases.download_osm(dest, md5_text="0" * 32 + "  x.osm.pbf",
                              session=FakeServer(["ok"]),
                              pause=lambda seconds: None)
    assert list(tmp_path.iterdir()) == []


def test_an_md5_file_that_cannot_be_read_stops_before_the_download(
        tmp_path):
    server = FakeServer(["ok"])
    with pytest.raises(releases.ReleaseError):
        releases.download_osm(tmp_path / "g.osm.pbf", md5_text="<html>",
                              session=server)
    assert server.calls == []


def test_fetch_osm_asks_right_before_and_keeps_a_day_once(tmp_path):
    asked = []

    def text_of(url):
        asked.append(url)
        return f"{MD5}  germany-latest.osm.pbf\n"

    found = releases.fetch_osm(tmp_path, ask_head=lambda url: LAST_MODIFIED,
                               ask_text=text_of,
                               download=lambda url, dest, session=None,
                               pause=None: releases.cc_index.download(
                                   url, dest, session=FakeServer(["ok"]),
                                   pause=lambda seconds: None))
    assert found["on_disk"] is False
    assert (tmp_path / "germany-20261221.osm.pbf").read_bytes() == DATA
    again = releases.fetch_osm(tmp_path, ask_head=lambda url: LAST_MODIFIED,
                               ask_text=text_of)
    assert again["on_disk"] is True
    assert asked == [releases.GEOFABRIK + ".md5"]


# ------------------------------------------------------- what may go

def test_only_index_files_of_crawls_read_beyond_the_newest_three_may_go(
        tmp_path):
    for crawl in ("CC-MAIN-2026-35", "CC-MAIN-2026-39", "CC-MAIN-2026-43",
                  "CC-MAIN-2026-47", "CC-MAIN-2026-51"):
        (tmp_path / crawl).mkdir()
    (tmp_path / "notes").mkdir()
    read = ["CC-MAIN-2026-35", "CC-MAIN-2026-39", "CC-MAIN-2026-43",
            "CC-MAIN-2026-47"]
    assert [path.name for path in releases.old_crawl_folders(
        read, 3, tmp_path)] == ["CC-MAIN-2026-35"]
    # Not read yet: never, however old.
    assert releases.old_crawl_folders(["CC-MAIN-2026-51"], 3,
                                      tmp_path) == []
    assert releases.old_crawl_folders([], 3, tmp_path) == []


def test_only_files_of_osm_older_than_the_newest_may_go(tmp_path):
    for day in ("20261101", "20261201", "20261221"):
        (tmp_path / f"germany-{day}.osm.pbf").write_bytes(b"x")
    (tmp_path / "germany-20261222.osm.pbf.download.part").write_bytes(b"x")
    newest = tmp_path / "germany-20261221.osm.pbf"
    assert [path.name for path in releases.old_osm_files(
        tmp_path, newest)] == ["germany-20261101.osm.pbf",
                               "germany-20261201.osm.pbf"]
    assert releases.old_osm_files(tmp_path, None) == []
