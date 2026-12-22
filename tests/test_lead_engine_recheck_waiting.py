"""Phase 9, V7: the addresses of the lists that wait for an upload are
checked again ten days before their check is 90 days old - only these, not
every old one (lead_engine/email_verify.py; emails_command.py recheck
--waiting-lists; 22.12.2026).

Every firm, head and address is invented; no mail server is asked.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from lead_engine import email_verify
from lead_engine import emails_command as command
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, days_ago, firm, head, one,
                                      ready, sql)
from tests.test_lead_engine_emails_command import (  # noqa: F401
    engine, reports, run, zone_30)
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)


def a_head(engine, last, checked_days_ago, status="valid"):
    """A ready firm and its head, with an address checked that long ago."""
    domain = f"{last.lower()}.example"
    uid = firm(engine, f"{last} GmbH", domain)
    ready(engine, uid)
    person = head(engine, uid, "Anna", last)
    value = f"anna.{last.lower()}@{domain}"
    email = address(engine, value, uid, person, origin="generated",
                    status=status, when=days_ago(checked_days_ago),
                    checked_by="reacher")
    return {"uid": uid, "person": person, "email": email, "address": value}


def a_list(engine, rows, made_days_ago=5):
    """An export of the Lead Engine with (sheet, head) rows."""
    export_id = one(engine, "INSERT INTO export (name, profile, file_name, "
                            "format, created_at) VALUES ('Test', 'it', "
                            "'test.xlsx', 'xlsx', :at) RETURNING id",
                    at=days_ago(made_days_ago))
    for sheet, found in rows:
        sql(engine, "INSERT INTO export_row (export_id, sheet, firma_uid, "
                    "person_id, email_id, address) VALUES (:export, :sheet, "
                    ":uid, :person, :email, :address)",
            export=export_id, sheet=sheet, uid=found["uid"],
            person=found["person"], email=found["email"],
            address=found["address"])
    return export_id


@pytest.fixture
def lists(engine):
    heads = {"waits": a_head(engine, "Alpha", 85),
             "fresh": a_head(engine, "Beta", 30),
             "impressum": a_head(engine, "Gamma", 85),
             "contacted": a_head(engine, "Delta", 85),
             "old": a_head(engine, "Epsilon", 95),
             "old_list": a_head(engine, "Zeta", 85)}
    a_list(engine, [("send", heads["waits"]), ("send", heads["fresh"]),
                    ("impressum_only", heads["impressum"]),
                    ("contacted", heads["contacted"]),
                    ("send", heads["old"])])
    a_list(engine, [("send", heads["old_list"])], made_days_ago=100)
    return heads


def persons_of(heads, *names):
    return sorted(heads[name]["person"] for name in names)


def test_only_the_heads_of_the_lists_that_wait(engine, lists):
    with engine.connect() as connection:
        assert email_verify.waiting_persons(connection) == persons_of(
            lists, "waits", "impressum", "old")
        assert email_verify.waiting_persons(connection, days=90) == \
            persons_of(lists, "old")


def test_an_uploaded_address_waits_no_more(engine, lists):
    """Uploaded: it is on its way; Instantly says what became of it."""
    review = one(engine, "INSERT INTO export_review (export_id, file_name, "
                         "file_digest, reviewed_by) SELECT min(id), "
                         "'test.xlsx', 'sha256:' || repeat('0', 64), "
                         "'Dafina' FROM export RETURNING id")
    push = one(engine, "INSERT INTO instantly_push (review_id, campaign_id, "
                       "pushed_by) VALUES (:review, 'c-1', 'Dafina') "
                       "RETURNING id", review=review)
    row = one(engine, "INSERT INTO export_review_row (review_id, "
                      "export_row_id, line, address, anrede) SELECT "
                      ":review, id, 2, address, 'Sehr geehrte Frau Alpha' "
                      "FROM export_row WHERE person_id = :person "
                      "RETURNING id", review=review,
              person=lists["waits"]["person"])
    sql(engine, "INSERT INTO instantly_push_row (push_id, review_row_id, "
                "address, outcome) VALUES (:push, :row, :address, "
                "'uploaded')", push=push, row=row,
        address=lists["waits"]["address"])
    with engine.connect() as connection:
        assert email_verify.waiting_persons(connection) == persons_of(
            lists, "impressum", "old")


def test_the_recheck_plans_those_heads_with_80_days(engine, lists):
    waiting = persons_of(lists, "waits", "impressum", "old")
    with engine.begin() as connection:
        job = email_verify.plan(connection, None, None, "waiting-lists",
                                True, persons=waiting,
                                stale_days=email_verify.BEFORE_USE_DAYS)
        usual = email_verify.plan(connection, None, None, "all", True)
    assert [payload for _, payload in job.steps] == [
        {"person": person, "stale_days": 80} for person in waiting]
    assert job.params["waiting_lists"] is True
    assert job.params["stale_days"] == 80
    # The usual recheck takes only what is older than 90 days, of every
    # ready firm - and nothing of the lists' heads checked 85 days ago.
    assert [payload for _, payload in usual.steps] == [
        {"person": lists["old"]["person"]}]


def test_a_check_counts_as_old_after_80_days_for_the_lists():
    now = datetime(2027, 1, 15, tzinfo=timezone.utc)
    rows = [SimpleNamespace(id=1, status="valid", origin="generated",
                            confidence=None,
                            last_check=now - timedelta(days=85)),
            SimpleNamespace(id=2, status="valid", origin="generated",
                            confidence=None,
                            last_check=now - timedelta(days=30))]
    assert [row.id for row in email_verify.queue(rows, now)] == []
    assert [row.id for row in email_verify.queue(
        rows, now, stale_days=email_verify.BEFORE_USE_DAYS)] == [1]


def test_the_command_takes_waiting_lists_only_for_the_recheck(
        engine, reports, backups, lists):
    code, report = run(reports, "recheck", "--waiting-lists", "--dry-run")
    assert code == command.DONE
    assert report["dry_run"] is True
    assert report["key"].startswith("waiting-lists-")
    assert report["steps"] == 3
    assert report["params"]["waiting_lists"] is True
    assert report["params"]["stale_days"] == 80
    assert backups == []
    with pytest.raises(SystemExit):
        command.parser().parse_args(["verify", "--waiting-lists"])
