"""Phase 4, step 6: the AI for the pages the rules read without a sure head
(lead_engine/impressum_ai.py; 21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, V6. The AI here is a fake:
no question leaves this machine and nothing is paid. What the tests guard:

- the AI is not asked when the rules suffice, nor for a page with no text,
  no Impressum or a template name;
- a dry run counts the pages and what they cost, and asks nothing;
- a run needs a budget, and stops when it is spent; a larger one goes on;
- its answer goes through the rules' checks: an invented name is not
  taken, no Prokurist becomes a head;
- a page asked once is never asked again, also a refused one;
- a refused key stops the run at once; three questions without an answer
  stop it too;
- the rules' rows and everything else stay as they were; the comparison of
  step 9 counts only the rules.

Every firm, person and address here is invented.
"""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from lead_engine import impressum_ai, impressum_nlp, impressum_rules, pages
from lead_engine import impressum_command as command
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, reports, run, sql, url, website)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
COST = impressum_ai.cost(1000, 200)        # what the fake bills a question


def impressum(*blocks):
    return ("<html><body><h1>Impressum</h1><p>Angaben gemäß § 5 DDG</p>"
            + "".join(blocks) + "</body></html>")


SURE = impressum("<p>Beispiel Systemhaus GmbH<br>Lindenstraße 5<br>"
                 "30159 Hannover</p>", "<p>Geschäftsführer: Jörg Weiß</p>",
                 "<p>Amtsgericht Hannover HRB 123456</p>")
TWO_OWNERS = impressum("<p>Lukas Beispiel<br>Erika Muster<br>Lindenweg 3<br>"
                       "30159 Hannover</p>", "<p>Telefon: 0511 98765</p>",
                       "<p>E-Mail: lukas.beispiel@beta.de</p>")
NO_HEAD = impressum("<p>Gamma Netzwerke GmbH<br>Ahornweg 7<br>30159 "
                    "Hannover</p>", "<p>Ansprechpartnerin: Erika Muster</p>",
                    "<p>Amtsgericht Hannover HRB 654321</p>")
TEMPLATE = impressum("<p>Max Mustermann<br>Musterstraße 1<br>30159 "
                     "Hannover</p>")
NOBODY = {"personen": [], "mail_domain": None}


def person(first, last, role=None):
    return {"vorname": first, "nachname": last, "rolle": role,
            "linkedin": None}


class FakeAi:
    """Answers as the API does, by the domain the question names; counts
    every question. An answer may be an error to raise, or (stop reason,
    answer)."""

    def __init__(self):
        self.answers = {}
        self.asked = []
        self.messages = self

    def create(self, **request):
        self.asked.append(request)
        domain = request["messages"][0]["content"].split(
            "Webseiten-Domain: ")[1].split("\n")[0]
        answer = self.answers.get(domain, NOBODY)
        if isinstance(answer, Exception):
            raise answer
        stop, answer = answer if isinstance(answer, tuple) else (
            "end_turn", answer)
        return SimpleNamespace(
            stop_reason=stop,
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=json.dumps(answer))])

    def domains(self):
        return [request["messages"][0]["content"].split(
            "Webseiten-Domain: ")[1].split("\n")[0]
            for request in self.asked]


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(impressum_ai, "client", fake)
    impressum_ai.reset(None)
    yield fake
    impressum_ai.reset(None)


def a_page(url, domain, html):
    engine = __import__("sqlalchemy").create_engine(url)
    try:
        with engine.begin() as connection:
            pages.store(connection, pages.Page(
                domain=domain, url=f"https://{domain}/impressum",
                kind="impressum", origin="live", html=html, fetched_at=NOV))
    finally:
        engine.dispose()


def firm_with_page(url, number, domain, html):
    website(url, number, domain)
    a_page(url, domain, html)
    return f"f-{number:012x}"


def read_with_the_rules(reports):
    code, _ = run(reports, "read")
    assert code == command.DONE


def status_error(kind, status):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return kind("refused", response=httpx.Response(status, request=request),
                body=None)


def connection_error():
    return anthropic.APIConnectionError(request=httpx.Request(
        "POST", "https://api.anthropic.com/v1/messages"))


# ------------------------------------------------------------ who is asked

def test_a_dry_run_counts_what_goes_to_the_ai_and_asks_nothing(
        url, reports, backups, ai, capsys):
    firm_with_page(url, 1, "alpha.de", SURE)
    firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    firm_with_page(url, 3, "gamma.de", NO_HEAD)
    firm_with_page(url, 4, "delta.de", TEMPLATE)
    website(url, 5, "ohne-seite.de")
    read_with_the_rules(reports)
    code, report = run(reports, "ai", "--all", "--dry-run")
    assert code == command.DONE
    params = report["params"]
    assert (params["targets"], params["with_page"], params["sure"],
            params["no_use_asking"], params["to_ask"]) == (5, 4, 1, 1, 2)
    assert params["model"] == "claude-haiku-5-5"
    assert 0 < params["estimated_usd"] < 0.01
    assert report["steps"] == 2
    assert ai.asked == [] and backups == [1]     # the read run's backup only
    out = capsys.readouterr().out
    assert "at most about" in out and "--budget-usd" in out


def test_a_page_not_read_with_these_rules_is_not_asked(url, reports, ai):
    firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    code, report = run(reports, "ai", "--all", "--dry-run")
    assert report["params"]["not_read_yet"] == 1
    assert report["params"].get("to_ask", 0) == 0


def test_the_ai_is_not_asked_when_the_rules_suffice(url, reports, backups,
                                                     ai):
    firm_with_page(url, 1, "alpha.de", SURE)
    firm_with_page(url, 4, "delta.de", TEMPLATE)
    read_with_the_rules(reports)
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.DONE
    assert ai.asked == [] and report["status"] == "done"
    assert report["progress"].get("done", 0) == 0


def test_an_ai_run_needs_a_budget_and_a_zone_or_all(url, reports, backups,
                                                    ai, capsys):
    firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    read_with_the_rules(reports)
    assert command.main(["ai", "--all"]) == command.FAILED
    assert "needs Dafina's word and a budget" in capsys.readouterr().err
    assert command.main(["ai"]) == command.FAILED
    assert "needs --all" in capsys.readouterr().err
    assert ai.asked == []


# ------------------------------------------------------------- the answer

def test_the_ais_heads_are_checked_and_written(url, reports, backups, ai):
    uid = firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    read_with_the_rules(reports)
    rules_row = sql(url, "SELECT * FROM source_record WHERE source = "
                         "'impressum'")
    ai.answers["beta.de"] = {"personen": [
        person("Lukas", "Beispiel"), person("Peter", "Erfunden",
                                            "Geschäftsführer")],
        "mail_domain": None}
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.DONE and report["others_unchanged"]
    counts = report["counts"]
    assert (counts["asked"], counts["ai_heads"], counts["persons_added"],
            counts["emails_added_personal"]) == (1, 1, 1, 1)
    assert counts[f"ai_left_out: {impressum_rules.NOT_ON_PAGE}"] == 1
    assert report["spent_usd"] == pytest.approx(COST)
    found = sql(url, "SELECT * FROM person WHERE firma_uid = :uid", uid=uid)
    assert [(p.full_name, p.role_group, p.found_on) for p in found] == [
        ("Lukas Beispiel", "owner", "impressum")]
    (mail,) = sql(url, "SELECT * FROM email")
    assert (mail.address, mail.kind, mail.person_id) == (
        "lukas.beispiel@beta.de", "personal", found[0].id)
    rows = {row.raw["method"]: row for row in sql(
        url, "SELECT * FROM source_record WHERE source = 'impressum'")}
    assert rows["rules"] == rules_row[0]                  # left as it was
    kept = rows["ai"].raw
    assert kept["answer"] == ai.answers["beta.de"]
    assert (kept["model"], kept["input_tokens"], kept["output_tokens"]) == (
        "claude-haiku-5-5", 1000, 200)
    assert rows["ai"].source_id.endswith("#ai")
    assert [p["full_name"] for p in kept["reading"]["persons"]] == [
        "Lukas Beispiel"]
    assert kept["reading"]["unsure"] == []


def test_the_question_is_the_old_chains_and_only_the_legal_part(
        url, reports, backups, ai):
    firm_with_page(url, 3, "gamma.de", NO_HEAD.replace(
        "</body>", "<p>Webdesign: Max Webber</p></body>"))
    read_with_the_rules(reports)
    sql(url, "UPDATE company SET legal_name = 'Gamma Netzwerke GmbH'")
    run(reports, "ai", "--all", "--budget-usd", "1")
    (request,) = ai.asked
    from pipeline.sources.impressum import SYSTEM_AUFTRAG
    assert request["system"] == SYSTEM_AUFTRAG
    assert (request["model"], request["max_tokens"]) == (
        "claude-haiku-5-5", 16000)
    assert request["output_config"]["effort"] == "medium"
    assert request["output_config"]["format"]["schema"] == (
        impressum_ai.SCHEMA)
    asked = request["messages"][0]["content"]
    assert asked.startswith("Firma: Gamma Netzwerke GmbH\n"
                            "Webseiten-Domain: gamma.de\n\nImpressums-Text:")
    assert "Ansprechpartnerin: Erika Muster" in asked
    assert "Max Webber" not in asked


def test_no_contact_person_becomes_a_head_and_nothing_is_written(
        url, reports, backups, ai):
    uid = firm_with_page(url, 3, "gamma.de", NO_HEAD)
    read_with_the_rules(reports)
    ai.answers["gamma.de"] = {"personen": [
        person("Erika", "Muster", "Ansprechpartnerin")], "mail_domain": None}
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.DONE
    assert report["counts"]["ai_found_no_head"] == 1
    assert not sql(url, "SELECT * FROM person WHERE firma_uid = :uid",
                   uid=uid)
    (row,) = sql(url, "SELECT raw FROM source_record WHERE "
                      "raw->>'method' = 'ai'")
    assert impressum_ai.NO_HEAD_EITHER in row.raw["reading"]["unsure"]


def test_a_page_is_never_asked_twice(url, reports, backups, ai):
    firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    read_with_the_rules(reports)
    ai.answers["beta.de"] = {"personen": [person("Lukas", "Beispiel")],
                             "mail_domain": None}
    run(reports, "ai", "--all", "--budget-usd", "1")
    code, report = run(reports, "ai", "--all", "--budget-usd", "1",
                       "--again")
    assert code == command.DONE and report["others_unchanged"]
    assert len(ai.asked) == 1
    counts = report["counts"]
    assert counts["answered_before"] == 1 and "asked" not in counts
    assert counts["records_unchanged"] == 1 and report["spent_usd"] == 0


def test_a_refusal_is_kept_and_not_asked_again(url, reports, backups, ai):
    uid = firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    read_with_the_rules(reports)
    ai.answers["beta.de"] = ("refusal", NOBODY)
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.DONE and report["counts"]["refused"] == 1
    (row,) = sql(url, "SELECT raw FROM source_record WHERE "
                      "raw->>'method' = 'ai'")
    assert row.raw["refused"] and row.raw["answer"] is None
    assert not sql(url, "SELECT * FROM person WHERE firma_uid = :uid",
                   uid=uid)
    run(reports, "ai", "--all", "--budget-usd", "1", "--again")
    assert len(ai.asked) == 1


# ------------------------------------------------------------- the budget

def test_the_budget_stops_the_run_and_a_larger_one_goes_on(
        url, reports, backups, ai, capsys):
    for number, domain in enumerate(("a.de", "b.de", "c.de"), 1):
        firm_with_page(url, number, domain, TWO_OWNERS)
    read_with_the_rules(reports)
    code, report = run(reports, "ai", "--all", "--budget-usd",
                       str(COST * 1.5))
    assert code == command.NOT_FINISHED and report["status"] == "running"
    assert len(ai.asked) == 2                 # the second one passes it
    assert "the budget of" in report["ai_stopped"]
    assert "stopped: the budget of" in capsys.readouterr().out
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.DONE
    assert ai.domains() == ["a.de", "b.de", "c.de"]
    assert report["spent_usd"] == pytest.approx(3 * COST)


def test_a_refused_key_stops_the_run_at_once(url, reports, backups, ai,
                                             capsys):
    for number, domain in enumerate(("a.de", "b.de"), 1):
        firm_with_page(url, number, domain, TWO_OWNERS)
    read_with_the_rules(reports)
    ai.answers["a.de"] = status_error(anthropic.AuthenticationError, 401)
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.FAILED and report["status"] == "running"
    assert len(ai.asked) == 1
    assert "401" in report["ai_stopped"]
    assert impressum_ai.NO_KEY in report["ai_stopped"]
    assert not sql(url, "SELECT * FROM source_record WHERE "
                        "raw->>'method' = 'ai'")


def test_three_questions_without_an_answer_stop_the_run(url, reports, backups,
                                                        ai):
    for number, domain in enumerate(("a.de", "b.de", "c.de", "d.de"), 1):
        firm_with_page(url, number, domain, TWO_OWNERS)
        ai.answers[domain] = connection_error()
    read_with_the_rules(reports)
    ai.answers["b.de"] = status_error(anthropic.InternalServerError, 529)
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert code == command.NOT_FINISHED
    assert ai.domains() == ["a.de", "b.de", "c.de"]
    assert "did not answer 3 times in a row" in report["ai_stopped"]


# ------------------------------------------------------- what stays alone

def test_compare_counts_only_the_rules_readings(url, reports, backups, ai):
    uid = firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    sql(url, "INSERT INTO person (firma_uid, full_name, name_key, role, "
             "role_group, found_on) VALUES (:uid, 'Lukas Beispiel', "
             "'lukas beispiel', 'Inhaber', 'owner', 'history')", uid=uid)
    read_with_the_rules(reports)
    ai.answers["beta.de"] = {"personen": [person("Lukas", "Beispiel")],
                             "mail_domain": None}
    run(reports, "ai", "--all", "--budget-usd", "1")
    engine = __import__("sqlalchemy").create_engine(url)
    try:
        with engine.begin() as connection:
            found = command.compare(connection)
    finally:
        engine.dispose()
    assert found["counts"]["rules_found_nobody"] == 1
    assert found["same_head_percent"] == 0.0


# ------------------------------------------------- without the database

def test_a_page_with_two_firms_gets_its_heads_but_keeps_its_doubt():
    html = impressum("<p>Beispiel Systemhaus GmbH<br>Lindenstraße 5<br>"
                     "30159 Hannover</p>",
                     "<p>Geschäftsführer: Jörg Weiß</p>",
                     "<p>Amtsgericht Hannover HRB 123456</p>")
    reading = impressum_nlp.read(html, "beispiel.de")
    reading.unsure = [impressum_rules.SEVERAL_FIRMS,
                      impressum_rules.ROLE_BETWEEN_NAMES]
    checked, may_write, numbers = impressum_ai.apply(reading, html, {
        "personen": [person("Jörg", "Weiß", "Geschäftsführer")]})
    assert may_write and numbers["ai_heads"] == 1
    assert checked.unsure == [impressum_rules.SEVERAL_FIRMS]


def test_an_answer_of_another_shape_breaks_nothing():
    reading = impressum_nlp.read(TWO_OWNERS, "beta.de")
    checked, may_write, numbers = impressum_ai.apply(reading, TWO_OWNERS, {
        "personen": ["Lukas Beispiel", {"vorname": "Lukas", "nachname":
                                        "Beispiel", "rolle": 7}]})
    assert [p.full_name for p in checked.persons] == ["Lukas Beispiel"]
    assert may_write
    checked, may_write, _ = impressum_ai.apply(reading, TWO_OWNERS, None)
    assert checked.persons == [] and not may_write
    assert impressum_ai.NO_HEAD_EITHER in checked.unsure


def test_a_legal_part_too_long_is_not_sent(url, reports, backups, ai,
                                           monkeypatch):
    firm_with_page(url, 2, "beta.de", TWO_OWNERS)
    read_with_the_rules(reports)
    monkeypatch.setattr(impressum_ai, "LONGEST", 50)
    code, report = run(reports, "ai", "--all", "--dry-run")
    assert report["params"]["too_long"] == 1
    code, report = run(reports, "ai", "--all", "--budget-usd", "1")
    assert report["counts"]["too_long"] == 1 and ai.asked == []


def test_the_key_comes_from_the_environment_or_dot_env(tmp_path,
                                                       monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nANTHROPIC_API_KEY='sk-test-invented'\n",
                   encoding="utf-8")
    monkeypatch.setattr(impressum_ai, "ENV_FILE", env)
    assert impressum_ai.api_key() == "sk-test-invented"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-from-env")
    assert impressum_ai.api_key() == "sk-test-from-env"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(impressum_ai, "ENV_FILE", tmp_path / "none")
    assert impressum_ai.api_key() is None


def test_without_a_key_the_ai_is_not_ready(monkeypatch):
    monkeypatch.setattr(impressum_ai, "client", None)
    monkeypatch.setattr(impressum_ai, "_client", lambda: SimpleNamespace(
        api_key=None, auth_token=None, credentials=None))
    assert impressum_ai.ready() == impressum_ai.NO_KEY

