"""Phase 8: the command of the reviewed lists and the uploads
(lead_engine/push_command.py, werkzeuge/lead-engine-instantly.py;
22.12.2026).

What it promises: a reviewed file is approved and written down; an upload
reads Instantly's history first, and without it nothing goes; a dry run
reads and writes nothing; a real upload backs up first; a campaign that is
not a Draft or Paused takes nobody; an upload stopped half way says so with
its own exit code; the send approval starts nothing; the status shows the
uploads, the campaigns and the warnings.

Instantly here is invented: nothing leaves this machine. Every firm, person
and address is invented; the domains end in ".example".
"""
import json
from pathlib import Path
import subprocess
import sys

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (emails_command, exclusions, export, instantly_history,
                         instantly_push, profiles)
from lead_engine import push_command as command
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import days_ago, one, sql
from tests.test_lead_engine_export import five, make  # noqa: F401
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)
from tests.test_lead_engine_instantly_push import (CAMPAIGN, Answer,
                                                   FakeInstantly)

PROJECT = Path(__file__).resolve().parents[1]


class FakeAccount(FakeInstantly):
    """The invented Instantly, with the two questions of the history
    reader too."""

    def request(self, method, url, headers=None, timeout=None, json=None,
                params=None):
        path = url.removeprefix(instantly_push.BASE)
        if method == "GET" and path == "/campaigns":
            self.asked.append((method, path, params))
            return Answer(200, {"items": [dict(self.campaign)]})
        if method == "POST" and path == "/leads/list":
            self.asked.append((method, path, json))
            return Answer(200, {"items": []})
        return super().request(method, url, headers=headers,
                               timeout=timeout, json=json, params=params)


@pytest.fixture
def engine(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def account():
    return FakeAccount()


@pytest.fixture
def project(tmp_path, monkeypatch, account):
    monkeypatch.setattr(command, "PROJECT", tmp_path)
    monkeypatch.setattr(command, "REPORTS", tmp_path / "phase8")
    monkeypatch.setattr(emails_command, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("INSTANTLY_API_KEY", "test-key")
    monkeypatch.setattr(command, "_readers", lambda: {
        "blocklist": lambda daten_dir: [],
        "contacted": lambda daten_dir: set(),
        "lists": lambda daten_dir: ((), ())})
    monkeypatch.setattr(emails_command, "_instantly_reader", lambda key: (
        instantly_history.Reader(key, session=account)))
    monkeypatch.setattr(command, "_writer", lambda key: (
        instantly_push.Writer(key, session=account, sleep=lambda _: None)))
    return tmp_path


def run(project, *argv):
    """The exit code and the report this call wrote (None: none)."""
    folder = project / "phase8"
    before = set(folder.glob("*.json")) if folder.exists() else set()
    code = command.main([str(arg) for arg in argv])
    new = (set(folder.glob("*.json")) if folder.exists() else set()) - before
    assert len(new) <= 1
    return code, (json.loads(new.pop().read_text(encoding="utf-8"))
                  if new else None)


@pytest.fixture
def listed(engine, five, project):
    """A list of the five invented firms, in the project's exports."""
    return make(engine, project / export.FOLDER, catch_all=True)


@pytest.fixture
def reviewed(listed, project):
    code, report = run(project, "review", "--export", listed["id"], "--by",
                       "Dafina")
    assert code == command.DONE
    return report["review_id"]


def adds(account):
    return [body for method, path, body in account.asked
            if path == "/leads/add"]


# ---------------------------------------------------------------- review

def test_a_reviewed_file_is_approved_and_written_down(engine, listed,
                                                      project):
    code, report = run(project, "review", "--export", listed["id"], "--by",
                       "Dafina")
    assert code == command.DONE
    assert report["counts"]["accepted"] == 2
    assert report["file"] == listed["file_name"]
    assert one(engine, "SELECT reviewed_by FROM export_review") == "Dafina"


def test_a_file_that_is_not_there_is_refused(engine, listed, project,
                                             capsys):
    code, report = run(project, "review", "--export", listed["id"],
                       "--file", "nowhere.xlsx", "--by", "Dafina")
    assert (code, report) == (command.FAILED, None)
    assert "not a file in" in capsys.readouterr().err


# ---------------------------------------------------------------- push

def test_a_dry_run_reads_instantly_and_writes_nothing(engine, project,
                                                      reviewed, account,
                                                      backups):
    tables = ("instantly_push", "send_event", "campaign_status",
              "discovery_run")
    before = {table: one(engine, f"SELECT count(*) FROM {table}")
              for table in tables}
    code, report = run(project, "push", "--review", reviewed, "--campaign",
                       CAMPAIGN, "--by", "Dafina", "--dry-run")
    assert code == command.DONE and report["dry_run"]
    assert report["counts"] == {"go": 2, "engine_going": 2}
    assert report["campaign"]["status_word"] == "Draft"
    assert report["history"]["campaigns"] == 1
    assert {row["outcome"] for row in report["rows"]} == {"go"}
    assert adds(account) == [] and backups == []
    assert {table: one(engine, f"SELECT count(*) FROM {table}")
            for table in tables} == before


def test_an_upload_reads_the_history_first_and_backs_up(engine, project,
                                                        reviewed, account,
                                                        backups):
    code, report = run(project, "push", "--review", reviewed, "--campaign",
                       CAMPAIGN, "--by", "Dafina")
    assert code == command.DONE
    assert report["status"] == "done" and report["error"] is None
    assert report["counts"] == {"uploaded": 2}
    assert report["instantly"]["leads_uploaded"] == 2
    assert len(backups) == 1 and report["backup"]["dump"] == "test-1.dump"
    asked = [(method, path) for method, path, _ in account.asked]
    # The history first, then the campaign, then the contacts.
    assert asked[:2] == [("GET", "/campaigns"), ("POST", "/leads/list")]
    assert asked[2:] == [("GET", f"/campaigns/{CAMPAIGN}"),
                         ("GET", f"/campaigns/{CAMPAIGN}"),
                         ("POST", "/leads/add")]
    with engine.begin() as connection:
        assert instantly_history.last_read(connection) is not None


def test_without_the_history_nothing_goes(engine, project, reviewed,
                                          account, capsys):
    def broken(method, url, **more):
        return Answer(503, {})
    account.request = broken
    code, report = run(project, "push", "--review", reviewed, "--campaign",
                       CAMPAIGN, "--by", "Dafina")
    assert (code, report) == (command.FAILED, None)
    assert "503" in capsys.readouterr().err
    assert one(engine, "SELECT count(*) FROM instantly_push") == 0


def test_without_a_key_nothing_is_asked(engine, project, reviewed, account,
                                        monkeypatch, capsys):
    monkeypatch.delenv("INSTANTLY_API_KEY")
    code, _ = run(project, "push", "--review", reviewed, "--campaign",
                  CAMPAIGN, "--by", "Dafina", "--dry-run")
    assert code == command.FAILED
    assert "INSTANTLY_API_KEY" in capsys.readouterr().err
    assert account.asked == []


def test_a_campaign_that_is_sending_takes_nobody(engine, project, reviewed,
                                                 account, backups, capsys):
    account.campaign["status"] = 1
    code, _ = run(project, "push", "--review", reviewed, "--campaign",
                  CAMPAIGN, "--by", "Dafina")
    assert code == command.FAILED
    assert "only into a Draft or a Paused" in capsys.readouterr().err
    assert adds(account) == []


def test_an_upload_stopped_half_way_says_so(engine, project, reviewed,
                                            account, backups, monkeypatch):
    monkeypatch.setattr(instantly_push, "BATCH", 1)

    def started(fake):
        fake.campaign["status"] = 1
    account.after_add = started
    code, report = run(project, "push", "--review", reviewed, "--campaign",
                       CAMPAIGN, "--by", "Dafina")
    assert code == command.NOT_FINISHED
    assert report["status"] == "stopped" and "Active now" in report["error"]
    assert report["counts"] == {"uploaded": 1, "pending": 1}


# ------------------------------------------------- send approval, status

def test_the_send_approval_is_written_and_starts_nothing(engine, project,
                                                         account):
    code, report = run(project, "send-approval", "--campaign", CAMPAIGN,
                       "--by", "Dafina", "--note", "Testmail ok")
    assert code == command.DONE
    assert report["approved_by"] == "Dafina"
    assert "started by Dafina in Instantly" in report["note"]
    assert account.asked == []
    code, report = run(project, "send-approval", "--campaign", CAMPAIGN,
                       "--by", "Dafina", "--withdraw")
    assert (code, report["withdrawn"]) == (command.DONE, 1)
    code, _ = run(project, "send-approval", "--campaign", CAMPAIGN,
                  "--by", "Dafina", "--withdraw")
    assert code == command.FAILED


def test_the_status_shows_uploads_campaigns_and_warnings(engine, project,
                                                         reviewed, account,
                                                         backups, capsys):
    run(project, "push", "--review", reviewed, "--campaign", CAMPAIGN,
        "--by", "Dafina")
    sql(engine, "INSERT INTO campaign_status (campaign_id, name, status, "
                "seen_at, source) VALUES (:c, 'Test Kampagne', 1, :at, "
                "'history')", c=CAMPAIGN, at=days_ago(-1))
    capsys.readouterr()
    code, report = run(project, "status")
    assert code == command.DONE
    [push] = report["pushes"]
    assert push["rows"]["uploaded"] == 2
    [campaign] = report["campaigns"]
    assert campaign["status_word"] == "Active"
    [warning] = report["warnings"]
    assert "without Dafina's word" in warning
    printed = capsys.readouterr().out
    assert "WARNING: The campaign Test Kampagne" in printed
    assert "no send approval" in printed


def test_the_tool_runs_the_command():
    found = subprocess.run(
        [sys.executable, str(PROJECT / "werkzeuge" /
                             "lead-engine-instantly.py"), "--help"],
        capture_output=True, text=True, cwd=PROJECT, timeout=60)
    assert found.returncode == 0
    for word in ("review", "push", "send-approval", "status"):
        assert word in found.stdout
    assert "Starts no campaign" in " ".join(found.stdout.split())


def test_a_blocklist_that_cannot_be_read_stops_the_whole_upload(
        engine, project, reviewed, account, backups, monkeypatch, capsys):
    def unreadable(daten_dir):
        raise OSError("the list of /domains is not there")
    monkeypatch.setattr(command, "_readers", lambda: {
        "blocklist": unreadable, "contacted": lambda daten_dir: set(),
        "lists": lambda daten_dir: ((), ())})
    code, report = run(project, "push", "--review", reviewed, "--campaign",
                       CAMPAIGN, "--by", "Dafina")
    assert (code, report) == (command.FAILED, None)
    assert "blocklist cannot be read" in capsys.readouterr().err
    assert account.asked == [] and backups == []
    assert one(engine, "SELECT count(*) FROM instantly_push") == 0


# ------------------------------------------------------ samples (V12)

TEXT = {"sequences": [{"steps": [
    {"variants": [{"subject": "Frage an {{companyName}}",
                   "body": "<p>{{anrede}},</p><p>eine kurze Frage zu "
                           "{{ companyName }}.</p><div>{{website}}</div>"
                           "<div>{{accountSignature}}</div>"}]},
    {"variants": [{"subject": "Re: Frage", "body": "{{anrede}}, nur kurz "
                                                   "nachgefragt."}]}]}]}


def test_five_samples_show_what_the_contacts_would_get(engine, project,
                                                       reviewed, account,
                                                       backups, tmp_path,
                                                       capsys):
    account.campaign.update(TEXT)
    _, pushed = run(project, "push", "--review", reviewed, "--campaign",
                    CAMPAIGN, "--by", "Dafina")
    asked = len(account.asked)
    from pipeline.kampagnen_pruefung import referenz_aus_kampagne
    reference = tmp_path / "kampagne-referenz.json"
    reference.write_text(json.dumps(referenz_aus_kampagne(account.campaign)),
                         encoding="utf-8")
    capsys.readouterr()
    code, report = run(project, "samples", "--push", pushed["push_id"],
                       "--reference", reference)
    assert code == command.DONE
    assert report["steps"] == 2 and len(report["samples"]) == 2
    nina = next(s for s in report["samples"]
                if s["address"] == "nina@gut-muster.example")
    first, second = nina["mails"]
    assert first["subject"] == "Frage an Gut Muster"
    assert first["body"].splitlines()[0] == "Frau Muster,"
    assert "eine kurze Frage zu Gut Muster." in first["body"]
    assert "[accountSignature: Instantly]" in first["body"]
    assert second["body"] == "Frau Muster, nur kurz nachgefragt."
    assert report["unfilled"] == ["website"]
    assert report["differences"] == []
    printed = capsys.readouterr().out
    assert "variables left empty: website" in printed
    assert "the text is the one approved" in printed
    # Read only: one question, the campaign.
    assert [(m, p) for m, p, _ in account.asked[asked:]] == [
        ("GET", f"/campaigns/{CAMPAIGN}")]
    # The text changed in Instantly since: named.
    account.campaign["sequences"][0]["steps"][1]["variants"][0][
        "subject"] = "Noch eine Frage"
    code, report = run(project, "samples", "--push", pushed["push_id"],
                       "--reference", reference)
    assert any("Betreff geaendert" in line for line in report["differences"])


def test_samples_of_an_upload_that_is_not_there(engine, project, capsys):
    code, _ = run(project, "samples", "--push", 99)
    assert code == command.FAILED
    assert "no upload 99" in capsys.readouterr().err


def test_a_text_is_read_as_a_person_reads_it():
    from lead_engine import push_samples
    assert push_samples.plain("<p>Guten&nbsp;Tag</p><p>Zeile <b>zwei</b>"
                              "</p>") == "Guten Tag\nZeile zwei"
    filled, empty = push_samples.fill("{{ anrede }} {{Unknown}}",
                                      {"anrede": "Herr Muster"})
    assert (filled, empty) == ("Herr Muster ", {"Unknown"})
