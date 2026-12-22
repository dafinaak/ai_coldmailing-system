"""Phase 9, V8: the numbers of a month - quality, costs and the use of the
services (22.12.2026).

Plan: docs/lead-engine-faza9-plan-2026-12-22.md, approved by Dafina on
22.12.2026.

measure() counts the 17 numbers of part 15 of the platform plan, the
month's costs and the use of the services. snapshot() keeps them at the end
of every refresh (quality_snapshot), so the page "Quality" can set the
months side by side, and marks every number that changed by 20 % or more
against the snapshot before it. The thresholds of quality are Dafina's to
set, after two months with real data: until then nothing here gives an
alert, the marks only show.

The costs, never mixed between currencies:
- the AI in USD, from the answers it gave (job_item.result.cost_usd);
- Dropcontact in credits - an address it gave back costs one (email_check)
  - and in EUR with LEAD_ENGINE_DROPCONTACT_EUR_PER_CREDIT, when set;
- Google Places: 0, it is not used;
- the server in EUR with LEAD_ENGINE_SERVER_EUR_PER_MONTH, once rented.

The month's numbers also count what V4 leaves to Dafina, and only counts:
the firms whose home page changed after their judgment (they are not
judged again by themselves), and per source the places its newest reading
no longer has (they stay, marked by source_record.last_seen_at).

waiting_for_word() lists what waits for Dafina's word (V2): how many pages,
firms, heads and addresses, what it would cost at most where there is a
measure for it, and the command that shows the exact numbers first
(--dry-run). Numbers only, never a name.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text

from lead_engine import merge, settings

BERLIN = ZoneInfo("Europe/Berlin")
CHANGE = 0.20
FRESH_DAYS = 90
FETCHES = ("impressum_fetch", "home_fetch")
VISITS = ("impressum_live", "home_live")
# A page fetched or visited and kept: a live visit keeps the home page
# under its own names (live_crawl.keep_home).
KEPT = ("stored", "same_page", "home_stored", "home_same_page")
PRICES = {"dropcontact_eur_per_credit": "DROPCONTACT_EUR_PER_CREDIT",
          "server_eur_per_month": "SERVER_EUR_PER_MONTH"}

# The numbers of part 15, in its order, with what the page says of each.
METRICS = (
    ("discovered_companies", "Discovered companies"),
    ("companies_with_website", "Companies with a website"),
    ("companies_with_impressum_page", "Companies with an Impressum page"),
    ("companies_with_legal_details", "Companies with legal details"),
    ("companies_with_heads", "Companies with decision-makers"),
    ("heads_per_company", "Decision-makers per company"),
    ("heads_with_personal_email_share",
     "Decision-makers with a personal address (share)"),
    ("emails_by_origin", "Personal addresses by origin"),
    ("emails_by_status", "Personal addresses by status"),
    ("duplicate_rate", "Company duplicate rate (merged)"),
    ("extraction_success_rate", "Impressum readings that are sure"),
    ("crawling_success_rate", "Pages fetched of those tried (month)"),
    ("average_run_seconds", "Average run, start to end (month)"),
    ("ai_calls_per_company", "AI calls per company"),
    ("google_places_requests", "Google Places requests (month)"),
    ("cost_per_discovered_company", "Cost per new company (month)"),
    ("cost_per_usable_contact", "Cost per new usable contact (month)"),
)


def month_of(now) -> tuple[str, datetime, datetime]:
    """The month (Berlin) a moment is in: its name, start and end."""
    local = now.astimezone(BERLIN)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return f"{start:%Y-%m}", start, end


def _share(part, whole) -> Optional[float]:
    return round(part / whole, 4) if whole else None


def _per(amount, count) -> Optional[float]:
    return round(amount / count, 4) if count and amount is not None else None


def prices(environ=None, env_file=settings.ENV_FILE) -> dict:
    """The prices Dafina gave; a price not set is not there."""
    found = {}
    for key, name in PRICES.items():
        try:
            value = settings.optional_number(name, environ, env_file)
        except settings.SettingsError:
            found.setdefault("wrong", []).append(settings.PREFIX + name)
            continue
        if value is not None:
            found[key] = value
    return found


_COMPANIES = """
SELECT count(*) FILTER (WHERE merged_into IS NULL) AS active,
       count(*) FILTER (WHERE merged_into IS NOT NULL) AS merged,
       count(*) FILTER (WHERE merged_into IS NULL
                        AND (domain IS NOT NULL OR website IS NOT NULL))
           AS with_site,
       count(*) FILTER (WHERE merged_into IS NULL
                        AND (legal_name IS NOT NULL OR legal_form IS NOT NULL
                             OR register_number IS NOT NULL)) AS with_legal,
       count(*) FILTER (WHERE merged_into IS NULL AND first_seen >= :start
                        AND first_seen < :end) AS new_in_month
FROM company
"""

_WITH_IMPRESSUM = merge.CHAIN + """
SELECT count(DISTINCT ch.primary_uid) FROM chain ch
JOIN company c ON c.firma_uid = ch.firma_uid
WHERE c.domain IS NOT NULL
  AND EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain
              AND p.kind = 'impressum')
"""

_HEADS = merge.CHAIN + """
SELECT count(DISTINCT ch.primary_uid) AS firms, count(p.id) AS heads,
       count(p.id) FILTER (WHERE EXISTS (
           SELECT 1 FROM email e WHERE e.person_id = p.id
             AND e.kind = 'personal')) AS with_email
FROM person p JOIN chain ch ON ch.firma_uid = p.firma_uid
WHERE NOT p.left_flag
"""

_EMAILS = """
SELECT origin, status, count(*) AS n FROM email WHERE kind = 'personal'
GROUP BY origin, status
"""

_USABLE = """
SELECT count(*) FILTER (WHERE last_check >= :now
                        - make_interval(days => :days)) AS usable,
       count(*) FILTER (WHERE last_check >= :start AND last_check < :end)
           AS usable_new
FROM email WHERE kind = 'personal' AND status = 'valid'
"""

_READINGS = """
SELECT count(*) AS read,
       count(*) FILTER (WHERE jsonb_array_length(
           coalesce(raw->'reading'->'unsure', '[]'::jsonb)) = 0) AS sure
FROM source_record WHERE source = 'impressum' AND raw->>'method' = 'rules'
"""

_RUNS_OF_MONTH = """
SELECT source, counts, started_at, completed_at FROM discovery_run
WHERE status IN ('done', 'failed') AND completed_at >= :start
  AND completed_at < :end
"""

_AI = """
SELECT count(*) AS calls,
       count(*) FILTER (WHERE finished_at >= :start AND finished_at < :end)
           AS month_calls,
       coalesce(sum((result->>'cost_usd')::numeric), 0) AS usd,
       coalesce(sum((result->>'cost_usd')::numeric) FILTER (
           WHERE finished_at >= :start AND finished_at < :end), 0)
           AS month_usd
FROM job_item WHERE status = 'done' AND result->>'cost_usd' IS NOT NULL
"""

_CHECKS = """
SELECT checker, count(*) AS n FROM email_check
WHERE checked_at >= :start AND checked_at < :end GROUP BY checker
"""

_PLACES = """
SELECT count(*) FILTER (WHERE fetched_at >= :start AND fetched_at < :end)
FROM source_record WHERE source = 'google_places'
"""

_INSTANTLY = """
SELECT (SELECT count(*) FROM discovery_run WHERE source = :source
          AND status = 'done' AND completed_at >= :start
          AND completed_at < :end) AS whole_reads,
       (SELECT count(*) FROM routine_run WHERE name = 'instantly_status'
          AND status = 'done' AND started_at >= :start
          AND started_at < :end) AS status_looks
"""


def _sum(runs, sources, *keys) -> int:
    return sum(int((run.counts or {}).get(key) or 0) for run in runs
               if run.source in sources for key in keys)


def measure(connection, now=None, environ=None,
            env_file=settings.ENV_FILE) -> dict:
    """The month's numbers: {"month", "metrics", "costs", "usage"}."""
    from lead_engine import instantly_history
    now = now or datetime.now(timezone.utc)
    month, start, end = month_of(now)
    span = {"start": start, "end": end}
    firms = connection.execute(text(_COMPANIES), span).one()
    heads = connection.execute(text(_HEADS)).one()
    by_origin, by_status = {}, {}
    for row in connection.execute(text(_EMAILS)):
        by_origin[row.origin] = by_origin.get(row.origin, 0) + row.n
        by_status[row.status] = by_status.get(row.status, 0) + row.n
    usable = connection.execute(text(_USABLE), {
        **span, "now": now, "days": FRESH_DAYS}).one()
    readings = connection.execute(text(_READINGS)).one()
    runs = connection.execute(text(_RUNS_OF_MONTH), span).all()
    fetched = _sum(runs, FETCHES + VISITS, *KEPT)
    tried = fetched + _sum(runs, FETCHES, "unreadable", "not_a_page") + _sum(
        runs, VISITS, "failed", "skipped")
    seconds = {}
    for run in runs:
        seconds.setdefault(run.source, []).append(
            (run.completed_at - run.started_at).total_seconds())
    ai = connection.execute(text(_AI), span).one()
    checks = {row.checker: row.n
              for row in connection.execute(text(_CHECKS), span)}
    places = connection.scalar(text(_PLACES), span)
    instantly = connection.execute(text(_INSTANTLY), {
        **span, "source": instantly_history.SOURCE}).one()

    given = prices(environ, env_file)
    credits = checks.get("dropcontact", 0)
    costs = {"ai_usd": round(float(ai.month_usd), 4),
             "dropcontact_credits": credits,
             "google_places_usd": 0.0}
    if "dropcontact_eur_per_credit" in given:
        costs["dropcontact_eur"] = round(
            credits * given["dropcontact_eur_per_credit"], 2)
    if "server_eur_per_month" in given:
        costs["server_eur"] = round(given["server_eur_per_month"], 2)
    if given.get("wrong"):
        costs["prices_not_numbers"] = given["wrong"]
    total = {"usd": round(costs["ai_usd"] + costs["google_places_usd"], 4),
             "eur": round(costs.get("dropcontact_eur", 0)
                          + costs.get("server_eur", 0), 2)}
    costs["total"] = total
    costs["eur_complete"] = ("dropcontact_eur" in costs or not credits) and (
        "server_eur" in costs)

    metrics = {
        "discovered_companies": firms.active,
        "companies_with_website": firms.with_site,
        "companies_with_impressum_page": connection.scalar(
            text(_WITH_IMPRESSUM)),
        "companies_with_legal_details": firms.with_legal,
        "companies_with_heads": heads.firms,
        "heads_per_company": _share(heads.heads, heads.firms),
        "heads_with_personal_email_share": _share(heads.with_email,
                                                  heads.heads),
        "emails_by_origin": by_origin,
        "emails_by_status": by_status,
        "duplicate_rate": _share(firms.merged, firms.active + firms.merged),
        "extraction_success_rate": _share(readings.sure, readings.read),
        "crawling_success_rate": _share(fetched, tried),
        "average_run_seconds": {
            source: round(sum(found) / len(found), 1)
            for source, found in sorted(seconds.items())},
        "ai_calls_per_company": _share(ai.calls, firms.active),
        "google_places_requests": places,
        "cost_per_discovered_company": {
            "usd": _per(total["usd"], firms.new_in_month),
            "eur": _per(total["eur"], firms.new_in_month)},
        "cost_per_usable_contact": {
            "usd": _per(total["usd"], usable.usable_new),
            "eur": _per(total["eur"], usable.usable_new)},
        "new_companies": firms.new_in_month,
        "usable_contacts": usable.usable,
        "new_usable_contacts": usable.usable_new,
        "companies_page_changed_since_judgment": changed_since_judgment(
            connection),
        "records_not_seen": not_seen(connection),
    }
    usage = {
        "archive_pages_fetched": _sum(runs, FETCHES, "stored", "same_page",
                                      "unreadable", "not_a_page"),
        "websites_visited": (_sum(runs, VISITS, "sites")
                             - _sum(runs, VISITS, "visited_before")),
        "dns_domains_asked": _sum(runs, ("email_mx",), "domains"),
        "common_crawl_runs": sum(1 for run in runs
                                 if run.source == "common_crawl"),
        "reacher_checks": checks.get("reacher", 0),
        "instantly_whole_reads": instantly.whole_reads,
        "instantly_status_looks": instantly.status_looks,
        "ai_calls": ai.month_calls,
        "dropcontact_credits": credits,
        "google_places_requests": places,
    }
    return {"month": month, "metrics": metrics, "costs": costs,
            "usage": usage}


# ------------------------------------------------ what V4 only counts

# A home page stored after the firm's judgment of the newest version of a
# profile: a page is a new row only when its text changed (pages.store).
_PAGE_CHANGED = """
WITH newest AS (
    SELECT DISTINCT ON (key) key, version FROM industry_profile
    WHERE kind = 'industry' ORDER BY key, version DESC)
SELECT count(DISTINCT c.firma_uid) FROM company c
JOIN profile_result r ON r.firma_uid = c.firma_uid
JOIN newest n ON n.key = r.profile AND n.version = r.profile_version
WHERE c.merged_into IS NULL AND c.domain IS NOT NULL
  AND EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain
              AND p.kind = 'home' AND p.created_at > r.checked_at)
"""

DISCOVERY_SOURCES = ("common_crawl", "osm", "overture")

# Per source, its newest reading that is done, and the rows of its kind of
# run that reading did not see. "marked": the reading marked what it saw -
# a reading before phase 9 marked nothing, and then nothing is counted.
_NOT_SEEN = """
WITH newest AS (
    SELECT DISTINCT ON (source) source, started_at FROM discovery_run
    WHERE source = ANY(CAST(:sources AS text[])) AND status = 'done'
    ORDER BY source, completed_at DESC, id DESC)
SELECT n.source,
       EXISTS (SELECT 1 FROM source_record s
               WHERE s.source = n.source
                 AND s.last_seen_at >= n.started_at) AS marked,
       (SELECT count(*) FROM source_record s
        WHERE s.source = n.source
          AND s.discovery_run_id IN (SELECT d.id FROM discovery_run d
                                     WHERE d.source = n.source)
          AND (s.last_seen_at IS NULL OR s.last_seen_at < n.started_at))
           AS not_seen
FROM newest n ORDER BY n.source
"""


def changed_since_judgment(connection) -> int:
    """V4: the firms whose home page changed after their judgment. They are
    only counted; judging them again is Dafina's decision."""
    return int(connection.scalar(text(_PAGE_CHANGED)) or 0)


def not_seen(connection) -> dict:
    """V4: per source, the places its newest reading no longer has. They
    stay and keep the moment they were last seen; nothing is taken away.
    The refresh reads every source for all of Germany; a reading of a part
    only would count the rest as not seen."""
    return {row.source: row.not_seen for row in connection.execute(
        text(_NOT_SEEN), {"sources": list(DISCOVERY_SOURCES)}) if row.marked}


def _flat(found: dict, prefix="") -> dict:
    flat = {}
    for key, value in (found or {}).items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(_flat(value, f"{name}."))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            flat[name] = value
    return flat


def changes(before: Optional[dict], after: dict, share=CHANGE) -> list:
    """The numbers that changed by `share` or more (V8): from 0 to more
    counts as a change too."""
    if not before:
        return []
    old, new = _flat(before), _flat(after)
    found = []
    for key in sorted(set(old) & set(new)):
        was, now = old[key], new[key]
        if was == now:
            continue
        if was == 0:
            found.append({"number": key, "before": was, "now": now,
                          "change": None})
            continue
        # Rounded first: 0.25 -> 0.2 is a change of 20 %, not of 19.99...
        moved = round((now - was) / abs(was), 4)
        if abs(moved) >= share:
            found.append({"number": key, "before": was, "now": now,
                          "change": moved})
    return found


# ------------------------------------------------ waiting for the word

_AI_PAGES = """
SELECT count(*) FROM source_record s
WHERE s.source = 'impressum' AND s.raw->>'method' = 'rules'
  AND s.firma_uid IS NOT NULL
  AND jsonb_array_length(coalesce(s.raw->'reading'->'unsure', '[]'::jsonb))
      > 0
  AND NOT EXISTS (SELECT 1 FROM source_record a
                  WHERE a.source = 'impressum' AND a.raw->>'method' = 'ai'
                    AND a.raw->>'page_id' = s.raw->>'page_id')
"""

_UNJUDGED = """
WITH newest AS (
    SELECT DISTINCT ON (key) key, version FROM industry_profile
    WHERE kind = 'industry' ORDER BY key, version DESC)
SELECT count(*) FROM company c
WHERE c.merged_into IS NULL AND c.domain IS NOT NULL
  AND EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain
              AND p.kind = 'home')
  AND EXISTS (SELECT 1 FROM newest n
              WHERE NOT EXISTS (
                  SELECT 1 FROM profile_result r
                  WHERE r.firma_uid = c.firma_uid AND r.profile = n.key
                    AND r.profile_version = n.version))
"""

_NO_PAGE = """
SELECT count(*) FROM company c
WHERE c.merged_into IS NULL AND c.domain IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain)
"""

_UNCHECKED = """
SELECT count(*) FROM email WHERE kind = 'personal' AND status = 'unchecked'
"""

_NOT_UPLOADED = """
SELECT count(*) FROM export_row r JOIN export x ON x.id = r.export_id
WHERE r.sheet = 'send' AND r.address IS NOT NULL
  AND x.created_at >= now() - make_interval(days => :days)
  AND NOT EXISTS (SELECT 1 FROM instantly_push_row p
                  WHERE lower(p.address) = lower(r.address)
                    AND p.outcome = 'uploaded')
"""

_AVERAGE_COST = """
SELECT avg((result->>'cost_usd')::numeric) FROM job_item
WHERE job_kind = :kind AND status = 'done'
  AND result->>'cost_usd' IS NOT NULL
"""


def _average_cost(connection, kind) -> Optional[float]:
    found = connection.scalar(text(_AVERAGE_COST), {"kind": kind})
    return None if found is None else float(found)


def waiting_for_word(connection, environ=None,
                     env_file=settings.ENV_FILE) -> list:
    """What waits for Dafina's word, with the most it would cost where
    there is a measure, and the command that shows it exactly first. An
    item that cannot be counted says why; the others are counted."""
    from lead_engine import dashboard
    given = prices(environ, env_file)

    def ai_cost(kind, count):
        each = _average_cost(connection, kind)
        return (None if each is None
                else {"usd_about": round(each * count, 2),
                      "basis": "the average of the answers so far"})

    def heads():
        ready = dashboard.ready_by_profile(connection)
        return connection.scalar(text(dashboard._WAITING_HEADS), {
            "ready": sorted(set().union(*ready.values())) if ready else [],
            "heads": list(dashboard.HEAD_ORDER), "days": FRESH_DAYS})

    items = (
        ("impressum_ai", "Impressum pages the rules read without a sure "
                         "head: the AI", "pages",
         lambda: connection.scalar(text(_AI_PAGES)),
         lambda n: ai_cost("impressum_ai", n),
         "werkzeuge/lead-engine-impressum.py ai --all --dry-run"),
        ("classify_ai", "Firms with a home page without a judgment of the "
                        "newest profiles: the AI (at most)", "firms",
         lambda: connection.scalar(text(_UNJUDGED)),
         lambda n: ai_cost("classify", n),
         "werkzeuge/lead-engine-companies.py classify --all --dry-run"),
        ("live", "Firms with a website the archive has no page of: the "
                 "live visit (free, with your word)", "firms",
         lambda: connection.scalar(text(_NO_PAGE)), lambda n: None,
         "werkzeuge/lead-engine-impressum.py live --all --dry-run"),
        ("dropcontact", "Heads of ready firms without an address checked "
                        "within 90 days: Dropcontact", "heads",
         heads,
         lambda n: {"credits_at_most": n, **(
             {"eur_at_most": round(n * given["dropcontact_eur_per_credit"],
                                   2)}
             if "dropcontact_eur_per_credit" in given else {})},
         "werkzeuge/lead-engine-emails.py dropcontact --dry-run"),
        ("reacher", "Addresses never checked: Reacher (the server)",
         "addresses", lambda: connection.scalar(text(_UNCHECKED)),
         lambda n: None,
         "werkzeuge/lead-engine-emails.py verify --dry-run"),
        ("upload", "Contacts on lists younger than 90 days not uploaded: "
                   "Instantly", "contacts",
         lambda: connection.scalar(text(_NOT_UPLOADED),
                                   {"days": FRESH_DAYS}),
         lambda n: None, "werkzeuge/lead-engine-instantly.py status"),
    )
    found = []
    for key, what, unit, count, cost, command in items:
        try:
            with connection.begin_nested():
                number = int(count() or 0)
                most = cost(number) if number else None
        except Exception as error:   # noqa: BLE001 - said, others go on
            found.append({"key": key, "what": what, "unit": unit,
                          "count": None, "command": command,
                          "error": f"{type(error).__name__}: "
                                   f"{str(error).splitlines()[0][:160]}"})
            continue
        found.append({"key": key, "what": what, "unit": unit,
                      "count": number, "cost": most, "command": command})
    return found


def snapshot(connection, run_id=None, now=None, environ=None,
             env_file=settings.ENV_FILE) -> dict:
    """Keep the month's numbers (V8), with the marks of what changed by
    20 % or more against the snapshot before, and what waits for the
    word."""
    now = now or datetime.now(timezone.utc)
    found = measure(connection, now, environ, env_file)
    before = connection.execute(text(
        "SELECT metrics, costs, usage FROM quality_snapshot "
        "ORDER BY taken_at DESC, id DESC LIMIT 1")).first()
    marked = changes(
        {"metrics": before.metrics, "costs": before.costs,
         "usage": before.usage} if before else None,
        {"metrics": found["metrics"], "costs": found["costs"],
         "usage": found["usage"]})
    waiting = waiting_for_word(connection, environ, env_file)
    usage = {**found["usage"], "changes": marked, "waiting_for_word": waiting}
    snapshot_id = connection.scalar(text(
        "INSERT INTO quality_snapshot (month, taken_at, refresh_run_id, "
        "metrics, costs, usage) VALUES (:month, :now, :run, "
        "CAST(:metrics AS jsonb), CAST(:costs AS jsonb), "
        "CAST(:usage AS jsonb)) RETURNING id"),
        {"month": found["month"], "now": now, "run": run_id,
         "metrics": json.dumps(found["metrics"], default=str),
         "costs": json.dumps(found["costs"], default=str),
         "usage": json.dumps(usage, default=str)})
    return {"id": snapshot_id, **found, "changes": marked,
            "waiting_for_word": waiting}


def months(connection, limit=12) -> list:
    """The newest snapshot of each month, newest month first: the page
    "Quality"."""
    return [row._asdict() for row in connection.execute(text(
        "SELECT DISTINCT ON (month) id, month, taken_at, refresh_run_id, "
        "metrics, costs, usage FROM quality_snapshot "
        "ORDER BY month DESC, taken_at DESC, id DESC LIMIT :limit"),
        {"limit": limit})]


# --------------------------------------------------- the page "Quality"

MORE_METRICS = (
    ("new_companies", "New companies (month)"),
    ("usable_contacts", "Usable contacts"),
    ("new_usable_contacts", "New usable contacts (month)"),
    ("companies_page_changed_since_judgment",
     "Firms whose home page changed after their judgment (not judged "
     "again)"),
    ("records_not_seen", "Places the newest reading of a source no longer "
                         "has (kept)"),
)
COSTS = (
    ("ai_usd", "AI (USD)"),
    ("dropcontact_credits", "Dropcontact (credits)"),
    ("dropcontact_eur", "Dropcontact (EUR)"),
    ("google_places_usd", "Google Places (USD)"),
    ("server_eur", "Server (EUR)"),
    ("total", "Total"),
)
USAGE = (
    ("archive_pages_fetched", "Archive pages fetched"),
    ("websites_visited", "Websites visited live"),
    ("dns_domains_asked", "Domains asked at the DNS"),
    ("common_crawl_runs", "Readings of Common Crawl"),
    ("reacher_checks", "Checks by Reacher"),
    ("instantly_whole_reads", "Instantly read whole"),
    ("instantly_status_looks", "Looks at the campaigns of Instantly"),
    ("ai_calls", "AI calls"),
    ("dropcontact_credits", "Dropcontact credits"),
    ("google_places_requests", "Google Places requests"),
)
PARTS = (("metrics", "Quality", METRICS + MORE_METRICS),
         ("costs", "Costs", COSTS),
         ("usage", "Use of the services", USAGE))


def _parts(snapshot) -> dict:
    return {part: snapshot.get(part) or {} for part, _, _ in PARTS}


def side_by_side(snapshots) -> dict:
    """The months side by side for the page "Quality" (V8), the oldest on
    the left: one row per number, a nested number under its own (e.g. the
    addresses by origin). A number that moved by 20 % or more against the
    month on its left is marked. The marks are counted here, between the
    months shown, and not taken from the snapshot: a month may have been
    kept twice, and its mark would then be against itself."""
    shown = sorted(snapshots, key=lambda snapshot: snapshot["month"])
    marks = [{}] + [
        {change["number"]: change
         for change in changes(_parts(before), _parts(after))}
        for before, after in zip(shown, shown[1:])]
    sections = []
    for part, title, names in PARTS:
        order = [key for key, _ in names]
        labels = dict(names)
        flats = [_flat(snapshot.get(part) or {}) for snapshot in shown]
        keys = set().union(*flats) if flats else set()

        def place(key):
            top = key.split(".", 1)[0]
            return (order.index(top) if top in order else len(order), key)

        rows = []
        for key in sorted(keys, key=place):
            top, _, below = key.partition(".")
            label = labels.get(top, top)
            rows.append({
                "key": key,
                "label": f"{label} · {below}" if below else label,
                "values": [flat.get(key) for flat in flats],
                "marks": [found.get(f"{part}.{key}") for found in marks]})
        sections.append({"part": part, "title": title, "rows": rows})
    return {"months": [snapshot["month"] for snapshot in shown],
            "sections": sections}
