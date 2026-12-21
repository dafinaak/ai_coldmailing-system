"""Phase 3, step 3: OpenStreetMap for all of Germany
(lead_engine/discovery_osm.py).

The extract is written here, small, as a real PBF file with osmium and the
header Geofabrik writes. The plan's proofs: objects with a name and a
profile's tag, closed ones out, Facebook no website, a run that can be read
again without changing anything.
"""
from datetime import datetime, timezone
import json

import osmium
from osmium.osm import mutable
import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import discovery
from lead_engine import discovery_osm as dosm
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

DEC = "2026-12-17T21:20:02Z"
NOV = "2026-11-17T21:20:02Z"
HANNOVER = (9.732, 52.3759)                       # lon, lat

IT = {"office": "it", "name": "Nordfalke IT",
      "website": "https://www.nordfalke-it.de/",
      "addr:street": "Beispielweg", "addr:housenumber": "2",
      "addr:postcode": "30159", "addr:city": "Hannover",
      "phone": "+49 511 1234567", "email": "info@nordfalke-it.de",
      "contact:email": "post@nordfalke-it.de"}
CONSULTING = {"office": "consulting", "name": "Leine Beratung",
              "website": "https://leine-beratung.de",
              "addr:postcode": "30161"}


def changed(base, changes):
    tags = {**base, **changes}
    return {key: value for key, value in tags.items() if value is not None}


def write_extract(path, nodes=(), ways=(), relations=(), moment=DEC):
    """nodes: [(id, tags)] at Hannover; ways and relations: [(id, tags)]."""
    header = osmium.io.Header()
    if moment:
        header.set(dosm.DATE_IN_HEADER, moment)
    writer = osmium.SimpleWriter(str(path), 4096, header)
    try:
        for number in (1, 2, 3):
            writer.add_node(mutable.Node(id=number, location=HANNOVER))
        for number, tags in nodes:
            writer.add_node(mutable.Node(id=number, location=HANNOVER,
                                         tags=tags))
        for number, tags in ways:
            writer.add_way(mutable.Way(id=number, nodes=[1, 2, 3, 1],
                                       tags=tags))
        for number, tags in relations:
            writer.add_relation(mutable.Relation(
                id=number, members=[("w", 10, "outer")], tags=tags))
    finally:
        writer.close()
    return path


def read(path):
    job = dosm.plan([path])
    (_, payload), = job.steps
    found, numbers = dosm.read_step(payload)
    return {c.source_id: c for c in found}, numbers


# ------------------------------------------------------------ the objects

def test_an_office_becomes_a_candidate_with_what_it_has(tmp_path):
    found, numbers = read(write_extract(tmp_path / "de.osm.pbf",
                                        nodes=[(101, IT)]))

    row = found["node/101"]
    assert (row.source, row.domain) == ("osm", "nordfalke-it.de")
    assert row.url == "https://www.nordfalke-it.de/"
    assert row.postcode == "30159" and row.crawl == DEC
    assert row.fetched_at == datetime(2026, 12, 17, 21, 20, 2,
                                      tzinfo=timezone.utc)
    raw = row.raw
    assert raw["name"] == "Nordfalke IT" and raw["profiles"] == {
        "it": "office=it"}
    assert (raw["lon"], raw["lat"]) == HANNOVER
    assert raw["tags"]["addr:city"] == "Hannover"
    assert raw["tags"]["phone"] == "+49 511 1234567"
    assert "email" not in raw["tags"] and "contact:email" not in raw["tags"]
    assert "@" not in json.dumps(raw)                 # no e-mail is kept
    assert numbers["types"] == {"node": 1} and numbers["kept"] == 1


def test_ways_and_relations_come_in_without_a_point(tmp_path):
    found, numbers = read(write_extract(
        tmp_path / "de.osm.pbf", ways=[(10, CONSULTING)],
        relations=[(20, changed(IT, {"type": "multipolygon"}))]))

    assert sorted(found) == ["relation/20", "way/10"]
    assert found["way/10"].raw["profiles"] == {
        "prozess": "office=consulting",
        "unternehmensberater": "office=consulting"}
    assert "lat" not in found["way/10"].raw
    assert numbers["types"] == {"relation": 1, "way": 1}
    assert numbers["profiles"] == {"it": 1, "prozess": 1,
                                   "unternehmensberater": 1}


def test_objects_without_a_profile_tag_are_not_read(tmp_path):
    found, numbers = read(write_extract(tmp_path / "de.osm.pbf", nodes=[
        (101, IT), (102, {"amenity": "cafe", "name": "Café"}),
        (103, {"shop": "computer", "name": "PC Laden"})]))
    assert list(found) == ["node/101"] and numbers["objects"] == 1


@pytest.mark.parametrize("changes, reason", [
    ({"name": None}, "no_name"),
    ({"name": "  "}, "no_name"),
    ({"disused:office": "it"}, "closed"),
    ({"was:name": "Nordfalke IT alt"}, "closed"),
    ({"addr:country": "NL"}, "other_country"),
])
def test_what_does_not_belong_is_dropped_with_its_reason(tmp_path, changes,
                                                         reason):
    found, numbers = read(write_extract(tmp_path / "de.osm.pbf", nodes=[
        (101, changed(IT, changes))]))
    assert found == {} and numbers["dropped"][reason] == 1


@pytest.mark.parametrize("changes, postcode", [
    ({"addr:country": "DE"}, "30159"),
    ({"addr:postcode": "D-30159"}, "30159"),
    ({"addr:postcode": "1012 LG"}, None),
    ({"addr:postcode": None}, None),
])
def test_the_postal_code_is_the_german_code_of_addr_postcode(tmp_path,
                                                            changes,
                                                            postcode):
    found, _ = read(write_extract(tmp_path / "de.osm.pbf", nodes=[
        (101, changed(IT, changes))]))
    assert found["node/101"].postcode == postcode


@pytest.mark.parametrize("changes, url, domain", [
    ({"website": "https://www.facebook.com/nordfalke",
      "contact:website": "https://nordfalke-it.de"},
     "https://nordfalke-it.de", "nordfalke-it.de"),
    ({"website": "https://www.facebook.com/x; https://nordfalke-it.de"},
     "https://nordfalke-it.de", "nordfalke-it.de"),
    ({"website": "https://www.facebook.com/nordfalke"}, None, None),
    ({"website": None}, None, None),
])
def test_a_platform_page_is_no_website(tmp_path, changes, url, domain):
    found, _ = read(write_extract(tmp_path / "de.osm.pbf", nodes=[
        (101, changed(IT, changes))]))
    row = found["node/101"]
    assert (row.url, row.domain) == (url, domain)


# ------------------------------------------------------------- the plan

def test_one_extract_is_one_run_one_step_per_file(tmp_path):
    path = write_extract(tmp_path / "de.osm.pbf", nodes=[(101, IT)])

    job = dosm.plan([path])

    assert (job.source, job.key) == ("osm", DEC)
    (name, payload), = job.steps
    assert name == "de.osm.pbf" and payload["extract"] == DEC
    assert payload["file"] == str(path.resolve())
    assert payload["profiles"] == {
        "it": [["office", "it"]], "prozess": [["office", "consulting"]],
        "unternehmensberater": [["office", "consulting"]]}
    assert job.params["bytes"] == path.stat().st_size


def test_a_file_without_its_date_is_refused(tmp_path):
    path = write_extract(tmp_path / "de.osm.pbf", nodes=[(101, IT)],
                         moment=None)
    with pytest.raises(dosm.OsmError, match="osmosis_replication_timestamp"):
        dosm.plan([path])


def test_files_of_two_moments_are_not_one_run(tmp_path):
    one = write_extract(tmp_path / "nord.osm.pbf", nodes=[(101, IT)])
    two = write_extract(tmp_path / "sued.osm.pbf", nodes=[(102, IT)],
                        moment=NOV)
    with pytest.raises(dosm.OsmError, match="different moments"):
        dosm.plan([one, two])


@pytest.mark.parametrize("make, why", [
    (lambda p: p.write_bytes(b"not an osm file"), "cannot be read"),
    (lambda p: None, "not on disk"),
])
def test_a_file_that_is_not_an_extract_is_a_clear_error(tmp_path, make, why):
    path = tmp_path / "de.osm.pbf"
    make(path)
    with pytest.raises(dosm.OsmError, match=why):
        dosm.plan([path])


def test_a_file_replaced_since_the_plan_is_refused(tmp_path):
    path = write_extract(tmp_path / "de.osm.pbf", nodes=[(101, IT)])
    job = dosm.plan([path])
    path.unlink()
    write_extract(path, nodes=[(101, IT)], moment=NOV)

    with pytest.raises(dosm.OsmError, match="not the extract of"):
        dosm.read_step(job.steps[0][1])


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
                "SELECT source_id, domain, postcode, crawl, raw "
                "FROM source_record ORDER BY source_id"))]
    finally:
        engine.dispose()


def test_a_run_writes_the_extract_and_a_second_changes_nothing(url,
                                                               tmp_path):
    path = write_extract(tmp_path / "de.osm.pbf", nodes=[(101, IT)],
                         ways=[(10, CONSULTING)])

    report = discovery.run_job(url, dosm.plan([path]), make_backup=dict)

    assert report["status"] == "done" and report["counts"]["inserted"] == 2
    before = rows(url)
    assert [row[0] for row in before] == ["node/101", "way/10"]
    again = discovery.run_job(url, dosm.plan([path]), make_backup=dict)
    assert again["already_done"] and rows(url) == before


def test_a_newer_extract_replaces_and_an_older_one_leaves(url, tmp_path):
    december = write_extract(tmp_path / "dec.osm.pbf", nodes=[
        (101, changed(IT, {"name": "Nordfalke IT GmbH"}))])
    november = write_extract(tmp_path / "nov.osm.pbf", nodes=[(101, IT)],
                             moment=NOV)

    discovery.run_job(url, dosm.plan([december]), make_backup=dict)
    older = discovery.run_job(url, dosm.plan([november]), make_backup=dict)

    assert older["counts"]["older_reading"] == 1
    (row,) = rows(url)
    assert row[3] == DEC and row[4]["name"] == "Nordfalke IT GmbH"


def test_a_dry_run_counts_and_writes_nothing(url, tmp_path):
    path = write_extract(tmp_path / "de.osm.pbf", nodes=[(101, IT)],
                         ways=[(10, CONSULTING)])
    report = discovery.dry_run(dosm.plan([path]), dosm.read_step)
    assert report["counts"]["candidates"] == 2 and rows(url) == []
