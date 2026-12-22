"""The Lead Engine schema: built in numbered steps, and it holds the rules.

Two groups:

- steps: the schema goes up in an empty database, comes down and goes up
         again; the tables in lead_engine/models.py and the steps in
         lead_engine/migrations/ describe the same schema;
- rules: what the database itself refuses, whatever the code above it
         does. Every rule here is a decision that is written down:
         firma_uid is the identity (AGENTS.md, 08.09.2026); an automatic
         merge needs a register number or a domain, a Prokurist is not
         stored (both Dafina, 15.12.2026); one address is one row, so
         nobody is written to twice.

The tests use a database of their own (tests/lead_engine_db.py) and skip
when the server is not running.
"""
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy import func, select

from lead_engine import migrate, models, settings
from lead_engine.models import (Company, CompanyMerge, Email, JobItem,
                                Person, SourceRecord, SuppressionList)
from tests.lead_engine_db import (  # noqa: F401
    db, empty_database, migrated_database)

PLAN_TABLES = {"company", "source_record", "person", "profile_result",
               "domain_mail", "email", "send_event", "search",
               "discovery_run", "crawl_job", "suppression_list"}
TABLES = PLAN_TABLES | {"company_merge", "job_item", "page", "industry_profile",
                       "email_check", "postcode_area", "export", "export_row",
                       "export_review", "export_review_row", "instantly_push",
                       "instantly_push_row", "campaign_status",
                       "send_approval", "refresh_run", "refresh_step",
                       "run_request", "routine_run", "alert",
                       "quality_snapshot"}
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _uid(number):
    return f"f-{number:012x}"


def _company(number, **values):
    values.setdefault("kennung", f"firma{number}.de")
    return Company(firma_uid=_uid(number), **values)


def _person(number, **values):
    values = {"full_name": "Hans Müller", "name_key": "hans müller",
              "role": "Geschäftsführer", "role_group": "geschaeftsfuehrer",
              **values}
    return Person(firma_uid=_uid(number), **values)


def _email(address, **values):
    values = {"kind": "generic", "origin": "published", **values}
    return Email(address=address, **values)


def _merge(primary, merged, **values):
    values = {"status": "merged", "evidence_kind": "register", **values}
    return CompanyMerge(primary_uid=_uid(primary), merged_uid=_uid(merged),
                        **values)


def _stored(session, *rows):
    session.add_all(rows)
    session.commit()


def _refused(session, row, rule):
    """The database refuses the row, and for exactly this rule."""
    session.add(row)
    with pytest.raises(sa.exc.IntegrityError) as error:
        session.flush()
    session.rollback()
    assert rule in str(error.value.orig), error.value.orig


def _tables(url):
    engine = sa.create_engine(url)
    try:
        return set(sa.inspect(engine).get_table_names())
    finally:
        engine.dispose()


# ------------------------------------------------------------------ steps

def test_the_schema_has_the_tables_of_the_plan_and_twenty_more():
    assert set(models.Base.metadata.tables) == TABLES


def test_the_schema_goes_up_comes_down_and_goes_up_again(empty_database):
    migrate.upgrade(empty_database)
    assert TABLES <= _tables(empty_database)

    migrate.downgrade(empty_database)
    assert not TABLES & _tables(empty_database)

    migrate.upgrade(empty_database)
    assert TABLES <= _tables(empty_database)


def test_models_and_steps_describe_the_same_schema(migrated_database):
    assert migrate.difference_to_models(migrated_database) == []


def test_every_rule_of_the_models_is_in_the_database(migrated_database):
    # The comparison above does not look at CHECK rules. Without this test
    # a step could forget one, and nothing would notice.
    engine = sa.create_engine(migrated_database)
    try:
        inspector = sa.inspect(engine)
        in_database = {(table, rule["name"]) for table in TABLES
                       for rule in inspector.get_check_constraints(table)}
    finally:
        engine.dispose()
    in_models = {(table.name, str(rule.name))
                 for table in models.Base.metadata.tables.values()
                 for rule in table.constraints
                 if isinstance(rule, sa.CheckConstraint)}

    assert in_models, "the models carry no rules at all?"
    assert in_database == in_models


def test_the_database_reports_the_newest_step(migrated_database, empty_database):
    assert migrate.current(empty_database) is None
    assert migrate.current(migrated_database) == migrate.head()


def test_taking_the_schema_down_is_refused_outside_a_test_database():
    real = settings.database_url(settings.load(
        environ={"LEAD_ENGINE_DB_PASSWORD": "x", "LEAD_ENGINE_DB_HOST":
                 "host-that-is-never-asked.invalid"}, env_file=None))

    with pytest.raises(migrate.Refused, match="lead_engine"):
        migrate.downgrade(real)


@pytest.mark.parametrize("table, column", [
    ("company", "domain"), ("company", "postcode"),
    ("company", "legal_name"), ("company", "location"),
    ("person", "role_group"), ("email", "status"),
    ("source_record", "domain"), ("source_record", "postcode")])
def test_the_searches_of_the_plan_have_an_index(migrated_database, table,
                                                column):
    engine = sa.create_engine(migrated_database)
    try:
        first_columns = {index["column_names"][0]
                         for index in sa.inspect(engine).get_indexes(table)}
    finally:
        engine.dispose()

    assert column in first_columns


def test_postgis_is_there_and_companies_are_found_by_distance(db):
    _stored(db,
            _company(1, location="SRID=4326;POINT(9.7320 52.3759)"),   # Hannover
            _company(2, location="SRID=4326;POINT(13.4050 52.5200)"),  # Berlin
            _company(3))                                               # no place

    ten_km_around_hannover = db.scalars(
        select(Company.firma_uid).where(func.ST_DWithin(
            Company.location,
            func.ST_GeogFromText("SRID=4326;POINT(9.74 52.37)"), 10_000))
    ).all()

    assert ten_km_around_hannover == [_uid(1)]


def test_a_new_row_gets_its_dates_from_the_database(db):
    _stored(db, _company(1))

    company = db.get(Company, _uid(1))
    assert company.created_at.tzinfo is not None
    assert company.created_at == company.first_seen == company.last_seen
    assert company.country == "DE"


# ------------------------------------------------------- rules: identity

def test_two_companies_cannot_share_a_firma_uid(db):
    _stored(db, _company(1))

    _refused(db, Company(firma_uid=_uid(1), kennung="another.de"),
             "pk_company")


@pytest.mark.parametrize("not_an_id", ["4711", "f-123", "F-0000000000AB",
                                       "f-00000000000g"])
def test_a_firma_uid_has_the_shape_stamm_db_gives_it(db, not_an_id):
    # companies.id of master.db is a row number, not an identity: it must
    # not get in here by mistake.
    _refused(db, Company(firma_uid=not_an_id, kennung="firma.de"),
             "ck_company_firma_uid_shape")


def test_one_domain_has_one_active_company(db):
    _stored(db, _company(1, domain="firma.de"))

    _refused(db, _company(2, domain="firma.de"), "uq_company_active_domain")


def test_a_merged_company_keeps_its_domain_and_its_id(db):
    _stored(db, _company(1, domain="firma.de"))
    _stored(db, _company(2, kennung="firma.de ", domain="firma.de",
                         merged_into=_uid(1)))

    assert db.scalar(select(func.count()).select_from(Company)) == 2
    assert db.get(Company, _uid(2)).merged_into == _uid(1)


@pytest.mark.parametrize("not_clean", ["Firma.de", "firma.de ", " firma.de",
                                       "www.firma.de"])
def test_a_domain_is_stored_cleaned(db, not_clean):
    _refused(db, _company(1, domain=not_clean), "ck_company_domain_is_clean")


def test_a_company_is_not_merged_into_itself(db):
    _refused(db, _company(1, merged_into=_uid(1)),
             "ck_company_not_merged_into_itself")


# ---------------------------------------------------------- rules: merges

@pytest.mark.parametrize("evidence", ["register", "domain"])
def test_an_automatic_merge_is_stored_with_strong_evidence(db, evidence):
    _stored(db, _company(1), _company(2))

    _stored(db, _merge(1, 2, evidence_kind=evidence,
                       evidence={"register_court": "Amtsgericht Hannover",
                                 "register_number": "HRB 12345"}))

    merge = db.scalars(select(CompanyMerge)).one()
    assert (merge.decided_by, merge.status) == ("auto", "merged")
    assert merge.evidence["register_number"] == "HRB 12345"


@pytest.mark.parametrize("evidence", ["name_postcode", "splink"])
def test_name_and_postcode_never_merge_on_their_own(db, evidence):
    _stored(db, _company(1), _company(2))

    _refused(db, _merge(1, 2, evidence_kind=evidence),
             "ck_company_merge_automatic_needs_strong_evidence")


@pytest.mark.parametrize("evidence", ["name_postcode", "splink"])
def test_name_and_postcode_may_propose_and_a_person_may_confirm(db, evidence):
    _stored(db, _company(1), _company(2), _company(3))

    _stored(db, _merge(1, 2, evidence_kind=evidence, status="proposed"))
    _stored(db, _merge(1, 3, evidence_kind=evidence, decided_by="dafina"))

    assert db.scalar(select(func.count()).select_from(CompanyMerge)) == 2


def test_a_company_is_merged_into_one_company_at_a_time(db):
    _stored(db, _company(1), _company(2), _company(3), _merge(1, 3))

    _refused(db, _merge(2, 3), "uq_company_merge_one_active")


def test_an_undone_merge_stays_as_history_and_frees_the_company(db):
    _stored(db, _company(1), _company(2), _company(3),
            _merge(1, 3, status="undone", undone_at=NOW,
                   undone_reason="two firms in one building"))

    _stored(db, _merge(2, 3))

    assert sorted(db.scalars(select(CompanyMerge.status))) == [
        "merged", "undone"]


def test_an_undone_merge_carries_its_date(db):
    _stored(db, _company(1), _company(2))

    _refused(db, _merge(1, 2, status="undone"),
             "ck_company_merge_undone_has_date")


# ---------------------------------------------------------- rules: people

def test_a_prokurist_is_not_stored(db):
    _stored(db, _company(1))

    _refused(db, _person(1, role="Prokurist", role_group="prokurist"),
             "ck_person_no_prokurist")


def test_a_person_is_stored_once_per_company(db):
    _stored(db, _company(1), _company(2), _person(1))

    _refused(db, _person(1, role="Inhaber", role_group="inhaber"),
             "uq_person_firma_uid_name_key")
    _stored(db, _person(2))     # the same name in another firm is fine


# ---------------------------------------------------------- rules: emails

def test_the_same_address_is_stored_once(db):
    _stored(db, _email("info@firma.de"))

    _refused(db, _email("info@firma.de", origin="generated"),
             "uq_email_address")


def test_an_address_is_stored_in_small_letters(db):
    # Otherwise Info@firma.de and info@firma.de would be two rows, and one
    # mailbox would be written to twice.
    _refused(db, _email("Info@Firma.de"), "ck_email_address_lower")


def test_a_personal_address_belongs_to_a_person(db):
    _stored(db, _company(1), _person(1))
    person = db.scalars(select(Person)).one()

    _refused(db, _email("hans.mueller@firma.de", kind="personal"),
             "ck_email_personal_has_person")
    _refused(db, _email("info@firma.de", kind="generic", person_id=person.id),
             "ck_email_personal_has_person")
    _stored(db, _email("hans.mueller@firma.de", kind="personal",
                       person_id=person.id))


def test_a_checked_address_carries_the_date_of_its_check(db):
    # The 90-day rule needs the date: "valid" without one could never go
    # stale.
    _refused(db, _email("info@firma.de", status="valid"),
             "ck_email_checked_has_date")
    _stored(db, _email("info@firma.de", status="valid", last_check=NOW,
                       checked_by="reacher"))


@pytest.mark.parametrize("status", ["valid", "catch_all", "invalid", "risky",
                                    "unknown", "bounced"])
def test_the_statuses_of_the_plan_can_be_stored(db, status):
    _stored(db, _email("info@firma.de", status=status, last_check=NOW))


def test_a_new_address_is_unchecked_and_other_words_are_refused(db):
    _stored(db, _email("info@firma.de"))
    assert db.scalars(select(Email.status)).one() == "unchecked"

    _refused(db, _email("kontakt@firma.de", status="verified",
                        last_check=NOW), "ck_email_status")


# ------------------------------------------------- rules: stored only once

def test_a_source_record_is_stored_once_per_source(db):
    _stored(db, SourceRecord(source="osm", source_id="node/1"))

    _refused(db, SourceRecord(source="osm", source_id="node/1"),
             "uq_source_record_source_source_id")
    _stored(db, SourceRecord(source="overture", source_id="node/1"))


def test_a_job_item_exists_once_per_job(db):
    _stored(db, JobItem(job_kind="demo", job_key="a", item_key="1"))

    _refused(db, JobItem(job_kind="demo", job_key="a", item_key="1"),
             "uq_job_item_job_kind_job_key_item_key")
    _stored(db, JobItem(job_kind="demo", job_key="b", item_key="1"))


def test_a_blocked_value_is_stored_once_per_list(db):
    _stored(db, SuppressionList(kind="domain", value="firma.de",
                                reason="customer", source="manual"))

    _refused(db, SuppressionList(kind="domain", value="firma.de",
                                 reason="again", source="manual"),
             "uq_suppression_list_kind_value_source")
    _stored(db, SuppressionList(kind="domain", value="firma.de",
                                reason="blocked by Oliver",
                                source="gesperrt-oliver.txt"))
