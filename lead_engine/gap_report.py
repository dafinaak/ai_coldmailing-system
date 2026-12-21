"""Phase 3, step 5: the report of gaps (20.12.2026).

Plan: docs/lead-engine-faza3-plan-2026-12-18.md, step 5 and V5, approved by
Dafina on 20.12.2026. No Google Places client and no call: this report
shows, for each zone and profile, what the free sources find against what
the old chain found - with Maps, as V5 asks, and with all its sources. A
Places client is built only where the report shows a gap and Dafina decides,
with the numbers and the cost first (rule of 15.12.2026).

Who is in a zone is decided as always (AGENTS.md, zone rule): a source gives
a postal code from the zone's list (pipeline/zonen.py). Here:

- an old firm is in the zone when one of its old sources - the rows of the
  history import - gives a listed code. It is one of the profile's firms
  when its newest judgment for the profile is "yes";
- a free source finds an old firm when one of the discovery's rows has the
  firm's domain: Common Crawl (every crawl read), OSM and Overture (their
  newest finished reading - a place a newer release no longer has is not
  counted). A firm without a domain cannot be found by domain; such firms
  are counted apart;
- a new candidate is an OSM or Overture row of the newest finished reading,
  with a listed code and the profile's tag or category, whose domain is no
  firm's. Common Crawl gives no postal code: its hosts enter a zone only
  through a firm that exists, or later with the Impressum's code (phase 4).

The old firms' Impressum pages in Common Crawl are counted as well, per
crawl: the plan's proof for step 2 (phase 0 measured 23.4 % in November and
44.0 % in three months for zone 30).

The report only reads, in one read-only transaction, so every number is of
one moment.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

OLD = "history_import"            # discovery_run.source of the old chain's rows
MAPS = "maps"                     # the old chain's Google Maps rows (Apify)
FREE = ("common_crawl", "osm", "overture")
PLACED = ("osm", "overture")      # the free sources that give a postal code
COUNTRY = "DE"
# A German postal code inside what a source wrote: the rule of
# lead_engine.discovery.german_postcode, for the old chain's rows.
CODE_RULE = "(?<![0-9A-Z])[0-9]{5}(?![0-9A-Z])"


class GapReportRefused(RuntimeError):
    """The report would not say what it seems to say."""


# The newest finished reading of the row's own source.
_NEWEST = ("(SELECT max(d.params->>'key') FROM discovery_run d "
           "WHERE d.source = s.source AND d.status = 'done')")

_READINGS = """
SELECT source, params->>'key' AS key, status
FROM discovery_run
WHERE source = ANY(CAST(:free AS text[]))
ORDER BY source, key, id
"""

_OLD_FIRMS = """
WITH judged AS (
    SELECT DISTINCT ON (firma_uid) firma_uid, result
    FROM profile_result
    WHERE profile = :profile
    ORDER BY firma_uid, profile_version DESC, checked_at DESC
),
placed AS (
    SELECT COALESCE(c.merged_into, c.firma_uid) AS uid, s.source
    FROM source_record s
    JOIN discovery_run r ON r.id = s.discovery_run_id AND r.source = :old
    JOIN company c ON c.firma_uid = s.firma_uid
    WHERE substring(upper(s.postcode) FROM :rule) = ANY(CAST(:codes AS text[]))
)
SELECT c.firma_uid, c.domain, bool_or(p.source = :maps) AS by_maps
FROM placed p
JOIN company c ON c.firma_uid = p.uid AND c.merged_into IS NULL
JOIN judged j ON j.firma_uid = c.firma_uid AND j.result = 'yes'
GROUP BY c.firma_uid, c.domain
ORDER BY c.firma_uid
"""

_FOUND = f"""
SELECT DISTINCT s.domain, s.source
FROM source_record s
JOIN discovery_run r ON r.id = s.discovery_run_id AND r.source = s.source
WHERE s.source = ANY(CAST(:free AS text[]))
  AND s.domain = ANY(CAST(:domains AS text[]))
  AND (s.source = 'common_crawl' OR s.crawl = {_NEWEST})
"""

_IMPRESSUM_ANY = """
SELECT count(DISTINCT s.domain)
FROM source_record s
JOIN discovery_run r ON r.id = s.discovery_run_id AND r.source = s.source
WHERE s.source = 'common_crawl'
  AND s.domain = ANY(CAST(:domains AS text[]))
  AND jsonb_typeof(s.raw->'impressum') = 'object'
"""

_IMPRESSUM_BY_CRAWL = """
SELECT split_part(e.key, '/', 1) AS crawl, count(DISTINCT s.domain)
FROM source_record s
JOIN discovery_run r ON r.id = s.discovery_run_id AND r.source = s.source
CROSS JOIN LATERAL jsonb_each(s.raw->'seen') AS e
WHERE s.source = 'common_crawl'
  AND s.domain = ANY(CAST(:domains AS text[]))
  AND e.value->>'impressum' = 'true'
GROUP BY 1
ORDER BY 1
"""

_CANDIDATES = f"""
SELECT s.source, s.source_id, s.domain, c.firma_uid
FROM source_record s
JOIN discovery_run r ON r.id = s.discovery_run_id AND r.source = s.source
LEFT JOIN company c ON c.domain = s.domain AND c.merged_into IS NULL
WHERE s.source = ANY(CAST(:placed AS text[]))
  AND s.crawl = {_NEWEST}
  AND s.postcode = ANY(CAST(:codes AS text[]))
  AND s.raw->'profiles'->>CAST(:profile AS text) IS NOT NULL
"""


def _share(part, whole):
    """part of whole in percent, one decimal; None for nothing."""
    return round(100 * part / whole, 1) if whole else None


def readings(connection) -> dict:
    """What the free sources have read: every run's key and how it ended,
    and for OSM and Overture the reading the report counts."""
    found = {source: {"done": [], "not_done": []} for source in FREE}
    for source, key, status in connection.execute(text(_READINGS),
                                                  {"free": list(FREE)}):
        if status == "done":
            found[source]["done"].append(key)
        else:
            found[source]["not_done"].append(f"{key} ({status})")
    for source in PLACED:
        done = found[source]["done"]
        found[source]["counted"] = max(done) if done else None
    return found


def zone_report(connection, zone, profile, codes) -> dict:
    """The numbers of one zone and one profile; codes: the zone's list."""
    codes = sorted({str(code).strip() for code in codes})
    if not codes:
        raise GapReportRefused(f"zone {zone} ({profile}) has no postal codes: "
                               f"every number would be 0")
    firms = connection.execute(text(_OLD_FIRMS), {
        "profile": profile, "old": OLD, "rule": CODE_RULE, "codes": codes,
        "maps": MAPS}).all()
    with_domain = [firm for firm in firms if firm.domain]
    domains = sorted({firm.domain for firm in with_domain})

    found = defaultdict(set)                    # domain -> free sources
    for domain, source in connection.execute(text(_FOUND), {
            "free": list(FREE), "domains": domains}):
        found[domain].add(source)
    by_maps = [firm for firm in with_domain if firm.by_maps]
    impressum = connection.scalar(text(_IMPRESSUM_ANY), {"domains": domains})
    impressum_by_crawl = {crawl: count for crawl, count in connection.execute(
        text(_IMPRESSUM_BY_CRAWL), {"domains": domains})}

    old_uids = {firm.firma_uid for firm in firms}
    new_domains, new_by_source = set(), defaultdict(set)
    without_website, known_elsewhere, in_list = Counter(), set(), set()
    for source, _source_id, domain, uid in connection.execute(
            text(_CANDIDATES), {"placed": list(PLACED), "codes": codes,
                                "profile": profile}):
        if uid is None and domain:
            new_domains.add(domain)
            new_by_source[source].add(domain)
        elif uid is None:
            without_website[source] += 1
        elif uid in old_uids:
            in_list.add(uid)
        else:
            known_elsewhere.add(uid)

    found_firms = sum(1 for domain in domains if found.get(domain))
    found_maps = sum(1 for firm in by_maps if found.get(firm.domain))
    return {
        "zone": str(zone), "profile": profile, "postcodes": len(codes),
        "old_firms": {
            "firms": len(firms),
            "without_domain": len(firms) - len(with_domain),
            "with_domain": len(domains),
            "found": found_firms,
            "found_percent": _share(found_firms, len(domains)),
            "found_by_source": {source: sum(
                1 for domain in domains if source in found.get(domain, ()))
                for source in FREE},
            "maps": {"with_domain": len(by_maps), "found": found_maps,
                     "found_percent": _share(found_maps, len(by_maps))},
            "with_impressum": impressum,
            "with_impressum_percent": _share(impressum, len(domains)),
            "with_impressum_by_crawl": impressum_by_crawl,
        },
        "new_candidates": {
            "domains": len(new_domains),
            "domains_by_source": {source: len(new_by_source[source])
                                  for source in PLACED},
            "without_website": {source: without_website[source]
                                for source in PLACED},
            "firms_known_elsewhere": len(known_elsewhere),
            "old_firms_among_them": len(in_list),
        },
    }


def zone_codes(zone, profile) -> list:
    """The zone's list of postal codes, as the old chain reads it
    (pipeline/zonen.py). Refused for a zone outside Germany: the discovery
    reads Germany only (V2)."""
    from pipeline import zonen
    country = zonen.land(zone, profile)
    if country != COUNTRY:
        raise GapReportRefused(f"zone {zone} lies in {country}: the discovery "
                               f"reads Germany only (V2)")
    return zonen.plz_kodes(zone, profile)


def report(url, zones) -> dict:
    """The report of every (zone, profile, codes) in zones, in one
    read-only transaction."""
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL "
                                    "REPEATABLE READ, READ ONLY"))
            read = readings(connection)
            parts = [zone_report(connection, zone, profile, codes)
                     for zone, profile, codes in zones]
    finally:
        engine.dispose()
    return {"made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "readings": read, "zones": parts}
