"""Dropcontact as the fallback for the heads the engine could not resolve
(phase 6, V9, 21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md. Dropcontact is never
asked: the client is a fake, or the old chain's own client with an invented
network. The run folders are written into a folder of the test, and read
back with the old chain's register (pipeline/dropcontact_register.py) - the
proof that nobody is paid for twice.
"""
from datetime import date, datetime, timedelta
import json

import pytest

from lead_engine import dropcontact_fallback as fallback
from pipeline.dropcontact_register import load_register
from pipeline.sources.dropcontact import DropcontactSource
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, checks,  # noqa: F401
                                      domain, engine, firm, head, ready, sql)

TODAY = date(2026, 12, 21)
FOUND = "nominative@pro"


def row(first, last, email=None, qualification=FOUND):
    return {"first_name": first, "last_name": last,
            "email": [{"email": email, "qualification": qualification}]
            if email else [], "job": "Geschäftsführer"}


class FakeDropcontact:
    """Answers from a table, as the old chain's client does: a batch is
    handed over (paid), then fetched."""

    def __init__(self, answers=None, broken_fetches=0):
        self.answers = answers or {}
        self.handed, self.fetched = [], []
        self.broken = broken_fetches
        self.credits_left = 1000
        self.letzte_zeilen = []
        self._batches = {}

    def batch_abgeben(self, anfragen):
        sent = [(nr, a) for nr, a in enumerate(anfragen)
                if a.get("first_name") and a.get("last_name")]
        request_id = f"req-{len(self._batches) + 1}"
        self._batches[request_id] = [a for _, a in sent]
        self.handed.append([(a["first_name"], a["last_name"], a["website"])
                            for _, a in sent])
        return request_id, sent

    def batch_abholen(self, request_id, gesendet, gesamt=None):
        self.fetched.append(request_id)
        if self.broken:
            self.broken -= 1
            raise RuntimeError("Dropcontact answers 502")
        self.letzte_zeilen = [
            self.answers.get((a["first_name"], a["last_name"]),
                             row(a["first_name"], a["last_name"]))
            for _, a in gesendet]
        return [None] * (gesamt or len(gesendet))


def plain(name):
    for umlaut, written in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"),
                            ("ß", "ss")):
        name = name.lower().replace(umlaut, written)
    return name


def unresolved_head(engine, first="Jürgen", last="Müller",
                    website="beispiel.example", uid=None):
    """A head of a ready firm whose guess was checked: invalid."""
    if uid is None:
        uid = firm(engine, f"{last} GmbH", website)
        ready(engine, uid)
        domain(engine, website)
    person = head(engine, uid, first, last)
    address(engine, f"{plain(first)[0]}.{plain(last)}@{website}", uid,
            person, origin="generated", status="invalid",
            checked_by="reacher", confidence=0.4)
    return uid, person


def old_run(project, name, sent=(), found=(), catch_all=(), when="2026-12-01"):
    """A run folder of the old chain, as werkzeuge/zona32-dropcontact.py
    writes it."""
    folder = project / "laeufe" / "leadquellen" / name
    folder.mkdir(parents=True)
    (folder / "request-id.json").write_text(json.dumps({
        "request_id": "old", "zeit": f"{when}T10:00:00",
        "gesendet": [{"first_name": f, "last_name": l, "website": w}
                     for f, l, w in sent]}), encoding="utf-8")
    (folder / "ergebnisse.json").write_text(json.dumps([
        {"website": w, "leads": [{"first_name": f, "last_name": l,
                                  "email": e}]} for f, l, w, e in found]),
        encoding="utf-8")
    (folder / "paid-not-sendable.json").write_text(json.dumps([
        {"first_name": "X", "last_name": "Y", "website": w,
         "email": f"x@{w}", "qualification": "catch_all@pro"}
        for w in catch_all]), encoding="utf-8")


def go(engine, project, client, max_credits=10, **more):
    return fallback.go(engine, project, client,
                       make_backup=lambda: {"dump": "test"},
                       max_credits=max_credits, today=TODAY, **more)


# ----------------------------------------------------------------- who

def test_only_the_heads_the_engine_tried_and_could_not_resolve(engine):
    _, wanted = unresolved_head(engine)
    uid = firm(engine, "Andere GmbH", "andere.example")
    ready(engine, uid)
    valid = head(engine, uid, "Anna", "Berg")
    address(engine, "anna.berg@andere.example", uid, valid, origin="history",
            status="valid")
    waiting = head(engine, uid, "Bernd", "Clausen")
    address(engine, "b.clausen@andere.example", uid, waiting,
            origin="generated", status="invalid")
    address(engine, "bernd.clausen@andere.example", uid, waiting,
            origin="generated", confidence=0.3)
    untried = head(engine, uid, "Carla", "Dorn")
    caught = head(engine, uid, "Dieter", "Eck")
    address(engine, "d.eck@andere.example", uid, caught, origin="generated",
            status="catch_all")
    nameless = head(engine, uid, None, "Faber")
    address(engine, "faber@andere.example", uid, nameless,
            origin="generated", status="invalid")
    not_ready = firm(engine, "Nicht bereit GmbH", "nicht.example")
    other = head(engine, not_ready, "Emil", "Gans")
    address(engine, "e.gans@nicht.example", not_ready, other,
            origin="generated", status="invalid")
    with engine.begin() as connection:
        found = fallback.unresolved(connection)
    assert [p["person_id"] for p in found] == [wanted]
    assert found[0]["website"] == "beispiel.example"
    assert untried not in [p["person_id"] for p in found]


def test_not_on_a_domain_the_engine_found_catch_all(engine):
    unresolved_head(engine)
    sql(engine, "UPDATE domain_mail SET catch_all = true, last_probe = now()")
    with engine.begin() as connection:
        assert fallback.unresolved(connection) == []
    sql(engine, "UPDATE domain_mail SET last_probe = now() - "
                "interval '100 days'")
    with engine.begin() as connection:
        assert len(fallback.unresolved(connection)) == 1


# ------------------------------------------------------------ the register

def test_the_register_decides_who_is_asked(tmp_path):
    old_run(tmp_path, "2026-12-01-zona30-dropcontact-1",
            sent=[("Anna", "Berg", "a.example"),
                  ("Bernd", "Clausen", "b.example")],
            found=[("Anna", "Berg", "a.example", "anna.berg@a.example")],
            catch_all=["c.example"])
    old_run(tmp_path, "2026-08-01-zona20-dropcontact-1",
            sent=[("Dieter", "Eck", "d.example")], when="2026-08-01")
    persons = [{"first_name": f, "last_name": l, "website": w}
               for f, l, w in [("Anna", "Berg", "a.example"),
                               ("Bernd", "Clausen", "b.example"),
                               ("Carla", "Dorn", "c.example"),
                               ("Dieter", "Eck", "d.example"),
                               ("Emil", "Faber", "e.example")]]
    reuse, skip, ask = fallback.split(persons, load_register(tmp_path), TODAY)
    assert [(p["first_name"], p["email"], p["reused_date"]) for p in reuse] \
        == [("Anna", "anna.berg@a.example", "2026-12-01")]
    assert [p["first_name"] for p in skip] == ["Bernd", "Carla"]
    # Asked longer than 90 days ago, or never.
    assert [p["first_name"] for p in ask] == ["Dieter", "Emil"]


def test_the_same_person_twice_in_one_batch_is_asked_once(tmp_path):
    twice = [{"first_name": "Jürgen", "last_name": "Müller",
              "website": "beispiel.example", "person_id": n}
             for n in (1, 2)]
    reuse, skip, ask = fallback.split(twice, load_register(tmp_path), TODAY)
    assert [p["person_id"] for p in ask] == [1]
    assert [p["person_id"] for p in skip] == [2]


# ------------------------------------------------------------- a run

def test_without_a_ceiling_nothing_is_asked(engine, tmp_path):
    unresolved_head(engine)
    client = FakeDropcontact()
    with pytest.raises(fallback.FallbackRefused):
        go(engine, tmp_path, client, max_credits=None)
    assert client.handed == []


def test_a_run_pays_writes_its_folder_and_the_database(engine, tmp_path):
    uid, person = unresolved_head(engine)
    unresolved_head(engine, "Anna", "Berg", uid=uid)
    client = FakeDropcontact({("Jürgen", "Müller"): row(
        "Jürgen", "Müller", "juergen.mueller@beispiel.example")})
    report = go(engine, tmp_path, client, max_credits=1,
                now=datetime(2026, 12, 21, 12, 0, 0))
    assert report["status"] == "done" and report["others_unchanged"]
    assert report["planned"]["to_ask"] == 1
    assert report["planned"]["left_for_later"] == 1
    # One firm: its heads in the order they were found.
    assert client.handed == [[("Jürgen", "Müller", "beispiel.example")]]
    folder = tmp_path / "laeufe" / "leadquellen" / \
        "lead-engine-dropcontact-20261221-120000"
    assert {p.name for p in folder.iterdir()} == {
        "request-id.json", "ergebnisse.json", "paid-not-sendable.json",
        fallback.DONE}
    row_ = addresses(engine, person)["juergen.mueller@beispiel.example"]
    assert (row_.origin, row_.status, row_.checked_by) == \
        ("dropcontact", "valid", "dropcontact")
    assert [(c.checker, c.outcome) for c in checks(engine)] == \
        [("dropcontact", "valid")]
    # The old chain's register reads the folder: nobody is paid twice.
    known, mail = load_register(tmp_path).reuse(
        "Jürgen", "Müller", "beispiel.example", today=TODAY)
    assert known and mail["email"] == "juergen.mueller@beispiel.example"
    again = FakeDropcontact()
    go(engine, tmp_path, again, max_credits=5,
       now=datetime(2026, 12, 21, 12, 5, 0))
    assert again.handed == [[("Anna", "Berg", "beispiel.example")]]


def test_what_the_register_knows_is_taken_over_free(engine, tmp_path):
    _, person = unresolved_head(engine)
    old_run(tmp_path, "2026-12-01-zona30-dropcontact-1",
            sent=[("Jürgen", "Müller", "beispiel.example")],
            found=[("Jürgen", "Müller", "beispiel.example",
                    "jmueller@beispiel.example")])
    client = FakeDropcontact()
    report = go(engine, tmp_path, client, max_credits=5)
    assert client.handed == []
    assert report["taken_over"]["valid_new"] == 1
    row_ = addresses(engine, person)["jmueller@beispiel.example"]
    assert (row_.status, row_.last_check.date()) == \
        ("valid", date(2026, 12, 1))


def test_a_catch_all_answer_is_kept_apart_and_its_domain_noted(engine,
                                                               tmp_path):
    uid, person = unresolved_head(engine)
    unresolved_head(engine, "Anna", "Berg", uid=uid)
    client = FakeDropcontact({("Jürgen", "Müller"): row(
        "Jürgen", "Müller", "juergen.mueller@beispiel.example",
        "catch_all@pro")})
    go(engine, tmp_path, client, max_credits=1)
    assert addresses(engine, person)[
        "juergen.mueller@beispiel.example"].status == "catch_all"
    assert sql(engine, "SELECT catch_all FROM domain_mail WHERE domain = "
                       "'beispiel.example'")[0].catch_all is True
    folder = next((tmp_path / "laeufe" / "leadquellen").iterdir())
    kept = json.loads((folder / "paid-not-sendable.json").read_text(
        encoding="utf-8"))
    assert [k["email"] for k in kept] == ["juergen.mueller@beispiel.example"]
    # The register and the database know the domain now: the second head
    # is not asked.
    known, mail = load_register(tmp_path).reuse("Anna", "Berg",
                                                "beispiel.example",
                                                today=TODAY)
    assert (known, mail) == (True, None)
    again = FakeDropcontact()
    report = go(engine, tmp_path, again, max_credits=5)
    assert again.handed == [] and report["planned"]["to_ask"] == 0


def test_a_batch_paid_and_not_fetched_is_fetched_again_free(engine, tmp_path):
    _, person = unresolved_head(engine)
    client = FakeDropcontact({("Jürgen", "Müller"): row(
        "Jürgen", "Müller", "juergen.mueller@beispiel.example")},
        broken_fetches=1)
    with pytest.raises(RuntimeError):
        go(engine, tmp_path, client, max_credits=5)
    assert len(client.handed) == 1
    assert len(fallback.unfinished(tmp_path)) == 1
    report = go(engine, tmp_path, client, max_credits=5)
    assert len(client.handed) == 1, "nothing new was paid for"
    assert client.fetched == ["req-1", "req-1"]
    assert "fetched_again" in report
    assert fallback.unfinished(tmp_path) == []
    assert addresses(engine, person)[
        "juergen.mueller@beispiel.example"].status == "valid"


def test_dropcontact_does_not_overrule_a_check_that_said_invalid(engine,
                                                                 tmp_path):
    _, person = unresolved_head(engine)
    client = FakeDropcontact({("Jürgen", "Müller"): row(
        "Jürgen", "Müller", "j.mueller@beispiel.example")})
    report = go(engine, tmp_path, client, max_credits=5)
    assert addresses(engine, person)["j.mueller@beispiel.example"].status \
        == "invalid"
    assert report["paid"]["disagrees_with_invalid"] == 1
    assert [(c.checker, c.outcome) for c in checks(engine)] == \
        [("dropcontact", "valid")]


# ------------------------------------------------- the old chain's client

class FakeAnswer:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, ""

    def json(self):
        return self._body


class FakeNetwork:
    """Dropcontact's two addresses, invented: the batch is taken, then its
    rows come back - and the request must be on disk before that."""

    def __init__(self, folder_of):
        self.folder_of, self.sent = folder_of, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.sent.append(json)
        return FakeAnswer(200, {"request_id": "r-77", "success": True,
                                "error": False})

    def get(self, url, headers=None, timeout=None):
        assert url.endswith("/r-77")
        assert (self.folder_of() / "request-id.json").exists(), \
            "the request was not written down before fetching"
        rows = [{"first_name": p["first_name"], "last_name": p["last_name"],
                 "email": [{"email": "juergen.mueller@beispiel.example",
                            "qualification": FOUND}]}
                for p in self.sent[-1]["data"]]
        return FakeAnswer(200, {"success": True, "data": rows})


def test_the_old_chains_client_works_as_it_is(engine, tmp_path):
    _, person = unresolved_head(engine)
    folders = tmp_path / "laeufe" / "leadquellen"
    network = FakeNetwork(lambda: next(folders.iterdir()))
    client = DropcontactSource("not-a-key", session=network,
                               batch_wartezeit=0)
    report = go(engine, tmp_path, client, max_credits=5)
    assert report["status"] == "done"
    assert network.sent[0]["data"] == [{
        "first_name": "Jürgen", "last_name": "Müller",
        "company": "Müller GmbH", "website": "beispiel.example"}]
    assert addresses(engine, person)[
        "juergen.mueller@beispiel.example"].status == "valid"
    stored = json.loads((next(folders.iterdir()) / "request-id.json")
                        .read_text(encoding="utf-8"))
    assert stored["request_id"] == "r-77"
    assert timedelta(0) <= datetime.now() - datetime.fromisoformat(
        stored["zeit"]) < timedelta(minutes=5)
