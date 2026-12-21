"""The candidates that become firms (phase 5, step 4, 21.12.2026).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V1 and V2. Every firm,
place and address here is invented.

What the tests guard (the proofs of step 4):

- a second run changes nothing;
- a domain that has a firm gets no new firm, and its rows are linked;
- no firma_uid there is changes, and a link there is is never moved;
- the uid is the one stamm.db gives the same domain;
- the address comes from the place, else from the Impressum.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (companies, discovery, impressum_rules,
                         impressum_store, pages)
from pipeline import stamm_db
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
DOMAIN = "beispiel-systemhaus.de"
OLD = "f-00000000000a"


def impressum(firm="Beispiel Systemhaus GmbH", *lines, street="Lindenstraße 5",
              place="30159 Hannover"):
    body = "".join(f"<p>{line}</p>" for line in lines)
    return (f"<html><body><h1>Impressum</h1><p>{firm}<br>{street}<br>"
            f"{place}</p><p>Geschäftsführer: Jörg Weiß</p>"
            f"<p>Telefon: 0511 123456</p>{body}"
            f"<p>Amtsgericht Hannover HRB 123456</p></body></html>")


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    yield engine
    engine.dispose()


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def firm(engine, uid, domain, kennung=None, **fields):
    names = ", ".join(["firma_uid", "kennung", "domain", *fields])
    marks = ", ".join([":uid", ":kennung", ":domain",
                       *(f":{name}" for name in fields)])
    sql(engine, f"INSERT INTO company ({names}) VALUES ({marks})", uid=uid,
        kennung=kennung or domain or uid, domain=domain, **fields)


def osm(engine, domain, number=1, postcode="30159", street="Lindenstraße",
        city="Hannover", name="Beispiel Systemhaus"):
    tags = {"office": "it", "name": name, "addr:street": street,
            "addr:housenumber": "5", "addr:city": city,
            "phone": "+49 511 123456"}
    raw = {"name": name, "type": "node", "id": number, "tags": tags,
           "profiles": {"it": "office=it"}, "lat": 52.37, "lon": 9.73}
    sql(engine, "INSERT INTO source_record (source, source_id, domain, url, "
                "postcode, raw) VALUES ('osm', :id, :domain, :url, "
                ":postcode, CAST(:raw AS jsonb))", id=f"node/{number}",
        domain=domain, url=f"https://www.{domain}/", postcode=postcode,
        raw=json.dumps(raw))


def overture(engine, domain, number=1, postcode=None):
    raw = {"name": "Beispiel Beratung", "profiles": {"prozess": "category"},
           "address": {"freeform": "Marktplatz 1", "locality": "Hildesheim",
                       "postcode": postcode},
           "phones": ["+49 5121 1234"], "lat": 52.15, "lon": 9.95}
    sql(engine, "INSERT INTO source_record (source, source_id, domain, url, "
                "postcode, raw) VALUES ('overture', :id, :domain, :url, "
                ":postcode, CAST(:raw AS jsonb))", id=f"place-{number}",
        domain=domain, url=f"https://{domain}/", postcode=postcode,
        raw=json.dumps(raw))


def read(engine, domain, html):
    """Phase 4's work: the page kept and read by the rules."""
    page = pages.Page(domain=domain, url=f"https://{domain}/impressum",
                      kind="impressum", origin="live", html=html,
                      fetched_at=NOV)
    with engine.begin() as connection:
        run = discovery.start_run(connection, impressum_store.SOURCE,
                                  f"test-{domain}", {})
        page_id, _ = pages.store(connection, page)
        impressum_store.write(connection, page_id, page,
                              impressum_rules.read(html, domain=domain), run)


def create(engine, codes=None, again=False):
    with engine.begin() as connection:
        job = companies.plan(connection, codes)
    companies.reset()
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, kind=companies.KIND,
        again=again, sources=(companies.SOURCE,), guard=companies.guard)
    assert report["others_unchanged"], report
    return report


def firms(engine):
    return {row.domain: row for row in sql(
        engine, "SELECT *, ST_Y(location::geometry) AS lat, "
                "ST_X(location::geometry) AS lon FROM company")}


def links(engine):
    return {(row.source, row.source_id): row.firma_uid for row in sql(
        engine, "SELECT source, source_id, firma_uid FROM source_record")}


# --------------------------------------------------------------- identity

def test_the_uid_is_the_one_stamm_db_gives_the_domain():
    for domain in (DOMAIN, "müller-it.de", "a.de"):
        assert companies.uid_of(domain) == stamm_db._abgeleitet(domain)


# ------------------------------------------------------------- who is one

def test_a_place_with_a_sure_impressum_becomes_a_firm(engine):
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    report = create(engine)
    assert report["status"] == "done"
    assert report["counts"]["create"] == 1
    found = firms(engine)[DOMAIN]
    assert (found.firma_uid, found.kennung) == (companies.uid_of(DOMAIN),
                                                DOMAIN)
    assert (found.legal_name, found.legal_form) == (
        "Beispiel Systemhaus GmbH", "GmbH")
    assert (found.register_court, found.register_number) == (
        "Amtsgericht Hannover", "HRB 123456")
    assert found.trading_name == "Beispiel Systemhaus"
    assert (found.street, found.postcode, found.city) == (
        "Lindenstraße 5", "30159", "Hannover")
    assert (round(found.lat, 2), round(found.lon, 2)) == (52.37, 9.73)
    assert found.phone == "+49 511 123456"
    assert found.website == f"https://www.{DOMAIN}/"
    assert found.merged_into is None
    assert set(links(engine).values()) == {found.firma_uid}


def test_the_address_comes_from_the_impressum_when_no_place_has_one(engine):
    overture(engine, DOMAIN, postcode=None)
    read(engine, DOMAIN, impressum())
    create(engine)
    found = firms(engine)[DOMAIN]
    assert (found.street, found.postcode, found.city) == (
        "Lindenstraße 5", "30159", "Hannover")
    assert found.lat is None
    assert found.phone == "0511 123456"    # the place without an address
    assert found.trading_name == "Beispiel Beratung"


def test_the_place_with_the_impressums_postcode_is_taken_first(engine):
    osm(engine, DOMAIN, 1, postcode="31134", street="Domhof",
        city="Hildesheim")
    osm(engine, DOMAIN, 2, postcode="30159")
    read(engine, DOMAIN, impressum())
    create(engine)
    assert firms(engine)[DOMAIN].postcode == "30159"


@pytest.mark.parametrize("html, reason", [
    (None, "no Impressum read"),
    (impressum("Beispiel Systemhaus GmbH",
               "Andere Beispiel Consulting GmbH<br>Geschäftsführer: Peter "
               "Anders"), "unsure: " + impressum_rules.SEVERAL_FIRMS),
    ("<html><body><p>Willkommen</p></body></html>", "unsure: "),
    (impressum("Stadtverwaltung Beispielstadt"), "no legal name"),
    (impressum("Beispiel Sportverein e.V."), "an association, not a firm"),
    (impressum(place="Hannover"), "no German postcode"),
])
def test_a_reading_not_sure_of_one_firm_makes_no_firm(engine, html, reason):
    osm(engine, DOMAIN)
    if html is not None:
        read(engine, DOMAIN, html)
    report = create(engine)
    assert firms(engine) == {}
    assert report["counts"]["leave"] == 1
    assert [key for key in report["counts"]
            if key.startswith(f"leave: {reason}")], report["counts"]
    assert set(links(engine).values()) == {None}


def test_a_firm_with_another_head_is_still_a_firm(engine):
    """Only the firm must be sure: a page without a head makes a firm."""
    osm(engine, DOMAIN)
    html = impressum().replace("<p>Geschäftsführer: Jörg Weiß</p>", "")
    read(engine, DOMAIN, html)
    create(engine)
    assert DOMAIN in firms(engine)


# ------------------------------------------------------- what is already

def test_a_second_run_changes_nothing(engine):
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    create(engine)
    before = (firms(engine), links(engine))
    report = create(engine, again=True)
    assert report["status"] == "done"
    assert report["counts"].get("create", 0) == 0
    assert report["counts"].get("linked", 0) == 0
    assert (firms(engine), links(engine)) == before


def test_a_domain_a_firm_has_gets_no_new_firm_and_its_rows_are_linked(engine):
    firm(engine, OLD, DOMAIN, kennung="beispiel systemhaus")
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    report = create(engine)
    assert list(firms(engine)) == [DOMAIN]
    assert firms(engine)[DOMAIN].firma_uid == OLD
    assert report["counts"]["link"] == 1
    assert links(engine)[("osm", "node/1")] == OLD


def test_a_merged_firm_keeps_its_domain_and_its_rows(engine):
    firm(engine, "f-00000000000b", "beispiel-neu.de")
    firm(engine, OLD, DOMAIN, merged_into="f-00000000000b")
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    create(engine)
    assert len(firms(engine)) == 2
    assert links(engine)[("osm", "node/1")] == OLD


def test_a_link_that_is_there_is_never_moved(engine):
    firm(engine, OLD, DOMAIN)
    firm(engine, "f-00000000000b", "andere.de")
    osm(engine, DOMAIN)
    sql(engine, "UPDATE source_record SET firma_uid = 'f-00000000000b'")
    create(engine)
    assert links(engine)[("osm", "node/1")] == "f-00000000000b"


def test_a_kennung_or_uid_another_firm_has_makes_nothing(engine):
    """A firm of the old chain whose kennung is the domain, without the
    domain: a person looks at it, nothing is made."""
    firm(engine, companies.uid_of(DOMAIN), None, kennung=DOMAIN)
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    report = create(engine)
    assert report["counts"]["leave: another firm has this kennung or id"] == 1
    assert sql(engine, "SELECT count(*) FROM company")[0][0] == 1


def test_no_uid_there_is_changes(engine):
    firm(engine, OLD, "alt.de", legal_name="Alt GmbH", postcode="30159")
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    before = sql(engine, "SELECT * FROM company")
    create(engine)
    after = {row.firma_uid: row for row in sql(engine,
                                               "SELECT * FROM company")}
    assert [after[row.firma_uid] for row in before] == before


def test_a_zone_reads_only_its_places(engine):
    osm(engine, DOMAIN, postcode="30159")
    osm(engine, "anderswo.de", 2, postcode="80331")
    read(engine, DOMAIN, impressum())
    read(engine, "anderswo.de",
         impressum("Anderswo IT GmbH", place="80331 München"))
    report = create(engine, codes={"30159"})
    assert report["counts"]["domains"] == 1
    assert list(firms(engine)) == [DOMAIN]
    with engine.begin() as connection:            # no codes: no place,
        assert companies.candidates(connection, set()) == []   # not all
        assert len(companies.candidates(connection, None)) == 2


# ---------------------------------------------------------------- guard

def test_the_guard_sees_an_old_firm_change_and_not_the_runs_own(engine):
    firm(engine, OLD, "alt.de")
    osm(engine, DOMAIN)
    read(engine, DOMAIN, impressum())
    companies.reset()
    with engine.begin() as connection:
        before = companies.guard(connection)
    with engine.begin() as connection:
        job = companies.plan(connection)
    for _, payload in job.steps:
        with sa.orm.Session(engine) as session:
            item = type("Item", (), {"payload": payload})
            companies.create_step(session, item)
            session.commit()
    with engine.begin() as connection:
        assert companies.guard(connection) == before
    sql(engine, "UPDATE company SET trading_name = 'Anders' "
                "WHERE firma_uid = :uid", uid=OLD)
    with engine.begin() as connection:
        changed = companies.guard(connection)
    assert [name for name in changed if changed[name] != before[name]] == [
        "company"]
