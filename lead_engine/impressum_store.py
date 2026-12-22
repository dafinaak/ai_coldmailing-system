"""Phase 4, step 7: what an Impressum says, into the database (21.12.2026).

Plan: docs/lead-engine-faza4-plan-2026-12-21.md, approved by Dafina on
21.12.2026 with V2, V7 and V8.

Every reading of a page becomes a row of source "impressum" in
source_record (V2): the firm's fields, its heads, its e-mails, what was
left out and why, what is unsure, with the Impressum's postcode - a source
of its own for the zones (AGENTS.md, 15.12.2026). The same page read again
is the same row; it changes only when the reading changes (a new version of
the rules). No company and no firma_uid is made here: that is phase 5. The
row is linked to a company only when an active company has the same domain,
as in phase 3.

For a linked company, its newest page is written into its own tables too:

- persons (the heads): a new one is added; one seen before keeps its row.
  A person phase 4 found before follows the newest page (role, name,
  left_flag). A person of the old chain (found_on "history") is only seen
  again (last_seen): its row is otherwise left as it is.
- left_flag: set only when the newest Impressum of the firm, read with
  certainty and with a head on it, no longer names a person an older
  Impressum named. Nobody is ever deleted; a person of the old chain is
  never flagged only because the page does not name them - many came from
  Dropcontact, not from the page.
- e-mails (V7): an address that clearly belongs to one head is that
  person's ("personal"); info@, kontakt@ ... are the firm's ("generic").
  An address the rules cannot give to anybody stays only in the row of
  source_record. Every address is new and unchecked: the check is phase 6,
  and without it nothing is sent. An address that is there already is
  never changed.
- the firm's fields (V8): the legal ones - name, form, register court and
  number - come from the newest Impressum; the address and the phone only
  fill what is empty, because the Impressum's address is often the seat of
  the firm. The Impressum's own values always stay in its row.

A reading that is not sure writes its row, and into the firm's tables no
person, no person's address and no left_flag: its heads wait in the row for
the AI (step 6, only with Dafina's word) or for a person. Its firm fields and
the firm's generic addresses are still written - except when it saw more
than one firm, a template page or no Impressum at all.

A read run reads with the rules, spaCy and, where it is built, libpostal
(step 5, lead_engine/impressum_nlp.py). Their versions are part of the run's
key: other versions read the pages again, as a new run.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
from itertools import batched
import json
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, impressum_fetch, impressum_nlp
from lead_engine import impressum_rules, jobs, pages
from lead_engine.models import Base, Company, Person

SOURCE = "impressum"
KIND = "impressum_read"
STEP = 200                   # domains per step

_LEGAL = ("legal_name", "legal_form", "register_court", "register_number")
# Readings that may not set a firm's fields: they may be of another firm.
_NOT_FOR_FIELDS = frozenset({impressum_rules.SEVERAL_FIRMS,
                             impressum_rules.NOT_IMPRESSUM,
                             impressum_rules.PLACEHOLDER})
# What a read run may change at a company and at a person of the old chain.
_COMPANY_FIELDS = frozenset(_LEGAL + ("street", "postcode", "city", "phone",
                                      "updated_at"))
_SEEN_AGAIN = frozenset({"last_seen", "updated_at"})


def source_id(page, method="rules") -> str:
    """One row per page and way of reading: its address and the digest of
    its text; the AI's reading (step 6) has a row of its own, so that the
    rules, read again, never overwrite what was paid for."""
    found = f"{page.url}#{pages.digest(page.html)}"
    return found if method == "rules" else f"{found}#{method}"


def raw_of(page_id, page, reading, method, extra=None) -> dict:
    return {"method": method, "page_id": page_id, "page_kind": page.kind,
            "origin": page.origin, "reading": reading.raw(), **(extra or {})}


_RECORD = """
INSERT INTO source_record AS s (source, source_id, firma_uid, domain, url,
                                postcode, crawl, fetched_at, content_digest,
                                raw, discovery_run_id)
SELECT CAST(:source AS text), CAST(:source_id AS text), c.firma_uid,
       CAST(:domain AS text), CAST(:url AS text), CAST(:postcode AS text),
       CAST(:crawl AS text), CAST(:fetched_at AS timestamptz),
       CAST(:digest AS text), CAST(:raw AS jsonb), CAST(:run AS bigint)
FROM (SELECT 1) AS one
LEFT JOIN company c ON c.domain = :domain AND c.merged_into IS NULL
ON CONFLICT (source, source_id) DO UPDATE SET
    firma_uid = COALESCE(s.firma_uid, EXCLUDED.firma_uid),
    postcode = EXCLUDED.postcode, raw = EXCLUDED.raw,
    discovery_run_id = EXCLUDED.discovery_run_id
WHERE (s.firma_uid, s.postcode, s.raw)
      IS DISTINCT FROM (COALESCE(s.firma_uid, EXCLUDED.firma_uid),
                        EXCLUDED.postcode, EXCLUDED.raw)
RETURNING id, (xmax = 0) AS new
"""


def _record(connection, page_id, page, reading, run_id, method, extra):
    """(id, firma_uid, "inserted" | "updated" | "unchanged")."""
    values = {"source": SOURCE, "source_id": source_id(page, method),
              "domain": page.domain, "url": page.url,
              "postcode": reading.postcode.value if reading.postcode else None,
              "crawl": page.crawl, "fetched_at": page.fetched_at,
              "digest": pages.digest(page.html),
              "raw": json.dumps(raw_of(page_id, page, reading, method,
                                       extra), ensure_ascii=False),
              "run": run_id}
    written = connection.execute(text(_RECORD), values).first()
    row = connection.execute(text(
        "SELECT id, firma_uid FROM source_record WHERE source = :source "
        "AND source_id = :source_id"), values).one()
    if written is None:
        return row.id, row.firma_uid, "unchanged"
    return row.id, row.firma_uid, "inserted" if written.new else "updated"


# ------------------------------------------------------------- persons

_PERSON = """
SELECT id, found_on, full_name, first_name, last_name, title, role,
       role_group, source_record_id, last_seen, left_flag
FROM person WHERE firma_uid = :uid AND name_key = :key
FOR UPDATE
"""


def _person(connection, uid, record_id, person, seen, numbers) -> int:
    """The person's id; added, followed or only seen again."""
    row = connection.execute(text(_PERSON),
                             {"uid": uid, "key": person.name_key}).first()
    values = {"uid": uid, "key": person.name_key,
              "full_name": person.full_name,
              "first_name": person.first_name or None,
              "last_name": person.last_name or None, "title": person.title,
              "role": person.role, "group": person.group,
              "record": record_id, "seen": seen}
    if row is None:
        numbers["persons_added"] += 1
        return connection.scalar(text(
            "INSERT INTO person (firma_uid, full_name, name_key, first_name, "
            "last_name, title, role, role_group, found_on, source_record_id, "
            "first_seen, last_seen) VALUES (:uid, :full_name, :key, "
            ":first_name, :last_name, :title, :role, :group, 'impressum', "
            ":record, :seen, :seen) RETURNING id"), values)
    if row.found_on != SOURCE:
        # A person of the old chain: only seen again.
        if seen > row.last_seen:
            connection.execute(text(
                "UPDATE person SET last_seen = :seen, updated_at = now() "
                "WHERE id = :id"), {"seen": seen, "id": row.id})
            numbers["old_persons_seen_again"] += 1
        return row.id
    if seen < row.last_seen:
        numbers["persons_newer_already"] += 1
        return row.id
    now = (person.full_name, values["first_name"], values["last_name"],
           person.title, person.role, person.group, record_id, seen, False)
    before = (row.full_name, row.first_name, row.last_name, row.title,
              row.role, row.role_group, row.source_record_id, row.last_seen,
              row.left_flag)
    if now != before:
        connection.execute(text(
            "UPDATE person SET full_name = :full_name, first_name = "
            ":first_name, last_name = :last_name, title = :title, role = "
            ":role, role_group = :group, source_record_id = :record, "
            "last_seen = :seen, left_flag = false, updated_at = now() "
            "WHERE id = :id"), {**values, "id": row.id})
        numbers["persons_followed"] += 1
    return row.id


def _left(connection, uid, keys, seen, numbers):
    """Flag who an older Impressum named and the newest one does not."""
    flagged = connection.execute(text(
        "UPDATE person SET left_flag = true, updated_at = now() "
        "WHERE firma_uid = :uid AND found_on = :source AND NOT left_flag "
        "AND last_seen < :seen AND name_key <> ALL(CAST(:keys AS text[])) "
        "RETURNING id"), {"uid": uid, "source": SOURCE, "seen": seen,
                          "keys": sorted(keys)}).all()
    numbers["persons_flagged_left"] += len(flagged)


# ------------------------------------------------------------ e-mails

def _mails(connection, uid, record_id, reading, person_ids, numbers):
    for mail in reading.emails:
        if mail.kind == "personal" and mail.person_key not in person_ids:
            numbers["emails_unassigned"] += 1
            continue
        person_id = person_ids.get(mail.person_key)
        added = connection.scalar(text(
            "INSERT INTO email (address, person_id, firma_uid, kind, origin, "
            "method, source_record_id) VALUES (:address, :person, :uid, "
            ":kind, 'published', :method, :record) "
            "ON CONFLICT (address) DO NOTHING RETURNING id"), {
                "address": mail.address, "person": person_id, "uid": uid,
                "kind": mail.kind, "method": SOURCE, "record": record_id})
        if added is None:
            numbers["emails_known"] += 1
        else:
            numbers[f"emails_added_{mail.kind}"] += 1


# ------------------------------------------------------- firm's fields

def _fields(connection, uid, reading, numbers):
    row = connection.execute(text(
        "SELECT legal_name, legal_form, register_court, register_number, "
        "street, postcode, city, phone FROM company WHERE firma_uid = :uid "
        "FOR UPDATE"), {"uid": uid}).one()._asdict()
    read = {"legal_name": reading.legal_name, "legal_form": reading.legal_form,
            "register_court": reading.register_court,
            "register_number": reading.register_number}
    changes = {}
    for name, found in read.items():
        value = getattr(found, "value", found)
        if value and value != row[name]:
            changes[name] = value
    if (reading.postcode and row["street"] is None
            and row["postcode"] is None and row["city"] is None):
        changes["postcode"] = reading.postcode.value
        changes["city"] = reading.city.value if reading.city else None
        changes["street"] = reading.street.value if reading.street else None
    if row["phone"] is None and reading.phones:
        changes["phone"] = reading.phones[0].value
    changes = {name: value for name, value in changes.items()
               if value is not None}
    if not changes:
        return
    setting = ", ".join(f"{name} = :{name}" for name in changes)
    connection.execute(text(f"UPDATE company SET {setting}, updated_at = "
                            f"now() WHERE firma_uid = :uid"),
                       {**changes, "uid": uid})
    for name in changes:
        numbers[f"field_{name}"] += 1


# ------------------------------------------------------------- writing

def write(connection, page_id, page, reading, run_id, method="rules",
          extra=None, persons_sure=None) -> Counter:
    """Write one reading of one page, in the caller's transaction.

    method: rules, or ai (step 6: a row of its own). extra: more to keep in
    the row (the AI's answer). persons_sure: whether the heads may be
    written; by default when the reading is sure. The AI's heads may be,
    also on a page with two firms, whose fields stay unwritten."""
    numbers = Counter(pages_read=1)
    numbers["sure" if reading.sure else "unsure"] += 1
    for reason in reading.unsure:
        numbers[f"unsure: {reason}"] += 1
    numbers["with_head"] += bool(reading.persons)
    numbers["heads"] += len(reading.persons)
    numbers["heads_spacy_agrees"] += sum(person.nlp == "person"
                                         for person in reading.persons)
    numbers["heads_found_by_spacy"] += sum(
        person.how == "language_model_one_person"
        for person in reading.persons)
    numbers["address_by_libpostal"] += reading.address_by == "libpostal"
    record_id, uid, how = _record(connection, page_id, page, reading, run_id,
                                  method, extra)
    numbers[f"records_{how}"] += 1
    if uid is None:
        numbers["not_linked"] += 1
        return numbers
    numbers["linked"] += 1
    seen = page.fetched_at
    person_ids = {}
    if reading.sure if persons_sure is None else persons_sure:
        person_ids = {person.name_key: _person(connection, uid, record_id,
                                               person, seen, numbers)
                      for person in reading.persons}
        if reading.persons:
            _left(connection, uid, person_ids, seen, numbers)
    else:
        numbers["heads_waiting"] += len(reading.persons)
    if not _NOT_FOR_FIELDS & set(reading.unsure):
        _mails(connection, uid, record_id, reading, person_ids, numbers)
        _fields(connection, uid, reading, numbers)
    return numbers


# ---------------------------------------------------------------- runs

_WITH_PAGES = """
SELECT domain, max(id) AS newest FROM page
WHERE domain = ANY(CAST(:domains AS text[]))
  AND kind IN ('impressum', 'kontakt')
GROUP BY domain ORDER BY domain
"""


# The domains whose newest page has a reading with these rules already
# (phase 9, V4): the reading row is named after the page's address and text.
_READ_BEFORE = """
WITH newest AS (
    SELECT DISTINCT ON (domain) domain, url, content_digest
    FROM page
    WHERE domain = ANY(CAST(:domains AS text[]))
      AND kind IN ('impressum', 'kontakt')
    ORDER BY domain, kind = 'impressum' DESC, fetched_at DESC, id DESC
)
SELECT n.domain FROM newest n
JOIN source_record s ON s.source = :source
                    AND s.source_id = n.url || '#' || n.content_digest
WHERE s.raw->'reading'->>'rules_version' = :rules
  AND s.raw->'reading'->>'nlp_version' IS NOT DISTINCT FROM :nlp
"""


def plan(connection, codes=None, scope="all",
         only_new=False) -> discovery.Job:
    """The read run: the newest page of every target domain that has one,
    read with this version of the rules.

    only_new (phase 9, V4: the monthly refresh): only the domains whose
    newest page has no reading with this version of the rules and of the
    NLP yet - a new page, a changed one, or new rules. A run without it
    reads every page again, which changes nothing."""
    domains = [domain for domain, _ in impressum_fetch.targets(connection,
                                                               codes)]
    found = connection.execute(text(_WITH_PAGES),
                               {"domains": domains}).all()
    nlp = impressum_nlp.version()
    read_before = 0
    if only_new:
        done = set(connection.scalars(text(_READ_BEFORE), {
            "domains": [row.domain for row in found], "source": SOURCE,
            "rules": impressum_rules.RULES_VERSION, "nlp": nlp}))
        read_before = len(done)
        found = [row for row in found if row.domain not in done]
    digest = hashlib.sha1(json.dumps(
        [nlp, *[(row.domain, row.newest) for row in found]]).encode()
                          ).hexdigest()[:12]
    steps = [(f"domains-{number:05d}", {"domains": [row.domain
                                                    for row in part]})
             for number, part in enumerate(batched(found, STEP), 1)]
    params = {"scope": scope, "targets": len(domains),
              "with_page": len(found) + read_before,
              "rules_version": impressum_rules.RULES_VERSION,
              "nlp_version": nlp}
    if only_new:
        params.update(only_new=True, read_before=read_before,
                      to_read=len(found))
    new = "new-" if only_new else ""
    key = f"{scope}-{new}{impressum_rules.RULES_VERSION}-{digest}"
    return discovery.Job(SOURCE, key, steps, params)


@jobs.handler(KIND)
def read_step(session, item) -> dict:
    """Read the newest page of each domain of the step with the rules, and
    write what they read."""
    connection = session.connection()
    numbers = Counter()
    for domain in item.payload["domains"]:
        newest = pages.newest(connection, domain)
        if newest is None:
            numbers["no_page"] += 1
            continue
        page_id, page = newest
        reading = impressum_nlp.read(page.html, domain=domain)
        numbers.update(write(connection, page_id, page, reading,
                             item.payload["run_id"]))
    return dict(numbers)


def guard(connection, method="rules", run_source=SOURCE) -> dict:
    """What a read run must leave as it is: every table but its own rows;
    of a company everything but the fields of V8; of a person of the old
    chain everything but last_seen; every e-mail that was there. method
    and run_source: whose rows of source_record and discovery_run are the
    run's own - the rules' or the AI's (step 6, lead_engine/
    impressum_ai.py); each leaves the other's alone."""
    own = ("company", "person", "email", "source_record", "discovery_run",
           "job_item")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    company = [c.name for c in Company.__table__.columns
               if c.name not in _COMPANY_FIELDS]
    parts["company"] = f"(SELECT {', '.join(company)} FROM company)"
    person = [c.name for c in Person.__table__.columns
              if c.name not in _SEEN_AGAIN]
    parts["person"] = (f"(SELECT {', '.join(person)} FROM person "
                       f"WHERE found_on <> '{SOURCE}')")
    parts["email"] = ("(SELECT * FROM email WHERE NOT (origin = 'published' "
                      f"AND method = '{SOURCE}'))")
    parts["source_record"] = (
        f"(SELECT * FROM source_record WHERE NOT (source = '{SOURCE}' "
        f"AND raw->>'method' = '{method}'))")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{run_source}')")
    return discovery.checksum(connection, parts)
