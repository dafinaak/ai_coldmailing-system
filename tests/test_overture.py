"""Overture Maps Places as a free source for every zone (10.12.2026).

Everything here runs without internet: the Parquet files are small test
files written with the same column types as the real Overture release
(checked on 2026-11-18.0, schema 2.0.0), and the STAC catalog is a fake
with the same link structure as https://stac.overturemaps.org.

What the tests guard, in the order Dafina's order names it:

  zone from config  - circles, postal codes, country and postal format come
                      from pipeline.zonen; a test zone proves a new zone
                      needs config only;
  release           - the newest one from the catalog, a pinned one only to
                      repeat a run, a clear error when it is gone;
  what gets in      - only a postal code from the zone's list, nothing closed,
                      nothing from another country, no excluded category;
  identity          - Facebook & co. are no website (else every such firm
                      becomes "facebook.com"), one firm per kennung;
  nothing invented  - Overture's e-mails are not taken, missing fields stay
                      empty, every record keeps its sources.
"""
import duckdb
import pytest
import requests

from pipeline import zonen
from pipeline.sources import overture

STAC = "https://stac.overturemaps.org"
NEW = "2026-11-18.0"
OLD = "2026-10-21.0"

HANNOVER = (52.3759, 9.7320)
LIST = ["30159", "30169"]
IT = ("information_technology_company", "it_service_and_computer_repair",
      "software_development", "it_consultant")
NOT_IT = ("mobile_phone_repair",)

# Bounding boxes as STAC writes them: [west, south, east, north].
EUROPE_NORTH = (4.5, 51.48, 35.32, 80.5)       # the real item 00011
AMERICAS = (-180.0, -85.0, -74.87, 28.45)      # the real item 00000

SCHEMA = """
    id VARCHAR, version INTEGER, names STRUCT("primary" VARCHAR),
    confidence DOUBLE, websites VARCHAR[], emails VARCHAR[], phones VARCHAR[],
    addresses STRUCT(freeform VARCHAR, locality VARCHAR, postcode VARCHAR,
                     region VARCHAR, country VARCHAR)[],
    sources STRUCT(property VARCHAR, dataset VARCHAR, license VARCHAR,
                   record_id VARCHAR, update_time VARCHAR,
                   confidence DOUBLE)[],
    operating_status VARCHAR, basic_category VARCHAR,
    taxonomy STRUCT("primary" VARCHAR, hierarchy VARCHAR[],
                    alternates VARCHAR[]),
    bbox STRUCT(xmin DOUBLE, xmax DOUBLE, ymin DOUBLE, ymax DOUBLE)
"""


def place(**changes):
    """One Overture place as the release stores it; a test changes only
    what it is about."""
    p = {"id": "ovt-0001", "version": 2, "name": "Nordfalke IT GmbH",
         "confidence": 0.91,
         "websites": ["https://www.nordfalke-it.de/"],
         "emails": ["info@nordfalke-it.de"],
         "phones": ["+495111234567"],
         "addresses": [{"freeform": "Beispielweg 2", "locality": "Hannover",
                        "postcode": "30159", "region": "NI",
                        "country": "DE"}],
         "sources": [{"property": "", "dataset": "meta",
                      "license": "CDLA-Permissive-2.0",
                      "record_id": "1234567890",
                      "update_time": "2026-10-01T00:00:00.000Z",
                      "confidence": 0.91}],
         "operating_status": "open",
         "basic_category": "professional_service",
         "taxonomy": {"primary": "it_consultant",
                      "hierarchy": ["services_and_business",
                                    "professional_service", "it_consultant"],
                      "alternates": None},
         "lat": HANNOVER[0], "lon": HANNOVER[1]}
    p.update(changes)
    return p


def write_places(path, places):
    con = duckdb.connect()
    con.execute(f"CREATE TABLE p ({SCHEMA})")
    for p in places:
        names = None if p["name"] is None else {"primary": p["name"]}
        con.execute("INSERT INTO p VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [p["id"], p["version"], names, p["confidence"],
                     p["websites"], p["emails"], p["phones"], p["addresses"],
                     p["sources"], p["operating_status"], p["basic_category"],
                     p["taxonomy"],
                     {"xmin": p["lon"], "xmax": p["lon"],
                      "ymin": p["lat"], "ymax": p["lat"]}])
    con.execute(f"COPY p TO '{path}' (FORMAT parquet)")
    con.close()
    return str(path)


def fake_stac(items, releases=(OLD, NEW), latest=NEW, mark_latest=True):
    """The catalog the way stac.overturemaps.org links it: root -> release
    -> places -> place collection -> one item per file.
    items: [(item id, [west, south, east, north], file href)]"""
    root_links = [{"rel": "root", "href": f"{STAC}/catalog.json"}]
    for r in releases:
        link = {"rel": "child", "href": f"{STAC}/{r}/catalog.json",
                "title": f"{r} Overture Release"}
        if mark_latest and r == latest:
            link["latest"] = True
        root_links.append(link)
    pages = {f"{STAC}/catalog.json": {"links": root_links}}
    if latest:
        pages[f"{STAC}/catalog.json"]["latest"] = latest
    for r in releases:
        base = f"{STAC}/{r}"
        pages[f"{base}/catalog.json"] = {"links": [
            {"rel": "child", "href": f"{base}/buildings/catalog.json",
             "title": "buildings"},
            {"rel": "child", "href": f"{base}/places/catalog.json",
             "title": "places"}]}
        pages[f"{base}/places/catalog.json"] = {"links": [
            {"rel": "child", "href": f"{base}/places/place/collection.json",
             "title": "place"}]}
        pages[f"{base}/places/place/collection.json"] = {"links": [
            {"rel": "item", "href": f"{base}/places/place/{i}/{i}.json"}
            for i, _, _ in items]}
        for i, bbox, href in items:
            pages[f"{base}/places/place/{i}/{i}.json"] = {
                "id": i, "bbox": list(bbox),
                "assets": {"aws": {"href": href}}}

    def get_json(url):
        if url not in pages:
            raise requests.ConnectionError(f"no route to {url}")
        return pages[url]
    return get_json


def source_with(tmp_path, places, **kwargs):
    """A source whose catalog holds the given places in the file covering
    Hannover, plus a file in the Americas that must never be opened."""
    near = write_places(tmp_path / "part-00011.parquet", places)
    far = str(tmp_path / "part-00000-never-opened.parquet")
    items = [("00000", AMERICAS, far), ("00011", EUROPE_NORTH, near)]
    return overture.OvertureSource(get_json=fake_stac(items),
                                   allowed_prefixes=(str(tmp_path),),
                                   **kwargs)


def search(source, **kwargs):
    args = {"circles": [(HANNOVER, 10.0)], "postcodes": LIST,
            "categories": IT, "exclude": NOT_IT}
    args.update(kwargs)
    return source.search(**args)


# --------------------------------------------------------------- the record

def test_place_becomes_a_firm_in_the_shape_of_the_other_sources(tmp_path):
    source = source_with(tmp_path, [place()])
    firm, = search(source)
    assert firm == {
        "name": "Nordfalke IT GmbH",
        "website": "https://www.nordfalke-it.de/",
        "domain": "nordfalke-it.de",
        "address": "Beispielweg 2, 30159 Hannover",
        "plz": "30159",
        "ort": "Hannover",
        "telefon": "+495111234567",
        "vorhandene_email": "",
        "gf_name_liste": "",
        "categories": ["it_consultant"],
        "ausserhalb_region": False,
        "quellen": ["overture"],
        "quelle": "overture",
        "herkunft_detail": "overture-release 2026-11-18.0 (meta)",
        "lat": 52.3759,
        "lon": 9.732,
        "overture_id": "ovt-0001",
        "overture_version": 2,
        "overture_release": NEW,
        "overture_confidence": 0.91,
        "overture_status": "open",
        "overture_match": "primary:it_consultant",
        "overture_taxonomy": {"primary": "it_consultant",
                              "hierarchy": ["services_and_business",
                                            "professional_service",
                                            "it_consultant"],
                              "alternates": []},
        "overture_basic_category": "professional_service",
        "overture_sources": [{"property": "", "dataset": "meta",
                              "license": "CDLA-Permissive-2.0",
                              "record_id": "1234567890"}],
        "overture_websites": ["https://www.nordfalke-it.de/"],
        "overture_merged_ids": [],
    }


def test_missing_fields_stay_empty_and_nothing_is_made_up(tmp_path):
    bare = place(websites=None, emails=None, phones=None, confidence=None,
                 operating_status=None, basic_category=None, sources=None,
                 addresses=[{"freeform": None, "locality": None,
                             "postcode": "30159", "region": None,
                             "country": None}])
    firm, = search(source_with(tmp_path, [bare]))
    assert firm["website"] == firm["domain"] == firm["telefon"] == ""
    assert firm["address"] == "30159"
    assert firm["ort"] == ""
    assert firm["overture_confidence"] is None
    assert firm["overture_status"] == ""
    assert firm["overture_sources"] == []
    assert firm["herkunft_detail"] == "overture-release 2026-11-18.0"


def test_origin_names_who_delivered_the_place_not_single_fields(tmp_path):
    """Overture also names a source per field. On 10.12.2026 every Hannover
    place carried ('/properties/confidence', 'Overture') - Overture's own
    score, not where the place comes from. The field sources stay in the
    metadata, with the field they cover."""
    def src(prop, dataset, record):
        return {"property": prop, "dataset": dataset,
                "license": "CDLA-Permissive-2.0", "record_id": record,
                "update_time": None, "confidence": None}
    p = place(sources=[src("", "BrightQuery", "333"),
                       src("/properties/operating_status", "BrightQuery", "333"),
                       src("/properties/confidence", "Overture", "")])
    source = source_with(tmp_path, [p])
    firm, = search(source)
    assert firm["herkunft_detail"] == "overture-release 2026-11-18.0 (BrightQuery)"
    assert source.report["datasets"] == {"BrightQuery": 1}
    assert [s["property"] for s in firm["overture_sources"]] == [
        "", "/properties/operating_status", "/properties/confidence"]


def test_address_that_already_holds_the_code_is_not_doubled(tmp_path):
    full = place(addresses=[{"freeform": "Beispielweg 2, 30159 Hannover",
                             "locality": "Hannover", "postcode": "30159",
                             "region": "NI", "country": "DE"}])
    firm, = search(source_with(tmp_path, [full]))
    assert firm["address"] == "Beispielweg 2, 30159 Hannover"


def test_alternate_categories_are_kept_next_to_the_primary(tmp_path):
    shop = place(taxonomy={"primary": "computer_store",
                           "hierarchy": ["shopping", "computer_store"],
                           "alternates": ["it_consultant", "software_development"]})
    firm, = search(source_with(tmp_path, [shop]))
    assert firm["categories"] == ["computer_store", "it_consultant",
                                  "software_development"]
    assert firm["overture_match"] == "alternates:it_consultant"


# ------------------------------------------------- which places are taken

def test_place_matching_through_its_category_path_is_taken(tmp_path):
    """The hierarchy runs from general to specific (schema 2.0.0), so a
    category in it means: the place is that kind or a sub-kind of it."""
    sub = place(taxonomy={"primary": "computer_hardware_repair",
                          "hierarchy": ["services_and_business",
                                        "it_service_and_computer_repair",
                                        "computer_hardware_repair"],
                          "alternates": None})
    firm, = search(source_with(tmp_path, [sub]))
    assert firm["overture_match"] == "hierarchy:it_service_and_computer_repair"


def test_place_outside_the_categories_is_not_read_at_all(tmp_path):
    bakery = place(taxonomy={"primary": "bakery",
                             "hierarchy": ["food_and_drink", "bakery"],
                             "alternates": None})
    source = source_with(tmp_path, [bakery])
    assert search(source) == []
    assert source.report["rows_read"] == 0


@pytest.mark.parametrize("changes, reason", [
    ({"operating_status": "permanently_closed", "confidence": 0.0},
     "permanently_closed"),
    ({"operating_status": "temporarily_closed"}, "temporarily_closed"),
    ({"name": None}, "no_name"),
    ({"taxonomy": {"primary": "mobile_phone_repair",
                   "hierarchy": ["services_and_business",
                                 "it_service_and_computer_repair",
                                 "mobile_phone_repair"],
                   "alternates": None}}, "excluded_category"),
    ({"addresses": [{"freeform": "Ring 1", "locality": "Wien",
                     "postcode": "30159", "region": None,
                     "country": "AT"}]}, "other_country"),
    ({"addresses": None}, "postcode_missing"),
    ({"addresses": [{"freeform": "Weg 1", "locality": "Hannover",
                     "postcode": None, "region": None,
                     "country": "DE"}]}, "postcode_missing"),
    ({"addresses": [{"freeform": "Weg 1", "locality": "Hannover",
                     "postcode": "3015", "region": None,
                     "country": "DE"}]}, "postcode_unreadable"),
    ({"addresses": [{"freeform": "Weg 1", "locality": "Hannover",
                     "postcode": "30161", "region": None,
                     "country": "DE"}]}, "postcode_not_in_list"),
])
def test_place_that_does_not_belong_is_dropped_with_its_reason(
        tmp_path, changes, reason):
    source = source_with(tmp_path, [place(**changes)])
    assert search(source) == []
    dropped = {k: v for k, v in source.report["dropped"].items() if v}
    assert dropped == {reason: 1}


def test_excluded_category_only_among_the_alternates_stays(tmp_path):
    """An IT firm that also repairs phones is still an IT firm."""
    it_firm = place(taxonomy={"primary": "it_consultant",
                              "hierarchy": ["professional_service",
                                            "it_consultant"],
                              "alternates": ["mobile_phone_repair"]})
    firm, = search(source_with(tmp_path, [it_firm]))
    assert firm["overture_match"] == "primary:it_consultant"


def test_code_with_country_prefix_is_read_as_the_listed_code(tmp_path):
    prefixed = place(addresses=[{"freeform": "Beispielweg 2",
                                 "locality": "Hannover",
                                 "postcode": "D-30159", "region": None,
                                 "country": "DE"}])
    firm, = search(source_with(tmp_path, [prefixed]))
    assert firm["plz"] == "30159"


def test_place_without_country_is_judged_by_its_postal_code(tmp_path):
    unknown = place(addresses=[{"freeform": "Beispielweg 2",
                                "locality": "Hannover", "postcode": "30169",
                                "region": None, "country": None}])
    firm, = search(source_with(tmp_path, [unknown]))
    assert firm["plz"] == "30169"


# ---------------------------------------------------------- the search area

def test_search_box_is_the_circle_plus_five_km_and_the_code_decides(tmp_path):
    """12 km north of a 10 km circle is inside the 5 km margin; 17 km is
    not even read. 1 km = 1/111.32 degrees of latitude."""
    twelve_km = place(id="ovt-12km", name="Zwoelf IT",
                      websites=["https://zwoelf-it.de"],
                      lat=HANNOVER[0] + 12 / 111.32)
    seventeen_km = place(id="ovt-17km", name="Siebzehn IT",
                         websites=["https://siebzehn-it.de"],
                         lat=HANNOVER[0] + 17 / 111.32)
    source = source_with(tmp_path, [twelve_km, seventeen_km])
    assert [f["overture_id"] for f in search(source)] == ["ovt-12km"]
    assert source.report["rows_read"] == 1


def test_several_circles_search_each_box_not_the_whole_span(tmp_path):
    """Two 3 km towns 30 km apart: the point between them lies inside the
    span of both boxes but in neither box (3 + 5 = 8 km around each)."""
    town_b = (52.15, 9.95)
    in_a = place(id="ovt-a", name="A IT", websites=["https://a-it.de"])
    in_b = place(id="ovt-b", name="B IT", websites=["https://b-it.de"],
                 lat=town_b[0], lon=town_b[1])
    between = place(id="ovt-mid", name="Mitte IT",
                    websites=["https://mitte-it.de"], lat=52.263, lon=9.841)
    source = source_with(tmp_path, [in_a, in_b, between])
    firms = search(source, circles=[(HANNOVER, 3.0), (town_b, 3.0)])
    assert sorted(f["overture_id"] for f in firms) == ["ovt-a", "ovt-b"]


def test_file_far_from_the_zone_is_never_opened(tmp_path):
    source = source_with(tmp_path, [place()])
    search(source)
    assert source.report["files"] == [str(tmp_path / "part-00011.parquet")]


def test_zone_no_overture_file_covers_is_a_clear_error(tmp_path):
    source = source_with(tmp_path, [place()])
    with pytest.raises(overture.OvertureError, match="covers"):
        search(source, circles=[((-40.0, 100.0), 10.0)])


def test_file_from_a_foreign_host_is_refused_before_any_reading(tmp_path):
    """Refused, not tried: a failed read would name the host as well, so the
    test asks for the refusal itself. The '.invalid' name never resolves -
    even a broken check could not send a request anywhere."""
    items = [("00011", EUROPE_NORTH, "https://files.invalid/p.parquet")]
    source = overture.OvertureSource(get_json=fake_stac(items),
                                     allowed_prefixes=(str(tmp_path),))
    with pytest.raises(overture.OvertureError,
                       match="refusing to read https://files.invalid"):
        search(source)


def test_unreadable_file_is_a_clear_error(tmp_path):
    broken = tmp_path / "part-00011.parquet"
    broken.write_text("not parquet", encoding="utf-8")
    items = [("00011", EUROPE_NORTH, str(broken))]
    source = overture.OvertureSource(get_json=fake_stac(items),
                                     allowed_prefixes=(str(tmp_path),))
    with pytest.raises(overture.OvertureError, match="reading"):
        search(source)


def test_no_categories_is_an_error_before_anything_is_read(tmp_path):
    source = source_with(tmp_path, [place()])
    with pytest.raises(ValueError, match="categor"):
        search(source, categories=())


def test_empty_postal_code_list_is_an_error_not_zero_firms(tmp_path):
    """Without codes every place would fall out as 'not in list' - a zone
    that silently yields nothing."""
    source = source_with(tmp_path, [place()])
    with pytest.raises(ValueError, match="postal code"):
        search(source, postcodes=[])


# ------------------------------------------------------------------ release

def test_newest_release_comes_from_the_catalog(tmp_path):
    firm, = search(source_with(tmp_path, [place()]))
    assert firm["overture_release"] == NEW


def test_pinned_release_repeats_an_earlier_run(tmp_path):
    source = source_with(tmp_path, [place()], release=OLD)
    firm, = search(source)
    assert firm["overture_release"] == OLD
    assert source.report["release"] == OLD


def test_pinned_release_that_is_no_longer_online_is_a_clear_error(tmp_path):
    source = source_with(tmp_path, [place()], release="2026-08-20.0")
    with pytest.raises(overture.OvertureError,
                       match=r"2026-08-20\.0.*2026-10-21\.0, 2026-11-18\.0"):
        search(source)


def test_catalog_without_latest_key_uses_the_release_marked_latest():
    get_json = fake_stac([], latest=NEW)
    del get_json("https://stac.overturemaps.org/catalog.json")["latest"]
    assert overture.resolve_release(None, get_json) == NEW


def test_catalog_that_does_not_answer_is_a_clear_error():
    def get_json(url):
        raise requests.ConnectionError("network down")
    with pytest.raises(overture.OvertureError, match="catalog"):
        overture.resolve_release(None, get_json)


# ------------------------------------------------------- websites, identity

def test_facebook_page_is_no_website_and_is_kept_aside(tmp_path):
    fb = place(websites=["https://www.facebook.com/nordfalke"])
    firm, = search(source_with(tmp_path, [fb]))
    assert firm["website"] == firm["domain"] == ""
    assert firm["overture_websites"] == ["https://www.facebook.com/nordfalke"]


def test_own_website_after_a_platform_link_is_the_website(tmp_path):
    both = place(websites=["https://de-de.facebook.com/nordfalke",
                           "https://www.nordfalke-it.de/"])
    firm, = search(source_with(tmp_path, [both]))
    assert firm["domain"] == "nordfalke-it.de"


def test_two_firms_with_only_a_facebook_page_stay_two_firms(tmp_path):
    a = place(id="ovt-a", name="Alpha EDV",
              websites=["https://www.facebook.com/alpha"])
    b = place(id="ovt-b", name="Beta Systemhaus",
              websites=["https://www.facebook.com/beta"])
    firms = search(source_with(tmp_path, [a, b]))
    assert sorted(f["name"] for f in firms) == ["Alpha EDV", "Beta Systemhaus"]


def test_same_domain_is_one_firm_the_most_confident_place_stays(tmp_path):
    weak = place(id="ovt-0001", confidence=0.6)
    strong = place(id="ovt-0002", confidence=0.95,
                   addresses=[{"freeform": "Andere Str. 5",
                               "locality": "Hannover", "postcode": "30169",
                               "region": None, "country": "DE"}])
    source = source_with(tmp_path, [weak, strong])
    firm, = search(source)
    assert firm["overture_id"] == "ovt-0002"
    assert firm["overture_merged_ids"] == ["ovt-0001"]
    assert source.report["dropped"]["duplicate_identity"] == 1


def test_same_domain_and_same_confidence_keeps_the_lower_id(tmp_path):
    firm, = search(source_with(tmp_path, [place(id="ovt-0009"),
                                          place(id="ovt-0003")]))
    assert firm["overture_id"] == "ovt-0003"


def test_place_in_two_files_counts_once(tmp_path):
    one = write_places(tmp_path / "part-a.parquet", [place()])
    two = write_places(tmp_path / "part-b.parquet", [place()])
    items = [("a", EUROPE_NORTH, one), ("b", EUROPE_NORTH, two)]
    source = overture.OvertureSource(get_json=fake_stac(items),
                                     allowed_prefixes=(str(tmp_path),))
    assert len(search(source)) == 1
    assert source.report["dropped"]["duplicate_id"] == 1


# -------------------------------------------------------------- the report

def test_report_adds_up_and_names_sources_and_licenses(tmp_path):
    kept_meta = place(id="ovt-1")
    kept_fsq = place(id="ovt-2", name="Zweite IT", confidence=0.8,
                     websites=["https://zweite-it.de"],
                     sources=[{"property": "", "dataset": "Foursquare",
                               "license": "Apache-2.0", "record_id": "f-1",
                               "update_time": None, "confidence": None}])
    closed = place(id="ovt-3", name="Zu IT", websites=["https://zu-it.de"],
                   operating_status="permanently_closed")
    foreign = place(id="ovt-4", name="Fremd IT", websites=["https://fremd.de"],
                    addresses=[{"freeform": "Weg 1", "locality": "Celle",
                                "postcode": "29221", "region": None,
                                "country": "DE"}])
    source = source_with(tmp_path, [kept_meta, kept_fsq, closed, foreign])
    firms = search(source)
    report = source.report
    assert report["rows_read"] == 4
    assert report["kept"] == len(firms) == 2
    assert report["rows_read"] == report["kept"] + sum(report["dropped"].values())
    assert report["datasets"] == {"Foursquare": 1, "meta": 1}
    assert report["licenses"] == ["Apache-2.0", "CDLA-Permissive-2.0"]
    assert report["matched_by"] == {"primary:it_consultant": 2}
    assert report["release"] == NEW


# ------------------------------------------------------- zone from config

def _test_zone(monkeypatch, tmp_path):
    """A zone that exists only here: country XY, codes 'two letters, dash,
    three digits'. Nothing in the module may know it."""
    plz_file = tmp_path / "plz-liste-testzone.txt"
    plz_file.write_text("AB-123\nAB-124\n", encoding="utf-8")
    monkeypatch.setattr(zonen, "PLZ_ORDNER", tmp_path)
    monkeypatch.setitem(zonen.ZONEN, "T1", {
        "mitte": (50.0, 10.0), "radius": 10, "stadt": "Testort",
        "plz": plz_file.name, "lauf": "zonaT1-test",
        "land": "XY", "plz_format": "[A-Z]{2}-[0-9]{3}"})
    return "T1"


def test_new_zone_needs_config_only(monkeypatch, tmp_path):
    nummer = _test_zone(monkeypatch, tmp_path)

    def at_zone(pid, name, postcode, country):
        return place(id=pid, name=name, websites=[f"https://{pid}.example"],
                     lat=50.0, lon=10.0,
                     addresses=[{"freeform": "Street 1", "locality": "Test",
                                 "postcode": postcode, "region": None,
                                 "country": country}])
    places = [at_zone("p1", "Space Written", "AB 123", "XY"),
              at_zone("p2", "Not Listed", "AB-999", "XY"),
              at_zone("p3", "Other Country", "AB-124", "DE"),
              at_zone("p4", "No Country", "AB-124", None)]
    data = write_places(tmp_path / "part-x.parquet", places)
    source = overture.OvertureSource(
        get_json=fake_stac([("x", (0.0, 40.0, 20.0, 60.0), data)]),
        allowed_prefixes=(str(tmp_path),))
    # the categories come from the profile (pipeline/zielgruppen.py)
    firms = overture.search_zone(nummer, "it", source=source)
    assert sorted((f["overture_id"], f["plz"]) for f in firms) == [
        ("p1", "AB-123"), ("p4", "AB-124")]
    dropped = {k: v for k, v in source.report["dropped"].items() if v}
    assert dropped == {"postcode_not_in_list": 1, "other_country": 1}
    assert source.report["country"] == "XY"


def test_zone_search_leaves_out_what_the_profile_excludes(monkeypatch,
                                                          tmp_path):
    """The IT profile excludes mobile_phone_repair - also when the search
    goes through the zone and not through hand-given categories."""
    nummer = _test_zone(monkeypatch, tmp_path)
    phone_shop = place(
        id="p-phone", name="Handy Doktor", websites=["https://handy.example"],
        lat=50.0, lon=10.0,
        addresses=[{"freeform": "Street 2", "locality": "Test",
                    "postcode": "AB-123", "region": None, "country": "XY"}],
        taxonomy={"primary": "mobile_phone_repair",
                  "hierarchy": ["services_and_business", "technical_service",
                                "it_service_and_computer_repair",
                                "mobile_phone_repair"],
                  "alternates": None})
    data = write_places(tmp_path / "part-x.parquet", [phone_shop])
    source = overture.OvertureSource(
        get_json=fake_stac([("x", (0.0, 40.0, 20.0, 60.0), data)]),
        allowed_prefixes=(str(tmp_path),))
    assert overture.search_zone(nummer, "it", source=source) == []
    assert source.report["dropped"]["excluded_category"] == 1
