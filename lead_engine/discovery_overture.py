"""Phase 3, step 4: Overture places for all of Germany (20.12.2026).

Plan: docs/lead-engine-faza3-plan-2026-12-18.md, step 4, approved by Dafina
on 20.12.2026.

The rules of 10.12.2026 stay as pipeline/sources/overture.py has them, and
are taken from there, so that they live in one place:

- the catalog, the release and Overture's own file hosts;
- the categories of the profiles (pipeline/zielgruppen.py, V3): a place
  comes in for a profile when one of the profile's categories is its
  primary category, lies on its category path or is one of its alternate
  ones - and none of the profile's excluded ones is its primary category or
  lies on its path;
- closed places stay out, permanently or temporarily;
- a place of another country stays out;
- Facebook, directories and the like are no website;
- Overture's e-mails are not read at all.

New is the area: Germany, cut into tiles of one degree. Each tile is one
step of the run, and every place belongs to exactly one tile: the one that
holds the south-west corner of its box. What differs from the zone chain:

- no postal-code list. The index is for all of Germany; a place enters a
  zone later, in the report of gaps, with a code from the zone's list - as
  always (AGENTS.md, zone rule);
- a place is German when one of its addresses says DE. One without any
  country comes in only with a German postal code (five digits); one with
  no address at all stays out, since nothing says it is in Germany;
- every place is a row of its own. Nothing is merged, not even by domain
  (that is phase 5).

The row: source "overture", source_id the Overture id (GERS), crawl the
release, fetched_at the day of the release, postcode the German code of
the place's first German address. raw keeps what phase 5 needs: the name,
the addresses, the categories and the profiles they matched, the websites,
phones, sources and licenses, and the place's point.

A newer release replaces a row and an older one leaves it
(lead_engine/discovery.py). A place that a newer release no longer has, or
has as closed, keeps its row with the release that last had it open in
crawl - whoever counts can tell old rows by it.

This module runs from the repository, not inside the Lead Engine image: it
uses pipeline/.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import math

import duckdb

from lead_engine import discovery
from pipeline.sources import overture
from pipeline.zielgruppen import ZIELGRUPPEN

SOURCE = "overture"
COUNTRY = "DE"
# Whole degrees around Germany (5.87-15.04 E, 47.27-55.06 N): west, south,
# east, north. The tiles reaching over the border read a little of the
# neighbours, whose places fall out by their country.
GERMANY = (5, 47, 16, 56)
# Points in Germany for certain. A catalog whose files leave out one of
# them is wrong, and the run is refused before anything is read.
GERMAN_POINTS = {"Berlin": (13.40, 52.52), "Hamburg": (9.99, 53.55),
                 "Hannover": (9.73, 52.37), "Köln": (6.96, 50.94),
                 "München": (11.58, 48.14)}
DROP_REASONS = ("no_id", "duplicate_id", "no_name", "permanently_closed",
                "temporarily_closed", "excluded_category", "other_country",
                "country_unknown")
_ADDRESS_FIELDS = ("freeform", "locality", "postcode", "region", "country")
_IN_TILE = ("bbox.xmin >= ? AND bbox.xmin < ? "
            "AND bbox.ymin >= ? AND bbox.ymin < ?")


# ----------------------------------------------------------------- tiles

def tiles(area=GERMANY) -> list:
    """[(west, south, east, north)]: the squares of one degree that cover
    the area, whose corners are whole degrees."""
    if any(value != int(value) for value in area):
        raise ValueError(f"the area {area} needs whole degrees")
    west, south, east, north = (int(value) for value in area)
    return [(x, y, x + 1, y + 1)
            for x in range(west, east) for y in range(south, north)]


def tile_key(tile) -> str:
    return f"lon{tile[0]}-lat{tile[1]}"


def tile_of(lon, lat) -> tuple:
    west, south = math.floor(lon), math.floor(lat)
    return (west, south, west + 1, south + 1)


# -------------------------------------------------------------- the run

def profile_rules(profiles=None) -> dict:
    """{profile: {"categories": [...], "exclude": [...]}} of the profiles
    with Overture categories (pipeline/zielgruppen.py); all of them when
    none are named."""
    keys = sorted(ZIELGRUPPEN) if profiles is None else list(profiles)
    unknown = [key for key in keys if key not in ZIELGRUPPEN]
    if unknown:
        raise discovery.DiscoveryRefused(
            f"unknown profile(s) {unknown}; known: {sorted(ZIELGRUPPEN)}")
    rules = {key: {"categories": list(ZIELGRUPPEN[key].overture_categories),
                   "exclude": list(ZIELGRUPPEN[key].overture_exclude)}
             for key in keys if ZIELGRUPPEN[key].overture_categories}
    if not rules:
        raise discovery.DiscoveryRefused(
            f"none of the profiles {keys} has Overture categories")
    return rules


def released_on(release) -> datetime:
    """The day of a release, from its name: '2026-11-18.0' is 18.11.2026."""
    try:
        day = datetime.strptime(str(release).split(".", 1)[0], "%Y-%m-%d")
    except ValueError:
        raise overture.OvertureError(
            f"cannot read the day of the Overture release {release!r}") from None
    return day.replace(tzinfo=timezone.utc)


def plan(release=None, *, get_json=overture.fetch_json,
         allowed_prefixes=overture.ALLOWED_FILE_PREFIXES, area=GERMANY,
         profiles=None) -> discovery.Job:
    """The run of one release over the area: one step per tile that a file
    of the release covers. The newest release unless one is pinned - and a
    pinned one only while Overture keeps it online."""
    release, release_url = overture._release_and_url(release, get_json)
    released_on(release)
    items = overture._place_items(release_url, get_json)
    rules = profile_rules(profiles)
    allowed = tuple(allowed_prefixes)
    steps, without_file = [], []
    for tile in tiles(area):
        files = sorted(href for bbox, href in items
                       if overture._overlaps(bbox, tile))
        for href in files:
            if not href.startswith(allowed):
                raise overture.OvertureError(
                    f"refusing to read {href}: not one of Overture's own "
                    f"file hosts")
        if files:
            steps.append((tile_key(tile), {
                "release": release, "tile": list(tile), "files": files,
                "profiles": rules}))
        else:
            without_file.append(tile_key(tile))
    planned = {key for key, _ in steps}
    west, south, east, north = area
    missing = [city for city, (lon, lat) in GERMAN_POINTS.items()
               if west <= lon < east and south <= lat < north
               and tile_key(tile_of(lon, lat)) not in planned]
    if missing:
        raise overture.OvertureError(
            f"no file of the Overture release {release} covers "
            f"{', '.join(missing)}: the catalog looks wrong, nothing is read")
    return discovery.Job(SOURCE, release, steps, {
        "release": release, "area": list(area), "tiles": len(steps),
        "tiles_without_file": without_file, "profiles": rules})


# ---------------------------------------------------------- one tile

def _read(files, tile, categories):
    """The places of the tile that carry one of the categories. DuckDB
    skips the row groups of the files that lie outside the tile."""
    sql = (f"SELECT {overture._COLUMNS} FROM read_parquet(?) "
           f"WHERE {_IN_TILE} "
           'AND (list_contains(?::VARCHAR[], taxonomy."primary") '
           "OR list_has_any(taxonomy.hierarchy, ?::VARCHAR[]) "
           "OR list_has_any(taxonomy.alternates, ?::VARCHAR[]))")
    west, south, east, north = tile
    params = [list(files), west, east, south, north, *[list(categories)] * 3]
    con = duckdb.connect()
    try:
        cursor = con.execute(sql, params)
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    except duckdb.Error as error:
        raise overture.OvertureError(
            f"reading the Overture files of tile {tile_key(tile)} failed: "
            f"{error}") from error
    finally:
        con.close()


def _german_address(addresses):
    """-> (postal code or None, address, None) or (None, None, reason)."""
    german, unknown, foreign = [], [], False
    for address in addresses or []:
        address = address or {}
        land = (address.get("country") or "").strip().upper()
        if land == COUNTRY:
            german.append(address)
        elif land:
            foreign = True
        else:
            unknown.append(address)
    for address in german:
        code = discovery.german_postcode(address.get("postcode"))
        if code:
            return code, address, None
    if german:
        return None, german[0], None
    if foreign:
        return None, None, "other_country"
    for address in unknown:
        code = discovery.german_postcode(address.get("postcode"))
        if code:
            return code, address, None
    return None, None, "country_unknown"


def _own_website(websites):
    for site in websites or []:
        site = (site or "").strip()
        domain = discovery.website_domain(site)
        if domain:
            return site, domain
    return None, None


def _plain(address):
    return {field: address.get(field) for field in _ADDRESS_FIELDS
            if address.get(field)}


def _raw(row, name, status, taxonomy, matched, address, release):
    sources = [{"property": s.get("property") or "",
                "dataset": s.get("dataset") or "",
                "license": s.get("license") or "",
                "record_id": s.get("record_id") or ""}
               for s in row.get("sources") or [] if s]
    return {
        "name": name,
        "release": release,
        "version": row.get("version"),
        "confidence": row.get("confidence"),
        "operating_status": status,
        "basic_category": row.get("basic_category") or "",
        "taxonomy": {"primary": taxonomy.get("primary") or "",
                     "hierarchy": list(taxonomy.get("hierarchy") or []),
                     "alternates": list(taxonomy.get("alternates") or [])},
        "profiles": matched,
        "address": _plain(address),
        "addresses": [_plain(a) for a in row.get("addresses") or [] if a],
        "websites": [w for w in row.get("websites") or [] if w],
        "phones": [p for p in row.get("phones") or [] if p],
        "sources": sources,
        "providers": overture._providers(sources),
        "licenses": sorted({s["license"] for s in sources if s["license"]}),
        "lat": round((row["ymin"] + row["ymax"]) / 2, 7),
        "lon": round((row["xmin"] + row["xmax"]) / 2, 7),
    }


def candidates(rows, release, rules):
    """The candidates among the rows read, and the numbers: how many were
    read, kept, and dropped for which reason."""
    fetched = released_on(release)
    dropped = dict.fromkeys(DROP_REASONS, 0)
    per_profile = Counter()
    seen, found = set(), []
    for row in sorted(rows, key=lambda r: str(r.get("id") or "")):
        place_id = (row.get("id") or "").strip()
        if not place_id:
            dropped["no_id"] += 1
            continue
        if place_id in seen:
            dropped["duplicate_id"] += 1
            continue
        seen.add(place_id)
        name = (row.get("name") or "").strip()
        if not name:
            dropped["no_name"] += 1
            continue
        status = row.get("operating_status") or ""
        if status in overture.CLOSED:
            dropped[status] += 1
            continue
        taxonomy = row.get("taxonomy") or {}
        matched = {}
        for profile, rule in rules.items():
            how = overture._match(taxonomy, rule["categories"])
            if how and not overture._excluded(taxonomy, rule["exclude"]):
                matched[profile] = how
        if not matched:
            dropped["excluded_category"] += 1
            continue
        postcode, address, reason = _german_address(row.get("addresses"))
        if reason:
            dropped[reason] += 1
            continue
        url, domain = _own_website(row.get("websites"))
        per_profile.update(matched.keys())
        found.append(discovery.Candidate(
            SOURCE, place_id, domain=domain, url=url, postcode=postcode,
            fetched_at=fetched, crawl=release,
            raw=_raw(row, name, status, taxonomy, matched, address, release)))
    numbers = {"rows_read": len(rows), "kept": len(found),
               "with_domain": sum(1 for c in found if c.domain),
               "with_postcode": sum(1 for c in found if c.postcode),
               "dropped": dropped,
               "profiles": dict(sorted(per_profile.items()))}
    return found, numbers


def read_step(payload) -> tuple:
    """One tile: read it, and turn what it holds into candidates."""
    rules = payload["profiles"]
    categories = sorted({c for rule in rules.values()
                         for c in rule["categories"]})
    rows = _read(payload["files"], payload["tile"], categories)
    return candidates(rows, payload["release"], rules)


step = discovery.register(SOURCE, read_step)
