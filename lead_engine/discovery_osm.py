"""Phase 3, step 3: OpenStreetMap for all of Germany, from one file
(20.12.2026).

Plan: docs/lead-engine-faza3-plan-2026-12-18.md, step 3, approved by Dafina
on 20.12.2026.

The file is Geofabrik's extract of Germany (germany-latest.osm.pbf from
https://download.geofabrik.de/europe/, about 4.5 GB [assumption]), read here
with osmium, free. The extract's moment comes from its header
(osmosis_replication_timestamp, which Geofabrik writes). A file without it
is refused: a row's date says which reading is newer.

What gets in (V3): an object - node, way or relation - with a name and the
OSM tag of a profile (osm_merkmale in pipeline/zielgruppen.py: office=it for
IT, office=consulting for both consulting profiles), as the old chain's
Overpass search takes them. Kept with it, as the object has them: its tags,
among them the website, the address and the postal code; and for a node its
point - a way's or a relation's point would need the points of every node
of Germany in memory.

Stays out:

- an object without a name;
- a closed one: a tag under disused: or was:, OSM's prefixes for what is
  no longer there;
- one whose addr:country names another country. The extract is Germany's;
  an object without addr:country stays in;
- e-mail addresses: none is kept, the e-mail comes from our engine
  (AGENTS.md), as with Overture;
- Facebook and the like as website: the firm stays without one
  (lead_engine/discovery.py).

The row: source "osm", source_id "node/123", "way/45" or "relation/6" (an
OSM id is unique within its type and stays with the object), crawl the
extract's moment, fetched_at the same, postcode the German code of
addr:postcode.

One run per extract, one step per file: Germany is one file. A newer
extract replaces a row; an older one leaves it (lead_engine/discovery.py).
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path

import osmium

from lead_engine import discovery
from pipeline.zielgruppen import ZIELGRUPPEN

SOURCE = "osm"
COUNTRY = "DE"
CLOSED_PREFIXES = ("disused:", "was:")
WEBSITE_TAGS = ("website", "contact:website")
DATE_IN_HEADER = "osmosis_replication_timestamp"
TYPES = {"n": "node", "w": "way", "r": "relation"}
DROP_REASONS = ("no_name", "closed", "other_country")


class OsmError(discovery.DiscoveryRefused):
    """The extract cannot be read as it should. Said loudly - never an empty
    result."""


# -------------------------------------------------------------- the run

def profile_rules(profiles=None) -> dict:
    """{profile: [[key, value], ...]}: the OSM tags of the profiles
    (pipeline/zielgruppen.py); all profiles when none are named."""
    keys = sorted(ZIELGRUPPEN) if profiles is None else list(profiles)
    unknown = [key for key in keys if key not in ZIELGRUPPEN]
    if unknown:
        raise discovery.DiscoveryRefused(
            f"unknown profile(s) {unknown}; known: {sorted(ZIELGRUPPEN)}")
    rules = {key: [list(pair) for pair in ZIELGRUPPEN[key].osm_merkmale]
             for key in keys if ZIELGRUPPEN[key].osm_merkmale}
    if not rules:
        raise discovery.DiscoveryRefused(
            f"none of the profiles {keys} has OSM tags")
    return rules


def extract_moment(path) -> str:
    """The moment of an extract, from its header, as Geofabrik writes it:
    '2026-12-17T21:20:02Z'."""
    try:
        header = osmium.FileProcessor(str(path)).header
        moment = header.get(DATE_IN_HEADER, "")
    except RuntimeError as error:
        raise OsmError(f"{path} cannot be read as an OSM file: {error}") \
            from error
    if not moment:
        raise OsmError(f"{Path(path).name} has no {DATE_IN_HEADER} in its "
                       f"header: without the extract's date nobody can tell "
                       f"which reading is newer. Geofabrik's extracts have "
                       f"it.")
    _parsed(moment)
    return moment


def _parsed(moment) -> datetime:
    try:
        when = datetime.fromisoformat(moment.replace("Z", "+00:00"))
    except ValueError:
        raise OsmError(f"cannot read the extract's moment {moment!r}") \
            from None
    if when.tzinfo is None:
        raise OsmError(f"the extract's moment {moment!r} has no time zone")
    return when


def plan(files, profiles=None) -> discovery.Job:
    """The run of one extract: one step per file. All files of a run are of
    the same moment."""
    paths = [Path(f) for f in files]
    if not paths:
        raise OsmError("no OSM file given")
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise OsmError(f"not on disk: {', '.join(missing)}")
    moments = {p.name: extract_moment(p) for p in paths}
    if len(set(moments.values())) != 1:
        raise OsmError(f"the files are of different moments {moments}: one "
                       f"run reads one extract")
    moment = next(iter(moments.values()))
    rules = profile_rules(profiles)
    steps = [(p.name, {"file": str(p.resolve()), "extract": moment,
                       "profiles": rules}) for p in paths]
    return discovery.Job(SOURCE, moment, steps, {
        "extract": moment, "files": [p.name for p in paths],
        "bytes": sum(p.stat().st_size for p in paths), "profiles": rules})


# ------------------------------------------------------------ one file

def _own_website(tags):
    for key in WEBSITE_TAGS:
        for site in (tags.get(key) or "").split(";"):
            site = site.strip()
            domain = discovery.website_domain(site)
            if domain:
                return site, domain
    return None, None


def _candidate(obj, moment, fetched, rules, numbers):
    kind = TYPES[obj.type_str()]
    tags = {tag.k: tag.v for tag in obj.tags}
    numbers["objects"] += 1
    name = (tags.get("name") or "").strip()
    country = (tags.get("addr:country") or "").strip().upper()
    reason = None
    if not name:
        reason = "no_name"
    elif any(key.startswith(CLOSED_PREFIXES) for key in tags):
        reason = "closed"
    elif country and country != COUNTRY:
        reason = "other_country"
    if reason:
        numbers["dropped"][reason] += 1
        return None
    matched = {}
    for profile, pairs in rules.items():
        for key, value in pairs:
            if tags.get(key) == value:
                matched[profile] = f"{key}={value}"
                break
    url, domain = _own_website(tags)
    point = {}
    if obj.is_node() and obj.location.valid():
        point = {"lat": round(obj.location.lat, 7),
                 "lon": round(obj.location.lon, 7)}
    raw = {"name": name, "type": kind, "id": obj.id, "extract": moment,
           "profiles": matched,
           "tags": {key: value for key, value in sorted(tags.items())
                    if "email" not in key},
           **point}
    numbers["kept"] += 1
    numbers["types"][kind] += 1
    numbers["profiles"].update(matched.keys())
    return discovery.Candidate(
        SOURCE, f"{kind}/{obj.id}", domain=domain, url=url,
        postcode=discovery.german_postcode(tags.get("addr:postcode")),
        fetched_at=fetched, crawl=moment, raw=raw)


def read_step(payload) -> tuple:
    """One file: the objects with a profile's tag, as candidates."""
    path = Path(payload["file"])
    if not path.is_file():
        raise OsmError(f"{path} is not on disk any more")
    moment = payload["extract"]
    if extract_moment(path) != moment:
        raise OsmError(f"{path.name} is not the extract of {moment} any "
                       f"more: start a new run for the new file")
    fetched, rules = _parsed(moment), payload["profiles"]
    pairs = sorted({tuple(pair) for pairs in rules.values()
                    for pair in pairs})
    numbers = {"objects": 0, "kept": 0, "dropped": dict.fromkeys(
        DROP_REASONS, 0), "types": Counter(), "profiles": Counter()}
    found = []
    try:
        objects = osmium.FileProcessor(str(path)).with_filter(
            osmium.filter.TagFilter(*pairs))
        for obj in objects:
            candidate = _candidate(obj, moment, fetched, rules, numbers)
            if candidate is not None:
                found.append(candidate)
    except RuntimeError as error:
        raise OsmError(f"reading {path} failed: {error}") from error
    numbers["with_domain"] = sum(1 for c in found if c.domain)
    numbers["with_postcode"] = sum(1 for c in found if c.postcode)
    numbers["types"] = dict(sorted(numbers["types"].items()))
    numbers["profiles"] = dict(sorted(numbers["profiles"].items()))
    return found, numbers


step = discovery.register(SOURCE, read_step)
