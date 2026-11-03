"""Ein Quell-Ordner wird am Muster erkannt, nicht am Datum im Namen.

Die Zonen-Werkzeuge tragen ihre Quell-Ordner mit vollem Datum ein
("zona45-ub-overpass-2026-10-21"). Laeuft die Sammlung ueber
Mitternacht, legt die Kette den Ordner unter dem naechsten Tag an und
der Eintrag zeigt ins Leere - die Liste wird ohne diese Quelle gebaut.
Das ist diese Woche viermal passiert (09.10., 21.10. dreimal).
"""
import json

import pytest

from pipeline.lauf_ordner import aufloesen


def ordner(basis, name, firmen=1):
    d = basis / name
    d.mkdir()
    (d / "firmen.json").write_text(json.dumps([{"name": f"x{i}"}
                                               for i in range(firmen)]))
    return name


@pytest.fixture
def basis(tmp_path):
    return tmp_path


def test_der_ordner_der_da_ist_bleibt(basis):
    ordner(basis, "zona45-ub-overpass-2026-10-21")
    assert aufloesen(["zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-overpass-2026-10-21"]


def test_anderes_datum_wird_gefunden(basis):
    ordner(basis, "zona45-ub-overpass-2026-10-22")
    assert aufloesen(["zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-overpass-2026-10-22"]


def test_der_maps_ordner_zieht_den_overpass_ordner_nicht_an(basis):
    """"zona45-ub-*" passt auch auf "zona45-ub-overpass-..." - darf aber nicht."""
    ordner(basis, "zona45-ub-overpass-2026-10-22")
    assert aufloesen(["zona45-ub-2026-10-21"], basis) == [
        "zona45-ub-2026-10-21"]


def test_ohne_treffer_bleibt_der_name_stehen(basis):
    """Damit fehlende_quellen weiter laut wird, statt still zu schweigen."""
    assert aufloesen(["zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-overpass-2026-10-21"]


def test_ein_ordner_ohne_firmen_json_zaehlt_nicht(basis):
    (basis / "zona45-ub-overpass-2026-10-22").mkdir()
    assert aufloesen(["zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-overpass-2026-10-21"]


def test_bei_mehreren_gewinnt_der_neueste(basis):
    ordner(basis, "zona45-ub-overpass-2026-10-20")
    ordner(basis, "zona45-ub-overpass-2026-10-22")
    assert aufloesen(["zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-overpass-2026-10-22"]


def test_ein_name_ohne_datum_bleibt_wie_er_ist(basis):
    ordner(basis, "zona45-ub-sonderlauf")
    assert aufloesen(["zona45-ub-sonderlauf"], basis) == ["zona45-ub-sonderlauf"]


def test_die_reihenfolge_bleibt(basis):
    ordner(basis, "zona45-ub-2026-10-22")
    ordner(basis, "zona45-ub-overpass-2026-10-22")
    assert aufloesen(["zona45-ub-2026-10-21",
                      "zona45-ub-overpass-2026-10-21"], basis) == [
        "zona45-ub-2026-10-22", "zona45-ub-overpass-2026-10-22"]
