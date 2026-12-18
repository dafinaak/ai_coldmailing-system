"""werkzeuge/zonen-overture.py - Overture for every zone, free (Part C1).

Dafina's order of 10.12.2026: one command reads Overture for one zone or
for all of them, for one profile or for all profiles. The zones come from
pipeline/zonen.py - also those added later - and nothing is overwritten
without a check:

  - a zone whose Overture folder exists is skipped;
  - --neu reads again into a folder with today's date, never over a
    finished folder;
  - a run that stops half way goes on where it stopped;
  - a source that fails leaves nothing half written behind;
  - at the end, one line per zone and profile says what happened.

The Overture source here is a fake that hands out firms and records what
it was asked: no internet, no cost. The zones are invented ("T7", "T8"),
so the tool cannot know them from anywhere but the config.
"""
import importlib.util
import json
from pathlib import Path

import pytest

from pipeline import zielgruppen, zonen
from pipeline.sources import overture

PROJECT = Path(__file__).resolve().parent.parent
TODAY = "2026-12-10"
CODES = ["99101", "99102"]


def load_tool():
    spec = importlib.util.spec_from_file_location(
        "zonen_overture_tool", PROJECT / "werkzeuge" / "zonen-overture.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


@pytest.fixture
def zones(monkeypatch, tmp_path):
    """Two invented zones in all three profile tables - and only them, so
    --alle cannot reach a real zone."""
    plz_dir = tmp_path / "plz"
    plz_dir.mkdir()
    entries = {}
    for number, place in (("T7", (50.0, 10.0)), ("T8", (51.0, 11.0))):
        (plz_dir / f"plz-liste-zona{number}.txt").write_text(
            "\n".join(CODES) + "\n", encoding="utf-8")
        entries[number] = {"mitte": place, "radius": 10.0,
                           "stadt": f"Testort {number}",
                           "plz": f"plz-liste-zona{number}.txt",
                           "lauf": f"zona{number}-testort-2026-12-01"}
    monkeypatch.setattr(zonen, "PLZ_ORDNER", plz_dir)
    monkeypatch.setattr(zonen, "ZONEN_JE_ZIELGRUPPE", {
        "it": dict(entries),
        "prozess": {n: {**e, "lauf": f"zona{n}-prozess-2026-12-01"}
                    for n, e in entries.items()},
        "unternehmensberater": {n: {**e, "lauf": f"zona{n}-ub-2026-12-01"}
                                for n, e in entries.items()},
    })
    return sorted(entries)


@pytest.fixture
def leadquellen(tmp_path):
    root = tmp_path / "laeufe" / "leadquellen"
    root.mkdir(parents=True)
    return root


def firm(name, domain, plz="99101"):
    return {"name": name, "website": f"https://{domain}/", "domain": domain,
            "plz": plz, "quellen": ["overture"], "quelle": "overture",
            "overture_id": f"ovt-{domain}"}


class FakeSource:
    """Stands in for pipeline.sources.overture.OvertureSource: hands out
    firms per search and keeps every question it was asked."""

    def __init__(self, firms=None, fail_on=(), stop_on=()):
        self.firms = firms if firms is not None else [
            firm("Nordfalke IT", "nordfalke.example"),
            firm("Elbe Systemhaus", "elbe.example", "99102")]
        self.fail_on = set(fail_on)      # circle centres that fail
        self.stop_on = set(stop_on)      # circle centres where the run stops
        self.asked = []
        self.report = {}

    def search(self, circles, postcodes, categories, exclude=(),
               country="DE", postcode_format=r"\d{5}"):
        centre = circles[0][0]
        self.asked.append({"circles": circles, "postcodes": list(postcodes),
                           "categories": tuple(categories),
                           "exclude": tuple(exclude), "country": country,
                           "postcode_format": postcode_format})
        if centre in self.stop_on:
            raise KeyboardInterrupt
        if centre in self.fail_on:
            raise overture.OvertureError("catalog did not answer")
        self.report = {"release": "2026-11-18.0", "kept": len(self.firms),
                       "licenses": ["Apache-2.0", "CDLA-Permissive-2.0"],
                       "rows_read": 7, "seconds": 0.1}
        return [dict(f) for f in self.firms]


def run(tool, leadquellen, *args, source=None, today=TODAY):
    return tool.main(list(args), source=source or FakeSource(),
                     leadquellen=leadquellen, today=today)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------ the folder

def test_zone_run_writes_firms_and_meta_into_the_zone_folder(zones,
                                                             leadquellen):
    tool = load_tool()
    source = FakeSource()
    assert run(tool, leadquellen, "--zone=T7", "--zielgruppe=it",
               source=source) == 0

    folder = leadquellen / f"zonaT7-overture-{TODAY}"
    assert read(folder / "firmen.json") == source.firms
    meta = read(folder / "overture-meta.json")
    assert meta["zone"] == "T7"
    assert meta["profile"] == "it"
    assert meta["firms"] == 2
    assert meta["release"] == "2026-11-18.0"
    # the licenses as the data names them - nothing written by hand
    assert meta["licenses"] == ["Apache-2.0", "CDLA-Permissive-2.0"]
    assert meta["started_at"] <= meta["finished_at"]
    assert meta["report"]["rows_read"] == 7
    assert meta["postcodes"] == len(CODES)


def test_search_takes_zone_and_categories_from_the_config(zones,
                                                          leadquellen):
    tool = load_tool()
    source = FakeSource()
    run(tool, leadquellen, "--zone=T8", "--zielgruppe=it", source=source)
    group = zielgruppen.zielgruppe("it")
    assert source.asked == [{
        "circles": [((51.0, 11.0), 10.0)], "postcodes": CODES,
        "categories": tuple(group.overture_categories),
        "exclude": tuple(group.overture_exclude),
        "country": "DE", "postcode_format": zonen.STANDARD_PLZ_FORMAT}]


def test_folder_name_comes_from_the_profile(zones, leadquellen):
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=unternehmensberater")
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=prozess")
    assert sorted(p.name for p in leadquellen.iterdir()) == [
        f"zonaT7-prozess-overture-{TODAY}", f"zonaT7-ub-overture-{TODAY}"]


def test_without_a_profile_every_profile_with_categories_is_read(
        zones, leadquellen):
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7")
    assert sorted(p.name for p in leadquellen.iterdir()) == [
        f"zonaT7-overture-{TODAY}", f"zonaT7-prozess-overture-{TODAY}",
        f"zonaT7-ub-overture-{TODAY}"]


def test_nothing_is_left_as_a_temporary_file(zones, leadquellen):
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    folder = leadquellen / f"zonaT7-overture-{TODAY}"
    assert sorted(p.name for p in folder.iterdir()) == [
        "firmen.json", "overture-meta.json"]


# ---------------------------------------------------- nothing overwritten

def test_existing_folder_of_any_date_is_skipped_untouched(zones,
                                                         leadquellen):
    old = leadquellen / "zonaT7-overture-2026-11-02"
    old.mkdir()
    judged = [{"name": "Alt", "domain": "alt.example", "profil_passt": True}]
    (old / "firmen.json").write_text(json.dumps(judged), encoding="utf-8")
    tool = load_tool()
    source = FakeSource()

    assert run(tool, leadquellen, "--zone=T7", "--zielgruppe=it",
               source=source) == 0
    assert source.asked == []
    assert read(old / "firmen.json") == judged
    assert [p.name for p in leadquellen.iterdir()] == [old.name]


def test_neu_reads_again_into_a_folder_of_today(zones, leadquellen):
    old = leadquellen / "zonaT7-overture-2026-11-02"
    old.mkdir()
    (old / "firmen.json").write_text("[]", encoding="utf-8")
    tool = load_tool()

    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it", "--neu")
    assert read(old / "firmen.json") == []
    assert len(read(leadquellen / f"zonaT7-overture-{TODAY}"
                    / "firmen.json")) == 2


def test_neu_never_overwrites_a_finished_folder_of_today(zones,
                                                        leadquellen):
    today = leadquellen / f"zonaT7-overture-{TODAY}"
    today.mkdir()
    judged = [{"name": "Heute", "domain": "heute.example",
               "profil_passt": False}]
    (today / "firmen.json").write_text(json.dumps(judged), encoding="utf-8")
    tool = load_tool()
    source = FakeSource()

    assert run(tool, leadquellen, "--zone=T7", "--zielgruppe=it", "--neu",
               source=source) == 0
    assert source.asked == []
    assert read(today / "firmen.json") == judged


def test_folder_of_another_profile_does_not_count_as_this_one(zones,
                                                              leadquellen):
    other = leadquellen / "zonaT7-ub-overture-2026-11-02"
    other.mkdir()
    (other / "firmen.json").write_text("[]", encoding="utf-8")
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    assert (leadquellen / f"zonaT7-overture-{TODAY}" / "firmen.json").exists()


# -------------------------------------------------- stops, failures, resume

def test_interrupted_run_goes_on_where_it_stopped(zones, leadquellen):
    tool = load_tool()
    with pytest.raises(KeyboardInterrupt):
        run(tool, leadquellen, "--alle", "--zielgruppe=it",
            source=FakeSource(stop_on={(51.0, 11.0)}))
    assert [p.name for p in leadquellen.iterdir()] == [
        f"zonaT7-overture-{TODAY}"]

    source = FakeSource()
    assert run(tool, leadquellen, "--alle", "--zielgruppe=it",
               source=source) == 0
    # T7 was finished and is not read again; T8 is read now
    assert [a["circles"][0][0] for a in source.asked] == [(51.0, 11.0)]
    assert (leadquellen / f"zonaT8-overture-{TODAY}" / "firmen.json").exists()


def test_meta_without_firms_counts_as_not_done(zones, leadquellen):
    """The meta is written first and the firms last: a stop between the
    two leaves no firmen.json, and the zone is read again."""
    half = leadquellen / f"zonaT7-overture-{TODAY}"
    half.mkdir()
    (half / "overture-meta.json").write_text("{}", encoding="utf-8")
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    assert len(read(half / "firmen.json")) == 2
    assert read(half / "overture-meta.json")["firms"] == 2


def test_stop_while_writing_the_meta_leaves_no_firms_file(monkeypatch, zones,
                                                         leadquellen):
    """The firms come last: whatever stops the writing before them, the
    folder does not count as finished and no tool reads half a zone."""
    tool = load_tool()
    real = tool._write_whole

    def stop_at_meta(path, data):
        if path.name == "overture-meta.json":
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(tool, "_write_whole", stop_at_meta)
    with pytest.raises(OSError):
        run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    assert not list(leadquellen.glob("*/firmen.json"))


def test_folder_of_a_longer_zone_number_is_not_this_zone(zones, leadquellen):
    other = leadquellen / "zonaT70-overture-2026-11-02"
    other.mkdir()
    (other / "firmen.json").write_text("[]", encoding="utf-8")
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    assert (leadquellen / f"zonaT7-overture-{TODAY}" / "firmen.json").exists()


def test_folder_whose_name_does_not_end_in_a_date_is_not_a_run(zones,
                                                               leadquellen):
    """Same rule as pipeline/lauf_ordner.aufloesen: a run folder ends in
    its date. A copy made by hand ("...-overture-test") is no run."""
    copy = leadquellen / "zonaT7-overture-test"
    copy.mkdir()
    (copy / "firmen.json").write_text("[]", encoding="utf-8")
    tool = load_tool()
    run(tool, leadquellen, "--zone=T7", "--zielgruppe=it")
    assert (leadquellen / f"zonaT7-overture-{TODAY}" / "firmen.json").exists()


def test_failed_source_writes_nothing_and_the_run_reports_it(
        zones, leadquellen, capsys):
    tool = load_tool()
    code = run(tool, leadquellen, "--alle", "--zielgruppe=it",
               source=FakeSource(fail_on={(50.0, 10.0)}))
    assert code == 1
    assert [p.name for p in leadquellen.iterdir()] == [
        f"zonaT8-overture-{TODAY}"]
    out = capsys.readouterr().out
    assert "catalog did not answer" in out


def test_profile_without_overture_categories_is_skipped(monkeypatch, zones,
                                                        leadquellen, capsys):
    monkeypatch.setitem(zielgruppen.ZIELGRUPPEN, "prozess", zielgruppen.
                        Zielgruppe(**{**zielgruppen.ZIELGRUPPEN["prozess"].
                                      __dict__, "overture_categories": ()}))
    tool = load_tool()
    source = FakeSource()
    assert run(tool, leadquellen, "--zone=T7", "--zielgruppe=prozess",
               source=source) == 0
    assert source.asked == []
    assert list(leadquellen.iterdir()) == []
    assert "no Overture categories" in capsys.readouterr().out


def test_unknown_zone_stops_before_anything_is_read(zones, leadquellen):
    tool = load_tool()
    source = FakeSource()
    with pytest.raises(SystemExit) as stop:
        run(tool, leadquellen, "--zone=T9", "--zielgruppe=it", source=source)
    assert "T9" in str(stop.value)
    assert source.asked == []


def test_zone_or_alle_is_required(zones, leadquellen):
    tool = load_tool()
    with pytest.raises(SystemExit):
        run(tool, leadquellen, "--zielgruppe=it")


# --------------------------------------------------------- every zone

def test_alle_reads_every_zone_of_the_config_also_one_added_later(
        monkeypatch, zones, leadquellen):
    later = dict(zonen.ZONEN_JE_ZIELGRUPPE["it"]["T8"], stadt="Neu",
                 mitte=(52.0, 12.0))
    monkeypatch.setitem(zonen.ZONEN_JE_ZIELGRUPPE["it"], "T10", later)
    tool = load_tool()
    source = FakeSource()
    run(tool, leadquellen, "--alle", "--zielgruppe=it", source=source)
    assert sorted(p.name for p in leadquellen.iterdir()) == [
        f"zonaT10-overture-{TODAY}", f"zonaT7-overture-{TODAY}",
        f"zonaT8-overture-{TODAY}"]


def test_summary_has_one_line_per_zone_and_profile(zones, leadquellen,
                                                    capsys):
    skipped = leadquellen / "zonaT8-overture-2026-11-02"
    skipped.mkdir()
    (skipped / "firmen.json").write_text("[]", encoding="utf-8")
    tool = load_tool()
    run(tool, leadquellen, "--alle", "--zielgruppe=it")
    out = capsys.readouterr().out
    summary = out[out.index("SUMMARY"):]
    assert "T7" in summary and "read" in summary and "2 firms" in summary
    assert "T8" in summary and "skipped" in summary
    assert "zonaT8-overture-2026-11-02" in summary


def test_release_goes_to_the_source(monkeypatch, zones, leadquellen):
    made = []

    class Recorder(FakeSource):
        def __init__(self, release=None, **kwargs):
            made.append(release)
            super().__init__()

    monkeypatch.setattr(overture, "OvertureSource", Recorder)
    tool = load_tool()
    tool.main(["--zone=T7", "--zielgruppe=it", "--release=2026-10-21.0"],
              leadquellen=leadquellen, today=TODAY)
    assert made == ["2026-10-21.0"]
