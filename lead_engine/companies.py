"""Phase 5, V1 and V2: the candidates that become firms (21.12.2026).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

Who becomes a firm (V1, a): a candidate with a domain - for now the places
of OSM and Overture in the profiles' categories, the ones phase 4 read the
Impressum of - whose newest Impressum shows one firm for sure: a legal name
and a German postcode, and the page has no second firm on it, is an
Impressum, has text and no template name (impressum_rules: SEVERAL_FIRMS,
NOT_IMPRESSUM, SHORT, PLACEHOLDER). Its profile is judged after it was made
(lead_engine/classify.py); a firm that does not fit stays in the index and
never goes into a list. Associations and public bodies stay candidates
only when their Impressum shows no legal name; the profile keeps them out.

This changes the wording of phase 3's V6 ("a firm is made only when its
profile fits"): Dafina approved it with this plan.

Its identity (V2): firma_uid is made as stamm.db makes it ("f-" and the
first 12 hex digits of the SHA-256 of the kennung, pipeline/stamm_db.py),
with the domain as kennung: when the old chain finds the same domain, it
gives the same id. stamm.db is not touched.

Its fields (V2): the address from the place of OSM or Overture - the office,
with its point - else from the Impressum; the legal fields from the
Impressum (as phase 4's V8). The place with the Impressum's postcode is
taken first.

A domain some firm has already - also one merged into another - makes no
firm: the domain's rows are linked to that firm (strong evidence, the same
domain: AGENTS.md, 15.12.2026). A candidate whose domain is the kennung or
gives the id of another firm makes nothing and is listed: a person looks at
it. A link is only ever added where there was none, never moved or taken
away. The heads of a new firm are written by phase 4's read run started
again (lead-engine-impressum.py read --again): it finds the firm now.
"""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import batched
import json
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, impressum_rules, jobs
from lead_engine.models import Base, Company

SOURCE = KIND = "companies_create"
STEP = 200                   # domains per step
PLACES = ("osm", "overture")
# A reading with one of these does not show one firm for sure.
NOT_ONE_FIRM = frozenset({impressum_rules.SEVERAL_FIRMS,
                          impressum_rules.NOT_IMPRESSUM,
                          impressum_rules.SHORT,
                          impressum_rules.PLACEHOLDER})
# Associations stay candidates (V1 a): a legal name with one of these forms
# is not a firm. Public bodies have no legal form, so no legal name.
NOT_FIRMS = frozenset({"e.V."})
_LOCK = "SELECT pg_advisory_xact_lock(hashtext('lead_engine.companies'))"


def uid_of(kennung: str) -> str:
    """The id stamm.db gives a kennung (pipeline/stamm_db._abgeleitet)."""
    return "f-" + hashlib.sha256(kennung.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- what is

_CANDIDATES = """
SELECT DISTINCT s.domain FROM source_record s
WHERE s.source IN ('osm', 'overture') AND s.domain IS NOT NULL
  AND (CAST(:codes AS text[]) IS NULL
       OR s.postcode = ANY(CAST(:codes AS text[])))
ORDER BY s.domain
"""

# The newest Impressum of each domain (as pages.newest) and the rules'
# reading of it.
_READINGS = """
WITH newest AS (
    SELECT DISTINCT ON (domain) id, domain, url, content_digest, fetched_at
    FROM page WHERE domain = ANY(CAST(:domains AS text[]))
      AND kind IN ('impressum', 'kontakt')
    ORDER BY domain, kind = 'impressum' DESC, fetched_at DESC, id DESC)
SELECT n.domain, n.id AS page_id, n.fetched_at, r.id AS record_id,
       r.raw->'reading' AS reading
FROM newest n
LEFT JOIN source_record r ON r.source = 'impressum'
     AND r.source_id = n.url || '#' || n.content_digest
"""

_PLACES = """
SELECT source, source_id, domain, url, postcode, raw FROM source_record
WHERE source IN ('osm', 'overture') AND domain = ANY(CAST(:domains AS text[]))
ORDER BY domain, source, source_id
"""

_HOLDERS = """
SELECT domain, array_agg(firma_uid ORDER BY firma_uid) AS uids
FROM company WHERE domain = ANY(CAST(:domains AS text[]))
GROUP BY domain
"""

_TAKEN = """
SELECT kennung, firma_uid FROM company
WHERE kennung = ANY(CAST(:domains AS text[]))
   OR firma_uid = ANY(CAST(:uids AS text[]))
"""


def _value(found) -> Optional[str]:
    return (found or {}).get("value") if isinstance(found, dict) else found


def why_not_a_firm(reading) -> Optional[str]:
    """None when the reading shows one firm for sure; else why not."""
    if reading is None:
        return "no Impressum read"
    unsure = sorted(set(reading.get("unsure") or []) & NOT_ONE_FIRM)
    if unsure:
        return f"unsure: {unsure[0]}"
    if not _value(reading.get("legal_name")):
        return "no legal name"
    if reading.get("legal_form") in NOT_FIRMS:
        return "an association, not a firm"
    postcode = _value(reading.get("postcode"))
    if not postcode or not discovery.german_postcode(postcode):
        return "no German postcode"
    return None


def place_fields(record) -> dict:
    """The address, phone, point and name of one place of OSM or Overture."""
    raw = record["raw"] or {}
    if record["source"] == "osm":
        tags = raw.get("tags") or {}
        street = " ".join(part for part in (tags.get("addr:street"),
                                            tags.get("addr:housenumber"))
                          if part) or None
        city = tags.get("addr:city")
        phone = tags.get("phone") or tags.get("contact:phone")
    else:
        address = raw.get("address") or {}
        street, city = address.get("freeform"), address.get("locality")
        phone = next(iter(raw.get("phones") or []), None)
    point = (raw.get("lat"), raw.get("lon"))
    return {"street": street or None, "postcode": record["postcode"],
            "city": city or None, "phone": (phone or "").strip() or None,
            "lat": point[0] if None not in point else None,
            "lon": point[1] if None not in point else None,
            "name": (raw.get("name") or "").strip() or None,
            "website": record["url"],
            "place": f"{record['source']}:{record['source_id']}"}


def best_place(records, impressum_postcode) -> Optional[dict]:
    """The place a new firm takes its address from: one with a postcode,
    the Impressum's first; then one with a street; OSM before Overture."""
    fields = [place_fields(record) for record in records]
    with_code = [f for f in fields if f["postcode"]]
    if not with_code:
        return None
    return min(with_code, key=lambda f: (
        f["postcode"] != impressum_postcode, f["street"] is None,
        f["place"]))


def firm_values(domain, reading, places) -> dict:
    """The row of a new firm: identity, legal fields, address (V2)."""
    postcode = _value(reading.get("postcode"))
    place = best_place(places, postcode)
    names = [f["name"] for f in map(place_fields, places) if f["name"]]
    values = {
        "firma_uid": uid_of(domain), "kennung": domain, "domain": domain,
        "legal_name": _value(reading.get("legal_name")),
        "legal_form": reading.get("legal_form"),
        "register_court": _value(reading.get("register_court")),
        "register_number": _value(reading.get("register_number")),
        "trading_name": (place or {}).get("name") or next(iter(names), None),
        "website": ((place or {}).get("website")
                    or next((f["website"] for f in map(place_fields, places)
                             if f["website"]), None)
                    or f"https://{domain}/"),
        "address_from": "place" if place else "impressum",
        "place": (place or {}).get("place"),
        "lat": None, "lon": None}
    if place:
        values.update(street=place["street"], postcode=place["postcode"],
                      city=place["city"], lat=place["lat"], lon=place["lon"])
    else:
        values.update(street=_value(reading.get("street")),
                      postcode=postcode, city=_value(reading.get("city")))
    phones = [_value(p) for p in reading.get("phones") or []]
    values["phone"] = ((place or {}).get("phone")
                       or next((p for p in phones if p), None))
    return values


# ------------------------------------------------------------------ plan

def candidates(connection, codes=None) -> list[str]:
    return [row.domain for row in connection.execute(text(_CANDIDATES), {
        "codes": sorted(codes) if codes is not None else None})]


def look(connection, domains) -> dict:
    """{domain: (what to do, why, values)} - "create", "link" or "leave"."""
    readings = {row.domain: row._asdict() for row in connection.execute(
        text(_READINGS), {"domains": domains})}
    places = {}
    for row in connection.execute(text(_PLACES), {"domains": domains}):
        places.setdefault(row.domain, []).append(row._asdict())
    holders = {row.domain: row.uids for row in connection.execute(
        text(_HOLDERS), {"domains": domains})}
    taken = connection.execute(text(_TAKEN), {
        "domains": domains, "uids": [uid_of(d) for d in domains]}).all()
    kennungen = {row.kennung for row in taken}
    uids = {row.firma_uid for row in taken}
    found = {}
    for domain in domains:
        if domain in holders:
            uids_here = holders[domain]
            found[domain] = (("link", "the domain is a firm's already",
                              {"firma_uid": uids_here[0]})
                             if len(uids_here) == 1 else
                             ("leave", "the domain belongs to several firms",
                              {"firma_uids": uids_here}))
            continue
        row = readings.get(domain)
        reading = (row or {}).get("reading")
        reason = why_not_a_firm(reading)
        if reason:
            found[domain] = ("leave", reason, {})
            continue
        if domain in kennungen or uid_of(domain) in uids:
            found[domain] = ("leave", "another firm has this kennung or id",
                             {"firma_uid": uid_of(domain)})
            continue
        values = firm_values(domain, reading, places.get(domain, []))
        values["page_id"] = row["page_id"]
        values["impressum_record"] = row["record_id"]
        found[domain] = ("create", None, values)
    return found


def plan(connection, codes=None, scope="all") -> discovery.Job:
    domains = candidates(connection, codes)
    numbers = Counter(candidates=len(domains))
    for action, reason, _ in look(connection, domains).values():
        numbers[action] += 1
        if reason:
            numbers[f"{action}: {reason}"] += 1
    digest = hashlib.sha1(json.dumps(domains).encode()).hexdigest()[:12]
    steps = [(f"domains-{number:05d}", {"domains": list(part)})
             for number, part in enumerate(batched(domains, STEP), 1)]
    params = {"scope": scope, **dict(numbers)}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params)


# ------------------------------------------------------------------ step

_INSERT = """
INSERT INTO company (firma_uid, kennung, domain, legal_name, trading_name,
                     legal_form, register_court, register_number, street,
                     postcode, city, phone, website, location)
VALUES (:firma_uid, :kennung, :domain, :legal_name, :trading_name,
        :legal_form, :register_court, :register_number, :street, :postcode,
        :city, :phone, :website,
        CASE WHEN CAST(:lat AS float) IS NULL THEN NULL
             ELSE CAST(ST_SetSRID(ST_MakePoint(CAST(:lon AS float),
                                               CAST(:lat AS float)), 4326)
                       AS geography) END)
"""

_INSERTED = ("firma_uid", "kennung", "domain", "legal_name", "trading_name",
             "legal_form", "register_court", "register_number", "street",
             "postcode", "city", "phone", "website", "lat", "lon")

# Every row of these domains without a firm gets the domain's firm: the
# same domain is strong evidence (AGENTS.md, 15.12.2026). Only a domain
# exactly one firm has; a link that is there is never changed.
_LINK = """
WITH holders AS (
    SELECT domain, min(firma_uid) AS firma_uid FROM company
    WHERE domain = ANY(CAST(:domains AS text[]))
    GROUP BY domain HAVING count(*) = 1)
UPDATE source_record s SET firma_uid = h.firma_uid
FROM holders h
WHERE s.domain = h.domain AND s.firma_uid IS NULL
RETURNING s.source
"""


def link(connection, domains) -> Counter:
    """Link the rows of these domains that have no firm to the firm that
    has the domain; returns how many of each source."""
    return Counter(row.source for row in connection.execute(
        text(_LINK), {"domains": list(domains)}))


@jobs.handler(KIND)
def create_step(session, item) -> dict:
    """Make the firms of one step's domains and link their rows."""
    connection = session.connection()
    connection.execute(text(_LOCK))
    domains = item.payload["domains"]
    numbers = Counter(domains=len(domains))
    for domain, (action, reason, values) in look(connection,
                                                 domains).items():
        numbers[action] += 1
        if reason:
            numbers[f"{action}: {reason}"] += 1
        if action != "create":
            continue
        connection.execute(text(_INSERT), {name: values[name]
                                           for name in _INSERTED})
        numbers[f"address_from_{values['address_from']}"] += 1
        numbers["with_point"] += values["lat"] is not None
        numbers["with_register"] += bool(values["register_number"])
    for source, count in link(connection, domains).items():
        numbers[f"linked_{source}"] += count
        numbers["linked"] += count
    return dict(numbers)


# ------------------------------------------------------------- the guard

_state = {"since": None}


def reset() -> None:
    """Before a run: the guard's first count marks where the run begins."""
    _state["since"] = None


def guard(connection) -> dict:
    """What a create run must leave as it is: every firm that was there
    before it started, all columns; every row of source_record but its link
    (only ever added where there was none: _LINK, and a test keeps it so);
    every other table but its steps and its own runs. The run begins at the
    first count, by the database's clock: the firms made after it are the
    run's own."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    since = _state["since"]
    own = ("company", "source_record", "job_item", "discovery_run")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    parts["company"] = (f"(SELECT * FROM company WHERE created_at < "
                        f"'{since.isoformat()}')")
    columns = [c.name for c in Base.metadata.tables[
        "source_record"].columns if c.name != "firma_uid"]
    parts["source_record"] = f"(SELECT {', '.join(columns)} FROM " \
                             f"source_record)"
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)


assert {c.name for c in Company.__table__.columns} >= {
    "firma_uid", "kennung", "domain", "location"}
