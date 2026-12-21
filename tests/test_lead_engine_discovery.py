"""Phase 3, step 1: the common form of a discovered candidate and how it is
written (lead_engine/discovery.py).

The rules come from docs/lead-engine-faza3-plan-2026-12-18.md (approved by
Dafina on 20.12.2026):

- a reading again changes nothing; Common Crawl adds what every crawl saw
  and shows the newest Impressum page, in whatever order the crawls come;
  OSM and Overture: a newer reading replaces, an older one leaves the row;
- no company is made; a candidate is linked only to an active company
  with the same domain, and a link is never taken away;
- a row another kind of run wrote is never changed;
- a platform page (Facebook, directories) is no website of the firm.

The tests that need a database skip without the Lead Engine database
(werkzeuge/lead-engine-stack.sh up db); they use a database of their own.
"""
from datetime import datetime, timedelta, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import discovery as d
from lead_engine import jobs
from lead_engine.models import Base
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

UTC = timezone.utc
NOV, OCT, SEP = "CC-MAIN-2026-47", "CC-MAIN-2026-43", "CC-MAIN-2026-39"


def at(day, hour=12):
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def page(url, when, crawl=NOV, offset=100):
    return {"url": url, "crawl": crawl, "fetch_time": when.isoformat(),
            "warc_filename": f"crawl-data/{crawl}/x.warc.gz",
            "warc_record_offset": offset, "warc_record_length": 2000,
            "digest": f"sha1:{url}"}


def entry(when, impressum=False, kontakt=False, pages=5, ok_pages=4):
    return {"pages": pages, "ok_pages": ok_pages,
            "last_fetch": when.isoformat(), "impressum": impressum,
            "kontakt": kontakt}


def cc(host, seen, impressum=None, kontakt=None, registered=None):
    return d.common_crawl_candidate(host, registered or host, seen,
                                    impressum, kontakt)


def one_file(key, when, impressum=None, kontakt=None, host="firma.de"):
    """What one index file says of a host."""
    return cc(host, {key: entry(when, impressum is not None,
                                kontakt is not None)}, impressum, kontakt)


def overture(source_id="ovt-1", domain="nordfalke-it.de", when=at(18),
             release="2026-11-18.0", **raw):
    return d.Candidate("overture", source_id, domain=domain,
                       url=f"https://www.{domain}/" if domain else None,
                       postcode="30159", fetched_at=when, crawl=release,
                       raw={"name": "Nordfalke IT GmbH", **raw})


# ------------------------------------------------------- the candidate

@pytest.mark.parametrize("changes, why", [
    ({"source": "maps"}, "unknown discovery source"),
    ({"source_id": ""}, "needs the id"),
    ({"domain": "www.Firma.de"}, "not cleaned"),
    ({"fetched_at": datetime(2026, 11, 18)}, "time zone"),
])
def test_a_candidate_that_breaks_a_rule_is_refused_at_once(changes, why):
    fields = {"source": "overture", "source_id": "ovt-1",
              "domain": "firma.de", "fetched_at": at(18)}
    fields.update(changes)
    with pytest.raises(ValueError, match=why):
        d.Candidate(**fields)


@pytest.mark.parametrize("url, domain", [
    ("https://www.Nordfalke-IT.de/kontakt", "nordfalke-it.de"),
    ("nordfalke-it.de", "nordfalke-it.de"),
    ("https://firma.jimdo.de/", "firma.jimdo.de"),
    ("https://www.facebook.com/nordfalke", None),
    ("https://de-de.facebook.com/nordfalke", None),
    ("https://www.gelbeseiten.de/gsbiz/123", None),
    ("", None),
    (None, None),
    ("kein domain", None),
])
def test_only_an_own_website_gives_the_firm_a_domain(url, domain):
    assert d.website_domain(url) == domain


@pytest.mark.parametrize("text, code", [
    ("30159", "30159"), ("D-30159", "30159"), ("30159 Hannover", "30159"),
    (" 01067 ", "01067"), ("301", None), ("1012 LG", None), ("", None),
    (None, None)])
def test_postal_codes_are_read_as_german_codes(text, code):
    assert d.german_postcode(text) == code


# -------------------------------------------------------- Common Crawl

def test_the_row_shows_the_newest_impressum_of_every_crawl():
    old = page("https://firma.de/impressum", at(1), crawl=SEP)
    new = page("https://firma.de/impressum.html", at(20), crawl=NOV)
    sep = one_file(f"{SEP}/part-1.parquet", at(1), impressum=old)
    nov = one_file(f"{NOV}/part-7.parquet", at(20), impressum=new)

    row = d.merged({"raw": sep.raw}, nov)

    assert (row.url, row.crawl, row.fetched_at) == (new["url"], NOV, at(20))
    assert row.content_digest == new["digest"]
    assert row.raw["impressum"] == new
    assert row.raw["crawls"] == [SEP, NOV]
    assert (row.raw["pages"], row.raw["ok_pages"]) == (10, 8)
    assert row.raw["seen"][f"{SEP}/part-1.parquet"]["impressum"] is True


def test_without_an_impressum_the_kontakt_page_is_shown():
    kontakt = page("https://firma.de/kontakt", at(5))
    row = one_file(f"{NOV}/p.parquet", at(9), kontakt=kontakt)
    assert (row.url, row.fetched_at) == (kontakt["url"], at(5))
    assert row.raw["impressum"] is None and row.raw["kontakt"] == kontakt


def test_a_host_without_either_page_is_still_a_candidate():
    row = cc("firma.de", {f"{OCT}/a.parquet": entry(at(3)),
                          f"{NOV}/b.parquet": entry(at(9))})
    assert row.url is None and row.content_digest is None
    assert (row.crawl, row.fetched_at) == (NOV, at(9))


def test_of_two_pages_of_one_moment_the_shorter_address_wins_always():
    short = page("https://firma.de/impressum", at(5))
    long = page("https://firma.de/de/rechtliches/impressum", at(5))
    assert d.best_page(long, short) == d.best_page(short, long) == short
    assert d.best_page(None, short, None) == short
    assert d.best_page(None, None) is None


def test_crawls_read_in_any_order_give_the_same_row():
    sep = one_file(f"{SEP}/p.parquet", at(1),
                   impressum=page("https://firma.de/impressum", at(1), SEP))
    nov = one_file(f"{NOV}/p.parquet", at(20),
                   kontakt=page("https://firma.de/kontakt", at(20)))
    oct_ = one_file(f"{OCT}/p.parquet", at(10),
                    impressum=page("https://firma.de/impressum", at(10), OCT))

    rows = []
    for order in ([sep, nov, oct_], [nov, oct_, sep], [oct_, sep, nov]):
        row = order[0]
        for later in order[1:]:
            row = d.merged({"raw": row.raw}, later)
        rows.append(row.row())

    assert rows[0] == rows[1] == rows[2]
    assert rows[0]["url"] == "https://firma.de/impressum"   # still an Impressum
    assert rows[0]["crawl"] == OCT                          # the newest one


def test_one_index_file_read_again_replaces_only_its_own_entry():
    first = one_file(f"{NOV}/p.parquet", at(9),
                     impressum=page("https://firma.de/impressum", at(9)))
    assert d.merged({"raw": first.raw}, first).raw == first.raw


# -------------------------------------------------- OSM and Overture

def test_an_older_reading_leaves_a_newer_row_as_it_is():
    stored = {"raw": {}, "fetched_at": at(18)}
    assert d.merged(stored, overture(when=at(1))) is None
    assert d.merged(stored, overture(when=at(18))) is not None
    assert d.merged(stored, overture(when=at(25))).fetched_at == at(25)


def test_counts_of_the_steps_add_up_key_by_key():
    total = d.add_up([{"inserted": 2, "dropped": {"no_name": 1}, "ok": True},
                      {"inserted": 3, "dropped": {"no_name": 1, "closed": 2},
                       "note": "text"},
                      None])
    assert total == {"inserted": 5, "dropped": {"no_name": 2, "closed": 2}}


# ------------------------------------------------- with the database

@pytest.fixture
def url(migrated_database):
    empty_the_tables(migrated_database)
    return migrated_database


def _engine(url):
    return sa.create_engine(url, poolclass=NullPool)


def run(url, source="overture", key="2026-11-18.0", status="running"):
    engine = _engine(url)
    try:
        with engine.begin() as connection:
            run_id = d.start_run(connection, source, key, {})
            if status != "running":
                d.finish_run(connection, run_id, status, {})
        return run_id
    finally:
        engine.dispose()


def write(url, candidates, run_id):
    engine = _engine(url)
    try:
        with engine.begin() as connection:
            return d.write(connection, candidates, run_id)
    finally:
        engine.dispose()


def sql(url, statement, **params):
    engine = _engine(url)
    try:
        with engine.begin() as connection:
            result = connection.execute(sa.text(statement), params)
            return [tuple(row) for row in result] if result.returns_rows else []
    finally:
        engine.dispose()


def company(url, uid, domain, merged_into=None):
    sql(url, "INSERT INTO company (firma_uid, kennung, domain, merged_into) "
             "VALUES (:uid, :uid, :domain, :merged)",
        uid=uid, domain=domain, merged=merged_into)


def stored(url, source="overture"):
    return sql(url, "SELECT source_id, firma_uid, domain, url, postcode, crawl,"
                    " fetched_at, raw, discovery_run_id FROM source_record "
                    "WHERE source = :source ORDER BY source_id", source=source)


def test_candidates_are_written_once_and_a_second_reading_changes_nothing(url):
    first = run(url)
    candidates = [overture("ovt-1"), overture("ovt-2", domain="zweite.de")]

    counts = write(url, candidates, first)
    before = stored(url)
    again = write(url, candidates, first)

    assert counts["inserted"] == 2 and counts["updated"] == 0
    assert again == {**d._empty_counts(), "candidates": 2, "unchanged": 2}
    assert stored(url) == before
    assert [row[8] for row in before] == [first, first]


def test_a_candidate_is_linked_only_to_the_active_company_of_its_domain(url):
    company(url, "f-000000000001", "nordfalke-it.de")
    company(url, "f-000000000002", "zweite.de")
    company(url, "f-000000000003", "zweite.de", merged_into="f-000000000002")
    company(url, "f-000000000004", "alte-firma.de",
            merged_into="f-000000000001")
    candidates = [overture("ovt-1"), overture("ovt-2", domain="zweite.de"),
                  overture("ovt-3", domain="alte-firma.de"),
                  overture("ovt-4", domain=None), overture("ovt-5",
                                                           domain="neu.de")]

    counts = write(url, candidates, run(url))

    links = {row[0]: row[1] for row in stored(url)}
    assert links == {"ovt-1": "f-000000000001", "ovt-2": "f-000000000002",
                     "ovt-3": None, "ovt-4": None, "ovt-5": None}
    assert counts["linked"] == 2
    assert sql(url, "SELECT count(*) FROM company") == [(4,)]   # none made


def test_one_domain_from_three_sources_is_three_rows_of_one_company(url):
    company(url, "f-000000000001", "nordfalke-it.de")
    osm = d.Candidate("osm", "node/123", domain="nordfalke-it.de",
                      url="https://nordfalke-it.de", postcode="30159",
                      fetched_at=at(17), crawl="2026-11-17",
                      raw={"name": "Nordfalke IT"})
    host = one_file(f"{NOV}/p.parquet", at(9), host="nordfalke-it.de",
                    impressum=page("https://nordfalke-it.de/impressum", at(9)))

    for candidate in (overture(), osm, host):
        write(url, [candidate], run(url, source=candidate.source, key="k"))

    assert sql(url, "SELECT source, source_id, firma_uid FROM source_record "
                    "ORDER BY source") == [
        ("common_crawl", "nordfalke-it.de", "f-000000000001"),
        ("osm", "node/123", "f-000000000001"),
        ("overture", "ovt-1", "f-000000000001")]


def test_a_link_that_is_there_is_never_taken_away(url):
    company(url, "f-000000000001", "nordfalke-it.de")
    first = run(url)
    write(url, [overture("ovt-1")], first)
    sql(url, "UPDATE company SET domain = 'umgezogen.de'")

    write(url, [overture("ovt-1", when=at(25), release="2026-12-16.0")],
          run(url, key="2026-12-16.0"))

    assert stored(url)[0][1] == "f-000000000001"


@pytest.mark.parametrize("by", ["history_import", None])
def test_a_row_another_kind_of_run_wrote_is_never_changed(url, by):
    other = run(url, source=by, key="x") if by else None
    sql(url, "INSERT INTO source_record (source, source_id, domain, raw, "
             "discovery_run_id) VALUES ('overture', 'ovt-1', 'alt.de', "
             "CAST(:raw AS jsonb), :run)",
        raw=json.dumps({"from": "history"}), run=other)

    counts = write(url, [overture("ovt-1"), overture("ovt-2")], run(url))

    assert counts["other_job"] == 1 and counts["inserted"] == 1
    assert counts["linked"] == 0
    row = stored(url)[0]
    assert (row[1], row[2], row[7], row[8]) == (
        None, "alt.de", {"from": "history"}, other)


def test_an_older_release_leaves_the_newer_row_and_a_newer_one_replaces(url):
    write(url, [overture("ovt-1", when=at(18), name="Neu")],
          run(url, key="2026-11-18.0"))

    older = write(url, [overture("ovt-1", when=at(1), name="Alt")],
                  run(url, key="2026-10-21.0"))
    assert older["older_reading"] == 1
    assert stored(url)[0][7]["name"] == "Neu"

    newer = write(url, [overture("ovt-1", when=at(30), name="Neuer",
                                 release="2026-12-16.0")],
                  run(url, key="2026-12-16.0"))
    assert newer["updated"] == 1
    assert stored(url)[0][7]["name"] == "Neuer"


def test_crawls_written_in_either_order_end_in_the_same_row(url):
    sep = one_file(f"{SEP}/p.parquet", at(1),
                   impressum=page("https://firma.de/impressum", at(1), SEP))
    nov = one_file(f"{NOV}/p.parquet", at(20),
                   kontakt=page("https://firma.de/kontakt", at(20)))

    write(url, [sep], run(url, source="common_crawl", key=SEP))
    write(url, [nov], run(url, source="common_crawl", key=NOV))
    sep_first = stored(url, "common_crawl")[0][1:8]

    empty_the_tables(url)
    write(url, [nov], run(url, source="common_crawl", key=NOV))
    write(url, [sep], run(url, source="common_crawl", key=SEP))
    nov_first = stored(url, "common_crawl")[0][1:8]

    assert sep_first == nov_first
    assert sep_first[2] == "https://firma.de/impressum"
    assert sorted(sep_first[6]["seen"]) == [f"{SEP}/p.parquet",
                                            f"{NOV}/p.parquet"]


def test_a_long_stream_is_written_in_parts_and_counted_whole(url,
                                                             monkeypatch):
    monkeypatch.setattr(d, "BATCH", 2)
    company(url, "f-000000000001", "c1.de")
    company(url, "f-000000000002", "c4.de")
    stream = (overture(f"ovt-{i}", domain=f"c{i}.de") for i in range(1, 6))

    counts = write(url, stream, run(url))

    assert counts == {**d._empty_counts(), "candidates": 5, "inserted": 5,
                      "linked": 2}
    assert len(stored(url)) == 5


def test_an_id_twice_in_two_parts_of_a_stream_stores_nothing(url,
                                                             monkeypatch):
    monkeypatch.setattr(d, "BATCH", 2)
    stream = iter([overture("ovt-1"), overture("ovt-2"), overture("ovt-3"),
                   overture("ovt-1", domain="b.de")])
    with pytest.raises(d.DiscoveryRefused, match="come twice"):
        write(url, stream, run(url))
    assert stored(url) == []


@pytest.mark.parametrize("status", ["done", "failed"])
def test_a_run_that_is_not_running_writes_nothing(url, status):
    with pytest.raises(d.DiscoveryRefused, match="not a running"):
        write(url, [overture()], run(url, status=status))
    assert stored(url) == []


def test_a_run_of_another_source_writes_nothing(url):
    with pytest.raises(d.DiscoveryRefused, match="not a running overture"):
        write(url, [overture()], run(url, source="osm"))
    assert stored(url) == []


def test_an_id_that_comes_twice_writes_nothing(url):
    with pytest.raises(d.DiscoveryRefused, match="come twice"):
        write(url, [overture("ovt-1"), overture("ovt-1", domain="b.de")],
              run(url))
    assert stored(url) == []


# --------------------------------------------------------- the run

KIND = "test_discovery_step"


@pytest.fixture
def steps(monkeypatch):
    """A step handler that writes one Overture candidate per step; a step
    whose payload says so fails."""
    seen = []

    def handler(session, item):
        seen.append(item.item_key)
        if item.payload.get("fail"):
            raise RuntimeError("the source did not answer")
        return {"read": 1, **d.write(session.connection(), [
            overture(item.payload["id"], domain=item.payload["domain"])],
            item.payload["run_id"])}

    monkeypatch.setitem(jobs._handlers, KIND, handler)
    return seen


def job(*ids, fail=()):
    return d.Job("overture", "2026-11-18.0",
                 [(i, {"id": i, "domain": f"{i}.de", "fail": i in fail})
                  for i in ids], {"release": "2026-11-18.0"})


def test_a_run_backs_up_first_reads_every_step_and_counts(url, steps):
    order = []

    def backup():
        order.append("backup")
        assert stored(url) == []          # nothing written yet
        return {"dump": "test.dump"}

    report = d.run_job(url, job("a", "b", "c"), make_backup=backup, kind=KIND)

    assert order == ["backup"] and sorted(steps) == ["a", "b", "c"]
    assert report["status"] == "done" and report["resumed"] is False
    assert report["counts"]["read"] == 3 and report["counts"]["inserted"] == 3
    assert report["seconds"] >= 0 and report["source_record_bytes"] > 0
    (status, counts, params), = sql(
        url, "SELECT status, counts, params FROM discovery_run")
    assert status == "done" and counts["inserted"] == 3
    assert params["key"] == "2026-11-18.0" and params["steps"] == 3


def test_a_run_that_is_done_is_not_read_again(url, steps):
    d.run_job(url, job("a"), make_backup=lambda: {}, kind=KIND)
    backups = []

    report = d.run_job(url, job("a", "b"), make_backup=lambda: backups.append(1),
                       kind=KIND)

    assert report["already_done"] and backups == [] and steps == ["a"]


def test_a_cut_off_run_goes_on_where_it_stopped(url, steps):
    first = d.run_job(url, job("a", "b"), make_backup=lambda: {}, kind=KIND,
                      seconds=0)
    assert first["status"] == "running" and steps == []

    second = d.run_job(url, job("a", "b"), make_backup=lambda: {}, kind=KIND)

    assert second["resumed"] and second["run_id"] == first["run_id"]
    assert second["status"] == "done" and sorted(steps) == ["a", "b"]
    assert sql(url, "SELECT count(*) FROM discovery_run") == [(1,)]


def test_a_failing_step_keeps_the_run_open_and_the_rest_is_written(url, steps):
    report = d.run_job(url, job("a", "b", fail={"b"}), make_backup=lambda: {},
                       kind=KIND)

    assert report["status"] == "running"
    assert report["progress"] == {"pending": 1, "done": 1, "failed": 0,
                                  "total": 2}
    assert [row[0] for row in stored(url)] == ["a"]
    assert sql(url, "SELECT status FROM discovery_run") == [("running",)]


def test_a_run_without_backup_or_handler_is_refused_before_anything(url, steps):
    with pytest.raises(d.DiscoveryRefused, match="backup"):
        d.run_job(url, job("a"), make_backup=None, kind=KIND)
    with pytest.raises(d.DiscoveryRefused, match="no step handler"):
        d.run_job(url, job("a"), make_backup=lambda: {}, kind="nobody_knows")
    assert sql(url, "SELECT count(*) FROM discovery_run") == [(0,)]


def test_the_counts_are_plain_json(url, steps):
    report = d.run_job(url, job("a"), make_backup=lambda: {}, kind=KIND)
    assert json.loads(json.dumps(report)) == report


def test_a_run_read_again_is_a_new_run_that_changes_nothing(url, steps):
    first = d.run_job(url, job("a", "b"), make_backup=lambda: {}, kind=KIND)
    before = stored(url)
    backups = []

    second = d.run_job(url, job("a", "b"), kind=KIND, again=True,
                       make_backup=lambda: backups.append(1) or {})

    assert backups == [1] and second["run_id"] != first["run_id"]
    assert second["status"] == "done" and second["others_unchanged"]
    assert {key: second["counts"][key] for key in
            ("candidates", "inserted", "updated", "unchanged")} == {
        "candidates": 2, "inserted": 0, "updated": 0, "unchanged": 2}
    assert stored(url) == before                   # still the first run's
    (params,) = sql(url, "SELECT params FROM discovery_run WHERE id = :id",
                    id=second["run_id"])[0]
    assert params["read_again"] == first["run_id"]


def history_row(url, source_id="maps|x", domain="alt.de"):
    other = run(url, source="history_import", key="x", status="done")
    sql(url, "INSERT INTO source_record (source, source_id, domain, raw, "
             "discovery_run_id) VALUES ('maps', :id, :domain, '{}', :run)",
        id=source_id, domain=domain, run=other)


def test_the_fingerprint_sees_all_but_the_discoverys_own_rows(url):
    company(url, "f-000000000001", "alt.de")
    history_row(url)
    ours = run(url)
    write(url, [overture("ovt-1")], ours)
    engine = _engine(url)

    def now():
        with engine.begin() as connection:
            return d.fingerprint(connection)
    try:
        first = now()
        assert set(first) == ({table.name for table
                               in Base.metadata.sorted_tables}
                              - {"job_item"})
        assert first["company"]["rows"] == 1
        assert first["source_record"]["rows"] == 1     # the history row
        assert first["discovery_run"]["rows"] == 1     # the history run

        sql(url, "UPDATE source_record SET postcode = '30159' "
                 "WHERE source = 'overture'")
        write(url, [overture("ovt-2")], ours)
        assert now() == first                          # the discovery's own

        sql(url, "UPDATE source_record SET postcode = '30161' "
                 "WHERE source = 'maps'")
        changed = now()
        assert changed["source_record"] != first["source_record"]
        assert changed["company"] == first["company"]
    finally:
        engine.dispose()


def test_a_run_that_changed_other_data_fails_and_names_it(url, monkeypatch):
    company(url, "f-000000000001", "alt.de")

    def careless(session, item):
        session.connection().execute(sa.text(
            "UPDATE company SET domain = 'neu.de'"))
        return d.write(session.connection(), [overture(item.payload["id"])],
                       item.payload["run_id"])
    monkeypatch.setitem(jobs._handlers, KIND, careless)

    report = d.run_job(url, job("a"), make_backup=lambda: {}, kind=KIND)

    assert report["status"] == "failed" and not report["others_unchanged"]
    assert report["errors"] == [f"{d.CHANGED_OUTSIDE}: company"]
    assert sql(url, "SELECT status, errors FROM discovery_run") == [
        ("failed", [f"{d.CHANGED_OUTSIDE}: company"])]


def test_a_change_seen_before_the_run_is_finished_still_fails_it(url,
                                                                 monkeypatch):
    company(url, "f-000000000001", "alt.de")
    tries = []

    def handler(session, item):
        tries.append(item.item_key)
        if item.item_key == "a":
            session.connection().execute(sa.text(
                "UPDATE company SET domain = 'neu.de'"))
        elif tries.count("b") == 1:
            raise RuntimeError("the source did not answer")
        return d.write(session.connection(), [overture(item.payload["id"])],
                       item.payload["run_id"])
    monkeypatch.setitem(jobs._handlers, KIND, handler)
    problem = f"{d.CHANGED_OUTSIDE}: company"

    first = d.run_job(url, job("a", "b"), make_backup=lambda: {}, kind=KIND)

    assert first["status"] == "running" and not first["others_unchanged"]
    assert first["errors"] == [problem]
    assert sql(url, "SELECT status, errors FROM discovery_run") == [
        ("running", [problem])]

    sql(url, "UPDATE job_item SET not_before = now() WHERE status = 'pending'")
    second = d.run_job(url, job("a", "b"), make_backup=lambda: {}, kind=KIND)

    assert second["resumed"] and second["others_unchanged"]
    assert second["status"] == "failed" and second["errors"] == [problem]
    assert sql(url, "SELECT status, errors FROM discovery_run") == [
        ("failed", [problem])]


def test_a_run_that_left_everything_alone_says_so(url, steps):
    company(url, "f-000000000001", "alt.de")
    history_row(url)

    report = d.run_job(url, job("a"), make_backup=lambda: {}, kind=KIND)

    assert report["others_unchanged"] and report["errors"] == []
    assert report["others"]["company"]["rows"] == 1
    assert report["others"]["source_record"]["rows"] == 1
