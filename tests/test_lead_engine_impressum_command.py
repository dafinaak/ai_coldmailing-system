"""Phase 4: the command of the Impressum (lead_engine/impressum_command.py,
werkzeuge/lead-engine-impressum.py; 21.12.2026).

What it promises: a dry run counts and writes nothing; a run backs up first,
fetches and reads, and is not done twice; a second run changes nothing; the
archive's refusal ends a run as "not finished"; the comparison with the old
chain counts firm by firm. Every firm and person here is invented.
"""
from datetime import datetime, timezone
import json

import pytest
import sqlalchemy as sa

from lead_engine import discover_command, gap_report
from lead_engine import impressum_command as command
from lead_engine import impressum_fetch, impressum_nlp, impressum_rules
from lead_engine import live_crawl
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.test_lead_engine_impressum_fetch import place, record
from tests.test_lead_engine_live_crawl import Web, page_answer

NOV = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


def page(*lines, firm="Beispiel GmbH"):
    body = "".join(f"<p>{line}</p>"
                   for line in (*lines, "Amtsgericht Hannover HRB 123456"))
    return (f"<html><body><h1>Impressum</h1><p>{firm}<br>Lindenstraße 5<br>"
            f"30159 Hannover</p>{body}</body></html>")


@pytest.fixture
def reports(tmp_path, monkeypatch):
    folder = tmp_path / "phase4"
    monkeypatch.setattr(command, "REPORTS", folder)
    return folder


@pytest.fixture
def url(migrated_database, monkeypatch):
    empty_the_tables(migrated_database)
    monkeypatch.setattr(discover_command, "database_url",
                        lambda: migrated_database)
    return migrated_database


@pytest.fixture
def backups(monkeypatch):
    made = []

    def fake():
        made.append(1)
        return {"dump": f"test-{len(made)}.dump"}
    monkeypatch.setattr(discover_command, "backup_and_verify", fake)
    return made


@pytest.fixture
def archive(monkeypatch):
    records, asked = {}, []

    def fetch(filename, offset, length, *, session, pause, max_tries):
        asked.append(offset)
        answer = records[offset]
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(impressum_fetch, "fetch", fetch)
    monkeypatch.setattr(impressum_fetch, "pause", lambda seconds: None)
    impressum_fetch.reset()
    yield records
    impressum_fetch.reset()


def sql(url, query, **values):
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            result = connection.execute(sa.text(query), values)
            return result.all() if result.returns_rows else None
    finally:
        engine.dispose()


def firm(url, number, domain, postcode="30159", html=None, records=None):
    uid = f"f-{number:012x}"
    sql(url, "INSERT INTO company (firma_uid, kennung, domain, postcode) "
             "VALUES (:uid, :uid, :domain, :postcode)", uid=uid,
        domain=domain, postcode=postcode)
    sql(url, "INSERT INTO source_record (source, source_id, domain, raw) "
             "VALUES ('common_crawl', :domain, :domain, CAST(:raw AS jsonb))",
        domain=domain, raw=json.dumps({"impressum": place(domain, number)}))
    if records is not None:
        records[number] = record(html or page("Geschäftsführer: Jörg Weiß"))
    return uid


def old_person(url, uid, name, key):
    sql(url, "INSERT INTO person (firma_uid, full_name, name_key, role, "
             "role_group, found_on) VALUES (:uid, :name, :key, "
             "'Geschäftsführer', 'managing_director', 'history')",
        uid=uid, name=name, key=key)


def reports_of(folder):
    return sorted(folder.glob("*.json")) if folder.exists() else []


def run(reports, *argv):
    """The exit code of the command and the report this one call wrote."""
    before = set(reports_of(reports))
    code = command.main(list(argv))
    (path,) = set(reports_of(reports)) - before
    return code, json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ runs

def test_a_dry_run_counts_and_writes_nothing(url, reports, backups, archive,
                                             capsys):
    firm(url, 1, "alpha.de", records=archive)
    sql(url, "INSERT INTO company (firma_uid, kennung, domain) VALUES "
             "('f-0000000000ff', 'f-0000000000ff', 'ohne-archiv.de')")
    code, report = run(reports, "fetch", "--dry-run")
    assert code == command.DONE
    out = capsys.readouterr().out
    assert "dry run, counted only, nothing written" in out
    assert "with_archive_page" in out
    assert backups == [] and not sql(url, "SELECT * FROM page")
    assert report["without_archive_page"] == ["ohne-archiv.de"]
    assert report["params"]["with_archive_page"] == 1


def test_fetch_then_read_backs_up_and_writes(url, reports, backups,
                                             archive, capsys):
    uid = firm(url, 1, "alpha.de", records=archive)
    assert command.main(["fetch"]) == command.DONE
    assert command.main(["read"]) == command.DONE
    out = capsys.readouterr().out
    assert out.count("left alone, checked before and after") == 2
    assert backups == [1, 1]
    assert [row.name_key for row in sql(
        url, "SELECT name_key FROM person WHERE firma_uid = :uid",
        uid=uid)] == ["jörg weiss"]
    assert len(reports_of(reports)) == 2


def test_a_run_is_not_done_twice_and_again_changes_nothing(url, reports,
                                                           backups, archive,
                                                           capsys):
    firm(url, 1, "alpha.de", records=archive)
    command.main(["fetch"])
    command.main(["read"])
    assert command.main(["read"]) == command.DONE
    assert "already done" in capsys.readouterr().out
    before = sql(url, "SELECT * FROM person ORDER BY id")
    code, again = run(reports, "read", "--again")
    assert code == command.DONE and again["others_unchanged"] is True
    assert again["counts"]["records_unchanged"] == 1
    assert not {"records_inserted", "records_updated", "persons_added",
                "persons_followed"} & set(again["counts"])
    assert sql(url, "SELECT * FROM person ORDER BY id") == before


def test_a_read_dry_run_shows_what_the_rules_read(url, reports, backups,
                                                  archive, capsys):
    firm(url, 1, "alpha.de", records=archive)
    firm(url, 2, "beta.de", records=archive,
         html=page("Telefon: 0511 123456"))
    command.main(["fetch"])
    assert command.main(["read", "--dry-run"]) == command.DONE
    out = capsys.readouterr().out
    assert f"unsure: {impressum_rules.NO_HEAD}: 1" in out
    assert not sql(url, "SELECT * FROM source_record "
                        "WHERE source = 'impressum'")


def test_the_archives_refusal_ends_the_run_unfinished(url, reports, backups,
                                                      archive, capsys):
    firm(url, 1, "alpha.de", records=archive)
    archive[1] = RuntimeError("HTTP 403")
    assert command.main(["fetch"]) == command.NOT_FINISHED
    assert "the archive refused three times in a row" in (
        capsys.readouterr().out)


def test_a_zone_holds_the_run_to_its_postcodes(url, reports, backups,
                                               archive, monkeypatch, capsys):
    firm(url, 1, "alpha.de", postcode="30159", records=archive)
    firm(url, 2, "beta.de", postcode="80331", records=archive)
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: {"30159", "30161"})
    assert command.main(["fetch", "--zone", "30", "--profile", "it"]) == (
        command.DONE)
    assert [row.domain for row in sql(url, "SELECT domain FROM page")] == [
        "alpha.de"]
    assert "zone-30-it" in reports_of(reports)[0].name


def test_an_unknown_zone_fails_before_the_database(reports, monkeypatch,
                                                   capsys):
    def unknown(zone, profile):
        raise KeyError(f"Zone '{zone}' steht nicht in der Tabelle")
    monkeypatch.setattr(gap_report, "zone_codes", unknown)
    monkeypatch.setattr(discover_command, "database_url",
                        lambda: pytest.fail("the database was asked"))
    assert command.main(["read", "--zone", "999"]) == command.FAILED
    assert capsys.readouterr().err.startswith("failed: zone 999 (it): ")


def test_a_database_that_is_not_there_says_how_to_start_it(monkeypatch,
                                                           reports, capsys):
    monkeypatch.setattr(
        discover_command, "database_url",
        lambda: "postgresql+psycopg://x:y@127.0.0.1:1/none?connect_timeout=2")
    assert command.main(["fetch", "--dry-run"]) == command.FAILED
    assert "werkzeuge/lead-engine-stack.sh up db" in capsys.readouterr().err


def test_without_spacy_a_read_is_refused(url, reports, backups, archive,
                                         monkeypatch, capsys):
    firm(url, 1, "alpha.de", records=archive)
    command.main(["fetch"])

    def missing():
        raise impressum_nlp.NlpMissing("spaCy is not installed; install it "
                                       "with: ...")
    monkeypatch.setattr(impressum_nlp, "version", missing)
    assert command.main(["read"]) == command.FAILED
    assert "spaCy is not installed" in capsys.readouterr().err
    assert backups == [1]                     # only the fetch's


def test_other_versions_of_spacy_read_the_pages_again(url, reports, backups,
                                                      archive, monkeypatch):
    firm(url, 1, "alpha.de", records=archive)
    command.main(["fetch"])
    monkeypatch.setattr(impressum_nlp, "version", lambda: "spacy-A")
    code, first = run(reports, "read")
    monkeypatch.setattr(impressum_nlp, "version", lambda: "spacy-B")
    code, second = run(reports, "read")
    assert code == command.DONE and not second.get("already_done")
    assert first["key"] != second["key"]
    assert second["params"]["nlp_version"] == "spacy-B"
    assert second["counts"]["records_updated"] == 1


# ----------------------------------------------------------------- live

@pytest.fixture
def web(monkeypatch):
    found = Web()
    monkeypatch.setattr(live_crawl, "crawl", found.crawl)
    monkeypatch.setattr(live_crawl, "render", found.render)
    monkeypatch.setattr(live_crawl, "pause", lambda seconds: None)
    monkeypatch.setattr(live_crawl, "renderer_ready", lambda: None)
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: {"30159"})
    live_crawl.reset()
    yield found
    live_crawl.reset()


def website(url, number, domain, postcode="30159"):
    uid = f"f-{number:012x}"
    sql(url, "INSERT INTO company (firma_uid, kennung, domain, postcode) "
             "VALUES (:uid, :uid, :domain, :postcode)", uid=uid,
        domain=domain, postcode=postcode)


def test_a_live_visit_needs_a_zone_or_all(reports, monkeypatch, capsys):
    monkeypatch.setattr(discover_command, "database_url",
                        lambda: pytest.fail("the database was asked"))
    assert command.main(["live"]) == command.FAILED
    assert "needs --all" in capsys.readouterr().err


def test_a_live_dry_run_counts_and_visits_nobody(url, reports, backups, web,
                                                 capsys):
    website(url, 1, "alpha.de")
    website(url, 2, "beta.de")
    code, report = run(reports, "live", "--zone", "30", "--dry-run")
    assert code == command.DONE
    assert report["params"]["without_archive_page"] == 2
    assert report["crawl_job"] == {"not_noted_yet": 2}
    out = capsys.readouterr().out
    assert "the websites see the name: " + live_crawl.USER_AGENT in out
    assert web.visits == [] and backups == []
    assert not sql(url, "SELECT * FROM crawl_job")


def test_a_live_visit_of_a_zone(url, reports, backups, web, capsys):
    website(url, 1, "alpha.de")
    website(url, 2, "fern.de", postcode="80331")
    web.answers["alpha.de"] = page_answer("alpha.de")
    code, report = run(reports, "live", "--zone", "30")
    assert code == command.DONE and report["others_unchanged"]
    assert web.visits == [["alpha.de"]] and backups == [1]
    assert [row.status for row in sql(url, "SELECT status FROM crawl_job")
            ] == ["done"]
    assert "stored" in capsys.readouterr().out


def test_without_the_browser_a_live_visit_is_refused(url, reports, backups,
                                                     web, monkeypatch,
                                                     capsys):
    website(url, 1, "alpha.de")
    monkeypatch.setattr(live_crawl, "renderer_ready",
                        lambda: "Playwright is not installed; install ...")
    assert command.main(["live", "--zone", "30"]) == command.FAILED
    assert "Playwright is not installed" in capsys.readouterr().err
    assert web.visits == [] and backups == []


# -------------------------------------------------------------- compare

def test_the_comparison_with_the_old_chain(url, reports, backups, archive,
                                           capsys):
    same = firm(url, 1, "same.de", records=archive)
    old_person(url, same, "Jörg Weiß", "jörg weiss")
    other = firm(url, 2, "other.de", records=archive,
                 html=page("Geschäftsführer: Peter Neu"))
    old_person(url, other, "Karl Alt", "karl alt")
    nobody = firm(url, 3, "nobody.de", records=archive,
                  html=page("Telefon: 0511 123456"))
    old_person(url, nobody, "Eva Alt", "eva alt")
    firm(url, 4, "new-only.de", records=archive)
    command.main(["fetch"])
    command.main(["read"])
    capsys.readouterr()
    code, report = run(reports, "compare")
    assert code == command.DONE
    out = capsys.readouterr().out
    counts = report["counts"]
    assert (counts["same"], counts["different"],
            counts["rules_found_nobody"], counts["old_chain_found_nobody"]) == (
        1, 1, 1, 1)
    assert report["same_head_percent"] == pytest.approx(33.3)
    assert report["good_enough"] is False
    assert "NOT reached" in out
    assert {item["domain"]: item["verdict"]
            for item in report["differences"]} == {
        "other.de": "different", "nobody.de": "rules_found_nobody"}
    assert report["differences"][1]["old_chain"] == ["Karl Alt"]
