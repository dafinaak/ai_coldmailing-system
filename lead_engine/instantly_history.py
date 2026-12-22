"""Phase 6, V10: what happened to the mails Instantly sent - read only
(21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A). The first reading of the real account needs Dafina's
word; it costs nothing, sends nothing and changes nothing at Instantly.

The reader asks two things and nothing else - it has no way to start,
change or add anything (AGENTS.md, 17.08.2026: no campaign starts without
Dafina's word):

    GET  /api/v2/campaigns      the campaigns
    POST /api/v2/leads/list     the contacts of one campaign (a POST that
                                only lists)

Both checked on 21.12.2026 against Instantly's public description of its
API (https://api.instantly.ai/openapi/api_v2.json): a contact carries its
status (-1 bounced, -2 unsubscribed), the time of its last contact and the
number of its replies.

What is stored, into send_event, one row per thing that happened (a second
reading adds nothing it has):

    sent          the contact was written to, at its last contact
    bounced       status -1: the mail came back
    replied       at least one reply, at the last reply
    unsubscribed  status -2

Only what Instantly says. A bounce and an unsubscribe carry the time of the
last contact: Instantly writes to the contact no more after them, so a
second reading finds the same time and adds nothing. "Delivered" is not
stored: email_learn reads a mail sent at least 7 days ago with no bounce as
delivered (V10).

A bounced address becomes "bounced" in email (checker "instantly"), for
good: no later check makes it "valid" (V8) - also an address that comes
into the database after the bounce was read, at the next reading. Of the
contact only the fields used are kept, not its name or company.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
from typing import Optional

import requests
from sqlalchemy import text

from lead_engine import clean, discovery
from lead_engine.models import Base

BASE = "https://api.instantly.ai/api/v2"
SOURCE = "email_instantly"
PAGE = 100
MAX_PAGES = 1000
BOUNCED, UNSUBSCRIBED = -1, -2
KEPT = ("id", "status", "timestamp_last_contact", "timestamp_updated",
        "timestamp_last_reply", "email_reply_count", "esp_code",
        "verification_status")


class InstantlyRefused(RuntimeError):
    """Something other than reading was asked of the reader, or Instantly
    did not answer as described."""


class Reader:
    """Reads two things from Instantly and nothing else."""

    ALLOWED = frozenset({("GET", "/campaigns"), ("POST", "/leads/list")})

    def __init__(self, api_key: str, session=None, timeout=30):
        if not api_key:
            raise InstantlyRefused(
                "no key for Instantly: INSTANTLY_API_KEY in .env")
        self._session = session or requests.Session()
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout

    def _ask(self, method: str, path: str, **more) -> dict:
        if (method, path) not in self.ALLOWED:
            raise InstantlyRefused(f"the reader only reads; {method} {path} "
                                   f"is not one of its two questions")
        answer = self._session.request(method, f"{BASE}{path}",
                                       headers=self._headers,
                                       timeout=self._timeout, **more)
        if answer.status_code >= 400:
            raise InstantlyRefused(
                f"Instantly answered {answer.status_code} to {path}")
        found = answer.json()
        if not isinstance(found, dict) or not isinstance(
                found.get("items"), list):
            raise InstantlyRefused(f"Instantly's answer to {path} is not a "
                                   f"list of items")
        return found

    def _pages(self, ask) -> list[dict]:
        items, cursors = [], set()
        cursor = None
        for _ in range(MAX_PAGES):
            page = ask(cursor)
            items.extend(item for item in page["items"]
                         if isinstance(item, dict))
            cursor = page.get("next_starting_after")
            if cursor in (None, "") or cursor in cursors:
                return items
            cursors.add(cursor)
        raise InstantlyRefused(f"more than {MAX_PAGES} pages: stopped")

    def campaigns(self) -> list[dict]:
        def ask(cursor):
            params = {"limit": PAGE}
            if cursor:
                params["starting_after"] = cursor
            return self._ask("GET", "/campaigns", params=params)
        return self._pages(ask)

    def leads(self, campaign_id: str) -> list[dict]:
        def ask(cursor):
            body = {"campaign": campaign_id, "limit": PAGE}
            if cursor:
                body["starting_after"] = cursor
            return self._ask("POST", "/leads/list", json=body)
        return self._pages(ask)


def _moment(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def events_of(lead: dict) -> list[tuple[str, datetime]]:
    """What happened to one contact, as Instantly says it."""
    contacted = _moment(lead.get("timestamp_last_contact"))
    updated = _moment(lead.get("timestamp_updated"))
    status = lead.get("status")
    events = []
    if contacted:
        events.append(("sent", contacted))
    if status == BOUNCED and (contacted or updated):
        events.append(("bounced", contacted or updated))
    if (lead.get("email_reply_count") or 0) > 0:
        replied = _moment(lead.get("timestamp_last_reply")) or updated
        if replied:
            events.append(("replied", replied))
    if status == UNSUBSCRIBED and (contacted or updated):
        events.append(("unsubscribed", contacted or updated))
    return events


_EVENT = """
INSERT INTO send_event (address, email_id, firma_uid, campaign_id,
                        campaign_name, event, occurred_at, source, raw)
VALUES (:address, :email, :uid, :campaign, :name, :event, :at, 'instantly',
        CAST(:raw AS jsonb))
ON CONFLICT ON CONSTRAINT uq_send_event_once DO NOTHING RETURNING id
"""

_BOUNCED = """
UPDATE email SET status = 'bounced', checked_by = 'instantly',
       last_check = :at, updated_at = now()
WHERE id = :id AND status <> 'bounced'
"""

_CHECK = """
INSERT INTO email_check (email_id, mail_domain, provider, checker, outcome,
                         checked_at, run_key, raw)
VALUES (:email, :domain,
        (SELECT provider FROM domain_mail WHERE domain = :domain),
        'instantly', 'bounced', :at, :run, CAST(:raw AS jsonb))
"""


_STATUS_LAST = """
SELECT status FROM campaign_status WHERE campaign_id = :campaign
ORDER BY seen_at DESC, id DESC LIMIT 1
"""

_STATUS = """
INSERT INTO campaign_status (campaign_id, name, status, source)
VALUES (:campaign, :name, :status, :source)
"""


def note_status(connection, campaign: dict, source="history") -> bool:
    """The campaign's status, written down when it is not the one last seen
    (phase 8, V10): when a campaign was started or stopped can be told
    afterwards. True when it was written."""
    status = campaign.get("status")
    if not isinstance(status, (int, float)) or isinstance(status, bool):
        return False
    campaign_id = str(campaign.get("id") or "")
    if not campaign_id:
        return False
    if connection.scalar(text(_STATUS_LAST),
                         {"campaign": campaign_id}) == int(status):
        return False
    connection.execute(text(_STATUS), {
        "campaign": campaign_id, "name": campaign.get("name"),
        "status": int(status), "source": source})
    return True


def store(connection, campaign: dict, leads, run_key=None) -> Counter:
    """The events of one campaign's contacts, and its status; returns the
    numbers."""
    numbers = Counter(contacts=len(leads))
    if note_status(connection, campaign):
        numbers["campaign_status_changed"] += 1
    for lead in leads:
        address = clean.address(lead.get("email") or "")
        if address is None:
            numbers["without_address"] += 1
            continue
        row = connection.execute(text(
            "SELECT id, firma_uid FROM email WHERE address = :address"),
            {"address": address}).first()
        numbers["known_address" if row else "address_not_in_lead_engine"] += 1
        kept = {name: lead.get(name) for name in KEPT if name in lead}
        for event, at in events_of(lead):
            added = connection.scalar(text(_EVENT), {
                "address": address, "email": row.id if row else None,
                "uid": row.firma_uid if row else None,
                "campaign": str(campaign["id"]),
                "name": campaign.get("name"), "event": event, "at": at,
                "raw": json.dumps(kept, default=str)})
            numbers[f"{event}_new" if added else f"{event}_known"] += 1
            if event != "bounced" or row is None:
                continue
            if connection.execute(text(_BOUNCED), {"id": row.id,
                                                   "at": at}).rowcount:
                numbers["addresses_made_bounced"] += 1
                connection.execute(text(_CHECK), {
                    "email": row.id, "domain": address.rpartition("@")[2],
                    "at": at, "run": run_key,
                    "raw": json.dumps({"campaign": str(campaign["id"]),
                                       **kept}, default=str)})
    return numbers


def read(reader: Reader, campaign_ids=None) -> list[tuple[dict, list]]:
    """[(campaign, its contacts)] - of the campaigns named, or of all."""
    campaigns = reader.campaigns()
    if campaign_ids is not None:
        wanted = {str(c) for c in campaign_ids}
        missing = wanted - {str(c.get("id")) for c in campaigns}
        if missing:
            raise InstantlyRefused(f"no such campaign at Instantly: "
                                   f"{', '.join(sorted(missing))}")
        campaigns = [c for c in campaigns if str(c.get("id")) in wanted]
    return [(campaign, reader.leads(str(campaign["id"])))
            for campaign in campaigns]


def note_statuses(connection, reader: Reader) -> Counter:
    """The hourly look of the schedule (phase 9, V10): only the list of the
    campaigns, and the status of each written down when it changed, so a
    campaign that sends without Dafina's word shows within the hour. The
    contacts are not read, and nothing is changed at Instantly."""
    campaigns = reader.campaigns()
    numbers = Counter(campaigns=len(campaigns))
    for campaign in campaigns:
        if note_status(connection, campaign, source="status"):
            numbers["status_changed"] += 1
    return numbers


_NOTE = """
INSERT INTO discovery_run (source, status, params, counts, completed_at)
VALUES (:source, 'done', CAST(:params AS jsonb), CAST(:counts AS jsonb),
        now())
"""


def note_read(connection, key, counts) -> None:
    """A read of the history, written down as a run that is done: when
    Instantly was last read is what the lists of phase 7 show (V7.6). Only
    a read that was stored counts; a dry run is no read."""
    connection.execute(text(_NOTE), {
        "source": SOURCE, "params": json.dumps({"key": key}),
        "counts": json.dumps({name: value for name, value in counts.items()
                              if isinstance(value, (int, float))})})


def last_read(connection):
    """When the history was last read and stored; None: never."""
    return connection.scalar(text(
        "SELECT max(completed_at) FROM discovery_run "
        "WHERE source = :source AND status = 'done'"), {"source": SOURCE})


def guard(connection) -> dict:
    """What a reading must leave as it is: of the addresses everything but
    the status of the bounced ones and its date and checker; the checks of
    others than Instantly; every other table but send_event and the status
    of the campaigns (phase 8)."""
    own = ("email", "email_check", "send_event", "campaign_status")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    columns = ", ".join(c.name for c in Base.metadata.tables["email"].columns
                        if c.name not in ("status", "last_check",
                                          "checked_by", "updated_at"))
    parts["email"] = f"(SELECT {columns} FROM email)"
    parts["email_check"] = ("(SELECT * FROM email_check "
                            "WHERE checker <> 'instantly')")
    return discovery.checksum(connection, parts)
