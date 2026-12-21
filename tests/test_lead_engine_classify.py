"""Who is judged for what, and how (phase 5, steps 7 and 8, 21.12.2026).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V7 and V8. Every firm and
page here is invented; the AI and the sentence model are fakes - nothing is
paid, no model is loaded.

What the tests guard (the proofs of steps 7 and 8):

- the hard rules answer as the old chain's, on the old chain's own cases;
- the first stage never says "yes";
- the AI is not asked when the first stage says "no", nor for a firm judged
  before;
- the budget stops the run;
- an unreadable answer is "unsure";
- the automation check follows a "yes", only.
"""
from datetime import datetime, timezone
import json
import math
import re
from types import SimpleNamespace

import anthropic
import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import classify, classify_ai, discovery, pages, profiles
from pipeline import branchen_filter, website
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_branchen_filter import (DAFINAS_SOFTWAREFAELLE,
                                        OLIVERS_BESCHWERDEFAELLE)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
A, B, C = "f-00000000000a", "f-00000000000b", "f-00000000000c"
TEXT = ("Wir betreuen die IT von kleinen und mittleren Unternehmen in "
        "Hannover: Netzwerke, Server, Arbeitsplätze und Managed Services. "
        "Unser Systemhaus bietet IT-Support und Wartung für Ihre "
        "Infrastruktur, schnell und persönlich, seit 1998. ") * 2
YES = {"passt": True, "typ": "IT-Systemhaus", "grund": "betreut IT"}
NO = {"passt": False, "typ": "Softwarehaus", "grund": "eigene Software"}
CLEAN = {"einstufung": "keine_automation", "belege": "nur IT-Betreuung"}


class FakeAi:
    """Answers by the firm the question names and by the question's kind;
    counts every question."""

    def __init__(self):
        self.industry, self.automation, self.asked = {}, {}, []
        self.messages = self

    def create(self, **request):
        self.asked.append(request)
        name = re.match(r"Firma: (.*)", request["messages"][0]["content"]
                        ).group(1)
        automation = request["system"] == profiles.AUTOMATION_QUESTION
        answer = (self.automation if automation else self.industry).get(
            name, CLEAN if automation else YES)
        if isinstance(answer, Exception):
            raise answer
        stop, answer = answer if isinstance(answer, tuple) else (
            "end_turn", answer)
        return SimpleNamespace(
            stop_reason=stop,
            usage=SimpleNamespace(input_tokens=2000, output_tokens=300),
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=answer
                                     if isinstance(answer, str)
                                     else json.dumps(answer))])

    def names(self):
        return [re.match(r"Firma: (.*)", r["messages"][0]["content"]
                         ).group(1) for r in self.asked]


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(classify_ai, "client", fake)
    classify_ai.reset(None)
    yield fake
    classify_ai.reset(None)


@pytest.fixture
def model(monkeypatch):
    """A sentence model in two dimensions: a page part that names a
    "Systemhaus" is close to every description, any other far."""
    def encode(model_name, texts):
        found = [[1.0, 0.0]]
        for part in texts[1:]:
            close = 0.9 if "Systemhaus" in part else 0.1
            found.append([close, math.sqrt(1 - close * close)])
        return found
    monkeypatch.setattr(classify, "encode", encode)


@pytest.fixture
def engine(migrated_database):
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


def sql(engine, query, **values):
    with engine.begin() as connection:
        result = connection.execute(sa.text(query), values)
        return result.all() if result.returns_rows else None


def firm(engine, uid, domain, name="Beispiel Systemhaus", profile="it",
         postcode="30159", categories=None, **fields):
    names = ", ".join(["firma_uid", "kennung", "domain", "trading_name",
                       "postcode", *fields])
    marks = ", ".join([":uid", ":kennung", ":domain", ":name", ":postcode",
                       *(f":{f}" for f in fields)])
    sql(engine, f"INSERT INTO company ({names}) VALUES ({marks})", uid=uid,
        kennung=domain or uid, domain=domain, name=name, postcode=postcode,
        **fields)
    if profile:
        raw = {"name": name, "profiles": {profile: "test"},
               "taxonomy": {"primary": "information_technology_company",
                            "alternates": categories or []}}
        sql(engine, "INSERT INTO source_record (source, source_id, firma_uid, "
                    "domain, postcode, raw) VALUES ('overture', :id, :uid, "
                    ":domain, :postcode, CAST(:raw AS jsonb))",
            id=f"place-{uid}", uid=uid, domain=domain, postcode=postcode,
            raw=json.dumps(raw))


def home(engine, domain, body=TEXT):
    html = (f"<html><head><style>p {{color: red}}</style><script>var x = 1;"
            f"</script></head><body><h1>Willkommen</h1><p>{body}</p>"
            f"</body></html>")
    with engine.begin() as connection:
        pages.store(connection, pages.Page(
            domain=domain, url=f"https://{domain}/", kind="home",
            origin="live", html=html, fetched_at=NOV))


def judged(engine, uid, profile, result, method="history", version=1):
    sql(engine, "INSERT INTO profile_result (firma_uid, profile, "
                "profile_version, result, method) VALUES (:uid, :profile, "
                ":version, :result, :method)", uid=uid, profile=profile,
        version=version, result=result, method=method)


def results(engine):
    return {(row.firma_uid, row.profile): (row.result, row.method)
            for row in sql(engine, "SELECT * FROM profile_result")}


def evidence(engine, uid, profile):
    return sql(engine, "SELECT evidence FROM profile_result WHERE firma_uid "
                       "= :uid AND profile = :profile", uid=uid,
               profile=profile)[0][0]


def run(engine, codes=None, keys=None, budget=1.0, again=False):
    with engine.begin() as connection:
        job = classify.plan(connection, codes, keys)
    classify_ai.reset(budget)
    classify.reset()
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, kind=classify.KIND,
        again=again, sources=(classify.SOURCE,), guard=classify.guard,
        should_stop=classify_ai.should_stop)
    assert report["others_unchanged"], report
    return report


# ------------------------------------------------------------ the page

def test_the_text_is_what_the_old_chain_reads():
    html = ("<html><head><script>alert(1)</script><style>b{}</style></head>"
            "<body><h1>IT  Service</h1>\n<p>Netzwerke <b>und</b> Server</p>"
            "<noscript>bitte JS</noscript></body></html>")
    assert classify.visible_text(html) == website._sichtbarer_text(html)
    assert classify.visible_text("<p>B&uuml;ro &amp; IT</p>") == "Büro & IT"
    assert len(classify.visible_text("<p>" + "x " * 9000 + "</p>")) == 5000


# ---------------------------------------------------------- hard rules

@pytest.mark.parametrize("name, categories", [
    *OLIVERS_BESCHWERDEFAELLE, *DAFINAS_SOFTWAREFAELLE,
    ("Muster IT GmbH", ["IT-Berater"]),
    ("Eulah IT - Systemhaus für Digitalisierung, Software & IT",
     ["IT-Dienstleister", "Computerservice"]),
    ("Muster GmbH Zweigstelle Hannover", ["IT-Berater"]),
])
def test_the_hard_rules_answer_as_the_old_chains(name, categories):
    old = branchen_filter.harter_ausschluss({"name": name,
                                             "categories": categories})
    found = classify.hard_no(profiles.DEFINED[("it", 1)],
                             {"names": [name], "categories": categories})
    assert (found or {}).get("typ") == old


def test_every_name_of_a_firm_is_checked():
    group = {"names": ["Beispiel IT", "Beispiel IT GmbH Niederlassung Nord"],
             "categories": []}
    found = classify.hard_no(profiles.DEFINED[("it", 1)], group)
    assert (found["typ"], found["word"]) == ("niederlassung",
                                             "niederlassung")


# ------------------------------------------------------- the question

def test_the_question_is_put_as_the_old_chain_puts_it():
    asked = []

    class Ki:
        def frage(self, system, prompt):
            asked.append((system, prompt))
            return json.dumps(YES)
    firm_old = {"name": "Beispiel IT", "website": "https://beispiel.de/",
                "categories": ["IT-Berater", "Softwareentwickler/-hersteller"]}
    branchen_filter.firma_bewerten(firm_old, TEXT * 20, Ki())
    branchen_filter.ist_wettbewerber(firm_old, TEXT * 20, Ki())
    group = {"name": "Beispiel IT", "website": "https://beispiel.de/",
             "categories": firm_old["categories"], "text": TEXT * 20}
    assert asked[0] == (profiles.IT_QUESTION, classify_ai.industry_prompt(
        profiles.DEFINED[("it", 1)], group))
    assert asked[1] == (profiles.AUTOMATION_QUESTION,
                        classify_ai.automation_prompt(
                            profiles.DEFINED[(profiles.AUTOMATION, 1)],
                            group))


# ------------------------------------------------------------- who

def test_a_new_firm_is_judged_and_the_automation_check_follows(engine, ai):
    firm(engine, A, "beispiel.de")
    home(engine, "beispiel.de")
    report = run(engine)
    assert report["status"] == "done"
    assert results(engine) == {(A, "it"): ("yes", "ai"),
                               (A, profiles.AUTOMATION): ("yes", "ai")}
    assert report["counts"]["asked"] == 2
    kept = evidence(engine, A, "it")
    assert kept["answer"] == YES and kept["model"] == classify_ai.MODEL
    assert kept["input_tokens"] == 2000 and kept["cost_usd"] > 0
    assert kept["home"]["url"] == "https://beispiel.de/"
    assert kept["score"] is None             # no threshold yet: no stage 1
    assert "Systemhaus bietet" in ai.asked[0]["messages"][0]["content"]
    assert "var x" not in ai.asked[0]["messages"][0]["content"]


def test_no_automation_check_without_a_yes(engine, ai):
    firm(engine, A, "beispiel.de")
    home(engine, "beispiel.de")
    ai.industry["Beispiel Systemhaus"] = NO
    run(engine)
    assert results(engine) == {(A, "it"): ("no", "ai")}
    assert len(ai.asked) == 1


def test_a_hard_rule_says_no_without_a_page_and_without_the_ai(engine, ai):
    firm(engine, A, "beispiel.de", name="Beispiel IT Niederlassung Hannover")
    run(engine)
    assert results(engine) == {(A, "it"): ("no", "rules")}
    assert evidence(engine, A, "it")["word"] == "niederlassung"
    assert ai.asked == []


def test_without_a_home_page_the_firm_waits(engine, ai):
    firm(engine, A, "beispiel.de")
    report = run(engine)
    assert results(engine) == {}
    assert report["counts"]["waiting: no home page"] == 1
    assert ai.asked == []
    home(engine, "beispiel.de", body="Willkommen")
    report = run(engine, again=True)
    assert report["counts"]["waiting: little text on the home page"] == 1


def test_a_firm_judged_before_is_not_asked_again(engine, ai):
    firm(engine, A, "alt.de")
    judged(engine, A, "it", "yes")
    judged(engine, A, profiles.AUTOMATION, "yes")
    firm(engine, B, "neu.de")
    home(engine, "alt.de")
    home(engine, "neu.de")
    with engine.begin() as connection:
        job = classify.plan(connection)
    assert [uid for uid, _ in job.steps] == [B]
    assert job.params["judged_by_the_old_chain"] == 1
    run(engine)
    assert ai.names() == ["Beispiel Systemhaus"] * 2
    asked = len(ai.asked)
    report = run(engine, again=True)
    assert len(ai.asked) == asked
    assert report["counts"]["judged_before"] == 1


def test_an_old_yes_brings_the_automation_check(engine, ai):
    firm(engine, A, "alt.de")
    judged(engine, A, "it", "yes")
    home(engine, "alt.de")
    run(engine)
    assert results(engine)[(A, profiles.AUTOMATION)] == ("yes", "ai")
    assert len(ai.asked) == 1


def test_a_merged_firm_is_judged_with_its_primary(engine, ai):
    firm(engine, A, None, name="Beispiel Systemhaus", profile=None)
    firm(engine, B, "beispiel.de", name="Beispiel Systemhaus Nord",
         profile="it")
    sql(engine, "UPDATE company SET merged_into = :a WHERE firma_uid = :b",
        a=A, b=B)
    home(engine, "beispiel.de")
    run(engine)
    assert results(engine) == {(A, "it"): ("yes", "ai"),
                               (A, profiles.AUTOMATION): ("yes", "ai")}
    assert ai.names()[0] == "Beispiel Systemhaus"


def test_only_the_profiles_asked_for_are_judged(engine, ai):
    firm(engine, A, "beispiel.de", profile="prozess")
    home(engine, "beispiel.de")
    run(engine, keys=["it"])
    assert results(engine) == {}


# ----------------------------------------------------- the first stage

def test_below_the_threshold_the_answer_is_no_without_the_ai(engine, ai,
                                                             model):
    with engine.begin() as connection:
        profiles.set_threshold(connection, "it", 1, "model-x", 0.5, "test")
    firm(engine, A, "fern.de", name="Fern GmbH")
    home(engine, "fern.de", body="Wir backen Brot und Kuchen. " * 20)
    firm(engine, B, "nah.de")
    home(engine, "nah.de")
    run(engine)
    assert results(engine)[(A, "it")] == ("no", "embedding")
    assert evidence(engine, A, "it")["score"] == pytest.approx(0.1)
    assert results(engine)[(B, "it")] == ("yes", "ai")
    assert evidence(engine, B, "it")["score"] == pytest.approx(0.9)
    assert "Fern GmbH" not in ai.names()


def test_the_first_stage_never_says_yes(engine, ai, model):
    with engine.begin() as connection:
        profiles.set_threshold(connection, "it", 1, "model-x", 0.05, "test")
    ai.industry["Beispiel Systemhaus"] = NO
    firm(engine, A, "beispiel.de")
    home(engine, "beispiel.de")
    run(engine)
    assert results(engine) == {(A, "it"): ("no", "ai")}
    found = sql(engine, "SELECT result FROM profile_result "
                        "WHERE method IN ('rules', 'embedding')")
    assert all(row.result == "no" for row in found)


# --------------------------------------------------------- the answers

@pytest.mark.parametrize("answer", [
    ("refusal", YES), ("max_tokens", YES), "kein JSON", {"passt": "ja"}])
def test_an_answer_not_readable_is_unsure(engine, ai, answer):
    ai.industry["Beispiel Systemhaus"] = answer
    firm(engine, A, "beispiel.de")
    home(engine, "beispiel.de")
    run(engine)
    assert results(engine) == {(A, "it"): ("unsure", "ai")}


def test_the_automation_answers(engine, ai):
    for uid, domain, name, grade in (
            (A, "a.de", "Alpha IT", "automation"),
            (B, "b.de", "Beta IT", "keine_automation"),
            (C, "c.de", "Gamma IT", "unsicher")):
        firm(engine, uid, domain, name=name)
        home(engine, domain)
        ai.automation[name] = {"einstufung": grade, "belege": "x"}
    run(engine)
    found = results(engine)
    assert [found[(uid, profiles.AUTOMATION)][0] for uid in (A, B, C)] == [
        "no", "yes", "unsure"]


# ---------------------------------------------------------- the budget

def test_the_budget_stops_the_run_and_a_larger_one_goes_on(engine, ai):
    for number in range(4):
        uid, domain = f"f-00000000001{number}", f"firma{number}.de"
        firm(engine, uid, domain, name=f"Firma {number}")
        home(engine, domain)
        ai.industry[f"Firma {number}"] = NO
    report = run(engine, budget=0.0001)
    assert report["status"] == "running"
    assert len(ai.asked) == 1
    assert "budget" in classify_ai.why_stopped()
    report = run(engine, budget=1.0)
    assert report["status"] == "done" and report["resumed"]
    assert len(ai.asked) == 4


def test_a_refused_key_stops_the_run(engine, ai):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    ai.industry["Firma 0"] = anthropic.AuthenticationError(
        "refused", response=httpx.Response(401, request=request), body=None)
    for number in range(3):
        firm(engine, f"f-00000000002{number}", f"firma{number}.de",
             name=f"Firma {number}")
        home(engine, f"firma{number}.de")
    report = run(engine)
    assert classify_ai.fatal()
    assert report["status"] != "done"
    assert len(ai.asked) == 1
    assert results(engine) == {}


# ------------------------------------------------------------ the plan

def test_the_plan_counts_before_anything_is_asked(engine, ai):
    firm(engine, A, "a.de", name="Alpha IT Niederlassung Hannover")
    firm(engine, B, "b.de", name="Beta IT")
    firm(engine, C, "c.de", name="Gamma IT")
    home(engine, "c.de")
    with engine.begin() as connection:
        job = classify.plan(connection)
    params = job.params
    assert params["pairs_left"] == 3
    assert params["no_by_the_hard_rules"] == 1
    assert params["waiting_for_a_home_page"] == 1
    assert params["to_ask_at_most"] == 2        # Gamma, and its automation
    assert 0 < params["estimated_usd_at_most"] < 0.01
    assert ai.asked == []


def test_a_zone_judges_only_its_firms(engine, ai):
    firm(engine, A, "a.de", postcode="30159")
    firm(engine, B, "b.de", postcode="80331")
    home(engine, "a.de")
    home(engine, "b.de")
    run(engine, codes={"30159"})
    assert {uid for uid, _ in results(engine)} == {A}


# ------------------------------------------------------- measuring (V9)

def test_the_threshold_is_measured_on_the_old_judgments(engine, model,
                                                        monkeypatch):
    monkeypatch.setattr(classify, "FEWEST_YES", 3)
    for number in range(6):
        uid, domain = f"f-00000000003{number}", f"firma{number}.de"
        firm(engine, uid, domain)
        yes = number < 4
        home(engine, domain, body=TEXT if yes else "Brot und Kuchen. " * 30)
        judged(engine, uid, "it", "yes" if yes else "no")
    with engine.begin() as connection:
        found = classify.measure(connection, keys=["it"])["it"]
    assert (found["yes"], found["no"]) == (4, 2)
    assert found["threshold"] == pytest.approx(0.9)
    assert (found["yes_below"], found["no_below"]) == (0, 2)
    assert found["share_of_no_decided_free"] == 1.0


def test_too_few_old_yes_give_no_threshold(engine, model):
    firm(engine, A, "a.de")
    home(engine, "a.de")
    judged(engine, A, "it", "yes")
    with engine.begin() as connection:
        found = classify.measure(connection, keys=["it"])["it"]
    assert found["threshold"] is None and "at least" in found["why_none"]


def test_a_zone_without_firms_judges_measures_and_compares_nothing(
        engine, model):
    firm(engine, A, "a.de", postcode="30159")
    home(engine, "a.de")
    judged(engine, A, "it", "yes")         # the automation check is left
    with engine.begin() as connection:
        for codes in ({"99999"}, set()):
            found = classify.measure(connection, codes, ["it"])["it"]
            job = classify.compare_plan(connection, codes, ["it"])
            assert (found["yes"], found["no"], found["without_text"]) == (
                0, 0, 0)
            assert job.params["pairs"] == 0 and job.steps == []
            assert classify.plan(connection, codes).steps == []
        everywhere = classify.measure(connection, None, ["it"])["it"]
        assert len(classify.plan(connection, None).steps) == 1
    assert everywhere["yes"] == 1                  # not every zone's firms


def test_the_comparison_asks_again_and_writes_no_judgment(engine, ai):
    for number in range(6):
        uid, domain = f"f-00000000004{number}", f"firma{number}.de"
        firm(engine, uid, domain, name=f"Firma {number}")
        home(engine, domain)
        judged(engine, uid, "it", "yes" if number % 2 else "no")
        ai.industry[f"Firma {number}"] = YES
    before = results(engine)
    with engine.begin() as connection:
        job = classify.compare_plan(connection, keys=["it"], size=4)
    assert (job.params["pairs"], job.params["yes"], job.params["no"]) == (
        4, 2, 2)
    classify_ai.reset(1.0)
    report = discovery.run_job(
        engine.url.render_as_string(hide_password=False), job,
        make_backup=lambda: {"dump": "test"}, kind=classify.COMPARE,
        sources=(classify.COMPARE,), guard=classify.compare_guard,
        should_stop=classify_ai.should_stop)
    assert report["status"] == "done" and report["others_unchanged"]
    assert report["counts"]["asked"] == 4
    assert report["counts"]["agree"] == 2
    assert results(engine) == before
    with engine.begin() as connection:
        pairs = classify.compared(connection, report["run_id"])
    assert sorted((p["history"], p["ai"]) for p in pairs) == [
        ("no", "yes"), ("no", "yes"), ("yes", "yes"), ("yes", "yes")]
