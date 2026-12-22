"""Phase 8, V3 and V6: an approved list uploaded into a campaign of
Instantly that a person made (22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026. The first upload into the real account needs Dafina's word,
like every step at Instantly.

The writer asks two things and nothing else - it has no way to make,
start, pause, change or delete a campaign (AGENTS.md, 17.08.2026: no
campaign starts without Dafina's word):

    GET  /api/v2/campaigns/{id}   the campaign: its name and its status
    POST /api/v2/leads/add        up to BATCH contacts into it

Both checked on 21.12.2026 against Instantly's public description of its
API (https://api.instantly.ai/openapi/api_v2.json).

An upload, step by step:

1. The approved file is still the one approved (lead_engine/review.py).
2. The campaign is read: only a Draft (0) or a Paused (2) one takes
   contacts. Its status is written down (campaign_status, "push").
3. Every row is decided again, now (lead_engine/push_gate.py), and the
   upload is written down with every row: what goes, what was dropped and
   what is held, each with its reason - before anything goes out.
4. Batch by batch, at most BATCH contacts: the file and the campaign's
   status are checked again first; then the last gate (no firm's mailbox,
   no empty Anrede, nobody on the blocklist - as the old chain's last gate
   in pipeline/senders/instantly.py); then the contacts go, with
   "skip_if_in_workspace" (Instantly leaves out whom it has already) and a
   key of their own: sent twice, Instantly takes them once. What Instantly
   answered is written down after each batch.

Of a contact only five things go (V13): the address, the first and last
name, the firm, and the Anrede as the variable "anrede" - as the old
chain's import with Anrede does. Nothing else of what we know leaves.

When it stops half way - the campaign was started, the file changed,
Instantly refused or did not answer - the upload says so and why. Run again,
it is taken up where it stopped: what went stays, a batch without a clear
answer goes again with the same key, the rest is decided again.
"""
from __future__ import annotations

from collections import Counter
import json
import re
import time

import requests
from sqlalchemy import text

from lead_engine import clean, instantly_history, push_gate, review
from lead_engine.instantly_history import BASE, InstantlyRefused
from pipeline.campaign_eligibility import is_generic_email
from pipeline.sperrliste_pruefung import gesperrte_domains, ist_gesperrt

BATCH = 100
DRAFT, ACTIVE, PAUSED = 0, 1, 2
TAKES_CONTACTS = (DRAFT, PAUSED)
STATUS_WORDS = {0: "Draft", 1: "Active", 2: "Paused", 3: "Completed",
                4: "Running Subsequences", -1: "Accounts Unhealthy",
                -2: "Bounce Protect", -99: "Account Suspended"}
CAMPAIGN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
TRIES = 3
WAITS = (2, 5)
UNCLEAR = push_gate.UNCLEAR
REFUSED = "refused by Instantly"
# What Instantly counts of a batch, kept for the upload.
ANSWER_COUNTS = ("total_sent", "leads_uploaded", "in_blocklist",
                 "duplicated_leads", "skipped_count", "invalid_email_count",
                 "incomplete_count", "duplicate_email_count")
NOT_ADDED_WORDS = {"duplicated_leads": "in the workspace already",
                   "skipped_count": "skipped",
                   "in_blocklist": "on Instantly's blocklist",
                   "invalid_email_count": "invalid address",
                   "incomplete_count": "incomplete",
                   "duplicate_email_count": "twice in the batch"}


class PushRefused(RuntimeError):
    """The upload cannot go on: nothing more goes to Instantly."""


class InstantlyAnswered(InstantlyRefused):
    """Instantly refused a question: nothing of it was taken."""

    def __init__(self, status: int, path: str):
        super().__init__(f"Instantly answered {status} to {path}")
        self.status = status


class InstantlyUnclear(InstantlyRefused):
    """No clear answer: what was sent may have been taken or not."""


def status_word(status) -> str:
    return STATUS_WORDS.get(status, f"status {status}")


class Writer:
    """Reads one campaign and adds contacts to it; nothing else."""

    ALLOWED = frozenset({("GET", "/campaigns/{id}"), ("POST", "/leads/add")})

    def __init__(self, api_key: str, session=None, timeout=60,
                 sleep=time.sleep):
        if not api_key:
            raise InstantlyRefused(
                "no key for Instantly: INSTANTLY_API_KEY in .env")
        self._session = session or requests.Session()
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout
        self._sleep = sleep

    def _ask(self, method: str, question: str, path: str, **more) -> dict:
        if (method, question) not in self.ALLOWED:
            raise InstantlyRefused(
                f"the writer only reads a campaign and adds contacts; "
                f"{method} {question} is not one of its two questions")
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            try:
                answer = self._session.request(
                    method, f"{BASE}{path}", headers=self._headers,
                    timeout=self._timeout, **more)
            except requests.RequestException as error:
                if last:
                    raise InstantlyUnclear(
                        f"Instantly did not answer {question} "
                        f"({type(error).__name__})") from error
            else:
                code = answer.status_code
                if code < 400:
                    try:
                        found = answer.json()
                    except ValueError as error:
                        raise InstantlyUnclear(
                            f"Instantly's answer to {question} is not "
                            f"JSON") from error
                    if not isinstance(found, dict):
                        raise InstantlyUnclear(
                            f"Instantly's answer to {question} is not an "
                            f"object")
                    return found
                if code != 429 and code < 500:
                    raise InstantlyAnswered(code, question)
                if last:
                    if code == 429:
                        raise InstantlyAnswered(code, question)
                    raise InstantlyUnclear(
                        f"Instantly answered {code} to {question}")
            self._sleep(WAITS[min(attempt, len(WAITS) - 1)])
        raise AssertionError("not reached")

    def campaign(self, campaign_id: str) -> dict:
        if not CAMPAIGN_ID.match(str(campaign_id or "")):
            raise PushRefused(f"not a campaign id: {campaign_id!r}")
        found = self._ask("GET", "/campaigns/{id}",
                          f"/campaigns/{campaign_id}")
        if str(found.get("id")) != str(campaign_id) or not isinstance(
                found.get("status"), int):
            raise InstantlyUnclear("Instantly's answer is not the campaign "
                                   "asked for, with its status")
        return found

    def add(self, campaign_id: str, leads: list, key: str) -> dict:
        if not CAMPAIGN_ID.match(str(campaign_id or "")):
            raise PushRefused(f"not a campaign id: {campaign_id!r}")
        if not 0 < len(leads) <= BATCH:
            raise PushRefused(f"a batch is 1 to {BATCH} contacts, not "
                              f"{len(leads)}")
        found = self._ask("POST", "/leads/add", "/leads/add",
                          json=body(campaign_id, leads, key))
        if not isinstance(found.get("created_leads"), list):
            raise InstantlyUnclear("Instantly's answer does not say which "
                                   "contacts it took")
        return found


def body(campaign_id, leads, key) -> dict:
    """What goes to Instantly with one batch (V6)."""
    return {"campaign_id": str(campaign_id), "leads": leads,
            "skip_if_in_workspace": True, "skip_if_in_campaign": True,
            "verify_leads_on_import": False, "idempotency_key": key}


def key_of(push_id, batch) -> str:
    return f"lead-engine-{push_id}-{batch}"


def lead_of(row) -> dict:
    """The five things of a contact that go (V13)."""
    return {"email": row.address, "first_name": row.first_name or "",
            "last_name": row.last_name or "",
            "company_name": row.company or "",
            "custom_variables": {"anrede": row.anrede.strip()}}


def last_gate(rows, context) -> None:
    """The old chain's last gate, here too: one firm's mailbox, one empty
    Anrede or one blocked address stops the batch before it goes."""
    generic = [row.address for row in rows if is_generic_email(row.address)]
    empty = [row.address for row in rows if not (row.anrede or "").strip()]
    domains = gesperrte_domains(context.blocklist)
    addresses = {str(entry.get("email") or "").strip().lower()
                 for entry in context.blocklist if entry.get("email")}
    blocked = [row.address for row in rows
               if row.address in addresses
               or ist_gesperrt(row.address.rpartition("@")[2], domains)]
    for found, what in ((generic, "firm's mailbox(es)"),
                        (empty, "contact(s) without an Anrede"),
                        (blocked, "blocked address(es)")):
        if found:
            raise PushRefused(f"{len(found)} {what} in a batch: stopped "
                              f"before it went ({', '.join(found[:5])})")


# ------------------------------------------------------------- the base

_UNFINISHED = """
SELECT id FROM instantly_push
WHERE review_id = :review AND campaign_id = :campaign
  AND status IN ('running', 'stopped', 'failed')
ORDER BY id DESC LIMIT 1
"""

_PUSH = """
INSERT INTO instantly_push (review_id, campaign_id, campaign_name,
                            campaign_status, pushed_by)
VALUES (:review, :campaign, :name, :status, :by) RETURNING id
"""

_ROW = """
INSERT INTO instantly_push_row (push_id, review_row_id, firma_uid, person_id,
                                email_id, address, engine, outcome, reason,
                                batch)
VALUES (:push, :review_row, :uid, :person, :email, :address, :engine,
        :outcome, :reason, :batch)
"""

_REGATED = """
UPDATE instantly_push_row
SET outcome = :outcome, reason = :reason, batch = :batch, engine = :engine
WHERE push_id = :push AND review_row_id = :review_row
  AND (outcome IN ('pending', 'held')
       OR (outcome = 'failed' AND reason LIKE :refused))
"""

_NEXT_BATCH = """
SELECT coalesce(max(batch), 0) + 1 FROM instantly_push_row
WHERE push_id = :push
"""

_BATCHES = """
SELECT DISTINCT batch FROM instantly_push_row
WHERE push_id = :push AND batch IS NOT NULL
  AND (outcome = 'pending' OR (outcome = 'failed' AND reason = :unclear))
ORDER BY batch
"""

_BATCH_ROWS = """
SELECT r.id, r.address, rr.anrede, p.first_name, p.last_name,
       coalesce(c.legal_name, c.trading_name, c.domain) AS company
FROM instantly_push_row r
JOIN export_review_row rr ON rr.id = r.review_row_id
LEFT JOIN person p ON p.id = r.person_id
LEFT JOIN company c ON c.firma_uid = r.firma_uid
WHERE r.push_id = :push AND r.batch = :batch
  AND (r.outcome = 'pending' OR (r.outcome = 'failed' AND r.reason = :unclear))
ORDER BY r.id
"""

_OUTCOME = """
UPDATE instantly_push_row SET outcome = :outcome, reason = :reason,
       lead_id = :lead WHERE id = :id
"""

_FINISHED = """
UPDATE instantly_push SET status = :status, error = :error,
       completed_at = CASE WHEN :status = 'done' THEN now() END,
       counts = CAST(:counts AS jsonb)
WHERE id = :push
"""


def _rows_count(connection, push_id) -> dict:
    return dict(connection.execute(text(
        "SELECT outcome, count(*) FROM instantly_push_row WHERE push_id = "
        ":push GROUP BY outcome"), {"push": push_id}).all())


def _counts(connection, push_id, answered=None) -> dict:
    kept = connection.scalar(text(
        "SELECT counts FROM instantly_push WHERE id = :push"),
        {"push": push_id}) or {}
    instantly = Counter(kept.get("instantly") or {})
    for name, value in (answered or {}).items():
        instantly[name] += value
    return {"rows": _rows_count(connection, push_id),
            "instantly": dict(instantly),
            "batches": kept.get("batches", 0) + (1 if answered else 0)}


def _finish(connection, push_id, status, error=None, answered=None):
    connection.execute(text(_FINISHED), {
        "push": push_id, "status": status, "error": error,
        "counts": json.dumps(_counts(connection, push_id, answered))})


def _write_decisions(connection, push_id, decisions, new) -> None:
    start = connection.scalar(text(_NEXT_BATCH), {"push": push_id})
    going = 0
    for decision in decisions:
        row = decision.candidate
        batch = None
        if decision.outcome == "go":
            batch = start + going // BATCH
            going += 1
        values = {"push": push_id, "review_row": row.review_row_id,
                  "engine": row.engine, "batch": batch,
                  "outcome": "pending" if decision.outcome == "go"
                  else decision.outcome,
                  "reason": decision.reason or None}
        if new:
            connection.execute(text(_ROW), {
                **values, "uid": row.firma_uid, "person": row.person_id,
                "email": row.email_id, "address": row.address})
        else:
            connection.execute(text(_REGATED),
                               {**values, "refused": f"{REFUSED}%"})


def _not_added(answer) -> str:
    said = [f"{NOT_ADDED_WORDS[name]}: {answer[name]}"
            for name in NOT_ADDED_WORDS
            if isinstance(answer.get(name), int) and answer[name] > 0]
    return ("Instantly did not add it" +
            (f" (in this batch {', '.join(said)})" if said else ""))


def _store_answer(connection, rows, answer) -> Counter:
    created = [item for item in answer.get("created_leads") or []
               if isinstance(item, dict)]
    by_index = {item["index"]: item for item in created
                if isinstance(item.get("index"), int)}
    by_address = {clean.address(item.get("email")): item
                  for item in created if item.get("email")}
    told = Counter()
    for position, row in enumerate(rows):
        item = by_index.get(position)
        if item is None or clean.address(item.get("email")) != row.address:
            item = by_address.get(row.address)
        if item is not None:
            connection.execute(text(_OUTCOME), {
                "id": row.id, "outcome": "uploaded", "reason": None,
                "lead": str(item.get("id")) if item.get("id") else None})
            told["uploaded"] += 1
        else:
            connection.execute(text(_OUTCOME), {
                "id": row.id, "outcome": "not_added",
                "reason": _not_added(answer), "lead": None})
            told["not_added"] += 1
    return told


# ------------------------------------------------------------ the upload

def plan(engine, writer, review_id, campaign_id, daten_dir, context,
         now=None) -> dict:
    """What an upload would do now, written nowhere (V1: --dry-run)."""
    with engine.begin() as connection:
        approved = review.unchanged(connection, review_id, daten_dir)
    campaign = writer.campaign(campaign_id)
    with engine.connect() as connection:
        unfinished = connection.scalar(text(_UNFINISHED), {
            "review": review_id, "campaign": str(campaign_id)})
        decided = push_gate.decide(connection, approved, context, now=now,
                                   this_push=unfinished)
        connection.rollback()
    return {"review": review_id, "campaign": _shown(campaign),
            "takes_contacts": campaign["status"] in TAKES_CONTACTS,
            "taken_up_again": unfinished, "dry_run": True,
            "counts": decided["counts"], "engine": decided["engine"],
            "decisions": decided["decisions"]}


def _shown(campaign) -> dict:
    return {"id": str(campaign.get("id")), "name": campaign.get("name"),
            "status": campaign.get("status"),
            "status_word": status_word(campaign.get("status"))}


def push(engine, writer, review_id, campaign_id, by, daten_dir, context,
         now=None) -> dict:
    """Uploads an approved list into a campaign that takes contacts; an
    unfinished upload of the same list into the same campaign is taken up
    again. Returns what happened; a refusal before the first batch writes
    nothing but the campaign's status."""
    if not str(by or "").strip():
        raise PushRefused("an upload needs the name of who asks for it "
                          "(--by)")
    with engine.begin() as connection:
        approved = review.unchanged(connection, review_id, daten_dir)
    campaign = writer.campaign(campaign_id)
    with engine.begin() as connection:
        instantly_history.note_status(connection, campaign, source="push")
    if campaign["status"] not in TAKES_CONTACTS:
        raise PushRefused(
            f"the campaign {campaign.get('name') or campaign_id} is "
            f"{status_word(campaign['status'])}: contacts go only into a "
            f"Draft or a Paused campaign")
    with engine.begin() as connection:
        unfinished = connection.scalar(text(_UNFINISHED), {
            "review": review_id, "campaign": str(campaign_id)})
        decided = push_gate.decide(connection, approved, context, now=now,
                                   this_push=unfinished)
        if unfinished:
            push_id = unfinished
            connection.execute(text(
                "UPDATE instantly_push SET status = 'running', error = NULL "
                "WHERE id = :push"), {"push": push_id})
        else:
            push_id = connection.scalar(text(_PUSH), {
                "review": review_id, "campaign": str(campaign_id),
                "name": campaign.get("name"), "status": campaign["status"],
                "by": str(by).strip()})
        _write_decisions(connection, push_id, decided["decisions"],
                         new=not unfinished)
        _finish(connection, push_id, "running")
    report = {"push": push_id, "review": review_id,
              "campaign": _shown(campaign), "taken_up_again": unfinished,
              "engine": decided["engine"], "gate": decided["counts"]}
    with engine.connect() as connection:
        batches = list(connection.scalars(text(_BATCHES), {
            "push": push_id, "unclear": UNCLEAR}))
    for batch in batches:
        stopped = _one_batch(engine, writer, push_id, batch, review_id,
                             campaign_id, daten_dir, context)
        if stopped:
            status, error = stopped
            with engine.begin() as connection:
                _finish(connection, push_id, status, error)
                report["counts"] = _counts(connection, push_id)
            return {**report, "status": status, "error": error}
    with engine.begin() as connection:
        _finish(connection, push_id, "done")
        report["counts"] = _counts(connection, push_id)
    return {**report, "status": "done", "error": None}


def _one_batch(engine, writer, push_id, batch, review_id, campaign_id,
               daten_dir, context):
    """One batch; None when it went, else (status, why) of the upload."""
    try:
        with engine.begin() as connection:
            review.unchanged(connection, review_id, daten_dir)
    except review.ReviewRefused as error:
        return "stopped", str(error)
    try:
        campaign = writer.campaign(campaign_id)
    except InstantlyRefused as error:
        return "failed", f"the campaign cannot be read: {error}"
    with engine.begin() as connection:
        instantly_history.note_status(connection, campaign, source="push")
    if campaign["status"] not in TAKES_CONTACTS:
        return "stopped", (f"the campaign is "
                           f"{status_word(campaign['status'])} now: no more "
                           f"contacts go into it")
    with engine.begin() as connection:
        rows = list(connection.execute(text(_BATCH_ROWS), {
            "push": push_id, "batch": batch, "unclear": UNCLEAR}))
    if not rows:
        return None
    try:
        last_gate(rows, context)
    except PushRefused as error:
        return "stopped", str(error)
    # Written down before it goes: when nothing comes back, or the program
    # stops on the way, these rows are known to have gone perhaps.
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE instantly_push_row SET outcome = 'failed', reason = "
            ":unclear WHERE id = ANY(CAST(:ids AS bigint[]))"),
            {"unclear": UNCLEAR, "ids": [row.id for row in rows]})
    try:
        answer = writer.add(campaign_id, [lead_of(row) for row in rows],
                            key_of(push_id, batch))
    except InstantlyAnswered as error:
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE instantly_push_row SET outcome = 'failed', reason = "
                ":why WHERE id = ANY(CAST(:ids AS bigint[]))"),
                {"why": f"{REFUSED}: {error}",
                 "ids": [row.id for row in rows]})
        return "failed", f"batch {batch}: {error}"
    except InstantlyUnclear as error:
        return "failed", (f"batch {batch}: {error} - run the upload again: "
                          f"the batch goes again with the same key")
    numbers = {name: answer[name] for name in ANSWER_COUNTS
               if isinstance(answer.get(name), int)}
    with engine.begin() as connection:
        _store_answer(connection, rows, answer)
        connection.execute(text(
            "UPDATE instantly_push SET counts = CAST(:counts AS jsonb) "
            "WHERE id = :push"), {
                "push": push_id,
                "counts": json.dumps(_counts(connection, push_id, numbers))})
    return None
