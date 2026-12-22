"""Phase 8, V4 and V10: what became of the uploads, and Dafina's word for a
campaign (22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026.

Read only, but for the send approval:

- results(): each upload with what Instantly said since about its contacts
  (sent, bounced, replied, unsubscribed - lead_engine/instantly_history.py)
  and the bounce rate of the addresses of our engine against the limit
  (lead_engine/push_gate.py, V7);
- campaigns(): each campaign with contacts of the Lead Engine, its status
  last seen, and Dafina's word for it;
- warnings(): a campaign with contacts of the Lead Engine that was seen
  sending without Dafina's word written down before. Shown at once; whether
  it is stopped is her decision (AGENTS.md, 17.08.2026) - nothing here
  stops anything.

The send approval (V4) only writes down that Dafina said a campaign may
start: it starts nothing. Dafina starts the campaign in Instantly herself.
Lead Engine has no way to start one.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import text

from lead_engine import push_gate
from lead_engine.instantly_push import CAMPAIGN_ID, status_word

# Seen in these, a campaign sends (1 Active, 4 Running Subsequences).
SENDING = (1, 4)


class ApprovalRefused(ValueError):
    """The send approval cannot be written as asked."""


# ------------------------------------------------------- the send approval

def approve_send(connection, campaign_id, by, note=None) -> dict:
    """Writes down Dafina's word that a campaign may start. Starts
    nothing."""
    campaign_id = str(campaign_id or "").strip()
    if not CAMPAIGN_ID.match(campaign_id):
        raise ApprovalRefused(f"not a campaign id: {campaign_id!r}")
    if not str(by or "").strip():
        raise ApprovalRefused("the approval needs the name of who gives it "
                              "(--by)")
    found = connection.execute(text(
        "INSERT INTO send_approval (campaign_id, approved_by, note) VALUES "
        "(:campaign, :by, :note) RETURNING id, approved_at"), {
            "campaign": campaign_id, "by": str(by).strip(),
            "note": (str(note).strip() or None) if note else None}).one()
    return {"approval": found.id, "campaign_id": campaign_id,
            "approved_by": str(by).strip(), "approved_at": found.approved_at}


def withdraw_send(connection, campaign_id, by) -> int:
    """Withdraws the approvals of a campaign still standing; their number.
    Stops nothing at Instantly."""
    if not str(by or "").strip():
        raise ApprovalRefused("withdrawing needs the name of who does it "
                              "(--by)")
    return connection.execute(text(
        "UPDATE send_approval SET withdrawn_at = now(), withdrawn_by = :by "
        "WHERE campaign_id = :campaign AND withdrawn_at IS NULL"), {
            "campaign": str(campaign_id).strip(),
            "by": str(by).strip()}).rowcount


# ------------------------------------------------------------- the reads

_PUSHES = """
SELECT p.id, p.review_id, p.campaign_id, p.campaign_name, p.campaign_status,
       p.pushed_by, p.started_at, p.completed_at, p.status, p.error,
       e.id AS export_id, e.name AS export_name, e.profile,
       v.file_name, v.reviewed_by, v.reviewed_at
FROM instantly_push p
JOIN export_review v ON v.id = p.review_id
JOIN export e ON e.id = v.export_id
ORDER BY p.started_at DESC, p.id DESC
"""

_ROWS = """
SELECT push_id, outcome, engine, count(*) AS n
FROM instantly_push_row GROUP BY push_id, outcome, engine
"""

# What happened to each uploaded contact in the campaign it went to.
_EVENTS = """
SELECT r.push_id, r.engine, r.address, s.event
FROM instantly_push_row r
JOIN instantly_push p ON p.id = r.push_id
JOIN send_event s ON s.address = r.address AND s.campaign_id = p.campaign_id
WHERE r.outcome = 'uploaded'
GROUP BY r.push_id, r.engine, r.address, s.event
"""


def _rate(bounced, sent):
    return round(bounced / sent, 4) if sent else None


def results(connection) -> list[dict]:
    """Every upload, newest first, with what became of its contacts."""
    rows = defaultdict(Counter)
    for found in connection.execute(text(_ROWS)):
        rows[found.push_id][found.outcome] += found.n
        if found.engine and found.outcome == "uploaded":
            rows[found.push_id]["engine_uploaded"] += found.n
    events = defaultdict(Counter)
    for found in connection.execute(text(_EVENTS)):
        events[found.push_id][found.event] += 1
        if found.engine:
            events[found.push_id][f"engine_{found.event}"] += 1
    shown = []
    for push in connection.execute(text(_PUSHES)):
        happened = events[push.id]
        shown.append({
            **push._asdict(),
            "campaign_status_word": status_word(push.campaign_status),
            "rows": dict(rows[push.id]),
            "events": {name: happened[name] for name in
                       ("sent", "bounced", "replied", "unsubscribed")},
            "bounce_rate": _rate(happened["bounced"], happened["sent"]),
            "engine_sent": happened["engine_sent"],
            "engine_bounced": happened["engine_bounced"],
            "engine_bounce_rate": _rate(happened["engine_bounced"],
                                        happened["engine_sent"]),
        })
    return shown


_CAMPAIGNS = """
SELECT p.campaign_id, max(p.campaign_name) AS name,
       count(r.id) FILTER (WHERE r.outcome = 'uploaded') AS uploaded,
       count(r.id) FILTER (WHERE r.outcome = 'uploaded' AND r.engine)
           AS engine_uploaded,
       max(p.started_at) AS last_upload
FROM instantly_push p
LEFT JOIN instantly_push_row r ON r.push_id = p.id
GROUP BY p.campaign_id
ORDER BY max(p.started_at) DESC
"""

_STATUSES = """
SELECT campaign_id, name, status, seen_at, source FROM campaign_status
WHERE campaign_id = ANY(CAST(:campaigns AS text[]))
ORDER BY seen_at, id
"""

_APPROVALS = """
SELECT id, campaign_id, approved_by, approved_at, note, withdrawn_at,
       withdrawn_by
FROM send_approval WHERE campaign_id = ANY(CAST(:campaigns AS text[]))
ORDER BY approved_at, id
"""


def _approved_at(approvals, moment) -> bool:
    return any(a.approved_at <= moment
               and (a.withdrawn_at is None or a.withdrawn_at > moment)
               for a in approvals)


def campaigns(connection) -> list[dict]:
    """Each campaign with contacts of the Lead Engine: its status last seen,
    Dafina's word, and whether it was seen sending without it."""
    found = list(connection.execute(text(_CAMPAIGNS)))
    ids = [row.campaign_id for row in found]
    statuses, approvals = defaultdict(list), defaultdict(list)
    for row in connection.execute(text(_STATUSES), {"campaigns": ids}):
        statuses[row.campaign_id].append(row)
    for row in connection.execute(text(_APPROVALS), {"campaigns": ids}):
        approvals[row.campaign_id].append(row)
    shown = []
    for row in found:
        seen = statuses[row.campaign_id]
        last = seen[-1] if seen else None
        standing = [a for a in approvals[row.campaign_id]
                    if a.withdrawn_at is None]
        unapproved = [s for s in seen if s.status in SENDING
                      and not _approved_at(approvals[row.campaign_id],
                                           s.seen_at)]
        shown.append({
            "campaign_id": row.campaign_id,
            "name": (last.name if last and last.name else row.name),
            "uploaded": row.uploaded, "engine_uploaded": row.engine_uploaded,
            "last_upload": row.last_upload,
            "status": last.status if last else None,
            "status_word": status_word(last.status) if last else "unknown",
            "status_seen_at": last.seen_at if last else None,
            "approval": standing[-1]._asdict() if standing else None,
            "sending_without_approval": [
                {"status": s.status, "status_word": status_word(s.status),
                 "seen_at": s.seen_at} for s in unapproved],
        })
    return shown


def warnings(connection, english=True) -> list[str]:
    """A campaign with contacts of the Lead Engine seen sending without
    Dafina's word written down before it - each once, with when."""
    found = []
    for campaign in campaigns(connection):
        unapproved = campaign["sending_without_approval"]
        if not unapproved:
            continue
        first = unapproved[0]
        name = campaign["name"] or campaign["campaign_id"]
        if english:
            found.append(
                f"The campaign {name} ({campaign['campaign_id']}) with "
                f"{campaign['uploaded']} contact(s) of the Lead Engine was "
                f"seen {first['status_word']} on "
                f"{first['seen_at'].astimezone():%d.%m.%Y %H:%M} without "
                f"Dafina's word "
                f"written down before. Nothing was stopped: ask her whether "
                f"it is to be stopped.")
        else:
            found.append(
                f"Die Kampagne {name} ({campaign['campaign_id']}) mit "
                f"{campaign['uploaded']} Kontakt(en) aus der Lead Engine "
                f"war am {first['seen_at'].astimezone():%d.%m.%Y %H:%M} "
                f"{first['status_word']}, ohne dass Dafinas Freigabe vorher "
                f"eingetragen war. Nichts wurde gestoppt: Dafina fragen.")
    return found


def engine_limit(connection) -> dict:
    """The limits of our engine's addresses as they stand now (V7)."""
    state = push_gate.engine_state(connection)
    return {**state, "first": push_gate.ENGINE_FIRST,
            "wait_days": push_gate.ENGINE_WAIT_DAYS,
            "bounce_limit": push_gate.BOUNCE_LIMIT}


_BY_EXPORT = """
SELECT v.export_id, count(DISTINCT v.id) AS reviews,
       max(v.reviewed_at) AS last_review,
       (array_agg(v.reviewed_by ORDER BY v.reviewed_at DESC))[1]
           AS reviewed_by,
       count(DISTINCT p.id) AS pushes,
       count(r.id) FILTER (WHERE r.outcome = 'uploaded') AS uploaded,
       count(r.id) FILTER (WHERE r.outcome = 'held') AS held,
       string_agg(DISTINCT coalesce(p.campaign_name, p.campaign_id), ', ')
           AS campaigns
FROM export_review v
LEFT JOIN instantly_push p ON p.review_id = v.id
LEFT JOIN instantly_push_row r ON r.push_id = p.id
GROUP BY v.export_id
"""


def by_export(connection) -> dict:
    """export id: its approvals and its uploads, for the page of the
    exports."""
    return {row.export_id: row._asdict()
            for row in connection.execute(text(_BY_EXPORT))}
