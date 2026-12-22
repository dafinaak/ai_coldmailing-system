"""Phase 6: the command of the addresses (lead_engine/emails_command.py,
werkzeuge/lead-engine-emails.py; 21.12.2026).

What it promises: a dry run counts and writes nothing; a run that writes
backs up first; no mail server is asked without --max-checks and the switch
for real checks; Dropcontact is not asked without --max-credits and its
key; Instantly is only read. Every firm here is invented; DNS, Reacher,
Dropcontact and Instantly are fakes.
"""
import json
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import emails_command as command
from lead_engine import mail_dns, profiles, reacher
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (address, addresses, checks, domain,
                                      firm, head, ready, sql)
from tests.test_lead_engine_dropcontact_fallback import (FakeDropcontact,
                                                         row)
from tests.test_lead_engine_impressum_command import (  # noqa: F401
    backups, url)
from tests.test_lead_engine_instantly_history import (CAMPAIGN,
                                                      FakeInstantly, lead)


@pytest.fixture
def engine(url):
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        profiles.ensure(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def reports(tmp_path, monkeypatch):
    folder = tmp_path / "phase6"
    monkeypatch.setattr(command, "REPORTS", folder)
    monkeypatch.setattr(command, "PROJECT", tmp_path)
    monkeypatch.setattr(command, "ENV_FILE", tmp_path / ".env")
    for name in ("DROPCONTACT_API_KEY", "INSTANTLY_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return folder


@pytest.fixture(autouse=True)
def zone_30(monkeypatch):
    """Zone 30 holds one invented postcode: the real lists stay on the
    machine of the runs (laeufe/ is not in git)."""
    from lead_engine import gap_report
    monkeypatch.setattr(gap_report, "zone_codes",
                        lambda zone, profile: {"30159"})


@pytest.fixture
def dns(monkeypatch):
    answers = {}
    monkeypatch.setattr(mail_dns, "mx_records",
                        lambda name, **more: answers.get(
                            name, [(10, "mx.mail.example")]))
    monkeypatch.setattr(mail_dns, "_lookup",
                        {"function": lambda name: answers.get(
                            name, [(10, "mx.mail.example")])})
    return answers


def run(reports, *argv):
    """The exit code and the report this call wrote (None: none)."""
    before = set(reports.glob("*.json")) if reports.exists() else set()
    code = command.main(list(argv))
    new = (set(reports.glob("*.json")) if reports.exists() else set()) - before
    assert len(new) <= 1
    return code, (json.loads(new.pop().read_text(encoding="utf-8"))
                  if new else None)


def a_head(engine, first="Jürgen", last="Müller",
           website="beispiel.example"):
    uid = firm(engine, f"{last} GmbH", website)
    ready(engine, uid)
    return uid, head(engine, uid, first, last)


# ------------------------------------------------------- the free half

def test_dry_runs_write_nothing(engine, reports, backups, dns):
    a_head(engine)
    for argv in (["home-emails", "--dry-run"], ["mx", "--dry-run"],
                 ["learn", "--dry-run"], ["backtest"],
                 ["candidates", "--dry-run"], ["verify", "--dry-run"],
                 ["recheck", "--dry-run"], ["dropcontact", "--dry-run"]):
        code, report = run(reports, *argv)
        assert code == command.DONE, argv
        assert report["dry_run"], argv
    assert backups == []
    assert sql(engine, "SELECT * FROM domain_mail") == []
    assert sql(engine, "SELECT * FROM email") == []


def test_the_free_half_from_dns_to_the_guesses(engine, reports, backups,
                                               dns):
    uid, person = a_head(engine)
    other = head(engine, uid, "Anna", "Berg")
    address(engine, "a.berg@beispiel.example", uid, other, origin="history",
            status="valid")
    code, report = run(reports, "mx", "--zone", "30")
    assert code == command.DONE and report["others_unchanged"]
    assert sql(engine, "SELECT provider FROM domain_mail")[0].provider == \
        "other"
    code, report = run(reports, "learn")
    assert code == command.DONE and report["others_unchanged"]
    assert sql(engine, "SELECT learned_format FROM domain_mail")[0] \
        .learned_format == "f.last joined/std joined/std"
    code, report = run(reports, "candidates", "--zone", "30")
    assert code == command.DONE
    found = addresses(engine, person)
    assert len(found) == 5
    assert next(iter(found)) == "j.mueller@beispiel.example"
    code, report = run(reports, "candidates", "--zone", "30", "--again")
    assert code == command.DONE and addresses(engine, person) == found
    assert len(backups) == 4
    code, report = run(reports, "backtest")
    assert code == command.DONE and report["readable"] == 1
    assert len(backups) == 4


# ------------------------------------------------------------ the checks

def test_no_check_without_a_ceiling_or_with_the_switch_off(engine, reports,
                                                           backups,
                                                           monkeypatch):
    uid, person = a_head(engine)
    domain(engine, "beispiel.example")
    address(engine, "jm@beispiel.example", uid, person, origin="published")
    asked = []
    monkeypatch.setattr(reacher, "check",
                        lambda address, **more: asked.append(address))
    monkeypatch.setattr(command, "_settings", lambda: SimpleNamespace(
        reacher_real_checks=False))
    assert run(reports, "verify", "--zone", "30") == (command.FAILED, None)
    assert run(reports, "verify", "--zone", "30", "--max-checks", "5") == \
        (command.FAILED, None)
    assert asked == [] and backups == []


def test_a_check_run_with_everything_it_needs(engine, reports, backups,
                                              monkeypatch):
    uid, person = a_head(engine)
    domain(engine, "beispiel.example")
    address(engine, "jm@beispiel.example", uid, person, origin="published")
    asked = []

    def fake(address, **more):
        asked.append(address)
        return {"address": address, "status": "safe",
                "raw": {"is_reachable": "safe"}}
    monkeypatch.setattr(reacher, "check", fake)
    monkeypatch.setattr(command, "_settings", lambda: SimpleNamespace(
        reacher_real_checks=True))
    code, report = run(reports, "verify", "--zone", "30", "--max-checks",
                       "5", "--minutes", "1")
    assert code == command.DONE
    assert asked == ["jm@beispiel.example"]
    assert report["found"]["reacher: valid"] == 1
    assert addresses(engine)["jm@beispiel.example"].status == "valid"
    assert len(backups) == 1


# ------------------------------------------------------- Dropcontact

def unresolved(engine):
    uid, person = a_head(engine)
    domain(engine, "beispiel.example")
    address(engine, "j.mueller@beispiel.example", uid, person,
            origin="generated", status="invalid", confidence=0.4)
    return person


def test_dropcontact_needs_a_ceiling_and_its_key(engine, reports, backups,
                                                 monkeypatch, tmp_path):
    unresolved(engine)
    client = FakeDropcontact()
    monkeypatch.setattr(command, "_dropcontact_client", lambda key: client)
    code, report = run(reports, "dropcontact", "--dry-run")
    assert code == command.DONE and report["params"]["to_ask"] == 1
    assert run(reports, "dropcontact") == (command.FAILED, None)
    assert run(reports, "dropcontact", "--max-credits", "5") == \
        (command.FAILED, None)
    assert client.handed == [] and backups == []


def test_dropcontact_with_its_key_and_a_ceiling(engine, reports, backups,
                                                monkeypatch, tmp_path):
    person = unresolved(engine)
    (tmp_path / ".env").write_text("DROPCONTACT_API_KEY='test-key'\n",
                                   encoding="utf-8")
    keys, client = [], FakeDropcontact({("Jürgen", "Müller"): row(
        "Jürgen", "Müller", "juergen.mueller@beispiel.example")})

    def made(key):
        keys.append(key)
        return client
    monkeypatch.setattr(command, "_dropcontact_client", made)
    code, report = run(reports, "dropcontact", "--max-credits", "5")
    assert code == command.DONE and report["others_unchanged"]
    assert keys == ["test-key"]
    assert addresses(engine, person)[
        "juergen.mueller@beispiel.example"].status == "valid"
    assert (tmp_path / "laeufe" / "leadquellen").exists()
    assert len(backups) == 1


# --------------------------------------------------------- Instantly

def test_instantly_is_only_read(engine, reports, backups, monkeypatch):
    uid, person = a_head(engine)
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="valid")
    assert run(reports, "instantly-history") == (command.FAILED, None)
    monkeypatch.setenv("INSTANTLY_API_KEY", "test-key")
    network = FakeInstantly([CAMPAIGN], {"c-1": [
        lead("jm@beispiel.example", status=-1)]})
    monkeypatch.setattr(command, "_instantly_reader", lambda key: (
        command.instantly_history.Reader(key, session=network)))
    code, report = run(reports, "instantly-history", "--dry-run")
    assert code == command.DONE
    assert report["params"]["events: bounced"] == 1
    assert sql(engine, "SELECT * FROM send_event") == [] and backups == []
    # A dry run is no read: the lists of phase 7 still say "never read".
    with engine.begin() as connection:
        assert command.instantly_history.last_read(connection) is None
    code, report = run(reports, "instantly-history")
    assert code == command.DONE and report["others_unchanged"]
    assert addresses(engine)["jm@beispiel.example"].status == "bounced"
    # The stored read is written down, after the guard's count (V7.6).
    noted = sql(engine, "SELECT status, counts FROM discovery_run "
                        "WHERE source = 'email_instantly'")
    assert [status for status, _ in noted] == ["done"]
    assert noted[0].counts["bounced_new"] == 1
    with engine.begin() as connection:
        assert command.instantly_history.last_read(connection) is not None
    assert [c.checker for c in checks(engine)] == ["instantly"]
    assert {method for method, _ in network.asked} <= {"GET", "POST"}
    assert len(backups) == 1


def test_a_read_of_instantly_learns_and_says_the_warnings(
        engine, reports, backups, monkeypatch):
    # Phase 8, V10: a mail delivered teaches its format at once; V4: the
    # warnings of campaigns sending without Dafina's word come with it.
    uid, person = a_head(engine)
    address(engine, "jm@beispiel.example", uid, person, origin="history",
            status="valid")
    monkeypatch.setenv("INSTANTLY_API_KEY", "test-key")
    network = FakeInstantly([{**CAMPAIGN, "status": 1}], {"c-1": [
        lead("jm@beispiel.example", status=1)]})
    monkeypatch.setattr(command, "_instantly_reader", lambda key: (
        command.instantly_history.Reader(key, session=network)))
    code, report = run(reports, "instantly-history")
    assert code == command.DONE and report["others_unchanged"]
    assert report["learned"]["domains_learned"] == 1
    assert sql(engine, "SELECT learned_format FROM domain_mail WHERE "
                       "domain = 'beispiel.example'")[0][0]
    assert report["warnings"] == []
    assert sql(engine, "SELECT campaign_id, status FROM campaign_status") \
        == [("c-1", 1)]
