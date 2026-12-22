"""Phase 9, V6: the monitor finds what is wrong, keeps each finding once
and tells what is new once, with numbers and never the name of a person
(lead_engine/monitor.py; 22.12.2026).

Nothing here asks the stack, the disk or the Mac for real: /health, the disk
and osascript are invented. The firms, heads and addresses are the invented
ones of the earlier phases.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading

import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from lead_engine import (backup, email_verify, instantly_history, monitor,
                         monthly_command, refresh)
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, engine, firm, head, one, sql, url_of)
from tests.test_lead_engine_export import five  # noqa: F401
from tests.test_lead_engine_instantly_push import (  # noqa: F401
    CAMPAIGN, approved, instantly, upload)
from tests.test_lead_engine_push_status import status_seen

NOW = datetime(2027, 1, 12, 8, 30, tzinfo=timezone.utc)


def kinds(found):
    return [(finding.kind, finding.key) for finding in found]


def looked(engine, check, *args):
    with engine.connect() as connection:
        return check(connection, *args)


# ---------------------------------------------------------------- stack

def test_the_stack_not_answering_and_a_part_not_well():
    def down():
        raise ConnectionError("refused")

    assert kinds(monitor._health(down)) == [("stack_down", "")]
    unwell = {"status": "failed", "checks": {
        "database": {"ok": True}, "worker": {"ok": False, "error": "x"},
        "reacher": {"ok": False}}}
    assert kinds(monitor._health(lambda: (503, unwell))) == [
        ("health", "reacher"), ("health", "worker")]
    well = {"status": "ok", "checks": {"database": {"ok": True}}}
    assert monitor._health(lambda: (200, well)) == []


# ------------------------------------------------------------------ runs

def run(engine, source, status, started, completed=None, errors=0):
    return one(engine, "INSERT INTO discovery_run (source, status, errors, "
                       "started_at, completed_at) VALUES (:source, :status, "
                       "CAST(:errors AS jsonb), :started, :completed) "
                       "RETURNING id",
               source=source, status=status,
               errors=json.dumps([{"step": "s", "error": "x"}] * errors),
               started=started, completed=completed)


def test_a_failed_run_and_one_that_does_not_move(engine):
    failed = run(engine, "overture", "failed", NOW - timedelta(days=3),
                 NOW - timedelta(days=3), errors=2)
    run(engine, "osm", "failed", NOW - timedelta(days=9),
        NOW - timedelta(days=9))
    stuck = run(engine, "common_crawl", "running", NOW - timedelta(days=3))
    moving = run(engine, "impressum_fetch", "running",
                 NOW - timedelta(days=3))
    run(engine, "home_fetch", "running", NOW - timedelta(hours=5))
    sql(engine, "INSERT INTO job_item (job_kind, job_key, item_key, status, "
                "finished_at) VALUES ('impressum_fetch', :key, 'pages-1', "
                "'done', :at)", key=f"run-{moving}", at=NOW - timedelta(hours=5))
    found = looked(engine, monitor._runs, NOW)
    assert kinds(found) == [("run_failed", str(failed)),
                            ("run_stuck", str(stuck))]
    assert found[0].numbers == {"errors": 2}
    assert found[1].numbers == {"days": 3}


# --------------------------------------------------------------- refresh

def refresh_run(engine, key, status="running", at=NOW):
    with engine.begin() as connection:
        run_id = refresh.create_run(connection, key, "monthly", now=at)
        if status != "running":
            connection.execute(sa.text(
                "UPDATE refresh_run SET status = :status, completed_at = "
                ":at WHERE id = :id"), {"status": status, "at": at,
                                        "id": run_id})
    return run_id


def step(engine, run_id, name, **fields):
    sets = ", ".join(f"{field} = :{field}" if field != "counts"
                     else "counts = CAST(:counts AS jsonb)"
                     for field in fields)
    if "counts" in fields:
        fields["counts"] = json.dumps(fields["counts"])
    sql(engine, f"UPDATE refresh_step SET {sets} WHERE refresh_run_id = "
                f":run AND name = :name", run=run_id, name=name, **fields)


def test_a_stopped_refresh_waits_for_a_person(engine):
    stopped = refresh_run(engine, "month-2027-01", "stopped")
    step(engine, stopped, "cc_index", status="failed", tries=4,
         finished_at=NOW)
    [found] = looked(engine, monitor._refresh, NOW)
    assert (found.kind, found.key) == ("refresh_stopped", "month-2027-01")
    assert "cc_index after 4 failed tries" in found.message
    assert "resume --by" in found.message


def test_a_step_tried_again_and_the_archive_that_refused(engine):
    running = refresh_run(engine, "month-2027-01")
    step(engine, running, "cc_read", tries=2,
         not_before=NOW + timedelta(hours=6), error="failed: no answer")
    step(engine, running, "impressum_fetch",
         counts={"archive_refused": True},
         not_before=NOW + timedelta(days=1))
    found = looked(engine, monitor._refresh, NOW)
    assert kinds(found) == [
        ("refresh_retrying", "month-2027-01:cc_read"),
        ("archive_refused", "month-2027-01:impressum_fetch")]
    assert found[0].numbers == {"tries": 2}
    assert "failed: no answer" in found[0].message
    assert "13.01.2027 09:30" in found[1].message      # Berlin


def test_the_months_refresh_is_late_after_the_20th(engine):
    day_21 = datetime(2027, 1, 21, 8, 0, tzinfo=timezone.utc)
    # Before any refresh was made, nothing is late.
    assert looked(engine, monitor._refresh, day_21) == []
    refresh_run(engine, "month-2026-12", "done",
                datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc))
    [late] = looked(engine, monitor._refresh, day_21)
    assert (late.kind, late.key) == ("refresh_late", "month-2027-01")
    assert "(not started)" in late.message
    running = refresh_run(engine, "month-2027-01",
                          at=datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc))
    sql(engine, "UPDATE refresh_run SET releases = CAST(:found AS jsonb) "
                "WHERE id = :id", id=running, found=json.dumps({
                    "common_crawl": {"to_read": ["CC-MAIN-2026-51"]},
                    "overture": {"newest": "2026-12-17.0",
                                 "read_before": False}}))
    sql(engine, "INSERT INTO discovery_run (source, status, params, "
                "completed_at) VALUES ('overture', 'done', "
                "'{\"key\": \"2026-12-17.0\"}', now())")
    [late] = looked(engine, monitor._refresh, day_21)
    assert "New versions not read yet: CC-MAIN-2026-51." in late.message
    assert late.numbers == {"day": 21, "unread": 1}
    assert looked(engine, monitor._refresh,
                  datetime(2027, 1, 19, 8, 0, tzinfo=timezone.utc)) == []


# -------------------------------------------------- schedule and backups

def test_the_schedule_that_does_not_start(tmp_path):
    tick = tmp_path / "last-tick"
    assert monitor._schedule(tick, NOW) == []
    tick.write_text((NOW - timedelta(hours=1)).isoformat(), encoding="utf-8")
    assert monitor._schedule(tick, NOW) == []
    tick.write_text((NOW - timedelta(hours=3)).isoformat(), encoding="utf-8")
    [silent] = monitor._schedule(tick, NOW)
    assert (silent.kind, silent.numbers) == ("schedule_silent", {"hours": 3})
    tick.write_text("not a time", encoding="utf-8")
    assert monitor._schedule(tick, NOW) == []


def described(folder, name, made):
    folder.mkdir(parents=True, exist_ok=True)
    dump = folder / f"{name}.dump"
    dump.write_bytes(b"dump")
    dump.with_suffix(".json").write_text(json.dumps(
        {"created_at": made.isoformat(), "bytes": 4}), encoding="utf-8")
    return dump


def test_no_backup_an_old_one_and_one_not_proven(tmp_path):
    hand, schedule = tmp_path / "backups", tmp_path / "backups" / "schedule"
    assert kinds(monitor._backups(NOW, hand, schedule)) == [
        ("backup_none", "")]
    described(hand, "by-hand", NOW - timedelta(days=3))
    [old] = monitor._backups(NOW, hand, schedule)
    assert (old.kind, old.numbers) == ("backup_old", {"days": 3})
    dump = described(schedule, "lead_engine-20270112", NOW - timedelta(hours=2))
    assert kinds(monitor._backups(NOW, hand, schedule)) == [
        ("backup_unproven", dump.name)]
    backup.note_checked(dump, {"tables": 3, "rows": 9}, NOW)
    assert monitor._backups(NOW, hand, schedule) == []


def routine(engine, name, status, at, error=None):
    sql(engine, "INSERT INTO routine_run (name, status, error, started_at, "
                "finished_at) VALUES (:name, :status, :error, :at, :at)",
        name=name, status=status, error=error, at=at)


def test_a_routine_whose_last_run_failed(engine):
    routine(engine, "backup", "failed", NOW - timedelta(hours=8),
            "pg_dump: no space left")
    routine(engine, "instantly_status", "done", NOW - timedelta(hours=3))
    routine(engine, "instantly_status", "failed", NOW - timedelta(hours=1),
            "ConnectionError: down")
    routine(engine, "monitor", "failed", NOW - timedelta(hours=9))
    routine(engine, "monitor", "done", NOW - timedelta(hours=2))
    found = looked(engine, monitor._routines)
    assert kinds(found) == [("backup_failed", ""),
                            ("routine_failed", "instantly_status")]
    assert "no space left" in found[0].message
    routine(engine, "backup", "done", NOW)
    assert kinds(looked(engine, monitor._routines)) == [
        ("routine_failed", "instantly_status")]


def test_the_disk_almost_full():
    [low] = monitor._disk(lambda path: (1000e9, 900e9, 100e9), "/")
    assert (low.kind, low.numbers) == ("disk_low", {"free_share": 0.1,
                                                    "free_gb": 100.0})
    assert monitor._disk(lambda path: (1000e9, 800e9, 200e9), "/") == []


# -------------------------------------------------------------- Instantly

def test_a_campaign_sending_without_her_word_is_told_without_names(
        engine, approved, tmp_path, instantly):
    upload(engine, instantly, approved, tmp_path)
    status_seen(engine, 1)
    told = []
    with engine.begin() as connection:
        found = monitor.instantly_findings(connection)
        assert kinds(found) == [("sending_without_approval", CAMPAIGN)]
        # The alert itself says which campaign: the page shows it.
        assert "Test Kampagne" in found[0].message
        assert "Nothing was stopped" in found[0].message
        monitor.record(connection, found, NOW)
        said = monitor.notify(connection, NOW, platform="darwin",
                              run=lambda argv, **more: told.append(argv))
    assert said == ("Lead Engine: 1 new alert(s) - a campaign sends without "
                    "Dafina's word")
    assert [argv[:2] for argv in told] == [["osascript", "-e"]]
    assert "Test Kampagne" not in told[0][2]


def test_instantly_not_read_and_its_campaigns_not_looked_at(engine):
    # Never read: no alert - the first reading is Dafina's.
    assert looked(engine, monitor._instantly, NOW) == []
    sql(engine, "INSERT INTO discovery_run (source, status, completed_at) "
                "VALUES (:source, 'done', :at)",
        source=instantly_history.SOURCE, at=NOW - timedelta(hours=50))
    routine(engine, "instantly_status", "done", NOW - timedelta(hours=4))
    found = looked(engine, monitor._instantly, NOW)
    assert [(finding.kind, finding.numbers) for finding in found] == [
        ("instantly_read_old", {"hours": 50}),
        ("instantly_status_old", {"hours": 4})]


def test_waiting_lists_with_old_checks_are_counted_not_named(engine,
                                                             monkeypatch):
    monkeypatch.setattr(email_verify, "waiting_persons",
                        lambda connection, days: [
                            {"person_id": 1, "full_name": "Anna Beispiel"},
                            {"person_id": 2, "full_name": "Kay Muster"}])
    [found] = looked(engine, monitor._waiting)
    assert (found.kind, found.numbers) == ("waiting_lists_stale",
                                           {"heads": 2})
    assert "Anna" not in found.message and "Kay" not in found.message


# ---------------------------------------------------------------- budgets

def test_the_months_spending_and_the_budgets(engine):
    for at, cost, key in ((NOW - timedelta(days=1), 2.5, "a"),
                          (NOW - timedelta(days=40), 9.0, "b")):
        sql(engine, "INSERT INTO job_item (job_kind, job_key, item_key, "
                    "status, result, finished_at) VALUES ('classify', "
                    "'run-1', :key, 'done', CAST(:result AS jsonb), :at)",
            key=key, result=json.dumps({"cost_usd": cost}), at=at)
    uid = firm(engine, "Budget Beispiel GmbH", "budget.example")
    person = head(engine, uid, "Lea", "Beispiel")
    email = address(engine, "lea.beispiel@budget.example", uid, person,
                    origin="dropcontact", status="valid", when=NOW,
                    checked_by="dropcontact")
    for at in (NOW, NOW, NOW - timedelta(days=40)):
        sql(engine, "INSERT INTO email_check (email_id, mail_domain, "
                    "checker, outcome, checked_at) VALUES (:email, "
                    "'budget.example', 'dropcontact', 'valid', :at)",
            email=email, at=at)
    assert looked(engine, monitor.month_spent, NOW) == {
        "month": "2027-01", "ai_usd": 2.5, "dropcontact_credits": 2}
    found = looked(engine, monitor._budgets, NOW,
                   {"ai_usd": 2.0, "dropcontact_credits": 5})
    assert kinds(found) == [("budget_ai", "2027-01")]
    assert found[0].numbers == {"spent": 2.5, "budget": 2.0}
    assert "waits for Dafina's word" in found[0].message
    assert looked(engine, monitor._budgets, NOW, {}) == []
    assert kinds(looked(engine, monitor._budgets, NOW, {
        "wrong": ["LEAD_ENGINE_BUDGET_AI_USD"]})) == [
        ("setting_wrong", "LEAD_ENGINE_BUDGET_AI_USD")]


def test_the_budgets_come_from_the_environment_or_env(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LEAD_ENGINE_BUDGET_DROPCONTACT_CREDITS=40\n",
                        encoding="utf-8")
    assert monitor.budgets_set({"LEAD_ENGINE_BUDGET_AI_USD": "12.5"},
                               env_file) == {"ai_usd": 12.5,
                                             "dropcontact_credits": 40.0}
    nothing = tmp_path / "none.env"
    assert monitor.budgets_set({}, nothing) == {}
    for wrong in ("zwölf", "-1", "nan"):
        assert monitor.budgets_set({"LEAD_ENGINE_BUDGET_AI_USD": wrong},
                                   nothing) == {
            "wrong": ["LEAD_ENGINE_BUDGET_AI_USD"]}


# ------------------------------------------------------ the whole look

def test_a_quiet_database_has_only_the_missing_backup(engine, tmp_path):
    with engine.connect() as connection:
        found = monitor.look(connection, NOW, health=None,
                             disk=lambda path: (100, 10, 90),
                             backups_folder=tmp_path / "b",
                             schedule_folder=tmp_path / "b" / "schedule",
                             last_tick=tmp_path / "last-tick", budgets={})
    assert kinds(found) == [("backup_none", "")]


# ---------------------------------------------------------- the alerts

DISK = monitor.Finding("disk_low", "", "Only 10% of the disk is free.",
                       {"free_share": 0.1})
OLD = monitor.Finding("backup_old", "", "The newest backup is 3 days old.",
                      {"days": 3})
SENDING = monitor.Finding("sending_without_approval", "c-1",
                          "The campaign Anna Beispiel Kampagne was seen "
                          "Active.")


def alerts(engine):
    return sql(engine, "SELECT kind, times, resolved_at IS NULL FROM alert "
                       "ORDER BY id")


def test_each_finding_is_kept_once_and_resolved_when_gone(engine):
    with engine.begin() as connection:
        first = monitor.record(connection, [DISK, OLD, DISK], NOW)
    assert (len(first["new"]), first["open"], first["resolved"]) == (2, 2, 0)
    with engine.begin() as connection:
        again = monitor.record(connection, [DISK], NOW + timedelta(hours=1))
    assert again == {"new": [], "open": 1, "resolved": 1}
    assert alerts(engine) == [("disk_low", 2, True),
                              ("backup_old", 1, False)]
    assert one(engine, "SELECT last_seen FROM alert WHERE kind = "
                       "'disk_low'") == NOW + timedelta(hours=1)
    # Found again after it went: a new alert, told again.
    with engine.begin() as connection:
        third = monitor.record(connection, [DISK, OLD],
                               NOW + timedelta(hours=2))
    assert len(third["new"]) == 1
    assert one(engine, "SELECT count(*) FROM alert WHERE kind = "
                       "'backup_old'") == 2


def test_two_looks_at_once_keep_one_alert(engine):
    """The schedule's look and the one of 09:30 at the same moment: the
    second waits for the first and sees its alert again."""
    first = sa.create_engine(url_of(engine), poolclass=NullPool)
    second = sa.create_engine(url_of(engine), poolclass=NullPool)
    errors = []

    def other_look():
        try:
            with second.begin() as connection:
                monitor.record(connection, [DISK], NOW)
        except Exception as error:   # noqa: BLE001 - asserted below
            errors.append(error)

    try:
        with first.begin() as connection:
            monitor.record(connection, [DISK], NOW)
            other = threading.Thread(target=other_look)
            other.start()
            other.join(1.0)
            assert other.is_alive()      # it waits for this one
        other.join(20)
        assert not other.is_alive()
    finally:
        first.dispose()
        second.dispose()
    assert errors == []
    assert alerts(engine) == [("disk_low", 2, True)]


def test_the_hourly_look_resolves_only_its_own_kinds(engine):
    with engine.begin() as connection:
        monitor.record(connection, [DISK, SENDING], NOW)
        kept = monitor.record(connection, [], NOW,
                              kinds=monitor.INSTANTLY_KINDS)
    assert kept["resolved"] == 1
    assert alerts(engine) == [("disk_low", 1, True),
                              ("sending_without_approval", 1, False)]


def test_what_is_new_is_told_once_and_without_names(engine):
    told = []

    def osascript(argv, **more):
        told.append(argv)

    with engine.begin() as connection:
        monitor.record(connection, [SENDING, DISK, OLD], NOW)
        said = monitor.notify(connection, NOW, run=osascript,
                              platform="darwin")
        assert monitor.notify(connection, NOW, run=osascript,
                              platform="darwin") is None
    assert said == ("Lead Engine: 3 new alert(s) - the newest backup is old; "
                    "the disk is almost full; a campaign sends without "
                    "Dafina's word")
    assert len(told) == 1 and "Anna" not in told[0][2]
    assert one(engine, "SELECT count(*) FROM alert WHERE notified_at "
                       "IS NULL") == 0


def test_away_from_the_mac_nothing_is_started():
    def started(*args, **more):
        raise AssertionError("osascript was started")

    assert monitor.tell("x", run=started, platform="win32") is False
    assert monitor.tell("x", run=started, platform="linux") is False


def test_a_quote_cannot_end_the_notification_early():
    script = monitor._osascript('say "hi" \\ end')
    assert script == ('display notification "say \\"hi\\" \\\\ end" with '
                      'title "Lead Engine"')


# ------------------------------------------------ the database is down

def test_when_the_database_does_not_answer_that_is_told(monkeypatch,
                                                        capsys):
    told = []
    monkeypatch.setattr(monitor, "tell", lambda said, **more:
                        told.append(said))
    monkeypatch.setattr(refresh, "engine_of", lambda url=None: (
        sa.create_engine("postgresql+psycopg://nobody:none@127.0.0.1:9/none",
                         poolclass=NullPool,
                         connect_args={"connect_timeout": 3})))
    assert monthly_command.main(["monitor", "--notify"]) == \
        monthly_command.FAILED
    assert told == ["Lead Engine: the database does not answer (Docker "
                    "stopped?)"]
    assert "not reachable" in capsys.readouterr().err
    told.clear()
    assert monthly_command.main(["monitor"]) == monthly_command.FAILED
    assert told == []


def test_every_kind_the_monitor_finds_has_a_title():
    """A notification names the kinds by their titles: a kind without one
    would show as a bare key."""
    source = Path(monitor.__file__).read_text(encoding="utf-8")
    made = set(re.findall(r'Finding\(\s*"(\w+)"', source))
    made |= set(re.findall(r'\(\s*"(budget_\w+)", spent', source))
    assert made and made <= set(monitor.TITLES)
    assert set(monitor.TITLES) == set(monitor.LOOKED_AT)


# ------------------------------------- the two kinds without a case yet

def test_an_upload_above_the_limit_of_bounces(engine, approved, tmp_path,
                                              instantly):
    from tests.lead_engine_people import days_ago, sent
    from tests.test_lead_engine_instantly_push import KAY, NINA
    pushed = upload(engine, instantly, approved, tmp_path)
    sent(engine, NINA, campaign=CAMPAIGN, at=days_ago(9))
    sent(engine, KAY, campaign=CAMPAIGN, at=days_ago(9))
    with engine.connect() as connection:
        assert monitor.instantly_findings(connection) == []
    sent(engine, KAY, campaign=CAMPAIGN, event="bounced", at=days_ago(9))
    with engine.connect() as connection:
        found = monitor.instantly_findings(connection)
    # One alert for the upload, not one for all and one for the engine.
    assert kinds(found) == [("bounce_rate", f"{pushed['push']}:all")]
    assert found[0].numbers == {"rate": 0.5}
    assert "50.0% of the addresses bounced, above the limit of 2%" in \
        found[0].message
    assert KAY not in found[0].message


def test_dropcontact_above_the_months_budget(engine):
    uid = firm(engine, "Kredit Beispiel GmbH", "kredit.example")
    person = head(engine, uid, "Ida", "Beispiel")
    email = address(engine, "ida.beispiel@kredit.example", uid, person,
                    origin="dropcontact", status="valid", when=NOW,
                    checked_by="dropcontact")
    for at in (NOW, NOW - timedelta(hours=1)):
        sql(engine, "INSERT INTO email_check (email_id, mail_domain, "
                    "checker, outcome, checked_at) VALUES (:email, "
                    "'kredit.example', 'dropcontact', 'valid', :at)",
            email=email, at=at)
    # At the budget: no alert. Above it: one, with its numbers.
    assert looked(engine, monitor._budgets, NOW,
                  {"dropcontact_credits": 2.0}) == []
    found = looked(engine, monitor._budgets, NOW,
                   {"ai_usd": 100.0, "dropcontact_credits": 1.0})
    assert kinds(found) == [("budget_dropcontact", "2027-01")]
    assert found[0].numbers == {"spent": 2, "budget": 1.0}
    assert "2.00 credits spent, above the month's budget of 1.00 credits" \
        in found[0].message
