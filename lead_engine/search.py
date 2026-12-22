"""The search of phase 7: from filters to firms and people, straight from
the index (V3-V6; 21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026. A search reads; it starts nothing - no collection, no check,
no payment (V10).

What a search does, in this order:

1. the firms that are ready by their profile: "yes" for one of the
   profiles chosen, in its current version, and "not an automation
   provider" - the rule of phase 6 (email_candidates.industry_ready); it
   cannot be switched off;
2. the region (V3, lead_engine/regions.py): a firm is in it only through a
   postcode on the list that one of its sources gives it. The code of the
   Handelsregister (Dropcontact) is no evidence (AGENTS.md, 10.09.2026). A
   firm that is in the region only through its Impressum's code is kept
   apart (sheet "impressum_only"), for Dafina to see before anything is
   sent (AGENTS.md, 15.12.2026);
3. the legal form and the keywords (V4): the keywords are looked for, as
   words, in the firm's names, its domain and the categories its sources
   give it (Overture, OSM);
4. the heads (V5): the role groups chosen, nobody who left the firm, and
   only with a first and a last name - without them there is no "Anrede".
   "priority" (the default, as the old chain): per firm the highest head,
   by the order of the roles, who has an address ready; a head ranked
   higher without one is named in the row's "Hinweis". "all": every head
   chosen;
5. the address (V6): ready is a personal address checked "valid" within
   90 days (by Reacher or by Dropcontact). A catch-all address is never
   ready; it is shown on a sheet of its own when asked for. Risky, unknown,
   unchecked and generic addresses are not listed; they are counted.

The exclusions of V7 come after this, in lead_engine/exclusions.py:
search.run() does both, so the page and the export count the same rows.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
import re
from typing import Optional

from sqlalchemy import text

from lead_engine import (email_candidates, impressum_rules, merge, profiles,
                         regions, roles)

FRESH_DAYS = 90
ROLE_MODES = ("priority", "all")
HEAD_ORDER = tuple(group for group in roles.GROUPS if group in roles.HEADS)
LEGAL_FORMS = tuple(name for name, _ in impressum_rules._FORM_PATTERNS)
ORIGIN_ORDER = {"published": 0, "dropcontact": 1, "history": 2,
                "generated": 3}
# A source that never places a firm in a region by itself: the Impressum
# is kept apart, the Handelsregister's code is no evidence, the history
# row carries no postcode of its own.
NOT_PLACING = frozenset({"impressum", "dropcontact", "history"})
SOURCE_NAMES = {
    "common_crawl": "Common Crawl", "osm": "OpenStreetMap",
    "overture": "Overture", "impressum": "Impressum", "history": "Historie",
    "maps": "Google Maps", "google_places": "Google Places",
    "mailcom": "MailCom", "stamm": "stamm.db", "website": "Webseite",
    "gelbeseiten": "Gelbe Seiten", "dropcontact": "Dropcontact"}
FOUND_ON = {"impressum": "Impressum", "home": "Startseite",
            "history": "Historie", "team": "Teamseite"}
EMAIL_ORIGIN = {"published": "Webseite", "generated": "Motor",
                "dropcontact": "Dropcontact", "history": "Historie"}
CHECKERS = {"reacher": "Reacher", "dropcontact": "Dropcontact",
            "instantly": "Instantly", "domain": "Domain"}
OSM_KEYS = ("office", "craft", "shop", "amenity", "industrial",
            "description")
MAX_KEYWORDS = 20
_WORDS = re.compile(r"[\n,;]+")


class SearchRefused(ValueError):
    """The filters cannot be read: nothing is searched."""


# ------------------------------------------------------------ filters

@dataclass(frozen=True)
class Filters:
    profiles: tuple
    region: Optional[dict] = None
    include: tuple = ()
    exclude: tuple = ()
    legal_forms: tuple = ()
    role_mode: str = "priority"
    role_groups: tuple = HEAD_ORDER
    catch_all: bool = False

    def to_json(self) -> dict:
        return {"profiles": list(self.profiles), "region": self.region,
                "include": list(self.include), "exclude": list(self.exclude),
                "legal_forms": list(self.legal_forms),
                "role_mode": self.role_mode,
                "role_groups": list(self.role_groups),
                "catch_all": self.catch_all}


def _list(value) -> list:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if str(item).strip()]


def _words(value) -> tuple:
    found = []
    for item in _list(value):
        for word in _WORDS.split(item):
            word = " ".join(word.split())
            if word and word.casefold() not in {w.casefold() for w in found}:
                found.append(word)
    if len(found) > MAX_KEYWORDS:
        raise SearchRefused(f"at most {MAX_KEYWORDS} keywords")
    return tuple(found)


def parse_filters(raw) -> Filters:
    """The filters of a search, checked; SearchRefused or
    regions.RegionRefused when they cannot be read."""
    raw = raw or {}
    chosen = _list(raw.get("profiles"))
    if not chosen:
        raise SearchRefused("choose at least one profile")
    wrong = [key for key in chosen if key not in profiles.INDUSTRY]
    if wrong:
        raise SearchRefused(f"unknown profile: {', '.join(wrong)}")
    forms = _list(raw.get("legal_forms"))
    wrong = [form for form in forms if form not in LEGAL_FORMS]
    if wrong:
        raise SearchRefused(f"unknown legal form: {', '.join(wrong)}")
    mode = raw.get("role_mode") or "priority"
    if mode not in ROLE_MODES:
        raise SearchRefused(f"unknown way of choosing heads: {mode!r}")
    groups = _list(raw.get("role_groups")) or list(HEAD_ORDER)
    wrong = [group for group in groups if group not in HEAD_ORDER]
    if wrong:
        raise SearchRefused(f"not a role of the heads: {', '.join(wrong)}")
    return Filters(
        profiles=tuple(key for key in profiles.INDUSTRY if key in chosen),
        region=regions.parse(raw.get("region")),
        include=_words(raw.get("include")),
        exclude=_words(raw.get("exclude")),
        legal_forms=tuple(form for form in LEGAL_FORMS if form in forms),
        role_mode=mode,
        role_groups=tuple(group for group in HEAD_ORDER if group in groups),
        catch_all=bool(raw.get("catch_all")))


# --------------------------------------------------------------- rows

@dataclass
class Row:
    """One head of one firm, with the address that makes them listable."""
    firma_uid: str
    firm: str
    domain: Optional[str]
    website: Optional[str]
    postcode: Optional[str]
    city: Optional[str]
    phone: Optional[str]
    legal_form: Optional[str]
    country: str
    sources: tuple
    # sources: in the region through a source; impressum: only through the
    # Impressum's code; "": no region asked.
    region_by: str
    person_id: int
    first_name: str
    last_name: str
    title: Optional[str]
    salutation: Optional[str]
    role: str
    role_group: str
    found_on: str
    email_id: Optional[int]
    address: Optional[str]
    email_status: Optional[str]
    email_origin: Optional[str]
    email_checked_by: Optional[str]
    email_checked_at: Optional[object]
    hints: list = field(default_factory=list)
    # send, impressum_only, catch_all - and, after the exclusions, the
    # sheet a row is moved to (lead_engine/exclusions.py).
    sheet: str = "send"
    reason: str = ""
    # Mr or Mrs, as Dropcontact said it with the address it checked: what
    # the "Anrede" goes by before the first name (pipeline/anrede_spalte.py).
    civility: Optional[str] = None

    @property
    def person(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass
class Waiting:
    """A firm without a head with an address ready: what is missing."""
    firma_uid: str
    firm: str
    domain: Optional[str]
    postcode: Optional[str]
    region_by: str
    head: Optional[str]
    role: Optional[str]
    # no_head, no_name, no_address, stale, catch_all, unchecked, not_valid
    missing: str


@dataclass
class Result:
    filters: Filters
    region: Optional[regions.Region]
    rows: list
    waiting: list
    counts: Counter
    # Rows the exclusions took out entirely (blocklist, bounced,
    # unsubscribed): sheet "dropped", with their reason; counted, never
    # listed.
    dropped: list = field(default_factory=list)
    freshness: dict = field(default_factory=dict)


# ------------------------------------------------------------ queries

_EVIDENCE = merge.CHAIN + """
SELECT ch.primary_uid, s.source, s.postcode
FROM chain ch JOIN source_record s ON s.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
  AND s.postcode IS NOT NULL
  AND (s.postcode = ANY(CAST(:codes AS text[]))
       OR s.postcode LIKE ANY(CAST(:patterns AS text[])))
UNION ALL
SELECT ch.primary_uid, 'company', c.postcode
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
  AND c.postcode IS NOT NULL
  AND (c.postcode = ANY(CAST(:codes AS text[]))
       OR c.postcode LIKE ANY(CAST(:patterns AS text[])))
"""

_FIRMS = merge.CHAIN + """
SELECT ch.primary_uid, c.firma_uid, c.domain, c.legal_name, c.trading_name,
       c.legal_form, c.postcode, c.city, c.phone, c.website, c.country
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
ORDER BY ch.primary_uid, c.firma_uid <> ch.primary_uid, c.firma_uid
"""

_SOURCES = merge.CHAIN + """
SELECT ch.primary_uid, s.source,
       CASE WHEN :categories THEN s.raw->'taxonomy' END AS taxonomy,
       CASE WHEN :categories THEN s.raw->>'basic_category' END AS basic,
       CASE WHEN :categories THEN s.raw->'tags' END AS tags
FROM chain ch JOIN source_record s ON s.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
"""

_HEADS = merge.CHAIN + """
SELECT ch.primary_uid, p.id, p.first_name, p.last_name, p.title,
       p.salutation, p.role, p.role_group, p.found_on, p.first_seen
FROM chain ch JOIN person p ON p.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
  AND NOT p.left_flag
  AND p.role_group = ANY(CAST(:groups AS text[]))
"""

_CIVILITY = """
SELECT DISTINCT ON (e.person_id) e.person_id, c.raw->>'civility' AS civility
FROM email_check c JOIN email e ON e.id = c.email_id
WHERE e.person_id = ANY(CAST(:persons AS bigint[]))
  AND c.checker = 'dropcontact'
  AND coalesce(c.raw->>'civility', '') <> ''
ORDER BY e.person_id, c.checked_at DESC, c.id DESC
"""

_BOUNCES = """
SELECT split_part(address, '@', 2) AS domain, address,
       max(occurred_at) AS last
FROM send_event
WHERE event = 'bounced'
  AND split_part(address, '@', 2) = ANY(CAST(:domains AS text[]))
GROUP BY 1, 2
"""

_ADDRESSES = """
SELECT e.id, e.person_id, e.address, e.status, e.origin, e.checked_by,
       e.last_check
FROM email e
WHERE e.person_id = ANY(CAST(:persons AS bigint[])) AND e.kind = 'personal'
"""


# ------------------------------------------------------------- region

def region_of(connection, filters: Filters, zone_codes=None):
    """The postcodes of the search's region. A zone has a list for each
    profile (pipeline/zonen.py): a search over several profiles takes all
    of their lists; the export, of one profile, takes its own."""
    if filters.region["mode"] != "zone":
        return regions.codes_of(connection, filters.region,
                                zone_codes=zone_codes)
    found = [regions.codes_of(connection, filters.region, profile=key,
                              zone_codes=zone_codes)
             for key in filters.profiles]
    if len(found) == 1:
        return found[0]
    codes = frozenset().union(*(region.codes for region in found))
    return regions.Region("zone", codes, description=(
        f"zone {filters.region['zone']} ({len(codes)} postcodes, the lists "
        f"of {', '.join(filters.profiles)})"))


def region_evidence(connection, uids, region) -> dict:
    """{primary uid: (how, postcode, sources)} of the firms the region
    holds: how is "sources" when a source places it there, "impressum" when
    only its Impressum's code does.

    The firm's own postcode (company.postcode) counts as a source's, unless
    it is its Impressum's code: a firm made from its Impressum, or given the
    Impressum's address, carries that code there too."""
    found = defaultdict(lambda: {"strong": set(), "impressum": set(),
                                 "company": set(), "sources": set()})
    for row in connection.execute(text(_EVIDENCE), {
            "uids": sorted(uids), "codes": sorted(region.codes),
            "patterns": region.patterns()}):
        seen = found[row.primary_uid]
        if row.source == "company":
            seen["company"].add(row.postcode)
        elif row.source == "impressum":
            seen["impressum"].add(row.postcode)
        elif row.source not in NOT_PLACING:
            seen["strong"].add(row.postcode)
            seen["sources"].add(row.source)
    evidence = {}
    for uid, seen in found.items():
        strong = seen["strong"] | {code for code in seen["company"]
                                   if code not in seen["impressum"]}
        if strong:
            evidence[uid] = ("sources", min(strong), seen["sources"])
        elif seen["impressum"] or seen["company"]:
            evidence[uid] = ("impressum",
                             min(seen["impressum"] | seen["company"]),
                             {"impressum"})
    return evidence


# -------------------------------------------------------------- firms

def _first(rows, column):
    return next((getattr(row, column) for row in rows
                 if getattr(row, column)), None)


def firms(connection, uids, categories=False) -> dict:
    """{primary uid: what is known of the firm}, the active row first and
    the merged rows filling in what it lacks."""
    by_uid = defaultdict(list)
    for row in connection.execute(text(_FIRMS), {"uids": sorted(uids)}):
        by_uid[row.primary_uid].append(row)
    sources = defaultdict(set)
    words = defaultdict(list)
    for row in connection.execute(text(_SOURCES), {
            "uids": sorted(uids), "categories": categories}):
        sources[row.primary_uid].add(row.source)
        if categories:
            words[row.primary_uid].extend(_categories(row))
    found = {}
    for uid, rows in by_uid.items():
        names = [_first(rows, "legal_name"), _first(rows, "trading_name")]
        found[uid] = {
            "firma_uid": uid,
            "firm": names[0] or names[1] or _first(rows, "domain") or uid,
            "names": [name for name in names if name],
            "domain": _first(rows, "domain"),
            "website": _first(rows, "website"),
            "postcode": _first(rows, "postcode"),
            "city": _first(rows, "city"),
            "phone": _first(rows, "phone"),
            "legal_forms": {row.legal_form for row in rows
                            if row.legal_form},
            "legal_form": _first(rows, "legal_form"),
            "country": _first(rows, "country") or "DE",
            "sources": tuple(sorted(sources.get(uid, ()))),
            "categories": words.get(uid, []),
        }
    return found


def _categories(row) -> list:
    found = []
    taxonomy = row.taxonomy or {}
    if isinstance(taxonomy, dict):
        found.append(taxonomy.get("primary") or "")
        found.extend(taxonomy.get("alternates") or [])
        found.extend(taxonomy.get("hierarchy") or [])
    found.append(row.basic or "")
    tags = row.tags or {}
    if isinstance(tags, dict):
        found.extend(str(tags.get(key) or "") for key in OSM_KEYS)
    return [str(word).replace("_", " ") for word in found if word]


def _matches(word, texts) -> bool:
    pattern = re.compile(rf"(?<!\w){re.escape(word.casefold())}(?!\w)")
    return any(pattern.search(str(t).casefold()) for t in texts if t)


def keep_firm(firm, filters: Filters) -> bool:
    if filters.legal_forms and not (firm["legal_forms"]
                                    & set(filters.legal_forms)):
        return False
    texts = [*firm["names"], firm["domain"] or "", *firm["categories"]]
    if filters.include and not any(_matches(word, texts)
                                   for word in filters.include):
        return False
    return not any(_matches(word, texts) for word in filters.exclude)


# ------------------------------------------------------------- people

def _best(addresses, now, status):
    fresh = now - timedelta(days=FRESH_DAYS)
    wanted = [a for a in addresses if a.status == status
              and a.last_check is not None and a.last_check >= fresh]
    wanted.sort(key=lambda a: (-a.last_check.timestamp(),
                               ORIGIN_ORDER.get(a.origin, 9), a.id))
    return wanted[0] if wanted else None


def _missing(addresses, now) -> str:
    if not addresses:
        return "no_address"
    fresh = now - timedelta(days=FRESH_DAYS)
    if any(a.status in ("valid", "catch_all") and a.last_check is not None
           and a.last_check < fresh for a in addresses):
        return "stale"
    if any(a.status == "catch_all" for a in addresses):
        return "catch_all"
    if any(a.status == "unchecked" for a in addresses):
        return "unchecked"
    return "not_valid"


def _row(firm, evidence, head, address, sheet, hints) -> Row:
    how, postcode = evidence
    return Row(
        firma_uid=firm["firma_uid"], firm=firm["firm"],
        domain=firm["domain"], website=firm["website"],
        postcode=postcode or firm["postcode"], city=firm["city"],
        phone=firm["phone"], legal_form=firm["legal_form"],
        country=firm["country"], sources=firm["sources"], region_by=how,
        person_id=head.id, first_name=head.first_name.strip(),
        last_name=head.last_name.strip(), title=head.title,
        salutation=head.salutation, role=head.role,
        role_group=head.role_group, found_on=head.found_on,
        email_id=address.id if address else None,
        address=address.address if address else None,
        email_status=address.status if address else None,
        email_origin=address.origin if address else None,
        email_checked_by=address.checked_by if address else None,
        email_checked_at=address.last_check if address else None,
        hints=list(hints), sheet=sheet)


def _named(head) -> bool:
    return bool((head.first_name or "").strip()
                and (head.last_name or "").strip())


def _who(head) -> str:
    return f"{head.first_name or ''} {head.last_name or ''}".strip()


# --------------------------------------------------------------- find

def find(connection, filters: Filters, zone_codes=None) -> Result:
    """The rows of a search, before the exclusions of V7."""
    counts = Counter()
    now = connection.scalar(text("SELECT now()"))
    ready = email_candidates.industry_ready(connection, filters.profiles)
    counts["firms_ready"] = len(ready)
    region = None
    if filters.region:
        region = region_of(connection, filters, zone_codes)
        evidence = {uid: (how, code) for uid, (how, code, _) in
                    region_evidence(connection, ready, region).items()}
        counts["firms_in_region"] = sum(
            1 for how, _ in evidence.values() if how == "sources")
        counts["firms_only_by_impressum"] = sum(
            1 for how, _ in evidence.values() if how == "impressum")
    else:
        evidence = {uid: ("", None) for uid in ready}
    known = firms(connection, evidence,
                  categories=bool(filters.include or filters.exclude))
    kept = {uid: firm for uid, firm in known.items()
            if keep_firm(firm, filters)}
    counts["firms"] = len(kept)

    heads = defaultdict(list)
    for row in connection.execute(text(_HEADS), {
            "uids": sorted(kept), "groups": list(filters.role_groups)}):
        heads[row.primary_uid].append(row)
    addresses = defaultdict(list)
    persons = [head.id for found in heads.values() for head in found]
    for row in connection.execute(text(_ADDRESSES), {"persons": persons}):
        addresses[row.person_id].append(row)

    rows, waiting = [], []
    order = sorted(kept.values(),
                   key=lambda firm: (firm["firm"].casefold(),
                                     firm["firma_uid"]))
    for firm in order:
        uid = firm["firma_uid"]
        how = evidence[uid][0]
        found = sorted(heads.get(uid, ()), key=lambda head: (
            HEAD_ORDER.index(head.role_group), head.first_seen, head.id))
        counts["heads"] += len(found)
        named = [head for head in found if _named(head)]
        counts["heads_without_full_name"] += len(found) - len(named)
        firm_rows = _rows_of(firm, evidence[uid], named, addresses, now,
                             filters, counts)
        if firm_rows:
            rows.extend(firm_rows)
            continue
        top = named[0] if named else (found[0] if found else None)
        missing = ("no_head" if not found else "no_name" if not named
                   else _missing(addresses.get(top.id, ()), now))
        counts[f"firms_waiting_{missing}"] += 1
        waiting.append(Waiting(uid, firm["firm"], firm["domain"],
                               evidence[uid][1] or firm["postcode"], how,
                               _who(top) if top else None,
                               top.role if top else None, missing))
    for row in rows:
        if row.sheet == "catch_all":
            row.reason = "Catch-all-Domain: Adresse nicht bestätigt"
        if row.region_by == "impressum":
            if row.sheet == "catch_all":
                row.hints.append("Catch-all-Domain: Adresse nicht bestätigt")
            row.sheet = "impressum_only"
            row.reason = f"PLZ {row.postcode} nur aus dem Impressum"
    civilities = dict(connection.execute(text(_CIVILITY), {
        "persons": sorted({row.person_id for row in rows})}).all())
    for row in rows:
        row.civility = civilities.get(row.person_id)
    _bounces_on_the_domain(connection, rows)
    counts["firms_waiting"] = len(waiting)
    counts["rows"] = len(rows)
    return Result(filters, region, rows, waiting, counts)


def _bounces_on_the_domain(connection, rows) -> None:
    """Phase 8, V9: a mail to another address of the same domain came back.
    The domain is not blocked; the row is looked at ("Zur Kontrolle")."""
    domains = sorted({row.address.rpartition("@")[2] for row in rows
                      if row.address})
    if not domains:
        return
    bounced = defaultdict(dict)
    for found in connection.execute(text(_BOUNCES), {"domains": domains}):
        bounced[found.domain][found.address] = found.last
    for row in rows:
        if not row.address:
            continue
        others = {address: last for address, last in bounced.get(
            row.address.rpartition("@")[2], {}).items()
            if address != row.address}
        if others:
            row.hints.append(
                f"Rückläufer auf dieser Domain ({len(others)}, zuletzt "
                f"{max(others.values()):%d.%m.%Y})")


def _rows_of(firm, evidence, named, addresses, now, filters, counts) -> list:
    if filters.role_mode == "all":
        rows = []
        for head in named:
            valid = _best(addresses.get(head.id, ()), now, "valid")
            loose = (None if valid or not filters.catch_all else
                     _best(addresses.get(head.id, ()), now, "catch_all"))
            if valid:
                rows.append(_row(firm, evidence, head, valid, "send", []))
            elif loose:
                rows.append(_row(firm, evidence, head, loose, "catch_all",
                                 []))
            else:
                counts["heads_without_ready_address"] += 1
        return rows
    above = []
    for head in named:
        valid = _best(addresses.get(head.id, ()), now, "valid")
        if valid:
            hints = ([f"Höher gestellte Person ohne geprüfte E-Mail: "
                      f"{', '.join(f'{_who(h)} ({h.role})' for h in above)}"]
                     if above else [])
            return [_row(firm, evidence, head, valid, "send", hints)]
        above.append(head)
    if filters.catch_all:
        for head in named:
            loose = _best(addresses.get(head.id, ()), now, "catch_all")
            if loose:
                return [_row(firm, evidence, head, loose, "catch_all", [])]
    return []


def run(connection, filters: Filters, context, profile=None, search_id=None,
        zone_codes=None) -> Result:
    """A search with its exclusions (V7): what the page shows and the
    export writes. profile: the one profile of a list, for the rule
    "Prozess before Beratung"; search_id: a saved search, whose own earlier
    exports do not count as another list."""
    from lead_engine import exclusions
    result = find(connection, filters, zone_codes=zone_codes)
    exclusions.apply(connection, result, context, profile=profile,
                     search_id=search_id)
    return result
