"""A region as the postcodes it stands for (phase 7, V3).

Postcodes, places and coordinates here are invented for the test, near
enough to real ones that the distances make sense. No file is downloaded
and nothing outside is asked.
"""
import pytest

from lead_engine import regions
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import engine, one, sql  # noqa: F401

PLACES = [
    # postcode, place, state, district, lat, lon
    ("30159", "Hannover", "Niedersachsen", "Region Hannover", 52.3744, 9.7386),
    ("30855", "Langenhagen", "Niedersachsen", "Region Hannover", 52.4475, 9.7385),
    ("38100", "Braunschweig", "Niedersachsen", "Braunschweig", 52.2647, 10.5237),
    ("01067", "Kreisfreie Stadt Dresden", "Sachsen", "Dresden", 51.0570, 13.7210),
    ("60311", "Frankfurt am Main", "Hessen", "Frankfurt", 50.1109, 8.6821),
    ("15230", "Frankfurt (Oder)", "Brandenburg", "Frankfurt (Oder)", 52.3412, 14.5492),
    ("30161", "Hannoversch Münden Test", None, None, None, None),
]


def _load(engine, source="geonames", places=PLACES):
    rows = [{"country": "DE", "postcode": p, "place": place, "state": state,
             "district": district, "lat": lat, "lon": lon}
            for p, place, state, district, lat, lon in places]
    with engine.begin() as connection:
        return regions.load(connection, rows, source)


def _region(engine, raw, **kwargs):
    with engine.connect() as connection:
        return regions.codes_of(connection, raw, **kwargs)


# ------------------------------------------------------------- reading

def test_no_region_is_none_and_never_an_empty_list():
    assert regions.parse(None) is None
    assert regions.parse({}) is None


@pytest.mark.parametrize("raw, message", [
    ({"mode": "planet"}, "unknown kind"),
    ({"mode": "codes", "codes": "30159, 3015"}, "3015"),
    ({"mode": "codes", "codes": " , "}, "no postcodes"),
    ({"mode": "prefix", "prefix": "30a"}, "one to four digits"),
    ({"mode": "prefix", "prefix": "30159"}, "one to four digits"),
    ({"mode": "radius", "around": "30159", "km": "0"}, "between 1"),
    ({"mode": "radius", "around": "30159", "km": "301"}, "between 1"),
    ({"mode": "radius", "around": "30159", "km": "far"}, "number of km"),
    ({"mode": "radius", "around": "", "km": "10"}, "around which"),
    ({"mode": "zone", "zone": " "}, "which zone"),
    ({"mode": "state", "state": ""}, "which Bundesland"),
    ({"mode": "district", "district": ""}, "which Kreis"),
])
def test_a_region_that_cannot_be_read_is_refused(raw, message):
    with pytest.raises(regions.RegionRefused, match=message):
        regions.parse(raw)


def test_postcodes_may_come_with_commas_spaces_and_lines():
    parsed = regions.parse({"mode": "codes",
                            "codes": "30159, 30161;30163\n 30165 "})

    assert parsed == {"mode": "codes",
                      "codes": ["30159", "30161", "30163", "30165"]}


def test_a_radius_takes_a_comma_for_the_decimal_point():
    assert regions.parse({"mode": "radius", "around": "Hannover",
                          "km": "12,5"})["km"] == 12.5


# ---------------------------------------------------------- the codes

def test_a_zone_is_its_list_of_postcodes(engine):
    asked = []

    def zone_codes(zone, profile):
        asked.append((zone, profile))
        return ["30159", "30161"]

    region = _region(engine, {"mode": "zone", "zone": "30"},
                     profile="prozess", zone_codes=zone_codes)

    assert region.codes == {"30159", "30161"}
    assert asked == [("30", "prozess")]
    assert "zone 30" in region.description


def test_a_zone_without_its_list_on_this_machine_is_refused(engine):
    def missing(zone, profile):
        raise FileNotFoundError("laeufe/leadquellen/zona30.txt")

    with pytest.raises(regions.RegionRefused, match="zona30.txt"):
        _region(engine, {"mode": "zone", "zone": "30"}, zone_codes=missing)


def test_a_zone_with_an_empty_list_is_refused_not_read_as_everywhere(engine):
    with pytest.raises(regions.RegionRefused, match="never stands for"):
        _region(engine, {"mode": "zone", "zone": "30"},
                zone_codes=lambda zone, profile: [])


def test_postcodes_given_are_the_region(engine):
    region = _region(engine, {"mode": "codes", "codes": "30159 30855"})

    assert region.codes == {"30159", "30855"}
    assert region.holds("30855") and not region.holds("30856")


def test_a_prefix_holds_every_postcode_that_starts_with_it(engine):
    region = _region(engine, {"mode": "prefix", "prefix": "30"})

    assert region.patterns() == ["30%"]
    assert region.holds("30159") and region.holds("30999")
    assert not region.holds("31000")


def test_a_city_is_found_as_a_word_of_the_place(engine):
    _load(engine)

    dresden = _region(engine, {"mode": "city", "city": "dresden"})
    frankfurt = _region(engine, {"mode": "city", "city": "Frankfurt"})

    assert dresden.codes == {"01067"}
    assert dresden.places == ("Kreisfreie Stadt Dresden",)
    # Both Frankfurts are found, and both are shown.
    assert frankfurt.codes == {"60311", "15230"}
    assert frankfurt.places == ("Frankfurt (Oder)", "Frankfurt am Main")


def test_part_of_a_word_is_not_a_city(engine):
    _load(engine)

    with pytest.raises(regions.RegionRefused, match="no place called"):
        _region(engine, {"mode": "city", "city": "Hann"})


def test_a_radius_takes_the_postcodes_whose_middle_lies_within_it(engine):
    _load(engine)

    near = _region(engine, {"mode": "radius", "around": "30159", "km": 25})
    far = _region(engine, {"mode": "radius", "around": "Hannover", "km": 60})

    # Langenhagen lies about 8 km off, Braunschweig about 55 km.
    assert near.codes == {"30159", "30855"}
    assert far.codes == {"30159", "30855", "38100"}
    assert "25 km around 30159" in near.description


def test_a_radius_around_an_unknown_place_is_refused(engine):
    _load(engine)

    with pytest.raises(regions.RegionRefused, match="not in the table"):
        _region(engine, {"mode": "radius", "around": "Atlantis", "km": 10})


def test_a_bundesland_and_a_kreis_need_the_geonames_file(engine):
    _load(engine, "plz_koordinaten",
          [(p, place, None, None, lat, lon)
           for p, place, _s, _d, lat, lon in PLACES])

    with pytest.raises(regions.RegionRefused, match="GeoNames"):
        _region(engine, {"mode": "state", "state": "Niedersachsen"})


def test_a_bundesland_and_a_kreis_are_their_postcodes(engine):
    _load(engine)

    state = _region(engine, {"mode": "state", "state": "niedersachsen"})
    district = _region(engine, {"mode": "district",
                                "district": "Region Hannover"})

    assert state.codes == {"30159", "30855", "38100"}
    assert district.codes == {"30159", "30855"}


def test_without_the_table_of_postcodes_a_city_is_refused(engine):
    with pytest.raises(regions.RegionRefused, match="read it first"):
        _region(engine, {"mode": "city", "city": "Hannover"})


def test_the_choices_for_the_form(engine):
    _load(engine)

    with engine.connect() as connection:
        found = regions.choices(connection)

    assert found["states"] == ["Brandenburg", "Hessen", "Niedersachsen",
                               "Sachsen"]
    assert "Region Hannover" in found["districts"]


# ------------------------------------------------------------ loading

def test_loading_a_file_again_replaces_only_its_own_rows(engine):
    _load(engine, "plz_koordinaten", PLACES[:2])
    _load(engine, "geonames", PLACES[:3])

    numbers = _load(engine, "geonames", PLACES[3:5])

    assert numbers["stored"] == 2 and numbers["replaced"] == 3
    assert one(engine, "SELECT count(*) FROM postcode_area "
                       "WHERE source = 'plz_koordinaten'") == 2
    assert {row.postcode for row in sql(
        engine, "SELECT postcode FROM postcode_area "
                "WHERE source = 'geonames'")} == {"01067", "60311"}


def test_unreadable_and_foreign_rows_are_left_out_and_counted(engine):
    rows = [
        {"country": "DE", "postcode": "30159", "place": "Hannover"},
        {"country": "DE", "postcode": "30159", "place": "Hannover"},
        {"country": "DE", "postcode": "3015", "place": "Kurz"},
        {"country": "DE", "postcode": "30160", "place": " "},
        {"country": "AT", "postcode": "10100", "place": "Wien"},
    ]
    with engine.begin() as connection:
        numbers = regions.load(connection, rows, "geonames")

    assert numbers["stored"] == 1
    assert numbers["skipped_twice"] == 1
    assert numbers["skipped_unreadable"] == 2
    assert numbers["skipped_other_country"] == 1


def test_a_file_without_a_postcode_replaces_nothing(engine):
    _load(engine)

    with pytest.raises(regions.RegionRefused, match="nothing is replaced"):
        with engine.begin() as connection:
            regions.load(connection, [{"postcode": "x", "place": "y"}],
                         "geonames")

    assert one(engine, "SELECT count(*) FROM postcode_area") == len(PLACES)


def test_the_geonames_file_is_read_with_its_bundesland_and_kreis(tmp_path):
    path = tmp_path / "DE.txt"
    path.write_text(
        "DE\t30159\tHannover\tNiedersachsen\tNI\t\t\tRegion Hannover\t"
        "03241\t52.3744\t9.7386\t6\n"
        "DE\t01067\tDresden\tSachsen\tSN\tDresden Bezirk\t00\t\t\t"
        "51.057\t13.721\t4\n", encoding="utf-8")

    rows = list(regions.read_geonames(path))

    assert rows[0] == {"country": "DE", "postcode": "30159",
                       "place": "Hannover", "state": "Niedersachsen",
                       "district": "Region Hannover", "lat": "52.3744",
                       "lon": "9.7386"}
    # Without the third level the second stands in.
    assert rows[1]["district"] == "Dresden Bezirk"


def test_the_table_of_the_old_chain_is_read_without_bundesland(tmp_path):
    path = tmp_path / "plz_koordinaten.csv"
    path.write_text("plz,ort,lat,lon\n30159,Hannover,52.37,9.73\n",
                    encoding="utf-8")

    (row,) = regions.read_plz_koordinaten(path)

    assert row["postcode"] == "30159" and row["state"] is None
