"""Phase 8, V5 and V7: the checks right before an upload
(lead_engine/push_gate.py; 22.12.2026).

What it promises: every row of an approved list is decided again, now -
what happened since the list was written (a bounce, an unsubscribe, a send,
the blocklist, another list, another upload, a check grown old, a person
gone) takes the row out, with its reason; the list being uploaded is not
"another list"; the addresses of our engine go in small steps (the first
50, then wait for the sends, 7 days, and a bounce rate of at most 2 %),
those Dropcontact confirmed do not wait. Every firm, person and address
here is invented; the domains end in ".example".
"""
from datetime import datetime, timedelta, timezone

import pytest

from lead_engine import exclusions, push_gate, review
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    blocked, days_ago, engine, one, sent, sql)
from tests.test_lead_engine_export import five, make  # noqa: F401
from tests.test_lead_engine_review import approve, written

NINA = "nina@gut-muster.example"
KAY = "kay@kay-muster.example"


@pytest.fixture
def approved(engine, five, tmp_path):
    """The list of the five invented firms, written and approved as it
    is: Nina and Kay, both addresses of our engine."""
    made = written(engine, tmp_path)
    found = approve(engine, made, tmp_path)
    with engine.begin() as connection:
        return review.unchanged(connection, found["review"], tmp_path)


def decide(engine, approved, context=None, now=None):
    with engine.begin() as connection:
        return push_gate.decide(connection, approved,
                                context or exclusions.Context([]), now=now)


def outcomes(found) -> dict:
    return {d.candidate.address: (d.outcome, d.reason)
            for d in found["decisions"]}


def uploaded(engine, approved, value, campaign="c-9", engine_address=True,
             outcome="uploaded"):
    """value was uploaded before into campaign, as a row of this list's
    approval (the row of another list would do the same)."""
    row = one(engine, "SELECT id FROM export_review_row WHERE address = "
                      ":address", address=value)
    if row is None:
        row = _other_row(engine, approved, value)
    push = one(engine, "INSERT INTO instantly_push (review_id, campaign_id, "
                       "campaign_name, campaign_status, pushed_by, status) "
                       "VALUES (:review, :campaign, 'Kampagne ' || "
                       ":campaign, 0, 'Dafina', 'done') RETURNING id",
               review=approved["id"], campaign=campaign)
    sql(engine, "INSERT INTO instantly_push_row (push_id, review_row_id, "
                "address, person_id, engine, outcome) VALUES (:push, :row, "
                ":address, (SELECT person_id FROM email WHERE address = "
                ":address), :is_ours, :outcome)",
        push=push, row=row, address=value, is_ours=engine_address,
        outcome=outcome)
    return push


def _other_row(engine, approved, value):
    """A row of an approval for an address of no firm here: the uploads
    before this list."""
    export_row = one(engine, "INSERT INTO export_row (export_id, sheet, "
                             "address) VALUES (:export, 'send', :address) "
                             "RETURNING id",
                     export=approved["export_id"], address=value)
    review_id = one(engine, "INSERT INTO export_review (export_id, "
                            "file_name, file_digest, reviewed_by) VALUES "
                            "(:export, 'alt.xlsx', 'sha256:' || "
                            "repeat('0', 64), 'Dafina') RETURNING id",
                    export=approved["export_id"])
    return one(engine, "INSERT INTO export_review_row (review_id, "
                       "export_row_id, line, address, anrede) VALUES "
                       "(:review, :row, 2, :address, 'Herr Alt') "
                       "RETURNING id",
               review=review_id, row=export_row, address=value)


# ------------------------------------------------------------ the good

def test_rows_still_good_go_with_their_anrede(engine, approved):
    found = decide(engine, approved)
    assert outcomes(found) == {NINA: ("go", ""), KAY: ("go", "")}
    anrede = {d.candidate.address: d.candidate.anrede
              for d in found["decisions"]}
    assert anrede == {NINA: "Frau Muster", KAY: "Kay Lang"}
    assert found["counts"] == {"go": 2, "engine_going": 2}
    assert found["engine"]["cap"] == push_gate.ENGINE_FIRST


def test_the_list_being_uploaded_is_not_another_list(engine, approved,
                                                     tmp_path):
    # A second list of another search, written after: Nina and Kay are
    # "listed" there - and still go with the first.
    make(engine, tmp_path, name="Zona 30 Nochmal")
    assert set(outcomes(decide(engine, approved)).values()) == {("go", "")}


# ------------------------------------------------- what happened since

def _bounced(engine):
    sent(engine, NINA, event="bounced", at=days_ago(1))


def _unsubscribed(engine):
    sent(engine, NINA, event="unsubscribed", at=days_ago(1))


def _sent(engine):
    sent(engine, NINA, at=days_ago(1))


def _blocked_domain(engine):
    blocked(engine, "domain", "gut-muster.example")


def _catch_all_now(engine):
    sql(engine, "UPDATE email SET status = 'catch_all' WHERE address = :a",
        a=NINA)


def _old_check(engine):
    sql(engine, "UPDATE email SET last_check = now() - interval '91 days' "
                "WHERE address = :a", a=NINA)


def _left(engine):
    sql(engine, "UPDATE person SET left_flag = true WHERE id = (SELECT "
                "person_id FROM email WHERE address = :a)", a=NINA)


def _address_changed(engine):
    # The address was put right in the base since: the old one is gone.
    sql(engine, "UPDATE email SET address = 'info@gut-muster.example' "
                "WHERE address = :a", a=NINA)


@pytest.mark.parametrize("since, why", [
    (_bounced, "bounced"),
    (_unsubscribed, "unsubscribed"),
    (_sent, "written to before"),
    (_blocked_domain, "blocklist: domain"),
    (_catch_all_now, "is \"catch_all\" now"),
    (_old_check, "older than 90 days"),
    (_left, "left the firm"),
    (_address_changed, "no longer in the Lead Engine"),
])
def test_what_happened_since_takes_the_row_out(engine, approved, since,
                                               why):
    since(engine)
    found = outcomes(decide(engine, approved))
    outcome, reason = found[NINA]
    assert outcome == "dropped" and why in reason
    assert found[KAY] == ("go", "")


def test_the_live_blocklist_is_read_again(engine, approved):
    context = exclusions.Context([{"email": NINA}])
    assert outcomes(decide(engine, approved, context))[NINA] == (
        "dropped", "blocklist: address")


def test_a_list_of_the_old_chain_counts(engine, approved):
    context = exclusions.Context([], lists=(exclusions.ListEntry(
        "it", KAY, "kay lang", "kay-muster.example",
        "IT-Liste-Emails-Zona30-FERTIG.xlsx"),))
    outcome, reason = outcomes(decide(engine, approved, context))[KAY]
    assert outcome == "dropped"
    assert reason == ("on another list: Liste "
                      "IT-Liste-Emails-Zona30-FERTIG.xlsx")


def test_a_firms_mailbox_never_goes(engine, approved, monkeypatch):
    monkeypatch.setattr(push_gate, "is_generic_email",
                        lambda value: value == NINA)
    assert outcomes(decide(engine, approved))[NINA] == (
        "dropped", "a firm's mailbox, not a person's")


def test_who_was_uploaded_before_is_not_uploaded_again(engine, approved):
    uploaded(engine, approved, NINA, campaign="c-7")
    outcome, reason = outcomes(decide(engine, approved))[NINA]
    assert outcome == "dropped"
    assert reason.startswith("uploaded before: upload ")
    assert "Kampagne c-7" in reason
    # Not taken by Instantly is not uploaded.
    sql(engine, "DELETE FROM instantly_push_row")
    uploaded(engine, approved, NINA, outcome="not_added")
    assert outcomes(decide(engine, approved))[NINA][0] == "go"


def test_the_same_person_under_another_address_was_uploaded(engine,
                                                            approved):
    person = one(engine, "SELECT person_id FROM email WHERE address = :a",
                 a=NINA)
    uid = one(engine, "SELECT firma_uid FROM email WHERE address = :a",
              a=NINA)
    sql(engine, "INSERT INTO email (address, person_id, firma_uid, kind, "
                "origin, status) VALUES ('n.muster@gut-muster.example', "
                ":person, :uid, 'personal', 'generated', 'unchecked')",
        person=person, uid=uid)
    uploaded(engine, approved, "n.muster@gut-muster.example")
    assert outcomes(decide(engine, approved))[NINA][0] == "dropped"


# ------------------------------------------------ the limits of our engine

def test_the_first_upload_takes_at_most_its_share(engine, approved,
                                                  monkeypatch):
    monkeypatch.setattr(push_gate, "ENGINE_FIRST", 1)
    found = decide(engine, approved)
    assert sorted(outcome for outcome, _ in outcomes(found).values()) == [
        "go", "held"]
    [held] = [d for d in found["decisions"] if d.outcome == "held"]
    assert "at most 1 of them" in held.reason
    assert found["counts"]["engine_going"] == 1


def test_what_dropcontact_confirmed_does_not_wait(engine, approved,
                                                  monkeypatch):
    monkeypatch.setattr(push_gate, "ENGINE_FIRST", 0)
    sql(engine, "UPDATE email SET checked_by = 'dropcontact' WHERE "
                "address = :a", a=KAY)
    found = outcomes(decide(engine, approved))
    assert found[KAY] == ("go", "")
    assert found[NINA][0] == "held"


ALT = "alt@alt-muster.example"


def test_the_next_waits_until_the_first_were_sent(engine, approved):
    uploaded(engine, approved, ALT)
    found = decide(engine, approved)
    assert {outcome for outcome, _ in outcomes(found).values()} == {"held"}
    assert "were not sent yet" in found["engine"]["hold"]


def test_the_next_waits_seven_days_after_the_first_send(engine, approved):
    uploaded(engine, approved, ALT, campaign="c-9")
    sent(engine, ALT, campaign="c-9", at=days_ago(3))
    found = decide(engine, approved)
    assert {outcome for outcome, _ in outcomes(found).values()} == {"held"}
    assert "7 days" in found["engine"]["hold"]
    later = datetime.now(timezone.utc) + timedelta(days=5)
    assert decide(engine, approved, now=later)["counts"]["go"] == 2


def test_bounces_above_the_limit_hold_every_address_of_our_engine(
        engine, approved, monkeypatch):
    for number in range(40):
        value = f"alt{number}@alt-muster.example"
        uploaded(engine, approved, value, campaign="c-9")
        sent(engine, value, campaign="c-9", at=days_ago(10))
    sent(engine, "alt0@alt-muster.example", campaign="c-9",
         event="bounced", at=days_ago(9))
    # 1 of 40: 2.5 %, above the limit.
    sql(engine, "UPDATE email SET checked_by = 'dropcontact' WHERE "
                "address = :a", a=KAY)
    found = decide(engine, approved)
    assert outcomes(found)[NINA][0] == "held"
    assert "above 2%" in found["engine"]["hold"]
    assert "1 of 40" in found["engine"]["hold"]
    assert outcomes(found)[KAY] == ("go", "")
    [campaign] = found["engine"]["campaigns"]
    assert (campaign["sent"], campaign["bounced"]) == (40, 1)
    # Ten more sent without a bounce: 1 of 50 is 2 %, not above it.
    for number in range(40, 50):
        value = f"alt{number}@alt-muster.example"
        uploaded(engine, approved, value, campaign="c-9")
        sent(engine, value, campaign="c-9", at=days_ago(10))
    assert decide(engine, approved)["engine"]["hold"] is None


def test_a_send_of_another_campaign_is_not_counted_for_this_one(engine,
                                                                approved):
    uploaded(engine, approved, ALT, campaign="c-9")
    sent(engine, ALT, campaign="c-1", at=days_ago(30))
    assert "were not sent yet" in decide(engine, approved)["engine"]["hold"]
