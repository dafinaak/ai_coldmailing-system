"""Phase 6, V3: the addresses on the firms' home pages (21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md (step 3), approved by
Dafina on 21.12.2026 (part 6A).

The home pages kept since phase 5 (lead_engine/home_pages.py) are read
again - nobody is visited - with the rules of phase 4 (lead_engine/
impressum_rules.py): the addresses of the whole visible page, also the
hidden and the linked ones, and not those of a line marked private.

- A firm's mailbox (info@, kontakt@ ...) is kept as the firm's: kind
  "generic" - only on one of the firm's own domains (its websites, and
  their subdomains). A home page shows the addresses of others as well: the
  designer of the website, a partner; as the firm's they would make another
  firm's domain its mail domain (V2).
- A personal address goes to a head of the firm only when it is clearly
  theirs: exactly one head's name fits it, by a format other than the
  initials; a format of one name part ("thomas@", "mueller@") only when the
  firm has one head. Else it is not written, only counted: a guess about
  whose it is would give a person somebody else's address.
- An address the database has is left as it is.

Written: origin "published", method "home_page", unchecked - evidence for
the formats (V3) and for the mail domain (V2), and checked before sending
like every address (V6).
"""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import batched
import json

from sqlalchemy import text

from lead_engine import (classify, discovery, email_format, email_learn,
                         impressum_rules, jobs, merge, pages)
from lead_engine.models import Base

SOURCE = KIND = "email_home"
METHOD = "home_page"
STEP = 50

_FIRMS = merge.CHAIN + """
SELECT ch.primary_uid, c.firma_uid, c.domain,
       (SELECT max(p.id) FROM page p WHERE p.domain = c.domain
        AND p.kind = 'home') AS newest
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE c.domain IS NOT NULL
  AND EXISTS (SELECT 1 FROM page p WHERE p.domain = c.domain
              AND p.kind = 'home')
ORDER BY ch.primary_uid, c.firma_uid
"""


def plan(connection, codes=None, scope="all") -> discovery.Job:
    """The firms with a home page kept, in the zone when one is asked; a
    newer home page makes a new run."""
    rows = connection.execute(text(_FIRMS)).all()
    if codes is not None:
        inside = classify.in_zone(connection, codes)
        rows = [row for row in rows if row.primary_uid in inside]
    uids = sorted({row.primary_uid for row in rows})
    steps = [(f"firms-{number:05d}", {"firms": list(part)})
             for number, part in enumerate(batched(uids, STEP), 1)]
    digest = hashlib.sha1(json.dumps(
        [[row.primary_uid, row.domain, row.newest] for row in rows]
    ).encode()).hexdigest()[:12]
    params = {"scope": scope, "firms_with_home_page": len(uids),
              "home_pages": len({row.domain for row in rows})}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params)


# --------------------------------------------------------------- step

_DOMAINS = merge.CHAIN + """
SELECT c.firma_uid, c.domain FROM chain ch
JOIN company c ON c.firma_uid = ch.firma_uid
WHERE ch.primary_uid = :uid AND c.domain IS NOT NULL
ORDER BY c.firma_uid <> ch.primary_uid, c.firma_uid
"""

_HEADS = merge.CHAIN + """
SELECT p.id, p.firma_uid, p.first_name, p.last_name FROM person p
JOIN chain ch ON ch.firma_uid = p.firma_uid
WHERE ch.primary_uid = :uid AND NOT p.left_flag
ORDER BY p.id
"""

_INSERT = """
INSERT INTO email (address, person_id, firma_uid, kind, origin, method)
VALUES (:address, :person, :uid, :kind, 'published', :method)
ON CONFLICT (address) DO NOTHING RETURNING id
"""


def owner(local: str, heads):
    """The one head an address is clearly the address of, or None."""
    named = []
    for head in heads:
        first = email_learn.clean_name(head.first_name)
        last = email_learn.clean_name(head.last_name)
        if first and last:
            named.append((head, first, last))
    matched = []
    for head, first, last in named:
        found = email_format.detect(first, last, local)
        if found and found[0] != "fl":
            matched.append((head, found[0]))
    if len(matched) != 1:
        return None
    head, pattern = matched[0]
    if pattern in ("first", "last") and len(named) > 1:
        return None
    return head


def own_domain(host: str, websites) -> bool:
    return any(host == site or host.endswith("." + site)
               for site in websites)


def firm_step(connection, uid) -> Counter:
    numbers = Counter(firms=1)
    heads = connection.execute(text(_HEADS), {"uid": uid}).all()
    rows = connection.execute(text(_DOMAINS), {"uid": uid}).all()
    websites = [row.domain for row in rows]
    seen = set()
    for row in rows:
        if row.domain in seen:
            continue
        seen.add(row.domain)
        found = pages.newest_home(connection, row.domain)
        if found is None:
            continue
        _, page = found
        numbers["home_pages"] += 1
        try:
            found_addresses = impressum_rules.page_addresses(page.html)
        except Exception:  # noqa: BLE001 - one odd page must not stop all
            numbers["pages_unreadable"] += 1
            continue
        for found_address in found_addresses:
            numbers["emails_on_pages"] += 1
            local, _, host = found_address.partition("@")
            person = None
            if impressum_rules.is_generic(local):
                kind = "generic"
                if not own_domain(host, websites):
                    numbers["emails_generic_of_another_domain"] += 1
                    continue
            else:
                kind = "personal"
                person = owner(local, heads)
                if person is None:
                    numbers["emails_unassigned"] += 1
                    continue
            added = connection.scalar(text(_INSERT), {
                "address": found_address,
                "person": person.id if person else None,
                "uid": person.firma_uid if person else row.firma_uid,
                "kind": kind, "method": METHOD})
            numbers[f"emails_added_{kind}" if added is not None
                    else "emails_known"] += 1
    return numbers


@jobs.handler(KIND)
def home_step(session, item) -> dict:
    connection = session.connection()
    numbers = Counter()
    for uid in item.payload["firms"]:
        numbers.update(firm_step(connection, uid))
    return dict(numbers)


# ------------------------------------------------------------- the guard

_state = {"since": None}


def reset() -> None:
    _state["since"] = None


def guard(connection) -> dict:
    """What a run must leave as it is: every address but the ones it adds
    (published, from a home page, after it began); every other table but its
    steps and its own runs."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    since = _state["since"].isoformat()
    own = ("email", "job_item", "discovery_run")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    parts["email"] = (f"(SELECT * FROM email WHERE NOT (origin = "
                      f"'published' AND method = '{METHOD}' AND created_at "
                      f">= '{since}'))")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)
