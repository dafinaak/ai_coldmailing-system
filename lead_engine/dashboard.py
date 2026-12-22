"""What the pages of phase 7 read: the overview and one firm (V9, V10;
21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026; the numbers are those of part 10.4 of the platform plan, the
firm those of part 10.5.

Everything here only reads, and is counted at the moment it is asked. The
overview also says what is missing and with which command it is done: no
page starts a job (V10) - some steps pay or ask outside, and those need
Dafina's word each time.
"""
from collections import defaultdict
from contextlib import contextmanager

from sqlalchemy import text

from lead_engine import email_candidates, instantly_history, merge, profiles
from lead_engine.search import FRESH_DAYS, HEAD_ORDER

SECONDS = 15
COMMANDS = {
    "heads": "python werkzeuge/lead-engine-impressum.py fetch --zone <zone> "
             "(then: live, read)",
    "addresses": "python werkzeuge/lead-engine-emails.py candidates --zone "
                 "<zone> (then: verify)",
    "stale": "python werkzeuge/lead-engine-emails.py recheck",
    "instantly": "python werkzeuge/lead-engine-emails.py instantly-history",
    "profiles": "python werkzeuge/lead-engine-companies.py classify",
}


@contextmanager
def reading(engine, seconds=SECONDS):
    """A transaction that can only read and gives up after a while (V12):
    a page never changes the base by accident, nor holds it."""
    with engine.begin() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text(
            f"SET LOCAL statement_timeout = {int(seconds * 1000)}"))
        yield connection


@contextmanager
def writing(engine, seconds=SECONDS):
    """For the three things a page may write (V12): a saved search, a
    manual exclusion, an export's record - and, since phase 9 (V9), the
    request of a button of the page "Refresh"."""
    with engine.begin() as connection:
        connection.execute(text(
            f"SET LOCAL statement_timeout = {int(seconds * 1000)}"))
        yield connection


# ----------------------------------------------------------- overview

_FIRMS = """
SELECT count(*) FILTER (WHERE merged_into IS NULL) AS active,
       count(*) FILTER (WHERE merged_into IS NOT NULL) AS merged,
       count(*) FILTER (WHERE merged_into IS NULL
                        AND (domain IS NOT NULL OR website IS NOT NULL))
           AS with_site
FROM company
"""

_WITH_PAGES = merge.CHAIN + """
SELECT count(DISTINCT ch.primary_uid) FROM chain ch
JOIN company c ON c.firma_uid = ch.firma_uid
WHERE c.domain IS NOT NULL
  AND EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain)
"""

_WITH_HEADS = merge.CHAIN + """
SELECT count(DISTINCT ch.primary_uid) FROM chain ch
JOIN person p ON p.firma_uid = ch.firma_uid
WHERE NOT p.left_flag
"""

_PEOPLE = """
SELECT role_group, count(*) FILTER (WHERE NOT left_flag) AS active,
       count(*) FILTER (WHERE left_flag) AS left
FROM person GROUP BY role_group
"""

_EMAILS = """
SELECT kind, origin, status, count(*) AS n FROM email
GROUP BY kind, origin, status
"""

_READY_ADDRESSES = """
SELECT count(*) FROM email
WHERE kind = 'personal' AND status = 'valid'
  AND last_check >= now() - make_interval(days => :days)
"""

_STALE = """
SELECT count(*) FROM email
WHERE kind = 'personal' AND status IN ('valid', 'catch_all')
  AND last_check < now() - make_interval(days => :days)
"""

_SOURCES = """
SELECT source, count(*) AS records, count(DISTINCT firma_uid) AS firms
FROM source_record GROUP BY source ORDER BY source
"""

_RUNS = """
SELECT id, source, status, started_at, completed_at, counts
FROM discovery_run
ORDER BY coalesce(completed_at, started_at) DESC NULLS LAST, id DESC
LIMIT :limit
"""

_MONTHS = """
SELECT to_char(date_trunc('month', coalesce(completed_at, started_at)),
               'YYYY-MM') AS month,
       source, status, count(*) AS n
FROM discovery_run
GROUP BY 1, 2, 3 ORDER BY 1 DESC, 2, 3
"""

_AI = """
SELECT job_kind, count(*) AS asked,
       coalesce(sum((result->>'cost_usd')::numeric), 0) AS usd
FROM job_item
WHERE status = 'done' AND result->>'cost_usd' IS NOT NULL
GROUP BY job_kind ORDER BY job_kind
"""

_CHECKS = """
SELECT checker, outcome, count(*) AS n FROM email_check
GROUP BY checker, outcome ORDER BY checker, outcome
"""

_EVENTS = """
SELECT event, count(*) AS n, count(DISTINCT campaign_id) AS campaigns
FROM send_event GROUP BY event ORDER BY event
"""

_WAITING_HEADS = merge.CHAIN + """
SELECT count(*) FROM person p JOIN chain ch ON ch.firma_uid = p.firma_uid
WHERE ch.primary_uid = ANY(CAST(:ready AS text[]))
  AND NOT p.left_flag AND p.role_group = ANY(CAST(:heads AS text[]))
  AND coalesce(btrim(p.first_name), '') <> ''
  AND coalesce(btrim(p.last_name), '') <> ''
  AND NOT EXISTS (
      SELECT 1 FROM email e WHERE e.person_id = p.id
        AND e.kind = 'personal' AND e.status = 'valid'
        AND e.last_check >= now() - make_interval(days => :days))
"""

_FIRMS_WITH_HEADS = merge.CHAIN + """
SELECT count(DISTINCT ch.primary_uid) FROM chain ch
JOIN person p ON p.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:ready AS text[]))
  AND NOT p.left_flag AND p.role_group = ANY(CAST(:heads AS text[]))
"""


def _rows(connection, query, **values) -> list:
    return [row._asdict() for row in connection.execute(text(query), values)]


def ready_by_profile(connection) -> dict:
    """{profile: the active firms ready for it}; empty without profiles."""
    try:
        return {key: email_candidates.industry_ready(connection, [key])
                for key in profiles.INDUSTRY}
    except email_candidates.CandidatesRefused:
        return {key: set() for key in profiles.INDUSTRY}


def overview(connection, runs=12) -> dict:
    firms = connection.execute(text(_FIRMS)).one()._asdict()
    firms["with_pages"] = connection.scalar(text(_WITH_PAGES))
    firms["with_heads"] = connection.scalar(text(_WITH_HEADS))
    ready = ready_by_profile(connection)
    every_ready = set().union(*ready.values())
    people = sorted(_rows(connection, _PEOPLE), key=lambda row: (
        list(HEAD_ORDER).index(row["role_group"])
        if row["role_group"] in HEAD_ORDER else len(HEAD_ORDER),
        row["role_group"]))
    emails = _rows(connection, _EMAILS)
    by_origin, by_status = defaultdict(int), defaultdict(int)
    for row in emails:
        by_origin[(row["kind"], row["origin"])] += row["n"]
        by_status[row["status"]] += row["n"]
    days = {"days": FRESH_DAYS}
    heads = list(HEAD_ORDER)
    waiting = {
        "heads_without_ready_address": connection.scalar(
            text(_WAITING_HEADS), {"ready": sorted(every_ready),
                                   "heads": heads, **days}),
        "ready_firms_without_head": len(every_ready) - connection.scalar(
            text(_FIRMS_WITH_HEADS), {"ready": sorted(every_ready),
                                      "heads": heads}),
        "stale_addresses": connection.scalar(text(_STALE), days),
    }
    last_read = instantly_history.last_read(connection)
    return {
        "firms": firms,
        "ready": {key: len(found) for key, found in ready.items()},
        "people": people,
        "emails": {"by_origin": dict(by_origin), "by_status": dict(by_status),
                   "ready": connection.scalar(text(_READY_ADDRESSES), days),
                   "fresh_days": FRESH_DAYS},
        "catch_all_domains": connection.scalar(text(
            "SELECT count(*) FROM domain_mail WHERE catch_all")),
        "sources": _rows(connection, _SOURCES),
        "runs": _rows(connection, _RUNS, limit=runs),
        "months": _rows(connection, _MONTHS),
        "ai": _rows(connection, _AI),
        "google_places": connection.scalar(text(
            "SELECT count(*) FROM source_record "
            "WHERE source = 'google_places'")),
        "checks": _rows(connection, _CHECKS),
        "instantly": {"last_read": last_read,
                      "events": _rows(connection, _EVENTS)},
        "searches": connection.scalar(text(
            "SELECT count(*) FROM search WHERE archived_at IS NULL")),
        "exports": connection.scalar(text("SELECT count(*) FROM export")),
        "waiting": waiting,
        "missing": missing(waiting, last_read, ready),
    }


def missing(waiting, last_read, ready) -> list:
    """What is missing, and the command that does it (V10): shown, never
    started from the page."""
    found = []
    if not any(ready.values()):
        found.append(("No firm is judged ready for a profile yet.",
                      COMMANDS["profiles"]))
    if waiting["ready_firms_without_head"]:
        found.append((f"{waiting['ready_firms_without_head']} ready firms "
                      f"without a head.", COMMANDS["heads"]))
    if waiting["heads_without_ready_address"]:
        found.append((f"{waiting['heads_without_ready_address']} heads "
                      f"without an address checked within {FRESH_DAYS} "
                      f"days.", COMMANDS["addresses"]))
    if waiting["stale_addresses"]:
        found.append((f"{waiting['stale_addresses']} addresses checked more "
                      f"than {FRESH_DAYS} days ago.", COMMANDS["stale"]))
    if last_read is None:
        found.append(("The history of Instantly was never read.",
                      COMMANDS["instantly"]))
    return found


# --------------------------------------------------------------- firm

_PRIMARY = merge.CHAIN + """
SELECT primary_uid FROM chain WHERE firma_uid = :uid
"""

_PARTS = merge.CHAIN + """
SELECT c.firma_uid, c.kennung, c.domain, c.legal_name, c.trading_name,
       c.legal_form, c.register_court, c.register_number, c.street,
       c.postcode, c.city, c.country, c.phone, c.website, c.size_band,
       c.merged_into, c.first_seen, c.last_seen
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid
ORDER BY c.firma_uid <> ch.primary_uid, c.firma_uid
"""

_FIRM_SOURCES = merge.CHAIN + """
SELECT s.id, s.source, s.source_id, s.firma_uid, s.domain, s.url,
       s.postcode, s.fetched_at, s.created_at
FROM chain ch JOIN source_record s ON s.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid ORDER BY s.source, s.id
"""

_FIRM_PROFILES = merge.CHAIN + """
SELECT r.profile, r.profile_version, r.result, r.method, r.reason,
       r.checked_at, r.firma_uid
FROM chain ch JOIN profile_result r ON r.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid ORDER BY r.profile, r.checked_at DESC, r.id DESC
"""

_FIRM_PEOPLE = merge.CHAIN + """
SELECT p.id, p.full_name, p.first_name, p.last_name, p.title, p.role,
       p.role_group, p.found_on, p.left_flag, p.first_seen, p.last_seen,
       p.firma_uid
FROM chain ch JOIN person p ON p.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid ORDER BY p.left_flag, p.id
"""

_FIRM_EMAILS = merge.CHAIN + """
SELECT e.id, e.address, e.person_id, e.kind, e.origin, e.method,
       e.confidence, e.status, e.checked_by, e.last_check
FROM chain ch JOIN email e ON e.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid ORDER BY e.person_id NULLS LAST, e.id
"""

_FIRM_CHECKS = """
SELECT c.email_id, c.checker, c.outcome, c.temporary, c.checked_at,
       c.run_key, c.provider
FROM email_check c WHERE c.email_id = ANY(CAST(:emails AS bigint[]))
ORDER BY c.checked_at DESC, c.id DESC
"""

_FIRM_MERGES = """
SELECT id, primary_uid, merged_uid, status, evidence_kind, decided_by,
       created_at, decided_at, undone_at
FROM company_merge
WHERE primary_uid = ANY(CAST(:uids AS text[]))
   OR merged_uid = ANY(CAST(:uids AS text[]))
ORDER BY created_at, id
"""

_FIRM_EVENTS = """
SELECT address, event, campaign_id, campaign_name, occurred_at
FROM send_event
WHERE firma_uid = ANY(CAST(:uids AS text[]))
   OR address = ANY(CAST(:addresses AS text[]))
ORDER BY occurred_at DESC
"""

_FIRM_RUNS = """
SELECT DISTINCT r.id, r.source, r.status, r.started_at, r.completed_at
FROM discovery_run r JOIN source_record s ON s.discovery_run_id = r.id
WHERE s.firma_uid = ANY(CAST(:uids AS text[]))
ORDER BY r.started_at DESC NULLS LAST, r.id DESC
"""

_FIRM_EXPORTS = """
SELECT e.id, e.name, e.profile, e.created_at, r.sheet, r.person_id,
       r.address
FROM export_row r JOIN export e ON e.id = r.export_id
WHERE r.firma_uid = ANY(CAST(:uids AS text[]))
ORDER BY e.created_at DESC, e.id DESC
"""


def firm(connection, uid) -> dict | None:
    """Everything about one firm and the rows merged into it (10.5): asked
    by any of its uids, shown once, under the active one."""
    primary = connection.scalar(text(_PRIMARY), {"uid": uid})
    if primary is None:
        return None
    parts = _rows(connection, _PARTS, uid=primary)
    uids = [part["firma_uid"] for part in parts]
    emails = _rows(connection, _FIRM_EMAILS, uid=primary)
    checks = defaultdict(list)
    for row in _rows(connection, _FIRM_CHECKS,
                     emails=[email["id"] for email in emails]):
        checks[row["email_id"]].append(row)
    for email in emails:
        email["checks"] = checks.get(email["id"], [])
    people = _rows(connection, _FIRM_PEOPLE, uid=primary)
    by_person = defaultdict(list)
    for email in emails:
        if email["person_id"] is not None:
            by_person[email["person_id"]].append(email)
    for person in people:
        person["emails"] = by_person.get(person["id"], [])
    current = profiles.current(connection)
    judged = []
    for row in _rows(connection, _FIRM_PROFILES, uid=primary):
        known = current.get(row["profile"])
        row["current"] = bool(known and known.version
                              == row["profile_version"])
        judged.append(row)
    return {
        "firma_uid": primary,
        "asked": uid,
        "company": parts[0],
        "parts": parts[1:],
        "profiles": judged,
        "sources": _rows(connection, _FIRM_SOURCES, uid=primary),
        "people": people,
        "generic": [email for email in emails if email["person_id"] is None],
        "merges": _rows(connection, _FIRM_MERGES, uids=uids),
        "runs": _rows(connection, _FIRM_RUNS, uids=uids),
        "events": _rows(connection, _FIRM_EVENTS, uids=uids,
                        addresses=[email["address"] for email in emails]),
        "exports": _rows(connection, _FIRM_EXPORTS, uids=uids),
    }
