"""What an Impressum says, into the database (phase 4, step 7, 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V2, V7, V8 and the rule
of left_flag. Every firm, person and address here is invented.

What the tests guard (the proofs of step 7):

- reading the same page again changes nothing;
- an older Impressum does not touch the newer one;
- nobody is deleted; a person of the old chain is only seen again;
- no Prokurist goes in;
- an unsure reading writes no person;
- what a read run must leave alone stays as it is (guard).
"""
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import discovery, impressum_rules, impressum_store, pages
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

UTC = timezone.utc
AUG = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)
NOV = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
DEC = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
UID = "f-00000000000a"
DOMAIN = "beispiel-systemhaus.de"


def impressum(*lines, firm="Beispiel Systemhaus GmbH"):
    body = "".join(f"<p>{line}</p>" for line in lines)
    return (f"<html><body><h1>Impressum</h1><p>{firm}<br>Lindenstraße 5<br>"
            f"30159 Hannover</p>{body}</body></html>")


PAGE = impressum("Geschäftsführer: Jörg Weiß, Anna Beispiel",
                 "Prokurist: Hans Beispiel",
                 "Telefon: 0511 123456",
                 "E-Mail: info@beispiel-systemhaus.de",
                 "E-Mail: joerg.weiss@beispiel-systemhaus.de",
                 "E-Mail: helfer.x@beispiel-systemhaus.de",
                 "Amtsgericht Hannover HRB 123456")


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


def company(engine, uid=UID, domain=DOMAIN, **fields):
    names = ", ".join(["firma_uid", "kennung", "domain", *fields])
    marks = ", ".join([":uid", ":uid", ":domain", *(f":{n}" for n in fields)])
    sql(engine, f"INSERT INTO company ({names}) VALUES ({marks})",
        uid=uid, domain=domain, **fields)


def a_run(engine, source=impressum_store.SOURCE):
    with engine.begin() as connection:
        return discovery.start_run(connection, source, "test", {})


def store_page(engine, html, when, domain=DOMAIN):
    page = pages.Page(domain=domain, url=f"https://{domain}/impressum",
                      kind="impressum", origin="live", html=html,
                      fetched_at=when)
    with engine.begin() as connection:
        page_id, _ = pages.store(connection, page)
    return page_id, page


def read_into(engine, page_id, page, run_id):
    with engine.begin() as connection:
        reading = impressum_rules.read(page.html, domain=page.domain)
        return impressum_store.write(connection, page_id, page, reading,
                                     run_id)


def write(engine, html, when, run_id, domain=DOMAIN):
    return read_into(engine, *store_page(engine, html, when, domain), run_id)


def persons(engine, uid=UID):
    return {row.name_key: row for row in sql(
        engine, "SELECT * FROM person WHERE firma_uid = :uid", uid=uid)}


def mails(engine):
    return {row.address: (row.kind, row.person_id is not None, row.origin,
                          row.status)
            for row in sql(engine, "SELECT * FROM email")}


# ------------------------------------------------------------ one reading

def test_a_reading_of_a_firm_goes_into_its_tables(engine):
    company(engine)
    numbers = write(engine, PAGE, NOV, a_run(engine))
    assert numbers["records_inserted"] == 1 and numbers["linked"] == 1
    record = sql(engine, "SELECT * FROM source_record")[0]
    assert (record.source, record.firma_uid, record.postcode) == (
        "impressum", UID, "30159")
    assert record.raw["method"] == "rules"
    assert record.raw["reading"]["rules_version"] == (
        impressum_rules.RULES_VERSION)
    found = persons(engine)
    assert set(found) == {"jörg weiss", "anna beispiel"}
    joerg = found["jörg weiss"]
    assert (joerg.role, joerg.role_group, joerg.found_on, joerg.left_flag,
            joerg.source_record_id) == ("Geschäftsführer",
                                        "managing_director", "impressum",
                                        False, record.id)
    assert joerg.first_seen == joerg.last_seen == NOV
    assert mails(engine) == {
        "info@beispiel-systemhaus.de": ("generic", False, "published",
                                        "unchecked"),
        "joerg.weiss@beispiel-systemhaus.de": ("personal", True, "published",
                                               "unchecked")}
    assert numbers["emails_unassigned"] == 1
    firm = sql(engine, "SELECT * FROM company")[0]
    assert (firm.legal_name, firm.legal_form, firm.register_court,
            firm.register_number) == ("Beispiel Systemhaus GmbH", "GmbH",
                                      "Amtsgericht Hannover", "HRB 123456")
    assert (firm.street, firm.postcode, firm.city, firm.phone) == (
        "Lindenstraße 5", "30159", "Hannover", "0511 123456")


def test_no_prokurist_goes_in(engine):
    company(engine)
    write(engine, PAGE, NOV, a_run(engine))
    assert "hans beispiel" not in persons(engine)
    record = sql(engine, "SELECT raw FROM source_record")[0].raw
    assert {"name": "Hans Beispiel", "role": "Prokurist",
            "reason": "prokurist"} in [
        {key: item[key] for key in ("name", "role", "reason")}
        for item in record["reading"]["left_out"]]


def test_a_domain_without_a_firm_gets_only_its_row(engine):
    numbers = write(engine, PAGE, NOV, a_run(engine))
    assert numbers["not_linked"] == 1
    assert sql(engine, "SELECT firma_uid FROM source_record")[0][0] is None
    assert sql(engine, "SELECT count(*) FROM person")[0][0] == 0
    assert sql(engine, "SELECT count(*) FROM email")[0][0] == 0


def test_the_same_page_read_again_changes_nothing(engine):
    company(engine)
    run = a_run(engine)
    write(engine, PAGE, NOV, run)
    with engine.begin() as connection:
        before = impressum_store.guard(connection)
        tables = {name: sql(engine, f"SELECT * FROM {name} ORDER BY 1")
                  for name in ("source_record", "person", "email", "company")}
    numbers = write(engine, PAGE, NOV, a_run(engine))
    assert numbers["records_unchanged"] == 1
    assert numbers["emails_known"] == 2
    for key in ("persons_added", "persons_followed", "records_inserted",
                "records_updated", "persons_flagged_left"):
        assert numbers[key] == 0, key
    with engine.begin() as connection:
        assert impressum_store.guard(connection) == before
    assert tables == {name: sql(engine, f"SELECT * FROM {name} ORDER BY 1")
                      for name in tables}


# ------------------------------------------------------------ the fields

def test_the_address_and_phone_only_fill_what_is_empty(engine):
    company(engine, street="Altweg 1", postcode="30161", city="Hannover",
            phone="0511 999999", legal_name="Alter Name GmbH")
    write(engine, PAGE, NOV, a_run(engine))
    firm = sql(engine, "SELECT * FROM company")[0]
    assert (firm.street, firm.postcode, firm.city, firm.phone) == (
        "Altweg 1", "30161", "Hannover", "0511 999999")
    assert firm.legal_name == "Beispiel Systemhaus GmbH"


def test_an_unsure_reading_writes_no_person_but_the_firms_fields(engine):
    company(engine)
    numbers = write(engine, impressum("Telefon: 0511 123456",
                                      "E-Mail: info@beispiel-systemhaus.de",
                                      "Amtsgericht Hannover HRB 123456"),
                    NOV, a_run(engine))
    assert numbers["unsure"] == 1
    assert numbers[f"unsure: {impressum_rules.NO_HEAD}"] == 1
    assert persons(engine) == {}
    assert set(mails(engine)) == {"info@beispiel-systemhaus.de"}
    assert sql(engine, "SELECT legal_name FROM company")[0][0] == (
        "Beispiel Systemhaus GmbH")


def test_a_page_with_two_firms_writes_only_its_row(engine):
    company(engine)
    numbers = write(engine, impressum(
        "Geschäftsführer: Jörg Weiß", "Andere Firma Consulting GmbH",
        "Geschäftsführer: Peter Anders",
        "E-Mail: info@beispiel-systemhaus.de"), NOV, a_run(engine))
    assert numbers["heads_waiting"] == 2
    assert persons(engine) == {}
    assert mails(engine) == {}
    assert sql(engine, "SELECT legal_name FROM company")[0][0] is None


def test_an_address_that_is_there_is_never_changed(engine):
    company(engine)
    sql(engine, "INSERT INTO email (address, firma_uid, kind, origin, "
                "status, last_check) VALUES ('info@beispiel-systemhaus.de', "
                ":uid, 'generic', 'dropcontact', 'valid', now())", uid=UID)
    before = sql(engine, "SELECT * FROM email")
    numbers = write(engine, PAGE, NOV, a_run(engine))
    assert numbers["emails_known"] == 1
    assert [row for row in sql(engine, "SELECT * FROM email")
            if row.address == "info@beispiel-systemhaus.de"] == before


# --------------------------------------------------- persons over time

def test_a_person_of_the_old_chain_is_only_seen_again(engine):
    company(engine)
    sql(engine, "INSERT INTO person (firma_uid, full_name, name_key, role, "
                "role_group, found_on, first_seen, last_seen) VALUES (:uid, "
                "'Jörg Weiß', 'jörg weiss', 'Inhaber', 'owner', 'history', "
                ":seen, :seen), (:uid, 'Karl Alt', 'karl alt', "
                "'Geschäftsführer', 'managing_director', 'history', :seen, "
                ":seen)", uid=UID, seen=AUG)
    write(engine, PAGE, NOV, a_run(engine))
    found = persons(engine)
    joerg = found["jörg weiss"]
    assert (joerg.role, joerg.role_group, joerg.found_on, joerg.last_seen,
            joerg.first_seen) == ("Inhaber", "owner", "history", NOV, AUG)
    # Karl is not on the page; he came from the old chain: no flag.
    assert found["karl alt"].left_flag is False
    assert found["karl alt"].last_seen == AUG


def test_who_the_newest_impressum_no_longer_names_is_flagged(engine):
    company(engine)
    write(engine, PAGE, NOV, a_run(engine))
    numbers = write(engine, impressum("Geschäftsführer: Jörg Weiß"), DEC,
                    a_run(engine))
    assert numbers["persons_flagged_left"] == 1
    found = persons(engine)
    assert found["anna beispiel"].left_flag is True
    assert found["jörg weiss"].left_flag is False
    assert found["jörg weiss"].last_seen == DEC
    # nobody is deleted
    assert set(found) == {"jörg weiss", "anna beispiel"}


def test_a_person_named_again_loses_the_flag(engine):
    company(engine)
    write(engine, PAGE, NOV, a_run(engine))
    write(engine, impressum("Geschäftsführer: Jörg Weiß"), DEC,
          a_run(engine))
    later = DEC + timedelta(days=10)
    write(engine, impressum("Geschäftsführer: Jörg Weiß, Anna Beispiel"),
          later, a_run(engine))
    anna = persons(engine)["anna beispiel"]
    assert (anna.left_flag, anna.last_seen) == (False, later)


def test_an_older_impressum_does_not_touch_the_newer(engine):
    company(engine)
    write(engine, impressum("Geschäftsführer: Jörg Weiß"), DEC,
          a_run(engine))
    before = persons(engine)
    numbers = write(engine, impressum("Geschäftsführerin: Jörg Weiß",
                                      "Inhaber: Peter Früher"),
                    AUG, a_run(engine))
    assert numbers["persons_newer_already"] == 1
    after = persons(engine)
    assert after["jörg weiss"] == before["jörg weiss"]
    # the person only the older page names is added, never flagged by it
    assert after["peter früher"].last_seen == AUG
    assert after["peter früher"].left_flag is False


def test_an_unsure_newest_page_flags_nobody(engine):
    company(engine)
    write(engine, PAGE, NOV, a_run(engine))
    write(engine, impressum("Telefon: 0511 123456"), DEC, a_run(engine))
    assert not any(row.left_flag for row in persons(engine).values())


# ------------------------------------------------------------ the guard

def test_the_guard_sees_what_a_read_run_must_leave_alone(engine):
    company(engine)
    run = a_run(engine)
    stored = store_page(engine, PAGE, NOV)     # the fetch run's work
    with engine.begin() as connection:
        before = impressum_store.guard(connection)
    read_into(engine, *stored, run)
    with engine.begin() as connection:
        assert impressum_store.guard(connection) == before
    sql(engine, "UPDATE company SET trading_name = 'Anders' "
                "WHERE firma_uid = :uid", uid=UID)
    with engine.begin() as connection:
        changed = impressum_store.guard(connection)
    assert [name for name in changed if changed[name] != before[name]] == [
        "company"]
