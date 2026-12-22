"""Phase 8, V5 and V7: the checks right before an upload to Instantly
(22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026.

Days pass between a list and its upload: an address may have bounced, a
person may have unsubscribed, been written to, or been put on another list,
and a check may have grown older than 90 days. So every row of an approved
list (lead_engine/review.py) is decided again, now:

- dropped - it is not uploaded, with its reason:
  - the person left the firm; the address is no longer "valid", or its
    check is older than 90 days; it is a firm's mailbox (info@ ...), by the
    old chain's rule (pipeline/campaign_eligibility.py);
  - the exclusions of phase 7 (lead_engine/exclusions.py), read fresh: the
    live blocklist with suppression_list, bounced, unsubscribed, written to
    before (Instantly, the old campaigns), Prozess before Beratung, on
    another list - the list being uploaded does not count;
  - uploaded before, into any campaign;
- held - it waits for a later upload: the limits of our engine's addresses
  (V7), below;
- go - it is uploaded.

The limits of V7, which Dafina sets (AGENTS.md, 15.12.2026). An address of
our engine is one Dropcontact did not confirm: built by us or found on the
firm's pages, confirmed by Reacher.

1. The first upload with such addresses takes at most ENGINE_FIRST of them.
2. The next waits until they were sent, and ENGINE_WAIT_DAYS after the first
   of them was sent.
3. Then: while in any campaign more than BOUNCE_LIMIT of the sent addresses
   of our engine bounced, no more of them are uploaded, until Dafina
   decides. The campaign is not stopped here: that is her word.

Addresses confirmed by Dropcontact have no such limit, as today.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional

from sqlalchemy import text

from lead_engine import exclusions
from lead_engine.search import FRESH_DAYS
from pipeline.campaign_eligibility import is_generic_email

# Dafina's limits for the addresses of our engine (V7, approved 22.12.2026).
ENGINE_FIRST = 50
ENGINE_WAIT_DAYS = 7
BOUNCE_LIMIT = 0.02
ENGINE_ORIGINS = ("generated", "published")
SHEET_WORDS = {"contacted": "written to before",
               "listed": "on another list",
               "prozess": "kept by a Prozess list"}


@dataclass
class Candidate:
    """One row of an approved list, with what the base says of it now. It
    reads like a row of a search (lead_engine/search.Row) where the
    exclusions need it to."""
    review_row_id: int
    export_row_id: int
    line: int
    anrede: str
    firma_uid: Optional[str]
    person_id: Optional[int]
    email_id: Optional[int]
    address: str
    first_name: str
    last_name: str
    left: bool
    firm: str
    website: Optional[str]
    domain: Optional[str]
    email_address: Optional[str]
    email_status: Optional[str]
    email_origin: Optional[str]
    email_checked_by: Optional[str]
    email_last_check: Optional[datetime]
    hints: list = field(default_factory=list)
    sheet: str = "send"
    reason: str = ""

    @property
    def person(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def engine(self) -> bool:
        return (self.email_origin in ENGINE_ORIGINS
                and self.email_checked_by != "dropcontact")


@dataclass
class Decision:
    candidate: Candidate
    outcome: str          # go, dropped, held
    reason: str = ""


_CANDIDATES = """
SELECT rr.id AS review_row_id, rr.export_row_id, rr.line, rr.anrede,
       rr.address, xr.firma_uid, xr.person_id, xr.email_id,
       p.first_name, p.last_name, coalesce(p.left_flag, false) AS left_flag,
       coalesce(c.legal_name, c.trading_name, c.domain, c.firma_uid) AS firm,
       c.website, c.domain,
       e.address AS email_address, e.status AS email_status,
       e.origin AS email_origin, e.checked_by AS email_checked_by,
       e.last_check AS email_last_check
FROM export_review_row rr
JOIN export_row xr ON xr.id = rr.export_row_id
LEFT JOIN person p ON p.id = xr.person_id
LEFT JOIN company c ON c.firma_uid = xr.firma_uid
LEFT JOIN email e ON e.id = xr.email_id
WHERE rr.review_id = :review
ORDER BY rr.line, rr.id
"""


def candidates(connection, review_id) -> list[Candidate]:
    return [Candidate(
        review_row_id=row.review_row_id, export_row_id=row.export_row_id,
        line=row.line, anrede=row.anrede, firma_uid=row.firma_uid,
        person_id=row.person_id, email_id=row.email_id, address=row.address,
        first_name=row.first_name or "", last_name=row.last_name or "",
        left=bool(row.left_flag), firm=row.firm or "", website=row.website,
        domain=row.domain, email_address=row.email_address,
        email_status=row.email_status, email_origin=row.email_origin,
        email_checked_by=row.email_checked_by,
        email_last_check=row.email_last_check)
        for row in connection.execute(text(_CANDIDATES),
                                      {"review": review_id})]


def _day(moment) -> str:
    return f"{moment:%d.%m.%Y}" if moment else ""


def address_now(candidate: Candidate, now) -> Optional[str]:
    """Why the address itself cannot go now, or None."""
    if candidate.person_id is None:
        return "the person is no longer in the Lead Engine"
    if candidate.left:
        return "the person has left the firm"
    if candidate.email_address != candidate.address:
        return "the address is no longer in the Lead Engine"
    if candidate.email_status != "valid":
        return f"the address is \"{candidate.email_status}\" now"
    checked = candidate.email_last_check
    if checked is None or checked < now - timedelta(days=FRESH_DAYS):
        return (f"its check is older than {FRESH_DAYS} days "
                f"({_day(checked) or 'never'}): check it again first")
    if is_generic_email(candidate.address):
        return "a firm's mailbox, not a person's"
    return None


_UPLOADED = """
SELECT r.person_id, r.address, p.id AS push, p.campaign_id,
       p.campaign_name, p.started_at
FROM instantly_push_row r JOIN instantly_push p ON p.id = r.push_id
WHERE r.outcome = 'uploaded'
  AND (r.person_id = ANY(CAST(:persons AS bigint[]))
       OR r.address = ANY(CAST(:addresses AS text[])))
ORDER BY p.started_at, p.id
"""


def uploaded_before(connection, rows) -> dict:
    """review row id: the earlier upload of the same person or address."""
    persons = sorted({row.person_id for row in rows
                      if row.person_id is not None})
    addresses = sorted({row.address for row in rows})
    by_person, by_address = {}, {}
    for found in connection.execute(text(_UPLOADED), {
            "persons": persons, "addresses": addresses}):
        if found.person_id is not None:
            by_person.setdefault(found.person_id, found)
        by_address.setdefault(found.address, found)
    earlier = {}
    for row in rows:
        found = by_person.get(row.person_id) or by_address.get(row.address)
        if found:
            earlier[row.review_row_id] = found
    return earlier


_ENGINE_UPLOADED = """
SELECT r.address, p.campaign_id, p.campaign_name
FROM instantly_push_row r JOIN instantly_push p ON p.id = r.push_id
WHERE r.engine AND r.outcome = 'uploaded'
  AND (CAST(:push AS bigint) IS NULL OR r.push_id <> :push)
"""

# The addresses of our engine an upload has sent already, or may have: an
# upload taken up again counts them against its own share.
_ENGINE_OF_PUSH = """
SELECT count(*) FROM instantly_push_row
WHERE push_id = :push AND engine
  AND (outcome = 'uploaded' OR (outcome = 'failed' AND reason = :unclear))
"""
UNCLEAR = ("sent to Instantly without a clear answer: sent again with the "
           "same key when the upload is taken up again")

_SETTLED = """
SELECT review_row_id FROM instantly_push_row
WHERE push_id = :push
  AND (outcome IN ('uploaded', 'not_added', 'dropped')
       OR (outcome = 'failed' AND reason = :unclear))
"""

_ENGINE_EVENTS = """
SELECT address, campaign_id, event, min(occurred_at) AS first
FROM send_event
WHERE address = ANY(CAST(:addresses AS text[]))
  AND event IN ('sent', 'bounced')
GROUP BY address, campaign_id, event
"""


def engine_state(connection, now=None, this_push=None) -> dict:
    """The addresses of our engine uploaded so far, what was sent and what
    bounced, campaign by campaign - and what that allows now (V7):
    {"uploaded", "sent", "first_sent", "campaigns", "cap", "hold"}.
    cap: how many more may go in this upload (None: no limit); hold: why
    none may go. this_push: an upload taken up again - its own rows are
    its share, not an upload before it."""
    now = now or datetime.now(timezone.utc)
    uploaded = list(connection.execute(text(_ENGINE_UPLOADED),
                                       {"push": this_push}))
    names = {row.campaign_id: row.campaign_name for row in uploaded}
    pairs = {(row.address, row.campaign_id) for row in uploaded}
    seen = defaultdict(dict)
    for row in connection.execute(text(_ENGINE_EVENTS), {
            "addresses": sorted({address for address, _ in pairs})}):
        if (row.address, row.campaign_id) in pairs:
            seen[(row.address, row.campaign_id)][row.event] = row.first
    campaigns = defaultdict(Counter)
    for (address, campaign), events in seen.items():
        if "sent" in events:
            campaigns[campaign]["sent"] += 1
            if "bounced" in events:
                campaigns[campaign]["bounced"] += 1
    sent = [events["sent"] for events in seen.values() if "sent" in events]
    first_sent = min(sent) if sent else None
    shown = [{"campaign_id": campaign, "name": names.get(campaign),
              "sent": numbers["sent"], "bounced": numbers["bounced"],
              "rate": numbers["bounced"] / numbers["sent"]}
             for campaign, numbers in sorted(campaigns.items())]
    state = {"uploaded": len(pairs), "sent": len(sent),
             "first_sent": first_sent, "campaigns": shown,
             "cap": None, "hold": None}
    if not pairs:
        taken = connection.scalar(text(_ENGINE_OF_PUSH), {
            "push": this_push, "unclear": UNCLEAR}) if this_push else 0
        state["cap"] = max(ENGINE_FIRST - taken, 0)
        return state
    if not sent:
        state["hold"] = ("the addresses of our engine uploaded before were "
                         "not sent yet: their bounces are not known")
        return state
    until = first_sent + timedelta(days=ENGINE_WAIT_DAYS)
    if now < until:
        state["hold"] = (f"{ENGINE_WAIT_DAYS} days after the first send of "
                         f"addresses of our engine are waited for (until "
                         f"{_day(until)})")
        return state
    over = [entry for entry in shown if entry["rate"] > BOUNCE_LIMIT]
    if over:
        worst = max(over, key=lambda entry: entry["rate"])
        state["hold"] = (
            f"bounces of addresses of our engine above "
            f"{BOUNCE_LIMIT:.0%}: {worst['bounced']} of {worst['sent']} in "
            f"campaign {worst['name'] or worst['campaign_id']} - Dafina "
            f"decides how to go on")
    return state


def decide(connection, review: dict, context, now=None,
           this_push=None) -> dict:
    """Every row of an approved list decided now:
    {"decisions": [Decision], "engine": engine_state, "counts"}.
    this_push: the upload taken up again, if it is one."""
    now = now or datetime.now(timezone.utc)
    rows = candidates(connection, review["id"])
    if this_push:
        # Of an upload taken up again, what went, what Instantly left out,
        # what was dropped and what perhaps went stays as it is.
        settled = set(connection.scalars(text(_SETTLED), {
            "push": this_push, "unclear": UNCLEAR}))
        rows = [row for row in rows if row.review_row_id not in settled]
    decisions = {}
    rest = []
    for row in rows:
        why = address_now(row, now)
        if why:
            decisions[row.review_row_id] = Decision(row, "dropped", why)
        else:
            rest.append(row)
    earlier = uploaded_before(connection, rest)
    checked = []
    for row in rest:
        found = earlier.get(row.review_row_id)
        if found:
            decisions[row.review_row_id] = Decision(
                row, "dropped",
                f"uploaded before: upload {found.push} into "
                f"{found.campaign_name or found.campaign_id} "
                f"({_day(found.started_at)})")
        else:
            checked.append(row)
    result = SimpleNamespace(rows=list(checked), counts=Counter(),
                             dropped=[], freshness={})
    exclusions.apply(connection, result, context, profile=review["profile"],
                     search_id=review.get("search_id"),
                     own_export=review["export_id"])
    for row in result.dropped:
        decisions[row.review_row_id] = Decision(row, "dropped", row.reason)
    going = []
    for row in result.rows:
        if row.sheet != "send":
            decisions[row.review_row_id] = Decision(
                row, "dropped",
                f"{SHEET_WORDS.get(row.sheet, row.sheet)}: {row.reason}")
        else:
            going.append(row)
    state = engine_state(connection, now, this_push)
    allowed = state["cap"]
    for row in going:
        if row.engine and state["hold"]:
            decisions[row.review_row_id] = Decision(row, "held",
                                                    state["hold"])
        elif row.engine and allowed is not None and allowed <= 0:
            decisions[row.review_row_id] = Decision(
                row, "held",
                f"the first upload with addresses of our engine takes at "
                f"most {ENGINE_FIRST} of them")
        else:
            if row.engine and allowed is not None:
                allowed -= 1
            decisions[row.review_row_id] = Decision(row, "go")
    ordered = [decisions[row.review_row_id] for row in rows]
    counts = Counter(decision.outcome for decision in ordered)
    counts["engine_going"] = sum(1 for decision in ordered
                                 if decision.outcome == "go"
                                 and decision.candidate.engine)
    return {"decisions": ordered, "engine": state, "counts": dict(counts)}
