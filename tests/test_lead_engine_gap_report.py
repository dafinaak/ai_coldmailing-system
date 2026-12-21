"""Phase 3, step 5: the report of gaps (lead_engine/gap_report.py).

An invented zone (codes 30159 and 30161) with firms and candidates whose
numbers are counted by eye in the comments. The rules guarded: a firm is in
the zone only through a listed code of an old source; a free source finds it
only by its domain, and only with its newest finished reading; a new
candidate needs a listed code and the profile's tag or category.
"""
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import gap_report as gap
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

CODES = ["30159", "30161"]
NOV = "CC-MAIN-2026-47"
NEW, OLD = "2026-11-18.0", "2026-10-21.0"
OSM_MOMENT = "2026-12-17T21:20:02Z"


@pytest.fixture
def url(migrated_database):
    empty_the_tables(migrated_database)
    return migrated_database


class Seed:
    def __init__(self, connection):
        self.c = connection
        self.runs = {}

    def run(self, source, key, status="done"):
        self.runs[(source, key)] = self.c.scalar(sa.text(
            "INSERT INTO discovery_run (source, status, params, completed_at) "
            "VALUES (:source, :status, CAST(:params AS jsonb), "
            "CASE WHEN :status = 'running' THEN NULL ELSE now() END) "
            "RETURNING id"), {"source": source, "status": status,
                              "params": json.dumps({"key": key})})
        return self.runs[(source, key)]

    def firm(self, number, domain, profile_it=None, merged_into=None):
        uid = f"f-{number:012x}"
        self.c.execute(sa.text(
            "INSERT INTO company (firma_uid, kennung, domain, merged_into) "
            "VALUES (:uid, :uid, :domain, :merged)"),
            {"uid": uid, "domain": domain, "merged": merged_into})
        if profile_it:
            self.c.execute(sa.text(
                "INSERT INTO profile_result (firma_uid, profile, result, "
                "method) VALUES (:uid, 'it', :result, 'history')"),
                {"uid": uid, "result": profile_it})
        return uid

    def row(self, run, source, source_id, domain=None, postcode=None,
            uid=None, crawl=None, raw=None):
        self.c.execute(sa.text(
            "INSERT INTO source_record (source, source_id, firma_uid, domain, "
            "postcode, crawl, raw, discovery_run_id) VALUES (:source, :id, "
            ":uid, :domain, :postcode, :crawl, CAST(:raw AS jsonb), :run)"),
            {"source": source, "id": source_id, "uid": uid, "domain": domain,
             "postcode": postcode, "crawl": crawl,
             "raw": json.dumps(raw or {}), "run": run})


def seed(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        s = Seed(connection)
        old = s.run("history_import", "2026-12-16")
        ovt, ovt_old = s.run("overture", NEW), s.run("overture", OLD)
        osm, cc = s.run("osm", OSM_MOMENT), s.run("common_crawl", NOV)
        s.run("common_crawl", "CC-MAIN-2026-43", status="running")

        # The old chain's firms of the zone, judged "yes" for IT: 1, 2, 3,
        # 4 (no domain) and 7.
        alpha = s.firm(1, "alpha.de", "yes")
        s.row(old, "maps", "zona30|alpha.de", "alpha.de", "30159", alpha)
        s.row(old, "overture", "zona30|alpha.de", "alpha.de", "30159", alpha)
        beta = s.firm(2, "beta.de", "yes")
        s.row(old, "overpass", "zona30|beta.de", "beta.de", "D-30161", beta)
        gamma = s.firm(3, "gamma.de", "yes")
        s.row(old, "maps", "zona30|gamma.de", "gamma.de", "30159", gamma)
        nameless = s.firm(4, None, "yes")
        s.row(old, "maps", "zona30|ohne", None, "30159", nameless)
        delta = s.firm(5, "delta.de", "no")                 # not IT
        s.row(old, "maps", "zona30|delta.de", "delta.de", "30159", delta)
        epsilon = s.firm(6, "epsilon.de", "yes")            # another zone
        s.row(old, "maps", "zona40|epsilon.de", "epsilon.de", "42103", epsilon)
        zeta = s.firm(7, "zeta.de", "yes")
        s.row(old, "maps", "zona30|zeta.de", "zeta.de", "30161", zeta)
        eta = s.firm(8, "eta.de", "yes")                    # another zone
        s.row(old, "maps", "zona40|eta.de", "eta.de", "42103", eta)
        s.row(old, "history", eta, "eta.de", None, eta)
        theta = s.firm(9, "theta.de", "yes")                # merged away
        s.row(old, "maps", "zona30|theta.de", "theta.de", "30159", theta)
        connection.execute(sa.text(
            "UPDATE company SET merged_into = :alpha WHERE firma_uid = :theta"),
            {"alpha": alpha, "theta": theta})

        it = {"profiles": {"it": "primary:it_consultant"}}
        # Free sources: alpha by Common Crawl and Overture, beta by OSM,
        # zeta only by an older Overture release - not counted.
        s.row(cc, "common_crawl", "alpha.de", "alpha.de", crawl=NOV, raw={
            "impressum": {"url": "https://alpha.de/impressum"},
            "seen": {f"{NOV}/p.parquet": {"impressum": True}}})
        s.row(ovt, "overture", "ovt-a", "alpha.de", "30159", alpha, NEW, it)
        s.row(osm, "osm", "node/1", "beta.de", "30161", beta, OSM_MOMENT,
              {"profiles": {"it": "office=it"}})
        s.row(ovt_old, "overture", "ovt-z", "zeta.de", "30161", zeta, OLD, it)
        s.row(cc, "common_crawl", "gamma.de", "gamma.de", crawl=NOV, raw={
            "impressum": None, "seen": {f"{NOV}/p.parquet": {
                "impressum": False}}})
        # Candidates in the zone: one new domain, one OSM office without a
        # website, one firm known in another zone; and three that do not
        # count: another profile, another zone, an older release.
        s.row(ovt, "overture", "ovt-new", "neu.de", "30159", None, NEW, it)
        s.row(osm, "osm", "node/2", None, "30161", None, OSM_MOMENT,
              {"profiles": {"it": "office=it"}})
        s.row(ovt, "overture", "ovt-eta", "eta.de", "30159", eta, NEW, it)
        s.row(ovt, "overture", "ovt-cons", "berater.de", "30159", None, NEW,
              {"profiles": {"prozess": "primary:business_consulting"}})
        s.row(ovt, "overture", "ovt-far", "weit.de", "42103", None, NEW, it)
        s.row(ovt_old, "overture", "ovt-old", "alt.de", "30159", None, OLD, it)
    engine.dispose()


def test_the_numbers_of_an_invented_zone(url):
    seed(url)

    report = gap.report(url, [("30", "it", CODES)])

    (zone,) = report["zones"]
    assert zone["zone"] == "30" and zone["postcodes"] == 2
    assert zone["old_firms"] == {
        "firms": 5,                 # 1, 2, 3, 4, 7; 9 is part of 1
        "without_domain": 1,        # 4
        "with_domain": 4,           # alpha, beta, gamma, zeta
        "found": 3,                 # alpha, beta, gamma - not zeta
        "found_percent": 75.0,
        "found_by_source": {"common_crawl": 2,   # alpha, gamma
                            "osm": 1,            # beta
                            "overture": 1},      # alpha
        "maps": {"with_domain": 3,               # alpha, gamma, zeta
                 "found": 2, "found_percent": 66.7},
        "with_impressum": 1, "with_impressum_percent": 25.0,   # alpha
        "with_impressum_by_crawl": {NOV: 1},
    }
    assert zone["new_candidates"] == {
        "domains": 1,               # neu.de
        "domains_by_source": {"osm": 0, "overture": 1},
        "without_website": {"osm": 1, "overture": 0},
        "firms_known_elsewhere": 1,  # eta
        "old_firms_among_them": 2,   # alpha, beta
    }


def test_the_report_says_which_readings_it_counts(url):
    seed(url)
    readings = gap.report(url, [("30", "it", CODES)])["readings"]
    assert readings["overture"] == {"done": [OLD, NEW], "not_done": [],
                                    "counted": NEW}
    assert readings["osm"]["counted"] == OSM_MOMENT
    assert readings["common_crawl"] == {
        "done": [NOV], "not_done": ["CC-MAIN-2026-43 (running)"]}


def test_a_merged_firm_counts_as_part_of_the_one_it_was_merged_into(url):
    seed(url)
    merged = gap.report(url, [("30", "it", CODES)])["zones"][0]["old_firms"]
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:            # the merge taken back
        connection.execute(sa.text(
            "UPDATE company SET merged_into = NULL "
            "WHERE firma_uid = 'f-000000000009'"))
    engine.dispose()
    apart = gap.report(url, [("30", "it", CODES)])["zones"][0]["old_firms"]
    assert (merged["firms"], apart["firms"]) == (5, 6)
    assert (merged["with_domain"], apart["with_domain"]) == (4, 5)


def test_another_profile_sees_its_own_candidates_only(url):
    seed(url)
    (zone,) = gap.report(url, [("30", "prozess", CODES)])["zones"]
    assert zone["old_firms"]["firms"] == 0            # nobody judged
    assert zone["new_candidates"]["domains"] == 1      # berater.de


def test_a_zone_without_codes_is_refused(url):
    with pytest.raises(gap.GapReportRefused, match="no postal codes"):
        gap.report(url, [("30", "it", [])])


def test_the_report_writes_nothing(url):
    seed(url)
    engine = sa.create_engine(url, poolclass=NullPool)

    def counts():
        with engine.begin() as connection:
            return [connection.scalar(sa.text(f"SELECT count(*) FROM {t}"))
                    for t in ("company", "source_record", "discovery_run",
                              "profile_result")]
    before = counts()
    gap.report(url, [("30", "it", CODES)])
    assert counts() == before
    engine.dispose()
