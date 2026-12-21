"""Proposals to merge, and the person's yes or no (phase 5, step 6).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V4. Every firm here is
invented.

What the tests guard (the proofs of step 6):

- invented pairs of firms are proposed by name + postcode and by Splink;
- nothing is merged without a person's yes;
- a rejected proposal does not come again.
"""
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import merge, merge_proposals as proposals
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
A, B, C = "f-00000000000a", "f-00000000000b", "f-00000000000c"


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


def firm(engine, uid, days_ago, **fields):
    names = ", ".join(["firma_uid", "kennung", "first_seen", *fields])
    marks = ", ".join([":uid", ":uid", ":seen",
                       *(f":{name}" for name in fields)])
    sql(engine, f"INSERT INTO company ({names}) VALUES ({marks})", uid=uid,
        seen=NOV - timedelta(days=days_ago), **fields)


def plan(engine, with_splink=True):
    with engine.begin() as connection:
        return proposals.plan(connection, with_splink)


def apply(engine, with_splink=True):
    with engine.begin() as connection:
        return proposals.apply(connection, with_splink=with_splink)


def merged_into(engine):
    return dict(sql(engine, "SELECT firma_uid, merged_into FROM company"))


def rows(engine):
    return sql(engine, "SELECT * FROM company_merge ORDER BY id")


# ------------------------------------------------------------------ keys

@pytest.mark.parametrize("one, other", [
    ("Müller IT-Service GmbH & Co. KG", "Mueller IT Service"),
    ("Müller IT-Service UG (haftungsbeschränkt)", "MÜLLER IT SERVICE"),
    ("Beispiel Systemhaus e.K.", "Beispiel Systemhaus"),
])
def test_one_name_written_two_ways_is_one_name(one, other):
    assert proposals.name_key(one) == proposals.name_key(other)


def test_the_street_and_the_phone_keys():
    assert proposals.street_key("Lindenstraße 5") == proposals.street_key(
        "Lindenstr. 5") == "lindenstr5"
    assert proposals.phone_key("+49 511 123456") == proposals.phone_key(
        "0511/123456") == proposals.phone_key("0049 511 123 456")
    assert proposals.phone_key("112") is None
    assert proposals.name_key("GmbH") is None


# ------------------------------------------------------- name + postcode

def test_the_same_name_at_the_same_postcode_is_proposed(engine):
    firm(engine, A, 10, legal_name="Beispiel Systemhaus GmbH",
         postcode="30159")
    firm(engine, B, 300, trading_name="Beispiel Systemhaus",
         postcode="30159")
    found = plan(engine, with_splink=False)
    assert [(a["action"], a["kind"]) for a in found] == [
        ("propose", "name_postcode")]
    assert found[0]["primary"]["firma_uid"] == B       # the older one
    assert apply(engine, with_splink=False) == {"propose_name_postcode": 1}
    assert merged_into(engine) == {A: None, B: None}
    row, = rows(engine)
    assert (row.status, row.evidence_kind, row.primary_uid,
            row.merged_uid) == ("proposed", "name_postcode", B, A)


def test_the_same_name_at_another_postcode_is_not(engine):
    firm(engine, A, 10, legal_name="Beispiel Systemhaus GmbH",
         postcode="30159")
    firm(engine, B, 300, trading_name="Beispiel Systemhaus",
         postcode="31134")
    assert plan(engine, with_splink=False) == []


# ---------------------------------------------------------------- Splink

def test_splink_proposes_a_firm_written_a_little_differently(engine):
    firm(engine, A, 10, trading_name="Beispiel Systemhaus Hannover",
         street="Lindenstraße 5", postcode="30159", city="Hannover",
         phone="0511 123456")
    firm(engine, B, 300, trading_name="Beispiel-Systemhaus",
         street="Lindenstr. 5", postcode="30159", city="Hannover",
         phone="+49 511 123456")
    firm(engine, C, 50, trading_name="Anders IT", street="Marktplatz 1",
         postcode="30159", city="Hannover", phone="0511 999999")
    found = plan(engine)
    assert [(a["action"], a["kind"]) for a in found] == [("propose",
                                                          "splink")]
    pair = found[0]
    assert (pair["primary"]["firma_uid"], pair["merged"]["firma_uid"]) == (
        B, A)
    assert pair["evidence"]["match_probability"] >= proposals.PROPOSE_AT
    assert pair["evidence"]["model"] == proposals.SPLINK_MODEL["version"]
    assert apply(engine) == {"propose_splink": 1}
    assert merged_into(engine) == {A: None, B: None, C: None}


def test_splink_gives_the_same_answer_every_time(engine):
    firm(engine, A, 10, trading_name="Beispiel Systemhaus Hannover",
         street="Lindenstraße 5", postcode="30159", city="Hannover",
         phone="0511 123456")
    firm(engine, B, 300, trading_name="Beispiel-Systemhaus",
         street="Lindenstr. 5", postcode="30159", city="Hannover")
    assert plan(engine) == plan(engine)


def test_a_pair_found_both_ways_is_proposed_once(engine):
    for uid, days in ((A, 10), (B, 300)):
        firm(engine, uid, days, trading_name="Beispiel Systemhaus",
             street="Lindenstraße 5", postcode="30159", city="Hannover",
             phone="0511 123456")
    assert [a["kind"] for a in plan(engine)] == ["name_postcode"]


# --------------------------------------------------------- yes and no

def proposed(engine):
    firm(engine, A, 10, legal_name="Beispiel Systemhaus GmbH",
         postcode="30159")
    firm(engine, B, 300, trading_name="Beispiel Systemhaus",
         postcode="30159")
    apply(engine, with_splink=False)
    return rows(engine)[0].id


def test_a_person_confirms_and_the_younger_firm_is_merged(engine):
    merge_id = proposed(engine)
    with engine.begin() as connection:
        assert proposals.confirm(connection, merge_id, "Dafina") == {
            "merge_id": merge_id, "primary": B, "merged": A,
            "decided_by": "Dafina"}
    assert merged_into(engine) == {A: B, B: None}
    row, = rows(engine)
    assert (row.status, row.decided_by) == ("merged", "Dafina")
    assert row.decided_at is not None
    with engine.begin() as connection:       # and it can be undone
        merge.undo(connection, merge_id, "Dafina", "not the same firm")
    assert merged_into(engine) == {A: None, B: None}


def test_a_rejected_proposal_does_not_come_again(engine):
    merge_id = proposed(engine)
    with engine.begin() as connection:
        proposals.reject(connection, merge_id, "Dafina")
    assert rows(engine)[0].status == "rejected"
    found = plan(engine, with_splink=False)
    assert [(a["action"], a["known_as"]) for a in found] == [
        ("known", ["rejected"])]
    assert apply(engine, with_splink=False) == {"known_name_postcode": 1}
    assert len(rows(engine)) == 1
    assert merged_into(engine) == {A: None, B: None}


def test_only_a_person_decides_and_only_a_waiting_proposal(engine):
    merge_id = proposed(engine)
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="a person decides"):
        proposals.confirm(connection, merge_id, "auto")
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="no proposal"):
        proposals.confirm(connection, merge_id + 9, "Dafina")
    with engine.begin() as connection:
        proposals.reject(connection, merge_id, "Dafina")
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="rejected, not a proposal"):
        proposals.confirm(connection, merge_id, "Dafina")


def test_a_proposal_whose_firm_was_merged_since_is_not_confirmed(engine):
    merge_id = proposed(engine)
    firm(engine, C, 900)
    sql(engine, "UPDATE company SET merged_into = :c WHERE firma_uid = :a",
        c=C, a=A)
    with engine.begin() as connection, pytest.raises(
            merge.MergeRefused, match="merged since the proposal"):
        proposals.confirm(connection, merge_id, "Dafina")
    assert rows(engine)[0].status == "proposed"


def test_the_waiting_proposals_are_listed(engine):
    merge_id = proposed(engine)
    with engine.begin() as connection:
        found = proposals.waiting(connection)
    assert [(row["id"], row["primary_uid"], row["merged_uid"],
             row["merged_legal_name"]) for row in found] == [
        (merge_id, B, A, "Beispiel Systemhaus GmbH")]
