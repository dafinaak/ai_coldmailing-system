"""Phase 3, step 4: Overture places for all of Germany
(lead_engine/discovery_overture.py).

Without internet: small Parquet files with the column types of the real
release and a fake STAC catalog, both from tests/test_overture.py. The rules
of 10.12.2026 are guarded there; here what is new: Germany in tiles, no
postal-code list, every place a row of its own, runs that can be cut off.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from lead_engine import discovery, jobs
from lead_engine import discovery_overture as do
from pipeline.sources import overture
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_overture import (AMERICAS, NEW, OLD, fake_stac, place,
                                 write_places)

AREA = (9, 52, 11, 54)                  # four tiles: Hannover and Hamburg
WEST_HALF = (9.0, 52.0, 9.9, 53.9)      # a file over the two western tiles
WHOLE = (9.0, 52.0, 10.5, 53.9)         # a file over all four


def catalog(tmp_path, places, release=NEW, bbox=WEST_HALF):
    folder = tmp_path / release
    folder.mkdir(exist_ok=True)
    near = write_places(folder / "part-00011.parquet", places)
    far = str(folder / "part-00000-never-opened.parquet")
    return fake_stac([("00000", AMERICAS, far), ("00011", bbox, near)],
                     releases=(release,), latest=release)


def plan(tmp_path, places, release=NEW, bbox=WEST_HALF, **kwargs):
    return do.plan(get_json=catalog(tmp_path, places, release, bbox),
                   allowed_prefixes=(str(tmp_path),), area=AREA, **kwargs)


def read_all(job):
    found, numbers = [], []
    for _key, payload in job.steps:
        candidates, counted = do.read_step(payload)
        found += candidates
        numbers.append(counted)
    return found, discovery.add_up(numbers)


def consulting(**changes):
    return place(**{"id": "ovt-berater", "name": "Leine Beratung",
                    "websites": ["https://leine-beratung.de"],
                    "taxonomy": {"primary": "business_consulting",
                                 "hierarchy": ["services_and_business",
                                               "business_consulting"],
                                 "alternates": None}, **changes})


PHONE_SHOP = {"primary": "mobile_phone_repair",
              "hierarchy": ["services_and_business", "professional_service",
                            "it_service_and_computer_repair",
                            "mobile_phone_repair"],
              "alternates": None}


# ------------------------------------------------------------- tiles

def test_germany_is_cut_into_tiles_of_one_degree():
    grid = do.tiles()
    assert len(grid) == 11 * 9
    assert all(east - west == 1 and north - south == 1
               for west, south, east, north in grid)
    for lon, lat in do.GERMAN_POINTS.values():
        assert sum(1 for w, s, e, n in grid
                   if w <= lon < e and s <= lat < n) == 1


def test_an_area_without_whole_degrees_is_refused():
    with pytest.raises(ValueError, match="whole degrees"):
        do.tiles((9.5, 52, 11, 54))


def test_a_place_on_the_border_of_two_tiles_is_read_by_one_of_them(tmp_path):
    job = plan(tmp_path, [place(id="ovt-east", lon=10.0, lat=52.5),
                          place(id="ovt-north", lon=9.5, lat=53.0)],
               bbox=WHOLE)
    by_tile = {key: [c.source_id for c in do.read_step(payload)[0]]
               for key, payload in job.steps}
    assert by_tile == {"lon9-lat52": [], "lon9-lat53": ["ovt-north"],
                       "lon10-lat52": ["ovt-east"], "lon10-lat53": []}


def test_only_the_tiles_a_file_covers_become_steps(tmp_path):
    job = plan(tmp_path, [place()])
    assert (job.source, job.key) == ("overture", NEW)
    assert [key for key, _ in job.steps] == ["lon9-lat52", "lon9-lat53"]
    assert job.params["release"] == NEW and job.params["tiles"] == 2
    assert job.params["tiles_without_file"] == ["lon10-lat52", "lon10-lat53"]
    assert all(payload["release"] == NEW and payload["files"]
               and "never-opened" not in " ".join(payload["files"])
               for _, payload in job.steps)


def test_a_catalog_that_leaves_out_a_german_city_is_refused(tmp_path):
    with pytest.raises(overture.OvertureError, match="Hamburg, Hannover"):
        plan(tmp_path, [place()], bbox=(10.2, 52.0, 10.9, 53.9))


def test_a_file_from_a_foreign_host_is_refused_before_any_reading(tmp_path):
    get_json = fake_stac([("00011", WEST_HALF, "https://example.org/x.parquet")],
                         releases=(NEW,), latest=NEW)
    with pytest.raises(overture.OvertureError, match="Overture's own"):
        do.plan(get_json=get_json, allowed_prefixes=(str(tmp_path),),
                area=AREA)


def test_a_pinned_release_that_is_gone_is_a_clear_error(tmp_path):
    get_json = catalog(tmp_path, [place()])
    with pytest.raises(overture.OvertureError, match="not online any more"):
        do.plan("2025-01-22.0", get_json=get_json,
                allowed_prefixes=(str(tmp_path),), area=AREA)


def test_an_unknown_profile_is_refused():
    with pytest.raises(discovery.DiscoveryRefused, match="unknown profile"):
        do.profile_rules(["it", "bäcker"])


# ------------------------------------------------------- the places

def test_a_place_becomes_a_candidate_of_the_profiles_it_matches(tmp_path):
    shop_that_consults = place(
        id="ovt-shop-berater", name="Handy und Beratung",
        websites=["https://handy-beratung.de"],
        taxonomy={**PHONE_SHOP, "alternates": ["business_consulting"]})
    found, numbers = read_all(plan(tmp_path, [
        place(), consulting(), shop_that_consults,
        place(id="ovt-shop", name="Handy Doktor", taxonomy=PHONE_SHOP)]))

    by_id = {c.source_id: c for c in found}
    assert sorted(by_id) == ["ovt-0001", "ovt-berater", "ovt-shop-berater"]
    assert by_id["ovt-0001"].raw["profiles"] == {"it": "primary:it_consultant"}
    assert by_id["ovt-berater"].raw["profiles"] == {
        "prozess": "primary:business_consulting",
        "unternehmensberater": "primary:business_consulting"}
    assert set(by_id["ovt-shop-berater"].raw["profiles"]) == {
        "prozess", "unternehmensberater"}            # never IT
    assert numbers["dropped"]["excluded_category"] == 1
    assert numbers["profiles"] == {"it": 1, "prozess": 2,
                                   "unternehmensberater": 2}


def test_the_row_of_a_place(tmp_path):
    (found,), _ = read_all(plan(tmp_path, [place()]))

    assert (found.source, found.source_id) == ("overture", "ovt-0001")
    assert (found.domain, found.url) == ("nordfalke-it.de",
                                         "https://www.nordfalke-it.de/")
    assert found.postcode == "30159" and found.crawl == NEW
    assert found.fetched_at == datetime(2026, 11, 18, tzinfo=timezone.utc)
    raw = found.raw
    assert raw["name"] == "Nordfalke IT GmbH" and raw["release"] == NEW
    assert raw["address"] == {"freeform": "Beispielweg 2",
                              "locality": "Hannover", "postcode": "30159",
                              "region": "NI", "country": "DE"}
    assert raw["phones"] == ["+495111234567"]
    assert raw["providers"] == ["meta"]
    assert raw["licenses"] == ["CDLA-Permissive-2.0"]
    assert (raw["lat"], raw["lon"]) == (52.3759, 9.732)
    assert "info@" not in json.dumps(raw)       # e-mails are never read


@pytest.mark.parametrize("changes, reason", [
    ({"name": None}, "no_name"),
    ({"operating_status": "permanently_closed"}, "permanently_closed"),
    ({"operating_status": "temporarily_closed"}, "temporarily_closed"),
    ({"addresses": [{"freeform": "Damrak 1", "locality": "Amsterdam",
                     "postcode": "1012 LG", "region": None,
                     "country": "NL"}]}, "other_country"),
    ({"addresses": [{"freeform": "Damrak 1", "locality": "Amsterdam",
                     "postcode": "10159", "region": None,
                     "country": "NL"},
                    {"freeform": None, "locality": None, "postcode": "30159",
                     "region": None, "country": None}]}, "other_country"),
    ({"addresses": [{"freeform": "Beispielweg 2", "locality": "Hannover",
                     "postcode": None, "region": None, "country": None}]},
     "country_unknown"),
    ({"addresses": []}, "country_unknown"),
    ({"addresses": None}, "country_unknown"),
])
def test_what_does_not_belong_is_dropped_with_its_reason(tmp_path, changes,
                                                         reason):
    found, numbers = read_all(plan(tmp_path, [place(**changes)]))
    assert found == []
    assert numbers["dropped"][reason] == 1 and numbers["rows_read"] == 1


def test_a_place_without_country_comes_in_with_a_german_code(tmp_path):
    (found,), _ = read_all(plan(tmp_path, [place(addresses=[
        {"freeform": "Beispielweg 2", "locality": "Hannover",
         "postcode": "D-30159", "region": None, "country": None}])]))
    assert found.postcode == "30159"


def test_a_german_place_without_a_readable_code_is_kept_without_one(tmp_path):
    (found,), numbers = read_all(plan(tmp_path, [place(addresses=[
        {"freeform": "Beispielweg 2", "locality": "Hannover",
         "postcode": "301", "region": None, "country": "DE"}])]))
    assert found.postcode is None and numbers["with_postcode"] == 0


@pytest.mark.parametrize("websites, domain, url", [
    (["https://www.facebook.com/nordfalke", "https://nordfalke-it.de"],
     "nordfalke-it.de", "https://nordfalke-it.de"),
    (["https://www.facebook.com/nordfalke"], None, None),
    (None, None, None),
])
def test_a_platform_page_is_no_website(tmp_path, websites, domain, url):
    (found,), _ = read_all(plan(tmp_path, [place(websites=websites)]))
    assert (found.domain, found.url) == (domain, url)
    assert found.raw["websites"] == [w for w in websites or []]


def test_two_places_of_one_domain_stay_two_rows(tmp_path):
    found, _ = read_all(plan(tmp_path, [place(), place(id="ovt-0002")]))
    assert [(c.source_id, c.domain) for c in found] == [
        ("ovt-0001", "nordfalke-it.de"), ("ovt-0002", "nordfalke-it.de")]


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
                "SELECT source_id, domain, url, postcode, crawl, fetched_at, "
                "raw FROM source_record ORDER BY source_id"))]
    finally:
        engine.dispose()


def runs(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            return [tuple(row) for row in connection.execute(sa.text(
                "SELECT source, params->>'key', status FROM discovery_run "
                "ORDER BY id"))]
    finally:
        engine.dispose()


PLACES = [place(), consulting(), place(id="ovt-hamburg", lat=53.55,
                                       lon=9.99, name="Elbe IT")]


def test_a_run_writes_every_tile_and_a_second_run_changes_nothing(url,
                                                                  tmp_path):
    job = plan(tmp_path, PLACES)
    report = discovery.run_job(url, job, make_backup=lambda: {"test": 1})

    assert report["status"] == "done"
    assert report["counts"]["inserted"] == 3
    assert report["counts"]["rows_read"] == 3
    before = rows(url)
    assert [row[0] for row in before] == ["ovt-0001", "ovt-berater",
                                          "ovt-hamburg"]

    again = discovery.run_job(url, job, make_backup=lambda: {"test": 2})

    assert again["already_done"] and rows(url) == before
    assert runs(url) == [("overture", NEW, "done")]


def test_a_run_cut_off_in_the_middle_ends_as_one_that_was_not(url, tmp_path):
    job = plan(tmp_path, PLACES)
    discovery.run_job(url, job, make_backup=dict)
    whole = rows(url)
    empty_the_tables(url)

    first = discovery.run_job(url, job, make_backup=dict, seconds=0)
    engine = sa.create_engine(url, poolclass=NullPool)
    with Session(engine) as session:        # one tile, then the worker stops
        assert jobs.work_one(session, discovery.kind_of("overture"),
                             f"run-{first['run_id']}") == "done"
    engine.dispose()
    assert len(rows(url)) in (1, 2) and runs(url)[0][2] == "running"

    second = discovery.run_job(url, job, make_backup=dict)

    assert second["resumed"] and second["status"] == "done"
    assert rows(url) == whole


def test_a_newer_release_replaces_and_an_older_one_leaves_the_rows(url,
                                                                   tmp_path):
    new = plan(tmp_path, [place(name="Nordfalke IT GmbH")], release=NEW)
    old = plan(tmp_path, [place(name="Nordfalke alt")], release=OLD)

    discovery.run_job(url, new, make_backup=dict)
    report = discovery.run_job(url, old, make_backup=dict)

    assert report["counts"]["older_reading"] == 1
    (row,) = rows(url)
    assert row[4] == NEW and row[6]["name"] == "Nordfalke IT GmbH"

    empty_the_tables(url)
    discovery.run_job(url, old, make_backup=dict)
    discovery.run_job(url, new, make_backup=dict)
    (row,) = rows(url)
    assert row[4] == NEW and row[6]["name"] == "Nordfalke IT GmbH"


def test_a_dry_run_counts_and_writes_nothing(url, tmp_path):
    report = discovery.dry_run(plan(tmp_path, PLACES), do.read_step)
    assert report["dry_run"] and report["counts"]["candidates"] == 3
    assert report["counts"]["kept"] == 3 and report["steps"] == 2
    assert rows(url) == [] and runs(url) == []
