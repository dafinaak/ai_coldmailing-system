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
import re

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
        "/lead-engine/overview", "/lead-engine/exclusions",
        "/lead-engine/refresh", "/lead-engine/quality"]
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


# ------------------------------------- refresh and quality (phase 9, V9)

def _requests(engine):
    return sql(engine, "SELECT action, requested_by, taken_at, finished_at "
                       "FROM run_request ORDER BY id")


def test_a_button_only_writes_the_request(team, engine):
    page = team.get("/lead-engine/refresh")
    assert page.status_code == 200
    assert "No refresh yet." in page.text and "No request yet." in page.text
    assert re.findall(r'name="action" value="([a-z]+)"', page.text) == [
        "refresh", "instantly", "backup", "monitor"]

    answer = team.post("/lead-engine/requests", data={"action": "backup"},
                       follow_redirects=False)
    assert answer.status_code == 303
    first = one(engine, "SELECT id FROM run_request")
    assert answer.headers["location"] == f"/lead-engine/refresh?asked={first}"
    assert _requests(engine) == [("backup", "Dafina", None, None)]
    # Pressed again before the schedule took it: nothing new is asked.
    again = team.post("/lead-engine/requests", data={"action": "backup"},
                      follow_redirects=False)
    assert again.headers["location"] == answer.headers["location"]
    assert len(_requests(engine)) == 1
    shown = team.get(answer.headers["location"])
    assert f"Asked: Backup (request {first}, by Dafina" in shown.text
    assert "within 15 minutes" in shown.text
    assert "waits for the next start" in shown.text
    # The page did nothing itself: no backup, no routine, no refresh.
    assert one(engine, "SELECT count(*) FROM routine_run") == 0
    assert one(engine, "SELECT count(*) FROM refresh_run") == 0
    assert team.post("/lead-engine/requests", data={"action": "monitor"},
                     follow_redirects=False).status_code == 303
    assert [row[0] for row in _requests(engine)] == ["backup", "monitor"]


@pytest.mark.parametrize("action", [
    "ai", "dropcontact", "live", "verify", "push", "upload", "reacher",
    "send-approval", ""])
def test_no_paid_or_outward_step_has_a_button(team, engine, action):
    from lead_engine import refresh
    assert set(refresh.ACTIONS) == {"refresh", "instantly", "backup",
                                    "monitor"}
    answer = team.post("/lead-engine/requests", data={"action": action})
    assert answer.status_code == 400
    assert "no such button" in answer.text
    assert _requests(engine) == []


def test_instantly_and_a_busy_refresh_say_why_not(team, engine):
    from lead_engine import refresh
    from tests.test_lead_engine_refresh import first_read_by_hand
    page = team.get("/lead-engine/refresh").text
    assert re.search(r'value="instantly">\s*<button[^>]*disabled', page)
    assert "never read by hand" in page
    refused = team.post("/lead-engine/requests",
                        data={"action": "instantly"})
    assert refused.status_code == 400
    assert "never read by hand" in refused.text
    first_read_by_hand(engine)
    assert team.post("/lead-engine/requests", data={"action": "instantly"},
                     follow_redirects=False).status_code == 303

    with engine.begin() as connection:
        run_id = refresh.create_run(connection, "month-2027-01", "monthly")
    busy = team.post("/lead-engine/requests", data={"action": "refresh"})
    assert busy.status_code == 400
    assert "the refresh month-2027-01 is running" in busy.text
    sql(engine, "UPDATE refresh_run SET status = 'stopped', completed_at = "
                "now() WHERE id = :id", id=run_id)
    stopped = team.post("/lead-engine/requests", data={"action": "refresh"})
    assert stopped.status_code == 400
    assert "resume --by" in stopped.text
    assert [row[0] for row in _requests(engine)] == ["instantly"]


def test_a_role_other_than_team_cannot_press(app, engine, monkeypatch):
    oliver = _client(app, "Oliver")
    for path in ("/lead-engine/refresh", "/lead-engine/quality"):
        answer = oliver.get(path, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (
            303, "/berichte")
    assert oliver.post("/lead-engine/requests",
                       data={"action": "backup"}).status_code == 403
    # A role the pages do not know passes the door, but not the button.
    from web import auth
    guest = _client(app)
    monkeypatch.setattr(auth, "rolle_von", lambda nutzer, name: "gast")
    answer = guest.post("/lead-engine/requests", data={"action": "backup"})
    assert answer.status_code == 403
    assert "Only the team may do this." in answer.text
    assert _requests(engine) == []


def test_the_refresh_its_steps_the_routines_and_the_alerts(team, engine):
    from datetime import datetime, timezone
    from lead_engine import monitor, refresh
    with engine.begin() as connection:
        run_id = refresh.create_run(connection, "month-2027-01", "monthly")
        monitor.record(connection, [monitor.Finding(
            "refresh_stopped", "month-2027-01",
            "The refresh month-2027-01 stopped at cc_index: it waits for "
            "a person.")], datetime.now(timezone.utc))
    sql(engine, "UPDATE refresh_run SET status = 'stopped', completed_at = "
                "now(), releases = CAST(:found AS jsonb) WHERE id = :id",
        id=run_id, found=json.dumps({
            "common_crawl": {"to_read": ["CC-MAIN-2026-51"]},
            "overture": {"newest": "2026-12-17.0", "read_before": True},
            "osm": {"error": "ConnectionError: no answer"}}))
    sql(engine, "UPDATE refresh_step SET status = 'failed', tries = 4, "
                "error = 'the index answered 503', finished_at = now() "
                "WHERE refresh_run_id = :id AND name = 'cc_index'", id=run_id)
    sql(engine, "INSERT INTO routine_run (name, status, finished_at) "
                "VALUES ('backup', 'done', now())")
    page = team.get("/lead-engine/refresh").text
    assert "month-2027-01" in page and "the index answered 503" in page
    assert "Common Crawl: the index of the new crawls" in page
    assert ("Common Crawl: CC-MAIN-2026-51 · Overture 2026-12-17.0: read "
            "before · OSM not asked: ConnectionError: no answer") in page
    assert "it waits for a person." in page
    assert re.search(r'value="refresh">\s*<button[^>]*disabled', page)
    assert "resume --by" in page
    overview = team.get("/lead-engine/overview").text
    assert "1 open alert</strong>" in overview
    assert "it waits for a person." in overview


def test_the_quality_page_sets_the_months_side_by_side(team, engine):
    assert "No month kept yet." in team.get("/lead-engine/quality").text
    waiting = [{"key": "dropcontact", "what": "Heads of ready firms: "
                "Dropcontact", "unit": "heads", "count": 2,
                "cost": {"credits_at_most": 2, "eur_at_most": 1.0},
                "command": "werkzeuge/lead-engine-emails.py dropcontact "
                           "--dry-run"},
               {"key": "reacher", "what": "Addresses never checked",
                "unit": "addresses", "count": None, "command": "x",
                "error": "OperationalError: timeout"}]
    for month, firms, usd, at in (("2026-11", 100, 1.0, "2026-11-30"),
                                  ("2026-12", 125, 1.1, "2026-12-31")):
        sql(engine, "INSERT INTO quality_snapshot (month, taken_at, metrics, "
                    "costs, usage) VALUES (:month, CAST(:at AS timestamptz), "
                    "CAST(:metrics AS jsonb), CAST(:costs AS jsonb), "
                    "CAST(:usage AS jsonb))", month=month, at=at,
            metrics=json.dumps({"discovered_companies": firms,
                                "emails_by_origin": {"published": 10}}),
            costs=json.dumps({"ai_usd": usd, "total": {"usd": usd}}),
            usage=json.dumps({"ai_calls": 10,
                              "waiting_for_word": waiting}))
    page = team.get("/lead-engine/quality").text
    assert page.index("2026-11") < page.index("2026-12")
    assert "Discovered companies" in page
    assert "Personal addresses by origin · published" in page
    assert "+25 %" in page and "Total · usd" in page
    assert page.count("le-marke le-marke--warn") == 1    # 1.0 -> 1.1: 10 %
    assert "2 heads" in page and "2 credits · 1.00 EUR" in page
    assert "lead-engine-emails.py dropcontact --dry-run" in page
    assert "not counted" in page and "OperationalError: timeout" in page


def test_what_the_releases_said_in_short_words():
    from web.routen.lead_engine import _amount, releases_said
    assert releases_said(None) == []
    assert releases_said({
        "common_crawl": {"to_read": []},
        "overture": {"newest": "2027-01-21.0", "read_before": False},
        "osm": {"day": "2027-01-01", "on_disk": False}}) == [
        "Common Crawl: nothing new", "Overture 2027-01-21.0: new",
        "OSM of 2027-01-01: to download"]
    assert [_amount(value) for value in (None, 1234, 0.25, 1.0, 12.34567,
                                         0.0, -0.0, -0.5, -0.00001)] == [
        "—", "1,234", "0.25", "1", "12.3457", "0", "0", "-0.5", "0"]
