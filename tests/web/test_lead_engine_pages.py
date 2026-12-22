"""Phase 7: the pages of the Lead Engine in the team interface
(web/routen/lead_engine.py; 21.12.2026).

What they promise: they are there only where the Lead Engine is connected,
and the older pages stay as they were; the role "berichte" never reaches
them; a search shows its rows and what was left out; a saved search is put
aside, never deleted; an export writes its file and its record, and only
the team takes it away; only the exclusions added by hand are changed here.
Every firm, person and address here is invented; the domains end in
".example". The Lead Engine's base is a test base; nothing reaches the
internet.
"""
import json

from fastapi.testclient import TestClient
from passlib.context import CryptContext
import pytest
from starlette.requests import Request
import yaml

from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    engine, one, sent, sql)
from tests.test_lead_engine_export import five  # noqa: F401
from tests.test_lead_engine_search import a_firm, source
from web.app import create_app
from web.nav import nav_kontext

PWD = CryptContext(schemes=["bcrypt"], deprecated="auto")
GEHEIM = "richtig123"
FREE = {"blocklist": lambda daten_dir: [],
        "contacted": lambda daten_dir: set(),
        "lists": lambda daten_dir: ([], [])}


def _app(tmp_path, monkeypatch, lead_engine=None):
    monkeypatch.setenv("WEB_SECRET", "test-geheimnis-nur-fuer-tests")
    monkeypatch.setenv("WEB_COOKIE_SECURE", "0")
    monkeypatch.delenv("LEAD_ENGINE_PAGES", raising=False)
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "users.yaml").write_text(yaml.safe_dump([
        {"name": "Dafina", "passwort_hash": PWD.hash(GEHEIM)},
        {"name": "Oliver", "passwort_hash": PWD.hash(GEHEIM),
         "rolle": "berichte"}], allow_unicode=True), encoding="utf-8")
    app = create_app(tmp_path)
    app.state.lead_engine = lead_engine
    app.state.lead_engine_readers = FREE
    return app


def _client(app, name="Dafina"):
    client = TestClient(app)
    answer = client.post("/login", data={"name": name, "passwort": GEHEIM},
                         follow_redirects=False)
    assert answer.status_code in (200, 302, 303), answer.status_code
    client.cookies.set("intro_gesehen", "1")
    return client


@pytest.fixture
def app(tmp_path, monkeypatch, engine):
    return _app(tmp_path, monkeypatch, engine)


@pytest.fixture
def team(app):
    return _client(app)


@pytest.fixture
def firms(engine):
    names = {"good": a_firm(engine, "Gut Muster", first="Nina")}
    source(engine, names["good"], "osm", "30159")
    names["sent"] = a_firm(engine, "Gesendet Muster", first="Dora")
    sent(engine, "dora@gesendet-muster.example")
    names["waiting"] = a_firm(engine, "Warte Muster", first="Emil",
                              status="unchecked")
    return names


def _request(app, path):
    return Request({"type": "http", "app": app, "path": path,
                    "query_string": b"", "headers": [], "scheme": "http",
                    "server": ("test", 80), "method": "GET"})


# ------------------------------------------------- where they are shown

def test_the_group_is_there_only_where_the_lead_engine_is_connected(
        tmp_path, monkeypatch, engine):
    hidden = _app(tmp_path / "a", monkeypatch)
    titles = [title for title, _ in nav_kontext(_request(hidden, "/crm"))
              ["gruppen"]]
    assert titles == ["CRM", "E-Mail-Kampagne"]
    answer = _client(hidden).get("/lead-engine/search")
    assert answer.status_code == 404
    assert "not connected here" in answer.text
    assert 'href="/lead-engine/overview"' not in answer.text

    shown = _app(tmp_path / "b", monkeypatch, engine)
    groups = dict(nav_kontext(_request(shown, "/lead-engine/search/x"))
                  ["gruppen"])
    assert [entry["url"] for entry in groups["Lead Engine"]] == [
        "/lead-engine/search", "/lead-engine/searches",
        "/lead-engine/exports", "/lead-engine/uploads",
        "/lead-engine/overview", "/lead-engine/exclusions"]
    assert groups["Lead Engine"][0]["aktiv"]
    assert [title for title, _ in nav_kontext(_request(shown, "/crm"))
            ["gruppen"]][:2] == ["CRM", "E-Mail-Kampagne"]


def test_the_switch_alone_does_not_make_a_connection(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    monkeypatch.setenv("LEAD_ENGINE_PAGES", "1")
    from lead_engine import settings
    monkeypatch.setattr(settings, "load", lambda *a, **k: (_ for _ in ())
                        .throw(settings.SettingsError("no password")))
    answer = _client(app).get("/lead-engine/overview")
    assert answer.status_code == 503
    assert "SettingsError" in answer.text
    assert app.state.lead_engine is None


def test_the_role_berichte_never_reaches_them(app):
    oliver = _client(app, "Oliver")
    for path in ("/lead-engine/search", "/lead-engine/overview",
                 "/lead-engine/exports/1/download"):
        answer = oliver.get(path, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (
            303, "/berichte")
    for path in ("/lead-engine/export", "/lead-engine/exclusions/add",
                 "/lead-engine/searches/save"):
        assert oliver.post(path, data={}).status_code == 403


# --------------------------------------------------------------- search

def test_the_form_alone_searches_nothing(team, firms):
    answer = team.get("/lead-engine/search")
    assert answer.status_code == 200
    assert 'name="profiles" value="it" checked' in answer.text
    assert "Gut Muster" not in answer.text


def test_a_search_shows_its_rows_and_what_was_moved(team, firms):
    answer = team.get("/lead-engine/search", params={
        "run": "1", "profiles": "it", "region_mode": "codes",
        "codes": "30159"})
    assert answer.status_code == 200
    page = answer.text
    assert "Gut Muster" in page and "nina@gut-muster.example" in page
    assert "Already contacted · 1" in page
    assert "Ready to send · 1" in page
    assert "The history of Instantly was never read" in page
    assert 'action="/lead-engine/export"' in page
    moved = team.get("/lead-engine/search", params={
        "run": "1", "profiles": "it", "region_mode": "codes",
        "codes": "30159", "view": "contacted"})
    assert "dora@gesendet-muster.example" in moved.text
    waiting = team.get("/lead-engine/search", params={
        "run": "1", "profiles": "it", "view": "waiting"})
    assert "address not checked yet" in waiting.text


def test_two_profiles_search_but_do_not_export(team, firms):
    page = team.get("/lead-engine/search", params={
        "run": "1", "profiles": ["it", "prozess"]}).text
    assert "choose one profile to export" in page
    assert 'action="/lead-engine/export"' not in page


def test_a_filter_that_cannot_be_read_is_said_on_the_page(team, firms):
    answer = team.get("/lead-engine/search", params={
        "run": "1", "profiles": "it", "region_mode": "codes",
        "codes": "301"})
    assert answer.status_code == 400
    assert "formular-fehler" in answer.text


# ------------------------------------------------------- saved searches

def test_a_search_is_saved_opened_and_put_aside(team, engine, firms):
    filters = {"profiles": ["it"], "region": {"mode": "codes",
                                              "codes": ["30159"]}}
    answer = team.post("/lead-engine/searches/save", data={
        "name": "Zona 30 Test", "filters": json.dumps(filters)},
        follow_redirects=False)
    assert answer.status_code == 303
    saved = one(engine, "SELECT id FROM search WHERE name = 'Zona 30 Test'")
    assert answer.headers["location"] == (
        f"/lead-engine/search?search_id={saved}")
    page = team.get(answer.headers["location"]).text
    assert "Saved search: <strong>Zona 30 Test</strong>" in page
    assert "nina@gut-muster.example" in page
    assert "Zona 30 Test" in team.get("/lead-engine/searches").text
    assert team.post(f"/lead-engine/searches/{saved}/archive",
                     follow_redirects=False).status_code == 303
    assert "Zona 30 Test" not in team.get("/lead-engine/searches").text
    assert "Zona 30 Test" in team.get("/lead-engine/searches",
                                      params={"archived": "1"}).text
    assert one(engine, "SELECT count(*) FROM search") == 1


# --------------------------------------------------------------- export

def test_an_export_is_written_listed_and_taken_by_the_team(team, engine,
                                                           firms, tmp_path):
    filters = {"profiles": ["it"]}
    answer = team.post("/lead-engine/export", data={
        "name": "Zona 30 Liste", "format": "xlsx",
        "filters": json.dumps(filters)}, follow_redirects=False)
    assert answer.status_code == 303
    made = one(engine, "SELECT id FROM export")
    assert answer.headers["location"] == f"/lead-engine/exports?made={made}"
    files = list((tmp_path / "laeufe" / "lead-engine" / "exports").iterdir())
    assert [path.name[:30] for path in files] == [
        "IT-Liste-Emails-Zona-30-Liste-"]
    page = team.get(answer.headers["location"]).text
    assert "Nothing was sent" in page and files[0].name in page
    assert one(engine, "SELECT created_by FROM export") == "Dafina"
    download = team.get(f"/lead-engine/exports/{made}/download")
    assert download.status_code == 200
    assert download.content[:2] == b"PK"
    assert team.get("/lead-engine/exports/999/download").status_code == 404


def test_an_export_of_two_profiles_is_refused(team, engine, firms):
    answer = team.post("/lead-engine/export", data={
        "name": "Zwei", "filters": json.dumps(
            {"profiles": ["it", "prozess"]})})
    assert answer.status_code == 400
    assert "one profile" in answer.text
    assert one(engine, "SELECT count(*) FROM export") == 0


# ------------------------------------------------- firm and overview

def test_the_firm_and_the_overview(team, firms):
    page = team.get(f"/lead-engine/firms/{firms['good']}")
    assert page.status_code == 200
    assert "Gut Muster" in page.text and "nina@gut-muster.example" in page.text
    assert team.get("/lead-engine/firms/f-nobody").status_code == 404
    overview = team.get("/lead-engine/overview")
    assert overview.status_code == 200
    assert "What is missing" in overview.text
    assert "lead-engine-emails.py instantly-history" in overview.text


# ----------------------------------------------------------- exclusions

def test_exclusions_added_and_taken_out_by_hand(team, engine):
    answer = team.post("/lead-engine/exclusions/add", data={
        "kind": "domain", "value": "https://www.neu-muster.example/",
        "reason": "asked by phone"}, follow_redirects=False)
    assert answer.status_code == 303
    entry = one(engine, "SELECT id FROM suppression_list")
    page = team.get("/lead-engine/exclusions").text
    assert "neu-muster.example" in page and "asked by phone" in page
    wrong = team.post("/lead-engine/exclusions/add", data={
        "kind": "email", "value": "no-address", "reason": "x"})
    assert wrong.status_code == 400 and "not an address" in wrong.text
    sql(engine, "INSERT INTO suppression_list (kind, value, reason, source) "
                "VALUES ('domain', 'alt-muster.example', 'old', "
                "'sperrliste-global.yaml')")
    other = one(engine, "SELECT id FROM suppression_list "
                        "WHERE source <> 'manual'")
    refused = team.post(f"/lead-engine/exclusions/{other}/remove")
    assert refused.status_code == 400 and "changed there" in refused.text
    assert team.post(f"/lead-engine/exclusions/{entry}/remove",
                     follow_redirects=False).status_code == 303
    assert one(engine, "SELECT count(*) FROM suppression_list") == 1


def test_the_web_app_starts_without_sqlalchemy():
    """The server's container has no SQLAlchemy: nothing of the Lead Engine
    may be imported when the app starts."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import sys; sys.modules['sqlalchemy'] = None; "
            "import web.app; "
            "print(any(m == 'lead_engine' or m.startswith('lead_engine.') "
            "for m in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, cwd=Path(__file__).resolve().parents[2])
    assert found.returncode == 0, found.stderr
    assert found.stdout.strip() == "False"


# ------------------------------------------------- the uploads (phase 8)

def test_the_uploads_page_says_when_there_is_none(team):
    answer = team.get("/lead-engine/uploads")
    assert answer.status_code == 200
    assert "No upload yet." in answer.text
    assert "werkzeuge/lead-engine-instantly.py" in answer.text


def test_the_uploads_are_shown_and_nothing_is_uploaded_here(
        team, engine, five, tmp_path):
    from tests.test_lead_engine_instantly_push import FakeInstantly, upload
    from tests.test_lead_engine_review import approve, written
    made = written(engine, tmp_path)
    found = approve(engine, made, tmp_path)
    fake = FakeInstantly()
    upload(engine, fake, found, tmp_path)
    sql(engine, "INSERT INTO campaign_status (campaign_id, name, status, "
                "seen_at, source) VALUES (:c, 'Test Kampagne', 1, now() + "
                "interval '1 hour', 'history')", c=fake.campaign["id"])
    asked = len(fake.asked)

    page = team.get("/lead-engine/uploads")
    assert page.status_code == 200
    assert "Test Kampagne" in page.text and "Active" in page.text
    assert "without Dafina&#39;s word" in page.text
    assert "not given" in page.text
    assert "Zona 30 Test" in page.text
    exports = team.get("/lead-engine/exports")
    assert "reviewed by Dafina" in exports.text
    assert "2 uploaded</a> to Test Kampagne" in exports.text
    overview = team.get("/lead-engine/overview")
    assert "without Dafina&#39;s word" in overview.text
    # The pages only read: Instantly was not asked again, and no page
    # takes an upload or a start.
    assert len(fake.asked) == asked
    for path in ("/lead-engine/uploads", "/lead-engine/push",
                 "/lead-engine/send-approval"):
        assert team.post(path).status_code in (404, 405)
