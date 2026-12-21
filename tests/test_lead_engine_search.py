"""Phase 7: the search (lead_engine/search.py; 21.12.2026).

What it promises: only firms ready by their profile; in a region only
through a source's postcode on the list - the Impressum's code alone sets a
firm apart, the Handelsregister's code places nothing; legal form and
keywords as words; per firm the highest head with an address checked
"valid" within 90 days, the ones above named in "Hinweis"; a catch-all
address only on its own sheet, and only when asked. Every firm, person and
address here is invented; the domains end in ".example".
"""
import itertools
import json

import pytest

from lead_engine import profiles, regions, search
from tests.lead_engine_db import (  # noqa: F401
    empty_the_tables, migrated_database)
from tests.lead_engine_people import (  # noqa: F401
    address, days_ago, engine, firm, head, judged, ready, sql)

_IDS = itertools.count(1)


def source(engine, uid, name, postcode=None, raw=None):
    sql(engine, "INSERT INTO source_record (source, source_id, firma_uid, "
                "postcode, raw) VALUES (:source, :id, :uid, :postcode, "
                "CAST(:raw AS jsonb))",
        source=name, id=f"{name}-{next(_IDS)}", uid=uid, postcode=postcode,
        raw=json.dumps(raw or {}))


def a_firm(engine, name, postcode="30159", industry="it", first="Anna",
           last="Muster", status="valid", when=None, role="Geschäftsführer",
           group="managing_director", checked_by="reacher"):
    """A firm ready for "industry", with one head and one address."""
    slug = name.lower().replace(" ", "-")
    uid = firm(engine, name, f"{slug}.example", postcode=postcode)
    if industry:
        ready(engine, uid, industry)
    person = head(engine, uid, first, last, role=role, group=group)
    address(engine, f"{first.lower()}@{slug}.example", uid, person,
            status=status, when=when,
            checked_by=None if status == "unchecked" else checked_by)
    return uid


def find(engine, zone_codes=None, **raw):
    raw.setdefault("profiles", ["it"])
    filters = search.parse_filters(raw)
    with engine.begin() as connection:
        return search.find(connection, filters, zone_codes=zone_codes)


def uids(result, sheet=None):
    return sorted(row.firma_uid for row in result.rows
                  if sheet is None or row.sheet == sheet)


# ------------------------------------------------------------- filters

def test_the_filters_are_checked_and_kept_in_order():
    filters = search.parse_filters({
        "profiles": ["unternehmensberater", "it"],
        "include": "Systemhaus, IT-Service\nsystemhaus",
        "legal_forms": ["GmbH", "UG (haftungsbeschränkt)"],
        "role_groups": ["managing_director", "owner"],
        "region": {"mode": "codes", "codes": "30161 30159"}})
    assert filters.profiles == ("it", "unternehmensberater")
    assert filters.include == ("Systemhaus", "IT-Service")
    assert filters.legal_forms == ("UG (haftungsbeschränkt)", "GmbH")
    assert filters.role_groups == ("owner", "managing_director")
    assert filters.region == {"mode": "codes", "codes": ["30159", "30161"]}
    assert filters.role_mode == "priority" and not filters.catch_all
    assert search.parse_filters(filters.to_json()) == filters


@pytest.mark.parametrize("raw, words", [
    ({}, "at least one profile"),
    ({"profiles": ["it", "maler"]}, "unknown profile"),
    ({"profiles": ["it"], "legal_forms": ["GmbH & Co"]}, "legal form"),
    ({"profiles": ["it"], "role_mode": "some"}, "choosing heads"),
    ({"profiles": ["it"], "role_groups": ["prokurist"]}, "not a role"),
    ({"profiles": ["it"], "include": ",".join(f"w{i}" for i in range(21))},
     "at most 20"),
])
def test_filters_that_cannot_be_read_are_refused(raw, words):
    with pytest.raises(search.SearchRefused, match=words):
        search.parse_filters(raw)


def test_a_wrong_region_is_refused():
    with pytest.raises(regions.RegionRefused):
        search.parse_filters({"profiles": ["it"],
                              "region": {"mode": "codes", "codes": "3015"}})


def test_every_head_group_is_a_head_and_no_prokurist():
    assert "prokurist" not in search.HEAD_ORDER
    assert search.HEAD_ORDER[0] == "owner"
    assert set(search.HEAD_ORDER) <= set(search.roles.HEADS)


# ---------------------------------------------------------- ready rule

def test_only_firms_ready_by_their_profile_are_found(engine):
    good = a_firm(engine, "Netz Muster", first="Anna")
    other = a_firm(engine, "Prozess Muster", industry="prozess",
                   first="Bert")
    seller = a_firm(engine, "Automat Muster", industry=None, first="Cora")
    judged(engine, seller, "it", "yes")
    judged(engine, seller, profiles.AUTOMATION, "no")
    a_firm(engine, "Ungeprueft Muster", industry=None, first="Dora")
    assert uids(find(engine)) == [good]
    assert uids(find(engine, profiles=["it", "prozess"])) == sorted(
        [good, other])


# -------------------------------------------------------------- region

def test_a_firm_is_in_the_region_only_through_a_source(engine):
    region = {"mode": "codes", "codes": "30159 30161"}
    by_osm = a_firm(engine, "Osm Muster", postcode="99999", first="Anna")
    source(engine, by_osm, "osm", "30159")
    # The firm's own code, from the old chain or a map: a source's.
    by_firm = a_firm(engine, "Stamm Muster", first="Bert")
    source(engine, by_firm, "history")
    # The Impressum's code, and the firm's code taken from it: apart.
    by_impressum = a_firm(engine, "Impressum Muster", first="Cora")
    source(engine, by_impressum, "impressum", "30159")
    # The Handelsregister's code places nothing.
    by_register = a_firm(engine, "Register Muster", postcode="99999",
                         first="Dora")
    source(engine, by_register, "dropcontact", "30159")
    # A source elsewhere and the Impressum here: the Impressum's alone.
    elsewhere = a_firm(engine, "Woanders Muster", postcode="99999",
                       first="Emil")
    source(engine, elsewhere, "overture", "10115")
    source(engine, elsewhere, "impressum", "30161")
    # The Impressum's code and a source's other code on the list.
    both = a_firm(engine, "Beides Muster", first="Finn")
    source(engine, both, "impressum", "30159")
    source(engine, both, "overture", "30161")

    result = find(engine, region=region)
    assert uids(result, "send") == sorted([by_osm, by_firm, both])
    assert uids(result, "impressum_only") == sorted([by_impressum,
                                                     elsewhere])
    shown = {row.firma_uid: (row.region_by, row.postcode)
             for row in result.rows}
    assert shown[by_osm] == ("sources", "30159")
    assert shown[both] == ("sources", "30161")
    assert shown[elsewhere] == ("impressum", "30161")
    row = next(r for r in result.rows if r.firma_uid == by_impressum)
    assert row.reason == "PLZ 30159 nur aus dem Impressum"
    assert result.counts["firms_in_region"] == 3
    assert result.counts["firms_only_by_impressum"] == 2


def test_a_prefix_holds_the_codes_that_start_with_it(engine):
    inside = a_firm(engine, "Hannover Muster", postcode="30161", first="Anna")
    a_firm(engine, "Braunschweig Muster", postcode="38100", first="Bert")
    result = find(engine, region={"mode": "prefix", "prefix": "301"})
    assert uids(result) == [inside]


def test_a_zone_of_several_profiles_takes_all_their_lists(engine):
    it = a_firm(engine, "Zone It Muster", postcode="30159", first="Anna")
    berater = a_firm(engine, "Zone Berater Muster", postcode="30161",
                     industry="unternehmensberater", first="Bert")
    lists = {"it": ["30159"], "unternehmensberater": ["30161"]}

    def zone_codes(zone, profile):
        assert zone == "30"
        return lists[profile]
    result = find(engine, zone_codes=zone_codes,
                  profiles=["it", "unternehmensberater"],
                  region={"mode": "zone", "zone": "30"})
    assert uids(result) == sorted([it, berater])
    assert uids(find(engine, zone_codes=zone_codes,
                     region={"mode": "zone", "zone": "30"})) == [it]


def test_an_empty_zone_is_refused_not_everywhere(engine):
    a_firm(engine, "Leer Muster")
    with pytest.raises(regions.RegionRefused, match="empty"):
        find(engine, zone_codes=lambda zone, profile: [],
             region={"mode": "zone", "zone": "30"})


def test_a_merged_firm_brings_its_sources_and_heads(engine):
    main = firm(engine, "Haupt Muster", "haupt-muster.example",
                postcode="99999")
    ready(engine, main)
    part = firm(engine, "Teil Muster", "teil-muster.example",
                postcode="99999", merged_into=main)
    source(engine, part, "osm", "30159")
    person = head(engine, part, "Anna", "Muster")
    address(engine, "anna@teil-muster.example", part, person,
            status="valid", checked_by="reacher")
    result = find(engine, region={"mode": "codes", "codes": "30159"})
    assert [(row.firma_uid, row.address) for row in result.rows] == [
        (main, "anna@teil-muster.example")]
    assert result.rows[0].firm == "Haupt Muster"


# ------------------------------------------------ legal form, keywords

def test_legal_form_and_keywords_are_matched_as_words(engine):
    haus = a_firm(engine, "Muster Systemhaus", first="Anna")
    sql(engine, "UPDATE company SET legal_form = 'GmbH' WHERE firma_uid = "
                ":uid", uid=haus)
    soft = a_firm(engine, "Muster Werkstatt", first="Bert")
    sql(engine, "UPDATE company SET legal_form = 'UG (haftungsbeschränkt)' "
                "WHERE firma_uid = :uid", uid=soft)
    source(engine, soft, "overture", "30159", {"taxonomy": {
        "primary": "software_development", "alternates": ["web_design"]}})
    hausen = a_firm(engine, "Systemhausen Technik", first="Cora")
    source(engine, hausen, "osm", "30159", {"tags": {"office": "it"}})

    assert uids(find(engine, legal_forms=["GmbH"])) == [haus]
    assert uids(find(engine, include="systemhaus")) == [haus]
    assert uids(find(engine, exclude="Software Development")) == sorted(
        [haus, hausen])
    assert uids(find(engine, include="it")) == [hausen]
    assert uids(find(engine, include="web design")) == [soft]


# --------------------------------------------------------------- heads

def test_the_highest_head_with_a_ready_address_and_who_is_above(engine):
    uid = a_firm(engine, "Kopf Muster", first="Max", last="Fuehrer")
    owner = head(engine, uid, "Olga", "Inhaber", role="Inhaberin",
                 group="owner")
    address(engine, "olga@kopf-muster.example", uid, owner)
    gone = head(engine, uid, "Lena", "Weg", left=True, role="Inhaberin",
                group="owner")
    address(engine, "lena@kopf-muster.example", uid, gone, status="valid",
            checked_by="reacher")
    nameless = head(engine, uid, "Nina", None, role="Inhaberin",
                    group="owner")
    address(engine, "nina@kopf-muster.example", uid, nameless,
            status="valid", checked_by="reacher")

    result = find(engine)
    [row] = result.rows
    assert (row.person, row.address) == ("Max Fuehrer",
                                         "max@kopf-muster.example")
    assert row.hints == ["Höher gestellte Person ohne geprüfte E-Mail: "
                         "Olga Inhaber (Inhaberin)"]
    assert result.counts["heads_without_full_name"] == 1
    # Only the owners asked: Olga has no ready address, the firm waits.
    result = find(engine, role_groups=["owner"])
    assert result.rows == []
    [waiting] = result.waiting
    assert (waiting.head, waiting.missing) == ("Olga Inhaber", "unchecked")


def test_all_heads_or_only_the_highest(engine):
    uid = a_firm(engine, "Zwei Muster", first="Max", last="Fuehrer")
    owner = head(engine, uid, "Olga", "Inhaber", role="Inhaberin",
                 group="owner")
    address(engine, "olga@zwei-muster.example", uid, owner, status="valid",
            checked_by="dropcontact")
    assert [row.person for row in find(engine).rows] == ["Olga Inhaber"]
    assert [row.person for row in find(engine, role_mode="all").rows] == [
        "Olga Inhaber", "Max Fuehrer"]


# ------------------------------------------------------------ addresses

def test_only_a_fresh_valid_address_is_ready(engine):
    fresh = a_firm(engine, "Frisch Muster", first="Anna")
    stale = a_firm(engine, "Alt Muster", first="Bert", when=days_ago(100))
    loose = a_firm(engine, "Offen Muster", first="Cora", status="catch_all")
    risky = a_firm(engine, "Riskant Muster", first="Dora", status="risky")
    unchecked = a_firm(engine, "Neu Muster", first="Emil",
                       status="unchecked")
    nobody = firm(engine, "Leer Muster", "leer-muster.example")
    ready(engine, nobody)
    address(engine, "info@leer-muster.example", nobody, status="valid",
            checked_by="reacher")

    result = find(engine)
    assert uids(result) == [fresh]
    missing = {w.firma_uid: w.missing for w in result.waiting}
    assert missing == {stale: "stale", loose: "catch_all",
                       risky: "not_valid", unchecked: "unchecked",
                       nobody: "no_head"}
    result = find(engine, catch_all=True)
    assert uids(result, "send") == [fresh]
    assert uids(result, "catch_all") == [loose]
    row = next(r for r in result.rows if r.sheet == "catch_all")
    assert row.reason.startswith("Catch-all")


def test_the_newest_check_decides_which_address(engine):
    uid = a_firm(engine, "Zwei Adressen", first="Anna", when=days_ago(40),
                 checked_by="dropcontact")
    [person] = sql(engine, "SELECT id FROM person WHERE firma_uid = :uid",
                   uid=uid)
    address(engine, "a.muster@zwei-adressen.example", uid, person.id,
            status="valid", when=days_ago(2), checked_by="reacher")
    [row] = find(engine).rows
    assert (row.address, row.email_checked_by) == (
        "a.muster@zwei-adressen.example", "reacher")
