"""A region as the postcodes it stands for (phase 7, V3; 21.12.2026).

Plan: docs/lead-engine-faza7-plan-2026-12-21.md, approved by Dafina on
21.12.2026.

Every way of choosing a region ends in a list of postcodes:

    zone      the postcode list of one zone (pipeline/zonen.py, Oliver's
              lists), the same codes the commands of phases 3-6 take
    codes     a list of postcodes typed or pasted in
    prefix    every postcode that starts with the digits given ("30")
    city      the postcodes of the places with that name
    radius    the postcodes whose middle lies within so many km of a
              postcode or a city
    state     the postcodes of a Bundesland     (GeoNames file only)
    district  the postcodes of a Kreis          (GeoNames file only)

After that the rule of AGENTS.md (10.09.2026) decides, in
lead_engine/search.py: a firm is in the region only through a postcode on
the list that one of its sources gives it. The circle of a radius decides
nothing by itself, just as the square of an Overture tile decides nothing.

A region that comes out empty is refused, never read as "everywhere": an
empty list of codes would let every firm through (the same rule as
lead_engine/impressum_command._codes). "Everywhere" is no region at all,
chosen on purpose.

postcode_area holds the postcodes with their places and where they lie. It
is read from a file by "lead-engine-search.py postcodes": the GeoNames file
of German postcodes (with Bundesland and Kreis; downloaded on the Mac, free,
CC BY 4.0) or the table of the old chain, pipeline/daten/plz_koordinaten.csv
(GeoNames too, without Bundesland and Kreis). Nothing here asks the
internet.
"""
from collections import Counter
import csv
from dataclasses import dataclass, field
import math
from pathlib import Path
import re
from typing import Iterable, Optional

from sqlalchemy import text

MODES = ("zone", "codes", "prefix", "city", "radius", "state", "district")
SOURCES = ("geonames", "plz_koordinaten")
MAX_KM = 300
EARTH_KM = 6371.0
POSTCODE = re.compile(r"^[0-9]{5}$")
PREFIX = re.compile(r"^[0-9]{1,4}$")
_SPLIT = re.compile(r"[\s,;]+")


class RegionRefused(ValueError):
    """The region cannot be turned into postcodes: it is not asked."""


@dataclass(frozen=True)
class Region:
    mode: str
    # The postcodes; with a prefix, the digits every postcode starts with.
    codes: frozenset = field(default_factory=frozenset)
    prefixes: tuple = ()
    # What a city or a radius matched, to be shown.
    places: tuple = ()
    description: str = ""

    def patterns(self) -> list:
        """The prefixes as LIKE patterns."""
        return [f"{prefix}%" for prefix in self.prefixes]

    def holds(self, postcode) -> bool:
        postcode = str(postcode or "").strip()
        return bool(postcode) and (postcode in self.codes or any(
            postcode.startswith(prefix) for prefix in self.prefixes))


# ------------------------------------------------------------- reading

def _plain(value) -> str:
    return " ".join(str(value or "").split())


def _fold(value) -> str:
    return _plain(value).casefold()


def parse(raw) -> Optional[dict]:
    """The region part of a search's filters, checked and cleaned; None for
    no region ("everywhere")."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise RegionRefused("a region is a mode with its values")
    mode = raw.get("mode")
    if mode not in MODES:
        raise RegionRefused(f"unknown kind of region: {mode!r}; "
                            f"one of {', '.join(MODES)}")
    if mode == "zone":
        zone = _plain(raw.get("zone"))
        if not zone:
            raise RegionRefused("which zone?")
        return {"mode": mode, "zone": zone}
    if mode == "codes":
        codes = _codes(raw.get("codes"))
        return {"mode": mode, "codes": sorted(codes)}
    if mode == "prefix":
        prefix = _plain(raw.get("prefix"))
        if not PREFIX.match(prefix):
            raise RegionRefused(
                f"a prefix is one to four digits, not {prefix!r}")
        return {"mode": mode, "prefix": prefix}
    if mode == "city":
        city = _plain(raw.get("city"))
        if not city:
            raise RegionRefused("which city?")
        return {"mode": mode, "city": city}
    if mode == "radius":
        around = _plain(raw.get("around"))
        if not around:
            raise RegionRefused("around which postcode or city?")
        try:
            km = float(str(raw.get("km") or "").replace(",", "."))
        except ValueError:
            raise RegionRefused(f"the radius is a number of km, not "
                                f"{raw.get('km')!r}") from None
        if not 0 < km <= MAX_KM:
            raise RegionRefused(f"the radius is between 1 and {MAX_KM} km")
        return {"mode": mode, "around": around, "km": km}
    value = _plain(raw.get(mode))
    if not value:
        raise RegionRefused(f"which {'Bundesland' if mode == 'state' else 'Kreis'}?")
    return {"mode": mode, mode: value}


def _codes(value) -> set:
    if isinstance(value, (list, tuple, set)):
        words = [str(word).strip() for word in value]
    else:
        words = _SPLIT.split(str(value or ""))
    words = [word for word in words if word]
    wrong = [word for word in words if not POSTCODE.match(word)]
    if wrong:
        raise RegionRefused(
            f"not a German postcode (five digits): {', '.join(wrong[:5])}"
            + (f" and {len(wrong) - 5} more" if len(wrong) > 5 else ""))
    if not words:
        raise RegionRefused("no postcodes given")
    return set(words)


# ---------------------------------------------------------- the codes

_AREAS = """
SELECT postcode, place, state, district, lat, lon FROM postcode_area
WHERE country = 'DE'
"""


def _areas(connection) -> list:
    rows = connection.execute(text(_AREAS)).all()
    if not rows:
        raise RegionRefused(
            "the table of postcodes is empty: read it first with "
            "werkzeuge/lead-engine-search.py postcodes")
    return rows


def _city_rows(rows, city) -> list:
    """The rows whose place is the city, or has it as a word of its own:
    "Dresden" finds "Kreisfreie Stadt Dresden", "Frankfurt" finds
    "Frankfurt am Main" and "Frankfurt (Oder)" - the places found are
    shown, so a wider match is seen, not hidden."""
    wanted = _fold(city)
    word = re.compile(rf"(?<![\w]){re.escape(wanted)}(?![\w])")
    return [row for row in rows if word.search(_fold(row.place))]


def _distance_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_KM * math.asin(math.sqrt(h))


def _middle(rows) -> Optional[tuple]:
    points = [(row.lat, row.lon) for row in rows
              if row.lat is not None and row.lon is not None]
    if not points:
        return None
    return (sum(p[0] for p in points) / len(points),
            sum(p[1] for p in points) / len(points))


def zone_codes_of(zone, profile) -> list:
    """The postcodes of one zone, from its list (on the Mac: laeufe/)."""
    from lead_engine import gap_report
    return gap_report.zone_codes(zone, profile)


def codes_of(connection, raw, profile="it", zone_codes=None) -> Region:
    """The postcodes of a region (filters["region"]). zone_codes(zone,
    profile) gives a zone's list; the tests give their own."""
    region = parse(raw)
    if region is None:
        raise RegionRefused("no region: that is everywhere, not a region")
    mode = region["mode"]
    if mode == "zone":
        from lead_engine.gap_report import GapReportRefused
        reader = zone_codes or zone_codes_of
        try:
            codes = set(reader(region["zone"], profile))
        except (KeyError, FileNotFoundError, ValueError,
                GapReportRefused) as error:
            reason = (error.args[0] if isinstance(error, KeyError)
                      and error.args else error)
            raise RegionRefused(f"zone {region['zone']} ({profile}): "
                                f"{reason}") from error
        if not codes:
            raise RegionRefused(
                f"zone {region['zone']} ({profile}): its list of postcodes "
                f"is empty, and an empty zone never stands for every zone")
        return Region(mode, frozenset(codes),
                      description=f"zone {region['zone']} "
                                  f"({len(codes)} postcodes)")
    if mode == "codes":
        codes = frozenset(region["codes"])
        return Region(mode, codes,
                      description=f"{len(codes)} postcodes given")
    if mode == "prefix":
        return Region(mode, prefixes=(region["prefix"],),
                      description=f"postcodes starting with "
                                  f"{region['prefix']}")
    rows = _areas(connection)
    if mode == "city":
        found = _city_rows(rows, region["city"])
        if not found:
            raise RegionRefused(f"no place called {region['city']!r} in "
                                f"the table of postcodes")
        places = tuple(sorted({row.place for row in found}))
        codes = frozenset(row.postcode for row in found)
        return Region(mode, codes, places=places,
                      description=f"{region['city']}: {len(codes)} postcodes "
                                  f"of {len(places)} places")
    if mode == "radius":
        around = region["around"]
        centre_rows = ([row for row in rows if row.postcode == around]
                       if POSTCODE.match(around)
                       else _city_rows(rows, around))
        centre = _middle(centre_rows)
        if centre is None:
            raise RegionRefused(f"{around!r}: not in the table of "
                                f"postcodes, or without a place on the map")
        found = [row for row in rows if row.lat is not None
                 and row.lon is not None
                 and _distance_km(centre, (row.lat, row.lon))
                 <= region["km"]]
        codes = frozenset(row.postcode for row in found)
        if not codes:
            raise RegionRefused(f"no postcode within {region['km']:g} km "
                                f"of {around}")
        return Region(mode, codes,
                      places=tuple(sorted({row.place for row in found})),
                      description=f"{region['km']:g} km around {around}: "
                                  f"{len(codes)} postcodes")
    column = mode
    if not any(getattr(row, column) for row in rows):
        raise RegionRefused(
            f"the table of postcodes has no "
            f"{'Bundesland' if mode == 'state' else 'Kreis'}: read the "
            f"GeoNames file with werkzeuge/lead-engine-search.py postcodes")
    wanted = _fold(region[mode])
    found = [row for row in rows if _fold(getattr(row, column)) == wanted]
    if not found:
        raise RegionRefused(f"no postcode in {region[mode]!r}")
    codes = frozenset(row.postcode for row in found)
    return Region(mode, codes, places=(region[mode],),
                  description=f"{region[mode]}: {len(codes)} postcodes")


def choices(connection) -> dict:
    """The Bundesländer and Kreise the table knows, for the form."""
    rows = connection.execute(text(
        "SELECT DISTINCT state, district FROM postcode_area "
        "WHERE country = 'DE'")).all()
    return {"states": sorted({row.state for row in rows if row.state}),
            "districts": sorted({row.district for row in rows
                                 if row.district})}


# ------------------------------------------------------------ loading

def read_geonames(path) -> Iterable[dict]:
    """The GeoNames file of postcodes (DE.txt from the postal codes
    download): tab-separated, twelve columns - country, postcode, place,
    then the names and codes of three levels of administration, latitude,
    longitude, accuracy. For Germany the first level is the Bundesland and
    the third the Kreis [assumption, to be looked at with the real file on
    the Mac]; where the third is empty, the second stands in."""
    with Path(path).open(encoding="utf-8", newline="") as handle:
        for line in csv.reader(handle, delimiter="\t",
                               quoting=csv.QUOTE_NONE):
            if len(line) < 11:
                continue
            yield {"country": line[0].strip(), "postcode": line[1].strip(),
                   "place": line[2], "state": line[3],
                   "district": line[7] or line[5],
                   "lat": line[9], "lon": line[10]}


def read_plz_koordinaten(path) -> Iterable[dict]:
    """pipeline/daten/plz_koordinaten.csv of the old chain: plz, ort, lat,
    lon."""
    with Path(path).open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield {"country": "DE", "postcode": row.get("plz", ""),
                   "place": row.get("ort", ""), "state": None,
                   "district": None, "lat": row.get("lat"),
                   "lon": row.get("lon")}


def _number(value) -> Optional[float]:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def clean_rows(rows, counted=None) -> list:
    """The rows worth keeping: German, five digits, a place; each
    (postcode, place) once."""
    counted = Counter() if counted is None else counted
    kept, seen = [], set()
    for row in rows:
        counted["read"] += 1
        country = _plain(row.get("country")).upper() or "DE"
        postcode = _plain(row.get("postcode"))
        place = _plain(row.get("place"))
        if country != "DE":
            counted["skipped_other_country"] += 1
            continue
        if not POSTCODE.match(postcode) or not place:
            counted["skipped_unreadable"] += 1
            continue
        if (postcode, place) in seen:
            counted["skipped_twice"] += 1
            continue
        seen.add((postcode, place))
        kept.append({"country": country, "postcode": postcode,
                     "place": place,
                     "state": _plain(row.get("state")) or None,
                     "district": _plain(row.get("district")) or None,
                     "lat": _number(row.get("lat")),
                     "lon": _number(row.get("lon"))})
    return kept


_INSERT = """
INSERT INTO postcode_area (country, postcode, place, state, district, lat,
                           lon, source)
VALUES (:country, :postcode, :place, :state, :district, :lat, :lon, :source)
"""


def load(connection, rows, source) -> dict:
    """The rows of one file in place of what that file gave before. The
    rows of the other source stay. Returns the numbers."""
    if source not in SOURCES:
        raise RegionRefused(f"unknown source {source!r}")
    counted = Counter()
    kept = clean_rows(rows, counted)
    if not kept:
        raise RegionRefused("the file gave no postcode: nothing is replaced")
    before = connection.scalar(text(
        "SELECT count(*) FROM postcode_area WHERE source = :source"),
        {"source": source})
    connection.execute(text("DELETE FROM postcode_area "
                            "WHERE source = :source"), {"source": source})
    connection.execute(text(_INSERT),
                       [{**row, "source": source} for row in kept])
    counted["stored"] = len(kept)
    counted["replaced"] = before
    counted["postcodes"] = len({row["postcode"] for row in kept})
    counted["states"] = len({row["state"] for row in kept if row["state"]})
    counted["districts"] = len({row["district"] for row in kept
                                if row["district"]})
    return dict(counted)
