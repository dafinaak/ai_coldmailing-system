"""What happened to the mails Instantly sent - read only (phase 6, V10,
21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. Instantly is never asked:
the network is a fake that answers the two questions of the reader and
fails the test on anything else.
"""
import pytest

from lead_engine import instantly_history as history
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, checks,  # noqa: F401
                                      engine, firm, head, sql)

CAMPAIGN = {"id": "c-1", "name": "IT-Dienstleister Test"}


def lead(email, status=1, contacted="2026-11-02T09:00:00.000Z", replies=0,
         replied=None, updated="2026-11-03T10:00:00.000Z", **more):
    return {"id": f"l-{email}", "email": email, "status": status,
            "timestamp_last_contact": contacted,
            "timestamp_updated": updated, "email_reply_count": replies,
            "timestamp_last_reply": replied, "first_name": "Jürgen",
            "company_name": "Beispiel GmbH", **more}


class FakeAnswer:
    def __init__(self, body, status=200):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class FakeInstantly:
    """Pages of campaigns and of their contacts; anything else fails."""

    def __init__(self, campaigns, leads, page=2):
        self.campaigns, self.leads, self.page = campaigns, leads, page
        self.asked = []

    def _slice(self, items, cursor):
        start = 0 if cursor is None else int(cursor)
        end = start + self.page
        return {"items": items[start:end],
                "next_starting_after": str(end) if end < len(items) else None}

    def request(self, method, url, headers=None, timeout=None, params=None,
                json=None):
        assert headers["Authorization"] == "Bearer test-key"
        self.asked.append((method, url))
        if method == "GET" and url == f"{history.BASE}/campaigns":
            return FakeAnswer(self._slice(self.campaigns,
                                          params.get("starting_after")))
        if method == "POST" and url == f"{history.BASE}/leads/list":
            assert json["limit"] <= 100
            return FakeAnswer(self._slice(self.leads[json["campaign"]],
                                          json.get("starting_after")))
        raise AssertionError(f"the reader asked {method} {url}")


# ------------------------------------------------------------ the reader

def test_the_reader_reads_every_page():
    network = FakeInstantly(
        [CAMPAIGN, {"id": "c-2"}, {"id": "c-3"}],
        {"c-1": [lead(f"a{n}@beispiel.example") for n in range(5)],
         "c-2": [], "c-3": []})
    reader = history.Reader("test-key", session=network)
    found = history.read(reader, ["c-1"])
    assert [campaign["id"] for campaign, _ in found] == ["c-1"]
    assert len(found[0][1]) == 5
    assert [m for m, _ in network.asked].count("POST") == 3


@pytest.mark.parametrize("method, path", [
    ("POST", "/campaigns"), ("POST", "/campaigns/c-1/activate"),
    ("DELETE", "/leads"), ("PATCH", "/campaigns/c-1"), ("POST", "/leads"),
    ("GET", "/leads/list")])
def test_the_reader_cannot_change_anything(method, path):
    reader = history.Reader("test-key", session=FakeInstantly([], {}))
    with pytest.raises(history.InstantlyRefused):
        reader._ask(method, path)


def test_without_a_key_nothing_is_asked():
    with pytest.raises(history.InstantlyRefused):
        history.Reader("", session=FakeInstantly([], {}))


def test_a_campaign_that_does_not_exist_is_refused():
    reader = history.Reader("test-key",
                            session=FakeInstantly([CAMPAIGN], {"c-1": []}))
    with pytest.raises(history.InstantlyRefused):
        history.read(reader, ["c-9"])


def test_an_answer_that_is_not_a_list_is_refused():
    class Broken(FakeInstantly):
        def request(self, *args, **kwargs):
            return FakeAnswer({"error": "nope"})
    reader = history.Reader("test-key", session=Broken([], {}))
    with pytest.raises(history.InstantlyRefused):
        reader.campaigns()


# ------------------------------------------------------------ the events

def test_what_happened_to_a_contact():
    assert [e for e, _ in history.events_of(lead("a@b.example"))] == ["sent"]
    assert [e for e, _ in history.events_of(
        lead("a@b.example", status=-1))] == ["sent", "bounced"]
    assert [e for e, _ in history.events_of(
        lead("a@b.example", replies=1,
             replied="2026-11-04T08:00:00Z"))] == ["sent", "replied"]
    assert [e for e, _ in history.events_of(
        lead("a@b.example", status=-2))] == ["sent", "unsubscribed"]
    assert history.events_of(lead("a@b.example", contacted=None)) == []


def store(engine, leads, campaign=CAMPAIGN):
    with engine.begin() as connection:
        before = history.guard(connection)
        numbers = history.store(connection, campaign, leads, "instantly-test")
        assert history.guard(connection) == before
    return numbers


def test_a_bounce_makes_the_address_bounced_for_good(engine):
    uid = firm(engine, "Beispiel GmbH", "beispiel.example")
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="valid")
    numbers = store(engine, [lead("JM@beispiel.example", status=-1)])
    assert numbers["addresses_made_bounced"] == 1
    row = addresses(engine)["jm@beispiel.example"]
    assert (row.status, row.checked_by) == ("bounced", "instantly")
    [check] = checks(engine)
    assert (check.checker, check.outcome, check.run_key) == \
        ("instantly", "bounced", "instantly-test")
    events = sql(engine, "SELECT event, email_id, firma_uid, raw FROM "
                         "send_event ORDER BY event")
    assert [e.event for e in events] == ["bounced", "sent"]
    assert {e.firma_uid for e in events} == {uid}
    # Only the fields used are kept, not the name or the company.
    assert "first_name" not in events[0].raw
    assert "company_name" not in events[0].raw


def test_a_second_reading_adds_nothing(engine):
    leads = [lead("a@beispiel.example", status=-1),
             lead("b@beispiel.example", status=-2),
             lead("c@beispiel.example", replies=2,
                  replied="2026-11-05T08:00:00Z")]
    store(engine, leads)
    count = len(sql(engine, "SELECT id FROM send_event"))
    numbers = store(engine, [dict(l, timestamp_updated="2026-12-01T00:00:00Z")
                             for l in leads])
    assert len(sql(engine, "SELECT id FROM send_event")) == count == 6
    assert numbers.get("bounced_new", 0) == 0
    assert numbers["address_not_in_lead_engine"] == 3


def test_an_address_that_comes_later_is_marked_at_the_next_reading(engine):
    store(engine, [lead("jm@beispiel.example", status=-1)])
    uid = firm(engine, "Beispiel GmbH", "beispiel.example")
    person = head(engine, uid, "Jürgen", "Müller")
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="valid")
    store(engine, [lead("jm@beispiel.example", status=-1)])
    assert addresses(engine)["jm@beispiel.example"].status == "bounced"
    assert len(checks(engine)) == 1


# ------------------------------------- the hourly look (phase 9, V10)

def test_the_hourly_look_reads_only_the_campaigns_and_their_status(engine):
    fake = FakeInstantly([{**CAMPAIGN, "status": 0},
                          {"id": "c-2", "name": "Zweite", "status": 1}],
                         {})
    reader = history.Reader("test-key", session=fake)
    with engine.begin() as connection:
        numbers = history.note_statuses(connection, reader)
    assert numbers == {"campaigns": 2, "status_changed": 2}
    assert {method for method, _ in fake.asked} == {"GET"}
    assert sql(engine, "SELECT campaign_id, status, source FROM "
                       "campaign_status ORDER BY campaign_id") == [
        ("c-1", 0, "status"), ("c-2", 1, "status")]
    # Seen again unchanged: nothing is written. Changed: one row more.
    fake.campaigns[0]["status"] = 1
    with engine.begin() as connection:
        assert history.note_statuses(connection, reader) == {
            "campaigns": 2, "status_changed": 1}
    assert len(sql(engine, "SELECT * FROM campaign_status")) == 3
    assert sql(engine, "SELECT * FROM send_event") == []
