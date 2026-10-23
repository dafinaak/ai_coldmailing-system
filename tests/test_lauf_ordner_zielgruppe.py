"""Die Sammel-Ordner einer Zone gehoeren je einer Zielgruppe.

Am 21.10.2026 nahm die Zonen-Excel von Zone 8 alle Ordner, die mit
"zona8-" anfangen: 1.581 Firmen aus drei Profilen in einer Liste.
"""
import pytest

from pipeline.lauf_ordner import gehoert_zu, quell_ordner

# So liegen die Ordner von Muenchen (Zone 8) wirklich auf der Platte.
MUENCHEN = [
    "zona8-muenchen-2026-10-08",
    "zona8-overpass-2026-10-08",
    "zona8-prozess-2026-10-15",
    "zona8-prozess-overpass-2026-10-16",
    "zona8-ub-2026-10-21",
    "zona8-ub-overpass-2026-10-21",
]


def test_it_bekommt_nur_die_eigenen_ordner():
    assert quell_ordner(MUENCHEN, "8", "it") == [
        "zona8-muenchen-2026-10-08", "zona8-overpass-2026-10-08"]


def test_prozess_bekommt_nur_die_eigenen_ordner():
    assert quell_ordner(MUENCHEN, "8", "prozess") == [
        "zona8-prozess-2026-10-15", "zona8-prozess-overpass-2026-10-16"]


def test_unternehmensberater_bekommt_nur_die_eigenen_ordner():
    assert quell_ordner(MUENCHEN, "8", "unternehmensberater") == [
        "zona8-ub-2026-10-21", "zona8-ub-overpass-2026-10-21"]


def test_jeder_ordner_gehoert_genau_einer_zielgruppe():
    """Keiner faellt durch, keiner zaehlt doppelt."""
    gezaehlt = [sum(gehoert_zu(o, "8", g)
                    for g in ("it", "prozess", "unternehmensberater"))
                for o in MUENCHEN]
    assert gezaehlt == [1] * len(MUENCHEN)


@pytest.mark.parametrize("gruppe", ["it", "prozess", "unternehmensberater"])
def test_zone_45_zieht_die_ordner_von_452_nicht_mit(gruppe):
    """"zona452-..." faengt mit "zona45" an - der Bindestrich trennt."""
    fremde = ["zona452-ub-2026-10-21", "zona452-overpass-2026-10-21",
              "zona452-prozess-2026-10-15"]
    assert quell_ordner(fremde, "45", gruppe) == []


def test_zone_452_bekommt_ihre_eigenen():
    assert quell_ordner(["zona452-ub-2026-10-21", "zona45-ub-2026-10-21"],
                        "452", "unternehmensberater") == [
        "zona452-ub-2026-10-21"]


def test_eine_andere_zone_gehoert_nie_dazu():
    assert quell_ordner(["zona9-muenchen-2026-10-08"], "8", "it") == []
