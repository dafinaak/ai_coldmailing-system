"""Phase 8, V3 and V6: an approved list uploaded into a campaign
(lead_engine/instantly_push.py; 22.12.2026).

What it promises: the writer asks Instantly two things only - a campaign,
and to add contacts - and nothing that makes, starts, pauses or deletes a
campaign; contacts go only into a Draft or a Paused campaign, checked
before every batch; a file changed after its approval goes nowhere; of a
contact only the address, the names, the firm and the Anrede go; batches of
at most 100, each with a key of its own, sent again with the same key when
no clear answer came; what Instantly took and what it left out is written
down; nobody is uploaded twice.

Instantly here is invented (FakeInstantly): nothing leaves this machine.
Every firm, person and address is invented; the domains end in ".example".
"""
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from lead_engine import exclusions, instantly_push, push_gate, review
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import engine, one, sql  # noqa: F401
from tests.test_lead_engine_export import five, make  # noqa: F401
from tests.test_lead_engine_review import (_no_anrede, approve, edited,
                                           written)

NINA = "nina@gut-muster.example"
KAY = "kay@kay-muster.example"
CAMPAIGN = "0d1e2f30-0000-4000-8000-00000000c0de"


class Answer:
    def __init__(self, status_code, found):
        self.status_code, self._found = status_code, found

    def json(self):
        return self._found


class FakeInstantly:
    """Instantly, invented: one campaign, its contacts, what it was asked."""

    def __init__(self, status=0, name="Test Kampagne"):
        self.campaign = {"id": CAMPAIGN, "name": name, "status": status}
        self.asked = []
        self.taken = {}
        self.in_workspace = set()
        self.add_answers = []      # scripted: an exception or (code, found)
        self.after_add = None      # called after each add that was taken
        self.answered = {}         # idempotency key: the first answer
        self.lose = 0              # answers taken but lost on the way

    def request(self, method, url, headers=None, timeout=None, json=None,
                params=None):
        path = url.removeprefix(instantly_push.BASE)
        self.asked.append((method, path, json))
        assert headers == {"Authorization": "Bearer test-key"}
        if method == "GET" and path == f"/campaigns/{CAMPAIGN}":
            return Answer(200, dict(self.campaign))
        if method == "GET" and path.startswith("/campaigns/"):
            return Answer(404, {"error": "not found"})
        if method == "POST" and path == "/leads/add":
            if self.add_answers:
                scripted = self.add_answers.pop(0)
                if isinstance(scripted, Exception):
                    raise scripted
                if scripted is not None:
                    return Answer(*scripted)
            key = json["idempotency_key"]
            if key not in self.answered:
                self._take(json, key)
            if self.lose:
                self.lose -= 1
                raise requests.ReadTimeout("the answer was lost")
            return Answer(200, self.answered[key])
        return Answer(405, {"error": "not described"})

    def _take(self, json, key):
        created, skipped = [], 0
        for index, lead in enumerate(json["leads"]):
            if lead["email"] in self.in_workspace:
                skipped += 1
                continue
            self.in_workspace.add(lead["email"])
            lead_id = f"lead-{len(self.taken) + 1}"
            self.taken[lead["email"]] = lead
            created.append({"index": index, "id": lead_id,
                            "email": lead["email"]})
        found = {"status": "success", "total_sent": len(json["leads"]),
                 "leads_uploaded": len(created),
                 "duplicated_leads": skipped, "in_blocklist": 0,
                 "created_leads": created}
        self.answered[key] = found
        if self.after_add:
            self.after_add(self)

    def adds(self):
        return [body for method, path, body in self.asked
                if path == "/leads/add"]


@pytest.fixture
def instantly():
    return FakeInstantly()


@pytest.fixture
def approved(engine, five, tmp_path):
    made = written(engine, tmp_path)
    found = approve(engine, made, tmp_path)
    found["path"] = made["path"]
    return found


def writer(fake, sleeps=None):
    return instantly_push.Writer(
        "test-key", session=fake,
        sleep=(sleeps.append if sleeps is not None else lambda _: None))


def upload(engine, fake, approved, tmp_path, context=None, by="Dafina",
           sleeps=None):
    return instantly_push.push(
        engine, writer(fake, sleeps), approved["review"], CAMPAIGN, by,
        tmp_path, context or exclusions.Context([]))


def rows(engine):
    return {row.address: row for row in sql(
        engine, "SELECT address, outcome, reason, batch, lead_id, engine "
                "FROM instantly_push_row ORDER BY id")}


# ------------------------------------------------------- the two questions

def test_the_writer_asks_two_things_and_nothing_else(instantly):
    made = writer(instantly)
    for method, question in (("POST", "/campaigns/{id}/activate"),
                             ("POST", "/campaigns/{id}/pause"),
                             ("POST", "/campaigns"),
                             ("DELETE", "/campaigns/{id}"),
                             ("PATCH", "/campaigns/{id}")):
        with pytest.raises(instantly_push.InstantlyRefused,
                           match="not one of its two questions"):
            made._ask(method, question, "/x")
    assert instantly.asked == []
    public = {name for name in dir(made) if not name.startswith("_")}
    assert public == {"ALLOWED", "campaign", "add"}


def test_no_word_of_starting_a_campaign_is_in_the_code():
    code = Path(instantly_push.__file__).read_text(encoding="utf-8")
    for word in ("/activate", "/pause", "/launch", "/start", '"DELETE"',
                 '"PATCH"'):
        assert word not in code


@pytest.mark.parametrize("campaign_id", ["", "../leads", "a b", "x" * 65,
                                         "c?status=1"])
def test_only_a_campaign_id_is_asked_for(instantly, campaign_id):
    with pytest.raises(instantly_push.PushRefused, match="not a campaign"):
        writer(instantly).campaign(campaign_id)
    assert instantly.asked == []


# -------------------------------------------------------------- an upload

def test_an_approved_list_goes_into_a_draft_campaign(engine, approved,
                                                     tmp_path, instantly):
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "done" and found["error"] is None
    assert found["campaign"]["status_word"] == "Draft"
    [sent] = instantly.adds()
    assert sent["campaign_id"] == CAMPAIGN
    assert sent["skip_if_in_workspace"] is True
    assert sent["verify_leads_on_import"] is False
    assert sent["idempotency_key"] == f"lead-engine-{found['push']}-1"
    by_address = {lead["email"]: lead for lead in sent["leads"]}
    assert set(by_address) == {NINA, KAY}
    # Five things of a contact, and nothing else (V13).
    assert by_address[NINA] == {
        "email": NINA, "first_name": "Nina", "last_name": "Muster",
        "company_name": "Gut Muster",
        "custom_variables": {"anrede": "Frau Muster"}}
    uploaded = rows(engine)
    assert {row.outcome for row in uploaded.values()} == {"uploaded"}
    assert {row.lead_id for row in uploaded.values()} == {"lead-1", "lead-2"}
    [(status, source)] = sql(engine, "SELECT status, source FROM "
                                     "campaign_status")
    assert (status, source) == (0, "push")
    [(by, done, counts)] = sql(engine, "SELECT pushed_by, status, counts "
                                       "FROM instantly_push")
    assert (by, done) == ("Dafina", "done")
    assert counts["rows"] == {"uploaded": 2}
    assert counts["instantly"]["leads_uploaded"] == 2


def test_the_anrede_put_right_in_the_file_is_the_one_sent(engine, five,
                                                          tmp_path,
                                                          instantly):
    from tests.test_lead_engine_review import line_of
    from lead_engine import export
    made = written(engine, tmp_path)

    def put_right(sheet, _):
        sheet.cell(line_of(sheet, "Kay Lang"),
                   export.KOPF.index("Anrede") + 1).value = "Herr Lang"
    edited(made["path"], put_right)
    found = approve(engine, made, tmp_path)
    upload(engine, instantly, found, tmp_path)
    assert instantly.taken[KAY]["custom_variables"] == {"anrede": "Herr Lang"}


@pytest.mark.parametrize("status", [1, 3, 4, -1, -2, -99])
def test_only_a_draft_or_a_paused_campaign_takes_contacts(
        engine, approved, tmp_path, status):
    fake = FakeInstantly(status=status)
    with pytest.raises(instantly_push.PushRefused,
                       match="only into a Draft or a Paused"):
        upload(engine, fake, approved, tmp_path)
    assert fake.adds() == []
    assert one(engine, "SELECT count(*) FROM instantly_push") == 0
    assert one(engine, "SELECT status FROM campaign_status") == status


def test_a_paused_campaign_takes_them(engine, approved, tmp_path):
    fake = FakeInstantly(status=2)
    assert upload(engine, fake, approved, tmp_path)["status"] == "done"


def test_a_file_changed_after_its_approval_goes_nowhere(engine, approved,
                                                        tmp_path, instantly):
    edited(approved["path"], _no_anrede)
    with pytest.raises(review.ReviewRefused, match="changed after"):
        upload(engine, instantly, approved, tmp_path)
    assert instantly.asked == []


def test_an_upload_needs_a_name(engine, approved, tmp_path, instantly):
    with pytest.raises(instantly_push.PushRefused, match="--by"):
        upload(engine, instantly, approved, tmp_path, by=" ")
    assert instantly.asked == []


def test_a_dry_run_reads_the_campaign_and_writes_nothing(engine, approved,
                                                         tmp_path,
                                                         instantly):
    found = instantly_push.plan(engine, writer(instantly),
                                approved["review"], CAMPAIGN, tmp_path,
                                exclusions.Context([]))
    assert found["counts"] == {"go": 2, "engine_going": 2}
    assert found["takes_contacts"] is True
    assert [method for method, *_ in instantly.asked] == ["GET"]
    for table in ("instantly_push", "instantly_push_row", "campaign_status"):
        assert one(engine, f"SELECT count(*) FROM {table}") == 0


# ---------------------------------------------------------- the batches

def test_batches_of_their_size_each_with_its_key(engine, approved, tmp_path,
                                                 instantly, monkeypatch):
    monkeypatch.setattr(instantly_push, "BATCH", 1)
    found = upload(engine, instantly, approved, tmp_path)
    keys = [body["idempotency_key"] for body in instantly.adds()]
    assert keys == [f"lead-engine-{found['push']}-1",
                    f"lead-engine-{found['push']}-2"]
    # The campaign is read before each batch.
    gets = [path for method, path, _ in instantly.asked if method == "GET"]
    assert len(gets) == 3
    assert found["counts"]["batches"] == 2


def test_a_campaign_started_on_the_way_stops_the_upload(
        engine, approved, tmp_path, instantly, monkeypatch):
    monkeypatch.setattr(instantly_push, "BATCH", 1)

    def started(fake):
        fake.campaign["status"] = 1
    instantly.after_add = started
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "stopped"
    assert "Active now" in found["error"]
    assert len(instantly.adds()) == 1
    outcomes = sorted(row.outcome for row in rows(engine).values())
    assert outcomes == ["pending", "uploaded"]
    statuses = [status for (status,) in sql(
        engine, "SELECT status FROM campaign_status ORDER BY id")]
    assert statuses == [0, 1]


def test_what_instantly_left_out_is_written_down(engine, approved, tmp_path,
                                                 instantly):
    instantly.in_workspace.add(KAY)
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "done"
    kay = rows(engine)[KAY]
    assert kay.outcome == "not_added"
    assert kay.reason == ("Instantly did not add it (in this batch in the "
                          "workspace already: 1)")
    assert rows(engine)[NINA].outcome == "uploaded"


def test_without_a_clear_answer_it_goes_again_with_the_same_key(
        engine, approved, tmp_path, instantly):
    instantly.add_answers = [requests.ConnectionError("x")] * 3
    sleeps = []
    found = upload(engine, instantly, approved, tmp_path, sleeps=sleeps)
    assert found["status"] == "failed"
    assert "run the upload again" in found["error"]
    assert sleeps == [2, 5]
    assert {row.reason for row in rows(engine).values()} == {
        instantly_push.UNCLEAR}
    again = upload(engine, instantly, approved, tmp_path)
    assert again["push"] == found["push"] and again["taken_up_again"]
    assert again["status"] == "done"
    keys = {body["idempotency_key"] for body in instantly.adds()}
    assert keys == {f"lead-engine-{found['push']}-1"}
    assert {row.outcome for row in rows(engine).values()} == {"uploaded"}


def test_an_answer_that_went_and_was_lost_is_taken_once(engine, approved,
                                                        tmp_path,
                                                        instantly):
    # Instantly takes the batch each time, but no answer arrives.
    instantly.lose = 3
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "failed" and len(instantly.taken) == 2
    again = upload(engine, instantly, approved, tmp_path)
    assert again["status"] == "done"
    # The same key: Instantly answers as the first time, and takes nobody
    # twice.
    assert {row.outcome for row in rows(engine).values()} == {"uploaded"}
    assert len(instantly.taken) == 2
    assert len({body["idempotency_key"] for body in instantly.adds()}) == 1


def test_a_refusal_is_written_down_and_sent_again_with_a_new_key(
        engine, approved, tmp_path, instantly):
    instantly.add_answers = [(402, {"error": "plan"})]
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "failed" and "402" in found["error"]
    assert {row.outcome for row in rows(engine).values()} == {"failed"}
    assert all(row.reason.startswith(instantly_push.REFUSED)
               for row in rows(engine).values())
    again = upload(engine, instantly, approved, tmp_path)
    assert again["status"] == "done" and again["push"] == found["push"]
    keys = [body["idempotency_key"] for body in instantly.adds()]
    assert keys == [f"lead-engine-{found['push']}-1",
                    f"lead-engine-{found['push']}-2"]


def test_too_many_questions_wait_and_ask_again(instantly):
    instantly.add_answers = [(429, {}), (503, {})]
    sleeps = []
    found = writer(instantly, sleeps).add(
        CAMPAIGN, [{"email": NINA, "custom_variables": {"anrede": "x"}}],
        "k-1")
    assert found["leads_uploaded"] == 1 and sleeps == [2, 5]


def test_an_answer_without_the_contacts_taken_is_not_clear(instantly):
    instantly.add_answers = [(200, {"status": "success"})]
    with pytest.raises(instantly_push.InstantlyUnclear):
        writer(instantly).add(CAMPAIGN, [{"email": NINA}], "k-1")


# ------------------------------------------------------- nobody twice

def test_a_list_uploaded_again_sends_nobody_twice(engine, approved,
                                                  tmp_path, instantly):
    upload(engine, instantly, approved, tmp_path)
    again = upload(engine, instantly, approved, tmp_path)
    assert again["status"] == "done" and not again["taken_up_again"]
    assert len(instantly.adds()) == 1
    reasons = {row.reason for row in sql(
        engine, "SELECT reason FROM instantly_push_row WHERE push_id = "
                ":push", push=again["push"])}
    assert all(reason.startswith("uploaded before") for reason in reasons)


def test_the_first_upload_of_our_engine_holds_the_rest(engine, approved,
                                                       tmp_path, instantly,
                                                       monkeypatch):
    monkeypatch.setattr(push_gate, "ENGINE_FIRST", 1)
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "done"
    assert sorted(row.outcome for row in rows(engine).values()) == [
        "held", "uploaded"]
    [sent] = instantly.adds()
    assert len(sent["leads"]) == 1


def test_an_upload_taken_up_again_keeps_its_share(engine, approved,
                                                  tmp_path, instantly,
                                                  monkeypatch):
    monkeypatch.setattr(push_gate, "ENGINE_FIRST", 2)
    monkeypatch.setattr(instantly_push, "BATCH", 1)
    instantly.add_answers = [None, (402, {})]
    found = upload(engine, instantly, approved, tmp_path)
    assert found["status"] == "failed"
    again = upload(engine, instantly, approved, tmp_path)
    # One went, one was refused: taken up again, the second still fits in
    # the share of two.
    assert again["status"] == "done"
    assert {row.outcome for row in rows(engine).values()} == {"uploaded"}


# ------------------------------------------------------- the last gate

def _row(address, anrede="Herr Muster"):
    return SimpleNamespace(address=address, anrede=anrede)


@pytest.mark.parametrize("batch, blocklist, why", [
    ([_row("info@gut-muster.example")], [], "firm's mailbox"),
    ([_row(NINA, anrede=" ")], [], "without an Anrede"),
    ([_row(NINA)], [{"email": NINA}], "blocked"),
    ([_row(NINA)], [{"domain": "gut-muster.example"}], "blocked"),
])
def test_the_last_gate_stops_a_batch(batch, blocklist, why):
    with pytest.raises(instantly_push.PushRefused, match=why):
        instantly_push.last_gate(batch, exclusions.Context(blocklist))


def test_the_last_gate_lets_a_good_batch_go():
    instantly_push.last_gate([_row(NINA)], exclusions.Context([]))
