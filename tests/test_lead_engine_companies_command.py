"""Phase 5: the command of the firms and the profiles (lead_engine/
companies_command.py, werkzeuge/lead-engine-companies.py; 21.12.2026).

What it promises: a dry run counts and writes nothing; a run that writes
backs up first; the AI is not asked without a budget, nor for every zone
without --all; a proposal is merged only by a person's yes, and a merge is
taken back. Every firm here is invented; the AI is a fake.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa

from lead_engine import classify, classify_ai, companies_command as command
from lead_engine import impressum_rules, impressum_store, pages, profiles
from lead_engine import discovery
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_classify import TEXT, FakeAi
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
DOMAIN = "beispiel-systemhaus.de"


@pytest.fixture
def reports(tmp_path, monkeypatch):
    folder = tmp_path / "phase5"
    monkeypatch.setattr(command, "REPORTS", folder)
    return folder


@pytest.fixture(autouse=True)
def zone_30(monkeypatch):
    """Zone 30 holds one invented postcode: the real lists stay on the
    machine of the runs (laeufe/ is not in git)."""
    from lead_engine import gap_report
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: {"30159"})


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(classify_ai, "client", fake)
    classify_ai.reset(None)
    yield fake
    classify_ai.reset(None)


def sql(url, query, **values):
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            result = connection.execute(sa.text(query), values)
            return result.all() if result.returns_rows else None
    finally:
        engine.dispose()


def run(reports, *argv):
    """The exit code and the report this call wrote (None: none)."""
    before = set(reports.glob("*.json")) if reports.exists() else set()
    code = command.main(list(argv))
    new = (set(reports.glob("*.json")) if reports.exists() else set()) - before
    assert len(new) <= 1
    return code, (json.loads(new.pop().read_text(encoding="utf-8"))
                  if new else None)


def candidate(url, domain=DOMAIN, name="Beispiel Systemhaus"):
    """An OSM place with a sure Impressum read (phase 4's work)."""
    raw = {"name": name, "tags": {"addr:street": "Lindenstraße",
                                  "addr:housenumber": "5",
                                  "addr:city": "Hannover"},
           "profiles": {"it": "office=it"}, "lat": 52.37, "lon": 9.73}
    sql(url, "INSERT INTO source_record (source, source_id, domain, url, "
             "postcode, raw) VALUES ('osm', :id, :domain, :link, '30159', "
             "CAST(:raw AS jsonb))", id=f"node/{domain}", domain=domain,
        link=f"https://{domain}/", raw=json.dumps(raw))
    html = (f"<html><body><h1>Impressum</h1><p>{name} GmbH<br>Lindenstraße "
            f"5<br>30159 Hannover</p><p>Geschäftsführer: Jörg Weiß</p>"
            f"<p>Amtsgericht Hannover HRB 123456</p></body></html>")
    page = pages.Page(domain=domain, url=f"https://{domain}/impressum",
                      kind="impressum", origin="live", html=html,
                      fetched_at=NOV)
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            run_id = discovery.start_run(connection, impressum_store.SOURCE,
                                         f"test-{domain}", {})
            page_id, _ = pages.store(connection, page)
            impressum_store.write(connection, page_id, page,
                                  impressum_rules.read(html, domain=domain),
                                  run_id)
            pages.store(connection, pages.Page(
                domain=domain, url=f"https://{domain}/", kind="home",
                origin="live", html=f"<html><body><p>{TEXT}</p></body>"
                                    f"</html>", fetched_at=NOV))
    finally:
        engine.dispose()


def count(url, table):
    return sql(url, f"SELECT count(*) FROM {table}")[0][0]


# -------------------------------------------------------------- profiles

def test_the_profiles_are_written_once_with_a_backup(url, reports, backups):
    code, report = run(reports, "profiles", "--dry-run")
    assert code == command.DONE and len(report["to_write"]) == 4
    assert count(url, "industry_profile") == 0 and backups == []
    code, report = run(reports, "profiles")
    assert code == command.DONE
    assert report["counts"] == {"written": 4, "there": 0}
    assert backups == [1]
    code, report = run(reports, "profiles")
    assert report["counts"] == {"written": 0, "there": 4}


def test_a_threshold_is_set_with_a_note(url, reports, backups):
    run(reports, "profiles")
    code, report = run(reports, "threshold", "it", "--value", "0.2",
                       "--note", "zone 30, 21.12.2026")
    assert code == command.DONE
    row, = sql(url, "SELECT embedding_threshold, embedding_model, "
                    "threshold_note FROM industry_profile WHERE key = 'it'")
    assert (row[0], row[1], row[2]) == (0.2, classify.DEFAULT_MODEL,
                                        "zone 30, 21.12.2026")


# -------------------------------------------------- create and classify

def test_create_then_classify_with_a_budget(url, reports, backups, ai):
    run(reports, "profiles")
    candidate(url)
    code, report = run(reports, "create", "--zone", "30", "--dry-run")
    assert code == command.DONE and report["params"]["create"] == 1
    assert count(url, "company") == 0
    code, report = run(reports, "create", "--zone", "30")
    assert code == command.DONE and report["counts"]["create"] == 1
    assert count(url, "company") == 1
    code, report = run(reports, "classify", "--zone", "30", "--dry-run")
    assert code == command.DONE
    assert report["params"]["to_ask_at_most"] == 2 and ai.asked == []
    code, _ = run(reports, "classify", "--zone", "30")
    assert code == command.FAILED and ai.asked == []     # no budget
    code, report = run(reports, "classify", "--zone", "30",
                       "--budget-usd", "0.5")
    assert code == command.DONE
    assert report["counts"]["asked"] == 2
    assert 0 < report["spent_usd"] <= 0.5
    found = {row.profile: row.result for row in sql(
        url, "SELECT profile, result FROM profile_result")}
    assert found == {"it": "yes", profiles.AUTOMATION: "yes"}


def test_every_zone_needs_all(url, reports, backups, ai):
    run(reports, "profiles")
    code, _ = run(reports, "classify", "--budget-usd", "1")
    assert code == command.FAILED
    code, _ = run(reports, "home", "--live")
    assert code == command.FAILED
    code, report = run(reports, "classify", "--all", "--dry-run")
    assert code == command.DONE


def test_without_the_profiles_the_judging_is_refused(url, reports, ai):
    code, _ = run(reports, "classify", "--zone", "30", "--dry-run")
    assert code == command.FAILED


def test_a_zone_without_postcodes_is_refused_not_read_as_every_zone(
        url, reports, backups, ai, monkeypatch, capsys):
    from lead_engine import gap_report
    monkeypatch.setattr(gap_report, "zone_codes", lambda zone, profile: [])
    run(reports, "profiles")
    candidate(url)
    for argv in (("create", "--zone", "30"),
                 ("home", "--zone", "30", "--live", "--dry-run"),
                 ("classify", "--zone", "30", "--budget-usd", "1")):
        code, report = run(reports, *argv)
        assert code == command.FAILED and report is None, argv
    assert "lists of postcodes are empty" in capsys.readouterr().err
    assert count(url, "company") == 0 and ai.asked == []
    assert backups == [1]                          # the profiles' only


# ------------------------------------------------------- merge and undo

def test_merge_lists_first_and_writes_with_a_backup(url, reports, backups):
    for number, domain in ((1, "beispiel-it.de"),
                           (2, "beispiel-it-hannover.de")):
        sql(url, "INSERT INTO company (firma_uid, kennung, domain, "
                 "first_seen) VALUES (:uid, :domain, :domain, :seen)",
            uid=f"f-{number:012x}", domain=domain,
            seen=datetime(2026, number, 1, tzinfo=timezone.utc))
        candidate(url, domain, "Beispiel IT")
    code, report = run(reports, "merge", "--dry-run")
    assert code == command.DONE and report["counts"] == {
        "merge_register": 1}
    assert backups == [] and count(url, "company_merge") == 0
    code, report = run(reports, "merge")
    assert code == command.DONE and backups == [1]
    merge_id = report["actions"][0]["merge_id"]
    assert sql(url, "SELECT merged_into FROM company WHERE firma_uid = "
                    "'f-000000000002'")[0][0] == "f-000000000001"
    code, report = run(reports, "undo", str(merge_id), "--by", "Dafina",
                       "--reason", "two firms")
    assert code == command.DONE and len(backups) == 2
    assert sql(url, "SELECT count(*) FROM company WHERE merged_into IS "
                    "NOT NULL")[0][0] == 0


def test_a_proposal_waits_for_a_person(url, reports, backups):
    for number, name in ((1, "Beispiel Systemhaus GmbH"),
                         (2, "Beispiel Systemhaus")):
        sql(url, "INSERT INTO company (firma_uid, kennung, legal_name, "
                 "postcode) VALUES (:uid, :uid, :name, '30159')",
            uid=f"f-{number:012x}", name=name)
    code, report = run(reports, "proposals", "--no-splink")
    assert code == command.DONE
    assert report["counts"] == {"propose_name_postcode": 1}
    assert sql(url, "SELECT count(*) FROM company WHERE merged_into IS "
                    "NOT NULL")[0][0] == 0
    code, report = run(reports, "waiting")
    assert code == command.DONE and len(report["proposals"]) == 1
    proposal = report["proposals"][0]["id"]
    code, report = run(reports, "confirm", str(proposal), "--by", "Dafina")
    assert code == command.DONE
    assert report["decided"]["decided_by"] == "Dafina"
    code, _ = run(reports, "reject", str(proposal), "--by", "Dafina")
    assert code == command.FAILED                  # it is merged, not waiting
