"""Phase 8, V4, V5, V9 and V10: what became of the uploads, Dafina's word for
a campaign, and what the next lists know of them
(lead_engine/push_status.py, instantly_history.py, exclusions.py,
search.py; 22.12.2026).

What it promises: each upload shows what Instantly said since of its
contacts, and the bounce rate of our engine's addresses; a campaign with
contacts of the Lead Engine seen sending without Dafina's word written down
before is said at once, and nothing is stopped; the send approval starts
nothing; the status of a campaign is written down when it changes; an
uploaded person is "on a list" in every later list till the mail goes; a
bounce on a domain sends its other addresses to "Zur Kontrolle".

Instantly here is invented. Every firm, person and address is invented; the
domains end in ".example".
"""
from datetime import timedelta

from openpyxl import load_workbook
import pytest

from lead_engine import exclusions, export, instantly_history, push_status, \
    search
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    days_ago, engine, one, sent, sql)
from tests.test_lead_engine_export import five, make, rows_of  # noqa: F401
from tests.test_lead_engine_instantly_push import (  # noqa: F401
    CAMPAIGN, KAY, NINA, FakeInstantly, approved, instantly, upload)
from tests.test_lead_engine_review import approve


def status_seen(engine, status, at=None, campaign=CAMPAIGN):
    sql(engine, "INSERT INTO campaign_status (campaign_id, name, status, "
                "seen_at, source) VALUES (:campaign, 'Test Kampagne', "
                ":status, :at, 'history')",
        campaign=campaign, status=status, at=at or days_ago(0))


def read(engine, fn, *args):
    with engine.begin() as connection:
        return fn(connection, *args)


# ------------------------------------------------- the status of a campaign

def test_the_status_is_written_when_it_changes(engine):
    campaign = {"id": "c-5", "name": "Fünf", "status": 0}
    with engine.begin() as connection:
        assert instantly_history.note_status(connection, campaign)
        assert not instantly_history.note_status(connection, campaign)
        assert instantly_history.note_status(connection,
                                             {**campaign, "status": 1})
        assert not instantly_history.note_status(
            connection, {**campaign, "status": "1"})
        assert not instantly_history.note_status(connection, {"id": "c-6"})
    assert sql(engine, "SELECT campaign_id, status, source FROM "
                       "campaign_status ORDER BY id") == [
        ("c-5", 0, "history"), ("c-5", 1, "history")]


def test_reading_the_history_writes_the_status_down(engine):
    with engine.begin() as connection:
        found = instantly_history.store(
            connection, {"id": "c-5", "name": "Fünf", "status": 1}, [])
        assert found["campaign_status_changed"] == 1
        # The guard of the reading lets it write the status.
        before = instantly_history.guard(connection)
        instantly_history.note_status(connection, {"id": "c-5",
                                                   "status": 2})
        assert instantly_history.guard(connection) == before


# ---------------------------------------------------------- the results

def test_each_upload_shows_what_became_of_its_contacts(engine, approved,
                                                       tmp_path, instantly):
    pushed = upload(engine, instantly, approved, tmp_path)
    sent(engine, NINA, campaign=CAMPAIGN, at=days_ago(9))
    sent(engine, KAY, campaign=CAMPAIGN, at=days_ago(9))
    sent(engine, KAY, campaign=CAMPAIGN, event="bounced", at=days_ago(9))
    sent(engine, NINA, campaign=CAMPAIGN, event="replied", at=days_ago(8))
    # Another campaign's events are not this upload's.
    sent(engine, NINA, campaign="c-other", event="bounced", at=days_ago(8))
    [found] = read(engine, push_status.results)
    assert found["id"] == pushed["push"]
    assert found["status"] == "done" and found["pushed_by"] == "Dafina"
    assert found["rows"] == {"uploaded": 2, "engine_uploaded": 2}
    assert found["events"] == {"sent": 2, "bounced": 1, "replied": 1,
                               "unsubscribed": 0}
    assert found["bounce_rate"] == 0.5
    assert found["engine_bounce_rate"] == 0.5
    assert found["export_name"] == "Zona 30 Test"
    limit = read(engine, push_status.engine_limit)
    assert limit["first"] == 50 and limit["bounce_limit"] == 0.02
    assert "above 2%" in limit["hold"]


def test_each_campaign_with_its_status_and_dafinas_word(engine, approved,
                                                        tmp_path,
                                                        instantly):
    upload(engine, instantly, approved, tmp_path)
    [campaign] = read(engine, push_status.campaigns)
    assert (campaign["status_word"], campaign["uploaded"]) == ("Draft", 2)
    assert campaign["approval"] is None
    assert campaign["sending_without_approval"] == []
    assert read(engine, push_status.warnings) == []


# ------------------------------------------- sending without her word

def test_a_campaign_seen_sending_without_her_word_is_said(engine, approved,
                                                          tmp_path,
                                                          instantly):
    upload(engine, instantly, approved, tmp_path)
    status_seen(engine, 1)
    [warning] = read(engine, push_status.warnings)
    assert "Test Kampagne" in warning and "Active" in warning
    assert "without Dafina's word" in warning
    assert "Nothing was stopped" in warning
    [german] = read(engine, push_status.warnings, False)
    assert "Dafina fragen" in german
    # Her word given afterwards does not make it given before: still said.
    read(engine, push_status.approve_send, CAMPAIGN, "Dafina")
    assert len(read(engine, push_status.warnings)) == 1


def test_with_her_word_written_down_before_nothing_is_said(engine, approved,
                                                           tmp_path,
                                                           instantly):
    upload(engine, instantly, approved, tmp_path)
    given = read(engine, push_status.approve_send, CAMPAIGN, " Dafina ",
                 "Text geprüft, Testmail ok")
    assert given["approved_by"] == "Dafina"
    status_seen(engine, 1, at=given["approved_at"] + timedelta(minutes=5))
    assert read(engine, push_status.warnings) == []
    [campaign] = read(engine, push_status.campaigns)
    assert campaign["approval"]["note"] == "Text geprüft, Testmail ok"
    assert campaign["status_word"] == "Active"


def test_a_word_withdrawn_before_the_send_counts_no_more(engine, approved,
                                                         tmp_path,
                                                         instantly):
    upload(engine, instantly, approved, tmp_path)
    read(engine, push_status.approve_send, CAMPAIGN, "Dafina")
    assert read(engine, push_status.withdraw_send, CAMPAIGN, "Dafina") == 1
    status_seen(engine, 4, at=days_ago(-1))
    [warning] = read(engine, push_status.warnings)
    assert "Running Subsequences" in warning


def test_the_send_approval_starts_nothing(engine, approved, tmp_path,
                                          instantly):
    upload(engine, instantly, approved, tmp_path)
    asked = len(instantly.asked)
    read(engine, push_status.approve_send, CAMPAIGN, "Dafina")
    assert len(instantly.asked) == asked
    assert instantly.campaign["status"] == 0


@pytest.mark.parametrize("campaign, by, why", [
    ("c 1", "Dafina", "not a campaign id"),
    ("../x", "Dafina", "not a campaign id"),
    (CAMPAIGN, "  ", "--by"),
])
def test_the_send_approval_needs_a_campaign_and_a_name(engine, campaign, by,
                                                       why):
    with pytest.raises(push_status.ApprovalRefused, match=why):
        read(engine, push_status.approve_send, campaign, by)
    assert one(engine, "SELECT count(*) FROM send_approval") == 0


# ----------------------------------------- what the next lists know

def test_an_uploaded_person_is_on_a_list_till_the_mail_goes(
        engine, five, tmp_path, instantly):
    saved = one(engine, "INSERT INTO search (name, filters) VALUES "
                        "('Zona 30', '{}') RETURNING id")
    folder = tmp_path / export.FOLDER
    made = make(engine, folder, search_id=saved)
    found = approve(engine, made, tmp_path)
    upload(engine, instantly, found, tmp_path)
    # The same saved search, written again: uploaded counts all the same.
    again = make(engine, folder, name="Zona 30 b", search_id=saved)
    moved = {line[1]: line for line in rows_of(
        load_workbook(again["path"])["Schon auf einer Liste"])[1:]}
    assert again["counts"].get("sheet_send", 0) == 0
    reason = next(iter(moved.values()))
    assert any("Instantly: hochgeladen in Test Kampagne" in str(cell)
               for cell in reason)
    # Sent: written to.
    sent(engine, NINA, campaign=CAMPAIGN, at=days_ago(1))
    third = make(engine, folder, name="Zona 30 c", search_id=saved)
    assert third["counts"]["sheet_contacted"] == \
        again["counts"]["sheet_contacted"] + 1
    assert third["counts"]["sheet_listed"] == \
        again["counts"]["sheet_listed"] - 1


def test_a_bounce_on_the_domain_sends_the_row_to_be_looked_at(
        engine, five, tmp_path):
    sent(engine, "alt@gut-muster.example", event="bounced", at=days_ago(2))
    result = None
    with engine.begin() as connection:
        result = search.run(connection, search.parse_filters(
            {"profiles": ["it"], "region": {"mode": "codes",
                                            "codes": "30159"}}),
            exclusions.Context([]), profile="it")
    nina = next(row for row in result.rows if row.address == NINA)
    assert nina.sheet == "send"
    assert any(hint.startswith("Rückläufer auf dieser Domain (1, zuletzt ")
               for hint in nina.hints)
    kay = next(row for row in result.rows if row.address == KAY)
    assert not any("Rückläufer" in hint for hint in kay.hints)
    made = make(engine, tmp_path)
    control = {line[1]: line[2] for line in rows_of(
        load_workbook(made["path"])["Zur Kontrolle"])[1:]}
    assert "Rückläufer auf dieser Domain" in control["Nina Muster"]
