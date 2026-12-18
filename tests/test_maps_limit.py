"""The Maps limit comes from the config, per profile and per zone (Part C3).

Dafina's order of 10.12.2026: the limit that sat in the zone chain as
--kufi=110 becomes config, at least per profile and, where needed, per
zone. Today's value stays the default. The aim: to decide later, for
example, that Maps is used for IT only - without changing code.

    profile   pipeline/zielgruppen.py   maps_kufi (default 110)
    zone      pipeline/zonen.py         "maps_kufi": {"it": 60} - only for
                                        the profile it names

0 means Maps is not used. Apify is never sent a 0: nothing confirms how
the actor reads it (it may mean "no limit"), so the step is left out.

The Apify requests in the tool tests below are fakes: nothing is sent.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

from pipeline import zielgruppen, zone_chain, zonen

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def zone(monkeypatch, tmp_path):
    """An invented zone in all three profile tables."""
    leadquellen = tmp_path / "laeufe" / "leadquellen"
    leadquellen.mkdir(parents=True)
    (leadquellen / "plz-liste-zonaT7.txt").write_text("99101\n",
                                                      encoding="utf-8")
    entry = {"mitte": (50.0, 10.0), "radius": 10.0, "stadt": "Testort",
             "plz": "plz-liste-zonaT7.txt", "lauf": "zonaT7-testort-2026-12-01"}
    tables = {"it": {"T7": dict(entry)},
              "prozess": {"T7": {**entry, "lauf": "zonaT7-prozess-2026-12-01"}},
              "unternehmensberater": {"T7": {**entry,
                                             "lauf": "zonaT7-ub-2026-12-01"}}}
    monkeypatch.setattr(zonen, "PLZ_ORDNER", leadquellen)
    monkeypatch.setattr(zonen, "ZONEN_JE_ZIELGRUPPE", tables)
    return tables


def set_profile_limit(monkeypatch, profile, limit):
    group = zielgruppen.ZIELGRUPPEN[profile]
    monkeypatch.setitem(zielgruppen.ZIELGRUPPEN, profile, zielgruppen.
                        Zielgruppe(**{**group.__dict__, "maps_kufi": limit}))


def set_zone_limit(zone, limits):
    for table in zone.values():
        table["T7"]["maps_kufi"] = limits


# ------------------------------------------------------------- the config

def test_default_is_todays_110_for_every_profile(zone):
    assert zielgruppen.STANDARD_MAPS_KUFI == 110
    for profile in zielgruppen.ZIELGRUPPEN:
        assert zone_chain.maps_limit("T7", profile) == 110


def test_real_profiles_keep_todays_limit():
    """No profile changes the limit until Dafina decides it."""
    for group in zielgruppen.ZIELGRUPPEN.values():
        assert group.maps_kufi == 110


def test_profile_limit_comes_from_the_profile(monkeypatch, zone):
    set_profile_limit(monkeypatch, "unternehmensberater", 60)
    assert zone_chain.maps_limit("T7", "unternehmensberater") == 60
    assert zone_chain.maps_limit("T7", "it") == 110


def test_zone_limit_for_one_profile_wins_over_the_profile(monkeypatch, zone):
    set_profile_limit(monkeypatch, "it", 90)
    set_zone_limit(zone, {"it": 40})
    assert zone_chain.maps_limit("T7", "it") == 40
    assert zone_chain.maps_limit("T7", "prozess") == 110


def test_zero_means_maps_is_not_used(monkeypatch, zone):
    set_profile_limit(monkeypatch, "prozess", 0)
    assert zone_chain.maps_limit("T7", "prozess") == 0
    assert zone_chain.maps_used("T7", "prozess") is False
    assert zone_chain.maps_used("T7", "it") is True


def test_zone_can_turn_maps_back_on_for_its_profile(monkeypatch, zone):
    set_profile_limit(monkeypatch, "prozess", 0)
    set_zone_limit(zone, {"prozess": 30})
    assert zone_chain.maps_used("T7", "prozess") is True
    assert zone_chain.maps_limit("T7", "prozess") == 30


def test_zone_limit_naming_an_unknown_profile_is_an_error(zone):
    """"ub" is the folder part, not the profile: a typo must not leave the
    limit unused in silence."""
    set_zone_limit(zone, {"ub": 40})
    with pytest.raises(ValueError, match="ub"):
        zone_chain.maps_limit("T7", "unternehmensberater")


@pytest.mark.parametrize("bad", ["60", -5, True, 2.5, None])
def test_limit_that_is_not_a_whole_number_is_an_error(monkeypatch, zone, bad):
    set_profile_limit(monkeypatch, "it", bad)
    with pytest.raises(ValueError, match="maps_kufi"):
        zone_chain.maps_limit("T7", "it")


def test_zone_limit_that_is_not_per_profile_is_an_error(zone):
    """A bare number would apply to every profile and silently turn Maps
    back on where a profile has it off - so only the per-profile form."""
    set_zone_limit(zone, 40)
    with pytest.raises(ValueError, match="maps_kufi"):
        zone_chain.maps_limit("T7", "it")


def test_real_zones_have_valid_limits():
    for profile in zielgruppen.ZIELGRUPPEN:
        for number in zonen.zonen_tabelle(profile):
            assert zone_chain.maps_limit(number, profile) >= 0


# ------------------------------------------------------- the Maps tool

def maps_tool(monkeypatch, tmp_path):
    monkeypatch.setattr("pipeline.env.lade_dotenv",
                        lambda *args, **kwargs: None)
    monkeypatch.setenv("APIFY_API_KEY", "test-token-not-real")
    spec = importlib.util.spec_from_file_location(
        "zonen_maps_limit", PROJECT / "werkzeuge" / "zonen-maps.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.PROJEKT = tmp_path

    class NoNetwork:
        def __getattr__(self, name):
            raise AssertionError(f"requests.{name} called in a test")
    tool.requests = NoNetwork()
    return tool


class Started(Exception):
    """Stops the tool at the point where it would ask Apify."""


def start_with(monkeypatch, tool, *args):
    seen = {}

    def lauf_starten(token, nummer, zone, max_usd=None):
        seen["limit"] = tool.KUFI_PER_KERKIM
        seen["payload"] = tool.eingabe(nummer)
        raise Started

    monkeypatch.setattr(tool, "lauf_starten", lauf_starten)
    monkeypatch.setattr(sys, "argv", ["zonen-maps.py", *args])
    with pytest.raises(Started):
        tool.main()
    return seen


def test_tool_without_kufi_takes_the_configured_limit(monkeypatch, zone,
                                                      tmp_path):
    set_zone_limit(zone, {"it": 40})
    tool = maps_tool(monkeypatch, tmp_path)
    seen = start_with(monkeypatch, tool, "--zone=T7", "--zielgruppe=it")
    assert seen["limit"] == 40
    assert seen["payload"]["maxCrawledPlacesPerSearch"] == 40


def test_tool_without_kufi_and_without_config_takes_110(monkeypatch, zone,
                                                        tmp_path):
    tool = maps_tool(monkeypatch, tmp_path)
    seen = start_with(monkeypatch, tool, "--zone=T7", "--zielgruppe=it")
    assert seen["payload"]["maxCrawledPlacesPerSearch"] == 110


def test_explicit_kufi_still_wins(monkeypatch, zone, tmp_path):
    set_zone_limit(zone, {"it": 40})
    tool = maps_tool(monkeypatch, tmp_path)
    seen = start_with(monkeypatch, tool, "--zone=T7", "--zielgruppe=it",
                      "--kufi=70")
    assert seen["payload"]["maxCrawledPlacesPerSearch"] == 70


@pytest.mark.parametrize("bad", ["0", "-3"])
def test_kufi_below_one_is_refused_before_apify_is_asked(monkeypatch, zone,
                                                         tmp_path, bad):
    tool = maps_tool(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", ["zonen-maps.py", "--zone=T7",
                                      f"--kufi={bad}"])
    monkeypatch.setattr(tool, "lauf_starten", lambda *a, **k: pytest.fail(
        "Apify would have been asked"))
    with pytest.raises(SystemExit, match="kufi"):
        tool.main()


def test_profile_with_maps_off_sends_nothing(monkeypatch, zone, tmp_path):
    set_profile_limit(monkeypatch, "prozess", 0)
    tool = maps_tool(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", ["zonen-maps.py", "--zone=T7",
                                      "--zielgruppe=prozess"])
    monkeypatch.setattr(tool, "lauf_starten", lambda *a, **k: pytest.fail(
        "Apify would have been asked"))
    with pytest.raises(SystemExit, match="Maps"):
        tool.main()
