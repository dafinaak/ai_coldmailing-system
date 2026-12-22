"""Phase 9, V6: what is wrong, said once (22.12.2026).

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026.

look() only reads, and finds:

- the stack does not answer, or one of its parts is not well (/health of
  phase 1, on this machine);
- a run failed in the last 7 days, or one has not moved for 2 days;
- the refresh stopped and waits for a person, a step of it failed and is
  tried again, the archive refused and it waits a day, or the month's
  refresh is not done by the 20th;
- the schedule has not started for 2 hours (the Mac asleep, launchd off);
- there is no backup, the newest is older than 2 days, or the schedule's
  newest was not proven; the schedule's last backup or another of its
  routines failed; the disk has less than 15 % free;
- a campaign with contacts of the Lead Engine sends without Dafina's word
  (phase 8, V4), or an upload bounces above the limit (phase 8, V7);
- Instantly was not read for 2 days, or its campaigns not looked at for 3
  hours, once the reading runs;
- addresses on lists that wait for an upload were checked more than 90
  days ago;
- the month's AI or Dropcontact is above the budget Dafina set, or a
  budget in .env is not a number.

It looks at how long ago things last went well, not only at errors: a
schedule that fails without a word is worse than none (deploy/DEPLOY.md).

record() keeps each finding once while it lasts - when it was first and last
seen, how often - and marks it resolved when it is no longer found. Only
what is new is told (notify): on the Mac as a notification, and always as a
line of text. A message has numbers and names of campaigns and steps, never
the name of a person. Nothing here stops, starts or changes anything.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text

from lead_engine import backup

BERLIN = ZoneInfo("Europe/Berlin")
PROJECT = Path(__file__).resolve().parent.parent
LOGS = PROJECT / "laeufe" / "lead-engine" / "phase9"
LAST_TICK = LOGS / "last-tick"
HEALTH_URL = "http://127.0.0.1:8010/health"

FAILED_RUN_DAYS = 7
STUCK_DAYS = 2
REFRESH_DONE_BY_DAY = 20
SCHEDULE_SILENT_HOURS = 2
BACKUP_DAYS = 2
DISK_FREE_SHARE = 0.15
READ_SILENT_HOURS = 48
STATUS_SILENT_HOURS = 3
STALE_DAYS = 90

# What a notification says of each kind: no keys, no names.
TITLES = {
    "stack_down": "the stack does not answer",
    "health": "a part of the stack is not well",
    "run_failed": "a run failed",
    "run_stuck": "a run does not move",
    "refresh_stopped": "the refresh stopped and waits for a person",
    "refresh_retrying": "a step of the refresh failed and is tried again",
    "archive_refused": "the archive refused; the refresh goes on tomorrow",
    "refresh_late": "the month's refresh is late",
    "schedule_silent": "the schedule does not start",
    "backup_none": "there is no backup",
    "backup_old": "the newest backup is old",
    "backup_unproven": "the newest backup was not proven",
    "backup_failed": "the schedule's backup failed",
    "routine_failed": "a routine of the schedule failed",
    "disk_low": "the disk is almost full",
    "sending_without_approval": "a campaign sends without Dafina's word",
    "bounce_rate": "bounces above the limit",
    "instantly_read_old": "Instantly was not read",
    "instantly_status_old": "the campaigns of Instantly were not looked at",
    "waiting_lists_stale": "addresses on waiting lists are too old",
    "budget_ai": "the AI is above the month's budget",
    "budget_dropcontact": "Dropcontact is above the month's budget",
    "setting_wrong": "a setting is not a number",
}
# The kinds look() checks: every open alert of these that is not found
# again is resolved.
LOOKED_AT = tuple(TITLES)
# What the hourly look at Instantly checks, between two whole looks.
INSTANTLY_KINDS = ("sending_without_approval", "bounce_rate")


@dataclass(frozen=True)
class Finding:
    kind: str
    key: str
    message: str
    numbers: dict = field(default_factory=dict)


def _utcnow():
    return datetime.now(timezone.utc)


def _day(moment) -> str:
    return moment.astimezone(BERLIN).strftime("%d.%m.%Y %H:%M")


def _hours(delta) -> int:
    return int(delta.total_seconds() // 3600)


# ------------------------------------------------------------ the checks

def ask_health(url=HEALTH_URL):
    """/health of the stack on this machine: (status code, answer)."""
    import requests
    answer = requests.get(url, timeout=15)
    return answer.status_code, answer.json()


def _health(ask) -> list[Finding]:
    try:
        _code, answer = ask()
    except Exception as error:   # noqa: BLE001 - the finding says it
        return [Finding("stack_down", "",
                        f"The Lead Engine stack does not answer at /health "
                        f"({type(error).__name__}).")]
    found = []
    for name, part in sorted((answer.get("checks") or {}).items()):
        if not part.get("ok"):
            found.append(Finding("health", name,
                                 f"/health: {name} is not well."))
    return found


_FAILED = """
SELECT id, source, completed_at, jsonb_array_length(errors) AS errors
FROM discovery_run
WHERE status = 'failed' AND completed_at >= :since
ORDER BY id
"""

_STUCK = """
SELECT r.id, r.source, r.started_at,
       (SELECT max(j.finished_at) FROM job_item j
        WHERE j.job_key = 'run-' || r.id) AS last_step
FROM discovery_run r
WHERE r.status = 'running' AND r.started_at < :since
ORDER BY r.id
"""


def _runs(connection, now) -> list[Finding]:
    found = []
    for row in connection.execute(text(_FAILED), {
            "since": now - timedelta(days=FAILED_RUN_DAYS)}):
        found.append(Finding(
            "run_failed", str(row.id),
            f"The run {row.id} of {row.source} failed on "
            f"{_day(row.completed_at)} ({row.errors} error(s); see its "
            f"report).", {"errors": row.errors}))
    since = now - timedelta(days=STUCK_DAYS)
    for row in connection.execute(text(_STUCK), {"since": since}):
        if row.last_step is not None and row.last_step >= since:
            continue
        found.append(Finding(
            "run_stuck", str(row.id),
            f"The run {row.id} of {row.source}, started on "
            f"{_day(row.started_at)}, has not moved for {STUCK_DAYS} days.",
            {"days": (now - (row.last_step or row.started_at)).days}))
    return found


_STEPS_WAITING = """
SELECT r.key, s.name, s.tries, s.not_before, s.error,
       coalesce((s.counts->>'archive_refused')::boolean, false) AS refused
FROM refresh_step s JOIN refresh_run r ON r.id = s.refresh_run_id
WHERE r.status = 'running' AND s.status = 'pending'
  AND (s.tries > 0 OR s.counts ? 'archive_refused')
ORDER BY r.id, s.position
"""


def unread_versions(connection, releases: dict) -> list[str]:
    """What a refresh found new at its start and is not read yet."""
    if not releases:
        return []
    found = []
    read = set(connection.scalars(text(
        "SELECT DISTINCT params->>'key' FROM discovery_run "
        "WHERE source = 'common_crawl' AND status = 'done'")))
    for crawl in (releases.get("common_crawl") or {}).get("to_read") or []:
        if crawl not in read:
            found.append(crawl)
    overture = releases.get("overture") or {}
    if overture.get("newest") and not overture.get("read_before"):
        if not connection.scalar(text(
                "SELECT EXISTS (SELECT 1 FROM discovery_run WHERE source = "
                "'overture' AND params->>'key' = :key AND status = 'done')"),
                {"key": overture["newest"]}):
            found.append(f"Overture {overture['newest']}")
    return found


def _refresh(connection, now) -> list[Finding]:
    found = []
    for row in connection.execute(text(
            "SELECT r.key, s.name, s.tries FROM refresh_run r "
            "LEFT JOIN refresh_step s ON s.refresh_run_id = r.id "
            "AND s.status = 'failed' WHERE r.status = 'stopped' "
            "ORDER BY r.id")):
        found.append(Finding(
            "refresh_stopped", row.key,
            f"The refresh {row.key} stopped at the step {row.name} after "
            f"{row.tries} failed tries; it waits for a person "
            f"(werkzeuge/lead-engine-monthly.py resume --by <name>, or "
            f"--skip).", {"tries": row.tries}))
    for row in connection.execute(text(_STEPS_WAITING)):
        if row.refused:
            found.append(Finding(
                "archive_refused", f"{row.key}:{row.name}",
                f"The archive refused three times in a row during the step "
                f"{row.name} of {row.key}; it goes on "
                f"{_day(row.not_before) if row.not_before else 'later'}.",
                {}))
        if row.tries:
            found.append(Finding(
                "refresh_retrying", f"{row.key}:{row.name}",
                f"The step {row.name} of {row.key} failed {row.tries} "
                f"time(s); it is tried again "
                f"{_day(row.not_before) if row.not_before else 'soon'} "
                f"(see its log; {(row.error or '').strip()[:160]}).",
                {"tries": row.tries}))
    local = now.astimezone(BERLIN)
    used = connection.scalar(text("SELECT count(*) FROM refresh_run"))
    if used and local.day >= REFRESH_DONE_BY_DAY:
        key = f"month-{local:%Y-%m}"
        row = connection.execute(text(
            "SELECT status, releases FROM refresh_run WHERE key = :key"),
            {"key": key}).first()
        if row is None or row.status != "done":
            unread = unread_versions(connection, row.releases if row else {})
            said = (f" New versions not read yet: {', '.join(unread)}."
                    if unread else "")
            found.append(Finding(
                "refresh_late", key,
                f"The refresh of {local:%m.%Y} is not done by the "
                f"{REFRESH_DONE_BY_DAY}th "
                f"({row.status if row else 'not started'}).{said}",
                {"day": local.day, "unread": len(unread)}))
    return found


def _schedule(last_tick: Path, now) -> list[Finding]:
    if not last_tick.exists():
        return []
    try:
        seen = datetime.fromisoformat(last_tick.read_text(
            encoding="utf-8").strip())
    except ValueError:
        return []
    if now - seen <= timedelta(hours=SCHEDULE_SILENT_HOURS):
        return []
    return [Finding("schedule_silent", "",
                    f"The schedule has not started for {_hours(now - seen)} "
                    f"hours (last {_day(seen)}): the Mac asleep, Docker "
                    f"stopped or the launchd job off?",
                    {"hours": _hours(now - seen)})]


def _backups(now, folder: Path, schedule_folder: Path) -> list[Finding]:
    found = []
    newest = None
    for place in (folder, schedule_folder):
        for description in sorted(Path(place).glob("*.json")) if Path(
                place).exists() else []:
            if description.name.endswith(backup.CHECKED):
                continue
            try:
                made = datetime.fromisoformat(json.loads(
                    description.read_text(encoding="utf-8"))["created_at"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            newest = made if newest is None else max(newest, made)
    if newest is None:
        found.append(Finding("backup_none", "",
                             "There is no backup of the Lead Engine "
                             "database."))
    elif now - newest > timedelta(days=BACKUP_DAYS):
        found.append(Finding(
            "backup_old", "",
            f"The newest backup is {(now - newest).days} days old "
            f"({_day(newest)}).", {"days": (now - newest).days}))
    scheduled = backup.schedule_backups(schedule_folder)
    if scheduled and not scheduled[0]["checked"]:
        found.append(Finding(
            "backup_unproven", scheduled[0]["dump"].name,
            f"The schedule's newest backup ({scheduled[0]['dump'].name}) "
            f"was not proven: its restore failed or did not run."))
    return found


_LAST_ROUTINES = """
SELECT DISTINCT ON (name) name, status, error, started_at FROM routine_run
WHERE status IN ('done', 'failed')
ORDER BY name, started_at DESC, id DESC
"""


def _routines(connection) -> list[Finding]:
    """A routine of the schedule whose last run failed. The backup: no step
    that writes runs until one is made and proven."""
    found = []
    for row in connection.execute(text(_LAST_ROUTINES)):
        if row.status != "failed":
            continue
        why = (row.error or "").strip()[:160]
        if row.name == "backup":
            found.append(Finding(
                "backup_failed", "",
                f"The schedule's backup of {_day(row.started_at)} failed; "
                f"no step that writes runs until one is made and proven "
                f"({why})."))
        else:
            found.append(Finding(
                "routine_failed", row.name,
                f"The routine {row.name} failed on {_day(row.started_at)} "
                f"({why}); it is tried again within the hour."))
    return found


def _disk(usage, path) -> list[Finding]:
    total, _used, free = usage(path)
    share = free / total if total else 1
    if share >= DISK_FREE_SHARE:
        return []
    return [Finding("disk_low", "",
                    f"Only {share:.0%} of the disk is free "
                    f"({free / 1e9:,.0f} GB).",
                    {"free_share": round(share, 3),
                     "free_gb": round(free / 1e9, 1)})]


def instantly_findings(connection) -> list[Finding]:
    """A campaign with contacts of the Lead Engine sending without Dafina's
    word (phase 8, V4), and an upload above the limit of bounces (phase 8,
    V7): what the hourly look at Instantly checks."""
    from lead_engine import push_gate, push_status
    found = []
    for campaign in push_status.campaigns(connection):
        unapproved = campaign["sending_without_approval"]
        if not unapproved:
            continue
        first = unapproved[0]
        name = campaign["name"] or campaign["campaign_id"]
        found.append(Finding(
            "sending_without_approval", campaign["campaign_id"],
            f"The campaign {name} with {campaign['uploaded']} contact(s) of "
            f"the Lead Engine was seen {first['status_word']} on "
            f"{_day(first['seen_at'])} without Dafina's word written down "
            f"before. Nothing was stopped: ask her whether it is to be "
            f"stopped.", {"uploaded": campaign["uploaded"]}))
    for push in push_status.results(connection):
        for rate, part in ((push["bounce_rate"], ""),
                           (push["engine_bounce_rate"], "engine ")):
            if rate is not None and rate > push_gate.BOUNCE_LIMIT:
                found.append(Finding(
                    "bounce_rate", f"{push['id']}:{part.strip() or 'all'}",
                    f"Upload {push['id']} into "
                    f"{push['campaign_name'] or push['campaign_id']}: "
                    f"{rate:.1%} of the {part}addresses bounced, above the "
                    f"limit of {push_gate.BOUNCE_LIMIT:.0%}.",
                    {"rate": rate}))
                break
    return found


def _instantly(connection, now) -> list[Finding]:
    from lead_engine import instantly_history
    found = instantly_findings(connection)
    last_read = instantly_history.last_read(connection)
    if last_read is not None and now - last_read > timedelta(
            hours=READ_SILENT_HOURS):
        found.append(Finding(
            "instantly_read_old", "",
            f"Instantly was last read {_hours(now - last_read)} hours ago "
            f"({_day(last_read)}).", {"hours": _hours(now - last_read)}))
    looked = connection.scalar(text(
        "SELECT max(started_at) FROM routine_run "
        "WHERE name = 'instantly_status' AND status = 'done'"))
    if last_read is not None and looked is not None and now - looked > \
            timedelta(hours=STATUS_SILENT_HOURS):
        found.append(Finding(
            "instantly_status_old", "",
            f"The campaigns of Instantly were last looked at "
            f"{_hours(now - looked)} hours ago.",
            {"hours": _hours(now - looked)}))
    return found


def _waiting(connection) -> list[Finding]:
    from lead_engine import email_verify
    persons = email_verify.waiting_persons(connection, days=STALE_DAYS)
    if not persons:
        return []
    return [Finding(
        "waiting_lists_stale", "",
        f"{len(persons)} head(s) on lists that wait for an upload have an "
        f"address checked more than {STALE_DAYS} days ago: they cannot be "
        f"uploaded before a new check.", {"heads": len(persons)})]


def month_spent(connection, now) -> dict:
    """What the month (Berlin) spent so far: the AI in USD, Dropcontact in
    credits (an address it gave back costs one)."""
    start = now.astimezone(BERLIN).replace(day=1, hour=0, minute=0, second=0,
                                           microsecond=0)
    ai = connection.scalar(text(
        "SELECT coalesce(sum((result->>'cost_usd')::numeric), 0) "
        "FROM job_item WHERE status = 'done' "
        "AND result->>'cost_usd' IS NOT NULL AND finished_at >= :start"),
        {"start": start})
    credits = connection.scalar(text(
        "SELECT count(*) FROM email_check WHERE checker = 'dropcontact' "
        "AND checked_at >= :start"), {"start": start})
    return {"month": f"{start:%Y-%m}", "ai_usd": float(ai),
            "dropcontact_credits": int(credits)}


def _budgets(connection, now, budgets) -> list[Finding]:
    found = [Finding("setting_wrong", name,
                     f"{name} in .env is not a number: no alert can say "
                     f"when the month's budget is passed.")
             for name in budgets.get("wrong", ())]
    if not set(budgets) - {"wrong"}:
        return found
    spent = month_spent(connection, now)
    for kind, used, limit, unit in (
            ("budget_ai", spent["ai_usd"], budgets.get("ai_usd"), "USD"),
            ("budget_dropcontact", spent["dropcontact_credits"],
             budgets.get("dropcontact_credits"), "credits")):
        if limit is not None and used > limit:
            found.append(Finding(
                kind, spent["month"],
                f"{spent['month']}: {used:,.2f} {unit} spent, above the "
                f"month's budget of {limit:,.2f} {unit}. Every payment still "
                f"waits for Dafina's word.", {"spent": used, "budget": limit}))
    return found


BUDGETS = {"ai_usd": "BUDGET_AI_USD",
           "dropcontact_credits": "BUDGET_DROPCONTACT_CREDITS"}


def budgets_set(environ=None, env_file=None) -> dict:
    """The month's budgets Dafina set (V8): LEAD_ENGINE_BUDGET_AI_USD and
    LEAD_ENGINE_BUDGET_DROPCONTACT_CREDITS, from the environment or .env.
    Not set: no budget, no alert. A value that is not a number stands as
    the setting's name under "wrong", and look() says so."""
    from lead_engine import settings
    more = {} if env_file is None else {"env_file": env_file}
    found = {}
    for key, name in BUDGETS.items():
        try:
            value = settings.optional_number(name, environ, **more)
        except settings.SettingsError:
            found.setdefault("wrong", []).append(settings.PREFIX + name)
            continue
        if value is not None:
            found[key] = value
    return found


def look(connection, now=None, *, health: Optional[Callable] = ask_health,
         disk: Callable = shutil.disk_usage, disk_path=None,
         backups_folder=None, schedule_folder=None, last_tick=None,
         budgets=None) -> list[Finding]:
    """Everything that is wrong now. Reads only."""
    now = now or _utcnow()
    found = []
    if health is not None:
        found += _health(health)
    found += _runs(connection, now)
    found += _refresh(connection, now)
    found += _schedule(Path(last_tick or LAST_TICK), now)
    found += _backups(now, Path(backups_folder or backup.FOLDER),
                      Path(schedule_folder or backup.SCHEDULE_FOLDER))
    found += _routines(connection)
    path = Path(disk_path or PROJECT / "laeufe")
    found += _disk(disk, path if path.exists() else PROJECT)
    found += _instantly(connection, now)
    found += _waiting(connection)
    found += _budgets(connection, now, budgets_set() if budgets is None
                      else budgets)
    return found


# ---------------------------------------------------------- the alerts

# One open alert per kind and key, also when two monitors look at once
# (the schedule's and the one of 09:30): the open one is only seen again.
_KEEP = """
INSERT INTO alert (kind, key, message, numbers, first_seen, last_seen)
VALUES (:kind, :key, :message, CAST(:numbers AS jsonb), :now, :now)
ON CONFLICT (kind, key) WHERE resolved_at IS NULL
DO UPDATE SET message = EXCLUDED.message, numbers = EXCLUDED.numbers,
              last_seen = EXCLUDED.last_seen, times = alert.times + 1
RETURNING id, (xmax = 0) AS new
"""


def record(connection, findings, now=None, kinds=LOOKED_AT) -> dict:
    """Keep the findings: one open alert per kind and key while it lasts;
    an open alert of the kinds looked at that was not found again is
    resolved. Returns the ids of the new ones, and the numbers."""
    now = now or _utcnow()
    new, seen = [], set()
    for finding in findings:
        if (finding.kind, finding.key) in seen:
            continue
        seen.add((finding.kind, finding.key))
        kept = connection.execute(text(_KEEP), {
            "kind": finding.kind, "key": finding.key,
            "message": finding.message, "now": now,
            "numbers": json.dumps(finding.numbers, default=str)}).one()
        if kept.new:
            new.append(kept.id)
    resolved = 0
    for row in connection.execute(text(
            "SELECT id, kind, key FROM alert WHERE resolved_at IS NULL "
            "AND kind = ANY(CAST(:kinds AS text[]))"),
            {"kinds": list(kinds)}).all():
        if (row.kind, row.key) not in seen:
            connection.execute(text(
                "UPDATE alert SET resolved_at = :now WHERE id = :id"),
                {"now": now, "id": row.id})
            resolved += 1
    open_count = connection.scalar(text(
        "SELECT count(*) FROM alert WHERE resolved_at IS NULL"))
    return {"new": new, "open": open_count, "resolved": resolved}


def open_alerts(connection) -> list[dict]:
    return [row._asdict() for row in connection.execute(text(
        "SELECT id, kind, key, message, numbers, first_seen, last_seen, "
        "times, notified_at FROM alert WHERE resolved_at IS NULL "
        "ORDER BY first_seen, id"))]


def untold(connection) -> list[dict]:
    return [alert for alert in open_alerts(connection)
            if alert["notified_at"] is None]


def notice(alerts) -> Optional[str]:
    """The text of a notification: how many, and of which kinds - no
    names."""
    if not alerts:
        return None
    kinds = Counter(alert["kind"] for alert in alerts)
    parts = [f"{TITLES.get(kind, kind)}" + (f" ({n})" if n > 1 else "")
             for kind, n in sorted(kinds.items())]
    return f"Lead Engine: {len(alerts)} new alert(s) - " + "; ".join(parts)


def _osascript(said: str) -> str:
    quoted = said.replace("\\", "\\\\").replace('"', '\\"')
    return f'display notification "{quoted}" with title "Lead Engine"'


def tell(said: str, *, run=subprocess.run, platform=sys.platform) -> bool:
    """A notification on the Mac (elsewhere nothing: the text goes to the
    log). True when it was handed to macOS."""
    if platform != "darwin":
        return False
    try:
        run(["osascript", "-e", _osascript(said)], check=False, timeout=15,
            capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def notify(connection, now=None, *, run=subprocess.run,
           platform=sys.platform) -> Optional[str]:
    """Tell what is new, once: a notification on the Mac, and the text
    back for the log. The alerts are marked told."""
    now = now or _utcnow()
    alerts = untold(connection)
    said = notice(alerts)
    if said is None:
        return None
    tell(said, run=run, platform=platform)
    connection.execute(text(
        "UPDATE alert SET notified_at = :now "
        "WHERE id = ANY(CAST(:ids AS bigint[]))"),
        {"now": now, "ids": [alert["id"] for alert in alerts]})
    return said
