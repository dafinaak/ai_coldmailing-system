"""Overture Maps Places - a free source for every zone (10.12.2026).

Overture publishes its places (about 90 million worldwide) once a month as
GeoParquet files, listed in a STAC catalog at https://stac.overturemaps.org.
We read them with DuckDB straight from Overture's own storage over HTTPS,
and only the pieces we need: the columns used here, and only the row groups
whose bounding box touches the zone - DuckDB skips the rest with the
statistics in the file footer. No account, no key, no cost.

The zone comes from pipeline.zonen only - circles, postal-code list,
country and postal-code format - so a new zone needs config, no code
(Dafina, 10.12.2026). Nothing zone-specific lives in this module.

What gets in (Dafina's decisions of 10.12.2026):

  - search box: the square around each circle of the zone, widened by
    5 km. The postal code decides who belongs: only a code from the
    zone's list counts, as for every source (AGENTS.md, zone rule);
  - closed places stay out: permanently_closed and temporarily_closed;
  - a place from another country stays out; one without a country is
    judged by its postal code alone;
  - Facebook, Instagram, directories and the like are no website: the
    firm stays without one, else all of them would share the identity
    "facebook.com". The links stay visible in overture_websites;
  - Overture's e-mails are not taken - e-mails come from Dropcontact
    only. The phone number is taken;
  - from here on the firm takes the Maps path: no fusionieren, no merge
    by name and postal code. One firm per kennung, the kennung built as in
    werkzeuge/zona32-lauf.py: (domain or name).lower().

Category matching: a place is taken when one of the profile's categories is
its primary category, lies on its category path (taxonomy.hierarchy, from
general to specific - so sub-kinds count too) or is one of its alternate
categories. It stays out when an excluded category is its primary category
or lies on its path (mobile_phone_repair is a child of
it_service_and_computer_repair). Each firm records how it matched in
overture_match, so the reports can tell the three ways apart.

Releases: the newest one comes from the catalog. A pinned release only
repeats an earlier run, and only while Overture keeps it online (two
releases were online on 10.12.2026). Every record and the report name the
release they came from.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from urllib.parse import urljoin

import duckdb
import requests

from pipeline import zonen
from pipeline.firmen_sammeln import bounding_box
from pipeline.sources.apify_maps import _domain_aus_website
from pipeline.zielgruppen import zielgruppe

STAC_CATALOG = "https://stac.overturemaps.org/catalog.json"

# Only Overture's own storage is read. The file addresses come from the
# catalog and go straight into DuckDB, so a catalog pointing anywhere else
# is refused rather than followed.
ALLOWED_FILE_PREFIXES = (
    "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/release/",
    "https://overturemapswestus2.blob.core.windows.net/release/",
)

SEARCH_MARGIN_KM = 5.0
CLOSED = ("permanently_closed", "temporarily_closed")
USER_AGENT = {"User-Agent": "AI-Coldmailing-Leadsuche/1.0 (internes Tool)"}

# Pages that belong to a platform, not to the firm. Several firms would
# share their domain, and the domain is the firm's identity. The live
# count lists the domains shared most often, so this list grows with
# evidence, not by guessing.
PLATFORM_DOMAINS = (
    # social networks, messengers and link-in-bio pages
    "facebook.com", "fb.com", "fb.me", "instagram.com", "linkedin.com",
    "xing.com", "twitter.com", "x.com", "youtube.com", "youtu.be",
    "tiktok.com", "pinterest.com", "pinterest.de", "linktr.ee",
    "wa.me", "whatsapp.com", "t.me",
    # maps and search engines
    "google.com", "google.de", "goo.gl", "g.page", "bing.com",
    # business directories
    "yelp.com", "yelp.de", "gelbeseiten.de", "dasoertliche.de",
    "dastelefonbuch.de", "11880.com", "golocal.de", "meinestadt.de",
    "cylex.de",
)

DROP_REASONS = ("duplicate_id", "no_name", "permanently_closed",
                "temporarily_closed", "excluded_category", "other_country",
                "postcode_missing", "postcode_unreadable",
                "postcode_not_in_list", "duplicate_identity")

_RELEASE_IN_HREF = re.compile(r"(\d{4}-\d{2}-\d{2}\.\d+)/catalog\.json$")

_COLUMNS = ('id, version, names."primary" AS name, addresses, websites, '
            'phones, taxonomy, basic_category, confidence, operating_status, '
            'sources, bbox.xmin AS xmin, bbox.xmax AS xmax, '
            'bbox.ymin AS ymin, bbox.ymax AS ymax')
_INSIDE = "(bbox.xmin >= ? AND bbox.xmax <= ? AND bbox.ymin >= ? AND bbox.ymax <= ?)"


class OvertureError(RuntimeError):
    """Overture could not be read. Said loudly - never an empty result."""


# ------------------------------------------------------------------ catalog

def fetch_json(url: str) -> dict:
    response = requests.get(url, timeout=30, headers=USER_AGENT)
    response.raise_for_status()
    return response.json()


def _get(get_json, url):
    try:
        return get_json(url)
    except (requests.RequestException, ValueError) as error:
        raise OvertureError(
            f"Overture catalog not reachable ({url}): {error}") from error


def _release_and_url(release, get_json):
    root = _get(get_json, STAC_CATALOG)
    online, marked = {}, []
    for link in root.get("links") or []:
        if link.get("rel") != "child":
            continue
        href = urljoin(STAC_CATALOG, link.get("href") or "")
        found = _RELEASE_IN_HREF.search(href)
        if not found:
            continue
        online[found.group(1)] = href
        if link.get("latest"):
            marked.append(found.group(1))
    names = ", ".join(sorted(online)) or "none"
    if release:
        if release not in online:
            raise OvertureError(
                f"Overture release {release} is not online any more "
                f"(online: {names}). A pinned release only repeats a run "
                f"while Overture keeps it; leave --release out to take the "
                f"newest.")
        return release, online[release]
    newest = root.get("latest") or (marked[0] if marked else None)
    if newest not in online:
        raise OvertureError(
            f"The Overture catalog names no newest release (online: {names}).")
    return newest, online[newest]


def resolve_release(release=None, get_json=fetch_json) -> str:
    """The newest release, or the pinned one if it is still online."""
    return _release_and_url(release, get_json)[0]


def _child(catalog, base_url, name):
    for link in catalog.get("links") or []:
        if link.get("rel") != "child":
            continue
        href = urljoin(base_url, link.get("href") or "")
        if link.get("title") == name or href.split("/")[-2:-1] == [name]:
            return href
    raise OvertureError(f"Overture catalog {base_url} has no part {name!r}")


def _place_items(release_url, get_json):
    """[(bbox [west, south, east, north], file url)] of every places file."""
    places_url = _child(_get(get_json, release_url), release_url, "places")
    collection_url = _child(_get(get_json, places_url), places_url, "place")
    collection = _get(get_json, collection_url)
    items = []
    for link in collection.get("links") or []:
        if link.get("rel") != "item":
            continue
        item_url = urljoin(collection_url, link.get("href") or "")
        item = _get(get_json, item_url)
        assets = item.get("assets") or {}
        href = ((assets.get("aws") or {}).get("href")
                or (assets.get("azure") or {}).get("href"))
        bbox = item.get("bbox") or []
        if not href or len(bbox) != 4:
            raise OvertureError(f"Overture item {item_url} has no file or no bbox")
        items.append((tuple(bbox), href))
    if not items:
        raise OvertureError(f"Overture collection {collection_url} lists no files")
    return items


# -------------------------------------------------------------- search area

def search_boxes(circles, margin_km=SEARCH_MARGIN_KM) -> list:
    """[(west, south, east, north)] - one square per circle of the zone,
    widened by margin_km."""
    boxes = []
    for centre, radius_km in circles:
        south, west, north, east = bounding_box(tuple(centre),
                                                float(radius_km) + margin_km)
        boxes.append((west, south, east, north))
    return boxes


def _overlaps(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _limits(box):
    west, south, east, north = box
    return [west, east, south, north]          # the order of _INSIDE


def _read(files, boxes, categories):
    """The places in the boxes that carry one of the categories. The span of
    all boxes lets DuckDB skip row groups; each box on its own then decides,
    so the land between two towns of a zone is not read."""
    span = (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))
    sql = (f"SELECT {_COLUMNS} FROM read_parquet(?) WHERE {_INSIDE} "
           f"AND ({' OR '.join([_INSIDE] * len(boxes))}) "
           'AND (list_contains(?::VARCHAR[], taxonomy."primary") '
           "OR list_has_any(taxonomy.hierarchy, ?::VARCHAR[]) "
           "OR list_has_any(taxonomy.alternates, ?::VARCHAR[]))")
    params = [list(files), *_limits(span)]
    for box in boxes:
        params.extend(_limits(box))
    params.extend([list(categories)] * 3)
    con = duckdb.connect()
    try:
        cursor = con.execute(sql, params)
        columns = [d[0] for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    except duckdb.Error as error:
        raise OvertureError(f"reading the Overture files failed: {error}") from error
    finally:
        con.close()


# ------------------------------------------------------------- postal codes

def _key(code):
    return re.sub(r"[\s-]", "", code).upper()


class _Postcodes:
    """The zone's codes, and how a code written by Overture maps onto them:
    "30159", "D-30159" and "30159 Hannover" all are 30159; "AB 123" is
    AB-123 in a zone that writes its codes with a dash."""

    def __init__(self, codes, postcode_format):
        self.by_key = {_key(c): c for c in codes}
        self.whole = re.compile(postcode_format)
        self.inside = re.compile(
            rf"(?<![0-9A-Z])(?:{postcode_format})(?![0-9A-Z])")

    def match(self, raw):
        """-> (listed code, None) or (None, drop reason)"""
        text = (raw or "").strip().upper()
        if not text:
            return None, "postcode_missing"
        if _key(text) in self.by_key:
            return self.by_key[_key(text)], None
        valid = bool(self.whole.fullmatch(text))
        for found in self.inside.finditer(text):
            code = self.by_key.get(_key(found.group(0)))
            if code:
                return code, None
            valid = True
        return None, "postcode_not_in_list" if valid else "postcode_unreadable"


def _zone_address(addresses, postcodes, country):
    """-> (code, address, None) or (None, None, reason). The first address
    with a listed code wins; otherwise the first address gives the reason."""
    reasons = []
    for address in addresses or []:
        address = address or {}
        land = (address.get("country") or "").strip().upper()
        if land and land != country:
            reasons.append("other_country")
            continue
        code, reason = postcodes.match(address.get("postcode"))
        if code:
            return code, address, None
        reasons.append(reason)
    return None, None, reasons[0] if reasons else "postcode_missing"


# ---------------------------------------------------------------- the firm

def _match(taxonomy, categories):
    if taxonomy.get("primary") in categories:
        return f"primary:{taxonomy['primary']}"
    for field in ("hierarchy", "alternates"):
        for category in taxonomy.get(field) or []:
            if category in categories:
                return f"{field}:{category}"
    return ""


def _excluded(taxonomy, exclude):
    kinds = set(taxonomy.get("hierarchy") or []) | {taxonomy.get("primary")}
    return bool(kinds & set(exclude))


def _is_platform(domain):
    return any(domain == p or domain.endswith("." + p)
               for p in PLATFORM_DOMAINS)


def _own_website(websites):
    for url in websites or []:
        url = (url or "").strip()
        if url and not _is_platform(_domain_aus_website(url)):
            return url
    return ""


def _address_text(address, code):
    street = (address.get("freeform") or "").strip()
    if street and code in street:       # some sources write it all there
        return street
    town = " ".join(t for t in (code, (address.get("locality") or "").strip())
                    if t)
    return ", ".join(t for t in (street, town) if t)


def _providers(sources):
    """Who delivered the place itself: the sources without a field. Overture
    also names a source per field - every Hannover place carried
    ('/properties/confidence', 'Overture') on 10.12.2026, Overture's own
    score, which says nothing about where the place comes from."""
    return list(dict.fromkeys(s["dataset"] for s in sources
                              if s["dataset"] and not s["property"]))


def _firm(row, name, code, address, match, release):
    taxonomy = row.get("taxonomy") or {}
    sources = [{"property": s.get("property") or "",
                "dataset": s.get("dataset") or "",
                "license": s.get("license") or "",
                "record_id": s.get("record_id") or ""}
               for s in row.get("sources") or [] if s]
    datasets = _providers(sources)
    detail = f"overture-release {release}"
    if datasets:
        detail += f" ({', '.join(datasets)})"
    categories = []
    for category in [taxonomy.get("primary"), *(taxonomy.get("alternates") or [])]:
        if category and category not in categories:
            categories.append(category)
    website = _own_website(row.get("websites"))
    phones = [p for p in row.get("phones") or [] if p]
    return {
        "name": name,
        "website": website,
        "domain": _domain_aus_website(website),
        "address": _address_text(address, code),
        "plz": code,
        "ort": (address.get("locality") or "").strip(),
        "telefon": phones[0] if phones else "",
        "vorhandene_email": "",           # e-mails come from Dropcontact only
        "gf_name_liste": "",
        "categories": categories,
        "ausserhalb_region": False,
        "quellen": ["overture"],
        "quelle": "overture",
        "herkunft_detail": detail,
        "lat": round((row["ymin"] + row["ymax"]) / 2, 7),
        "lon": round((row["xmin"] + row["xmax"]) / 2, 7),
        "overture_id": row["id"],
        "overture_version": row.get("version"),
        "overture_release": release,
        "overture_confidence": row.get("confidence"),
        "overture_status": row.get("operating_status") or "",
        "overture_match": match,
        "overture_taxonomy": {
            "primary": taxonomy.get("primary") or "",
            "hierarchy": list(taxonomy.get("hierarchy") or []),
            "alternates": list(taxonomy.get("alternates") or [])},
        "overture_basic_category": row.get("basic_category") or "",
        "overture_sources": sources,
        "overture_websites": [w for w in row.get("websites") or [] if w],
        "overture_merged_ids": [],
    }


def _one_per_kennung(candidates, dropped):
    """One firm per kennung, as zona32-lauf.py keeps it. Of several places
    of one firm the most confident stays, on a tie the lower id - so the
    choice does not depend on the order DuckDB returns the rows in."""
    groups = {}
    for firm in candidates:
        kennung = (firm["domain"] or firm["name"]).lower()
        groups.setdefault(kennung, []).append(firm)
    firms = []
    for group in groups.values():
        group.sort(key=lambda f: (-(f["overture_confidence"]
                                    if f["overture_confidence"] is not None
                                    else -1.0), f["overture_id"]))
        keep = group[0]
        keep["overture_merged_ids"] = [f["overture_id"] for f in group[1:]]
        dropped["duplicate_identity"] += len(group) - 1
        firms.append(keep)
    firms.sort(key=lambda f: (f["plz"], f["name"].lower(), f["overture_id"]))
    return firms


# ------------------------------------------------------------------ source

class OvertureSource:
    """Reads Overture places for one search area. The catalog is walked once
    per source, so a run over many zones asks it once."""

    def __init__(self, release=None, get_json=fetch_json,
                 allowed_prefixes=ALLOWED_FILE_PREFIXES,
                 margin_km=SEARCH_MARGIN_KM):
        self.pinned = release
        self.get_json = get_json
        self.allowed_prefixes = tuple(allowed_prefixes)
        self.margin_km = margin_km
        self._catalog = None              # (release, [(bbox, file url)])
        self.report = {}

    def _release_items(self):
        if self._catalog is None:
            release, url = _release_and_url(self.pinned, self.get_json)
            self._catalog = (release, _place_items(url, self.get_json))
        return self._catalog

    def _files(self, items, boxes):
        files = []
        for bbox, href in items:
            if not any(_overlaps(bbox, box) for box in boxes):
                continue
            if not href.startswith(self.allowed_prefixes):
                raise OvertureError(
                    f"refusing to read {href}: not one of Overture's own "
                    f"file hosts")
            files.append(href)
        if not files:
            raise OvertureError(
                f"no Overture places file covers the search area {boxes} - "
                f"are the zone's coordinates right?")
        return files

    def search(self, circles, postcodes, categories, exclude=(),
               country=zonen.STANDARD_LAND,
               postcode_format=zonen.STANDARD_PLZ_FORMAT) -> list:
        categories, exclude = tuple(categories), tuple(exclude)
        if not categories:
            raise ValueError(
                "no Overture categories given - a profile without categories "
                "is skipped by the caller, not searched with an empty filter")
        if not postcodes:
            raise ValueError("no postal codes given - every place would fall "
                             "out as 'not in list'")
        started = time.monotonic()
        boxes = search_boxes(circles, self.margin_km)
        release, items = self._release_items()
        files = self._files(items, boxes)
        rows = _read(files, boxes, categories)

        codes = _Postcodes(postcodes, postcode_format)
        country = country.upper()
        dropped = dict.fromkeys(DROP_REASONS, 0)
        seen, candidates = set(), []
        for row in sorted(rows, key=lambda r: str(r.get("id") or "")):
            if row["id"] in seen:
                dropped["duplicate_id"] += 1
                continue
            seen.add(row["id"])
            name = (row.get("name") or "").strip()
            status = row.get("operating_status") or ""
            taxonomy = row.get("taxonomy") or {}
            if not name:
                dropped["no_name"] += 1
                continue
            if status in CLOSED:
                dropped[status] += 1
                continue
            if _excluded(taxonomy, exclude):
                dropped["excluded_category"] += 1
                continue
            code, address, reason = _zone_address(row.get("addresses"),
                                                  codes, country)
            if reason:
                dropped[reason] += 1
                continue
            candidates.append(_firm(row, name, code, address,
                                    _match(taxonomy, categories), release))
        firms = _one_per_kennung(candidates, dropped)

        datasets = Counter(d for f in firms
                           for d in _providers(f["overture_sources"]))
        self.report = {
            "release": release,
            "files": files,
            "boxes": [list(b) for b in boxes],
            "categories": list(categories),
            "exclude": list(exclude),
            "country": country,
            "rows_read": len(rows),
            "kept": len(firms),
            "dropped": dropped,
            "matched_by": dict(sorted(Counter(
                f["overture_match"] for f in firms).items())),
            "datasets": dict(sorted(datasets.items())),
            "licenses": sorted({s["license"] for f in firms
                                for s in f["overture_sources"]
                                if s["license"]}),
            "platform_websites": sum(
                1 for f in firms if any(_is_platform(_domain_aus_website(u))
                                        for u in f["overture_websites"])),
            "seconds": round(time.monotonic() - started, 1),
        }
        return firms


def skip_reason(profile: str) -> str:
    """Why Overture is skipped for a profile - '' when it is not. A profile
    without Overture categories is skipped, not searched with an empty
    filter, so a new profile does not break the zone chain."""
    group = zielgruppe(profile)
    if group.overture_categories:
        return ""
    return (f"Overture skipped for profile '{group.schluessel}' "
            f"({group.name}): no Overture categories in "
            f"pipeline/zielgruppen.py")


def search_zone(zone_number, profile, source=None):
    """Overture places of one zone of one profile: the zone from
    pipeline.zonen, the categories from pipeline.zielgruppen."""
    reason = skip_reason(profile)
    if reason:
        raise ValueError(reason)
    group = zielgruppe(profile)
    source = source or OvertureSource()
    return source.search(
        circles=zonen.kreise(zone_number, profile),
        postcodes=zonen.plz_kodes(zone_number, profile),
        categories=group.overture_categories,
        exclude=group.overture_exclude,
        country=zonen.land(zone_number, profile),
        postcode_format=zonen.plz_format(zone_number, profile))
