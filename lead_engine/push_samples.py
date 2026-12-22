"""Phase 8, V12: the check before a start, as in August (22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026.

Five sample mails: the text of the campaign as it stands in Instantly (read,
not changed), filled with what went with five contacts of an upload - their
Anrede, names and firm. So a person sees, before Dafina gives her word, what
those people would get: "Sehr geehrte Frau Muster", not "Guten Tag ,".

A variable the text uses that the upload did not fill is named: Instantly
would leave it empty. When the text approved before is kept as a reference
(the old chain's text guard, pipeline/kampagnen_pruefung.py), every change
of a subject or a text since is named too.

The real test mail to our own mailbox is sent with the existing tool, with
Dafina's word - not from here. Nothing here sends or starts anything.
"""
from __future__ import annotations

import html
import re

from sqlalchemy import text

SAMPLES = 5
_VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_BREAK = re.compile(r"<\s*(br|/p|/div|/li)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")

_ROWS = """
SELECT r.address, rr.anrede, p.first_name, p.last_name,
       coalesce(c.legal_name, c.trading_name, c.domain) AS company
FROM instantly_push_row r
JOIN export_review_row rr ON rr.id = r.review_row_id
LEFT JOIN person p ON p.id = r.person_id
LEFT JOIN company c ON c.firma_uid = r.firma_uid
WHERE r.push_id = :push AND r.outcome = 'uploaded'
ORDER BY r.id
LIMIT :n
"""


def steps_of(campaign: dict) -> list[dict]:
    """[{subject, body}] of each step: its first variant, as the old
    chain's text guard reads it."""
    found = []
    sequences = campaign.get("sequences") or [{}]
    for step in (sequences[0] or {}).get("steps") or []:
        variants = step.get("variants") or [{}]
        found.append({"subject": variants[0].get("subject") or "",
                      "body": variants[0].get("body") or ""})
    return found


def values_of(row) -> dict:
    """What went to Instantly with one contact (V13), by the names a text
    may use for it."""
    first, last = row.first_name or "", row.last_name or ""
    company = row.company or ""
    return {"anrede": row.anrede, "firstname": first, "first_name": first,
            "lastname": last, "last_name": last, "companyname": company,
            "company_name": company, "email": row.address}


def instantlys_own(name: str) -> bool:
    """A variable Instantly fills itself, from the sending mailbox."""
    lowered = name.lower()
    return lowered.startswith("sendingaccount") or lowered == \
        "accountsignature"


def fill(template: str, values: dict) -> tuple[str, set]:
    """The text with its variables filled; and the names left empty."""
    empty = set()

    def one(match):
        name = match.group(1)
        if instantlys_own(name):
            return f"[{name}: Instantly]"
        found = values.get(name.lower())
        if found is None or found == "":
            empty.add(name)
            return ""
        return str(found)
    return _VARIABLE.sub(one, template), empty


def plain(body: str) -> str:
    """An HTML text read as a person reads it."""
    found = _TAG.sub("", _BREAK.sub("\n", body or ""))
    lines = [" ".join(line.split()) for line in html.unescape(found)
             .splitlines()]
    return "\n".join(lines).strip()


def samples(connection, campaign: dict, push_id, n=SAMPLES) -> dict:
    """{"steps", "samples": [{address, anrede, mails: [{step, subject,
    body}]}], "unfilled": [names]}."""
    steps = steps_of(campaign)
    rows = list(connection.execute(text(_ROWS), {"push": push_id, "n": n}))
    unfilled, shown = set(), []
    for row in rows:
        values = values_of(row)
        mails = []
        for number, step in enumerate(steps, 1):
            subject, empty_subject = fill(step["subject"], values)
            body, empty_body = fill(step["body"], values)
            unfilled |= empty_subject | empty_body
            mails.append({"step": number, "subject": subject,
                          "body": plain(body)})
        shown.append({"address": row.address, "anrede": row.anrede,
                      "mails": mails})
    return {"steps": len(steps), "samples": shown,
            "unfilled": sorted(unfilled)}


def differences(reference: dict, campaign: dict) -> list[str]:
    """The old chain's text guard: what changed since the text was
    approved; empty: nothing."""
    from pipeline.kampagnen_pruefung import abweichungen
    return abweichungen(reference, campaign)
