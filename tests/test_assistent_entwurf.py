"""The wizard's saved state.

The promise made to the user is: whatever you typed survives. These
tests hold that promise to the two ways it breaks - losing values
between steps, and a crash landing a half-written file on disk.
"""
import json

import pytest

from pipeline import assistent_entwurf as entwurf
from tests.betrieb_hilfe import beide_ablagen


# Phase 6, step 6d (05.11.2026): every test runs against the files AND
# against Postgres. The old assertions are untouched; three of them are
# about the file itself and run on the file only.
@pytest.fixture(autouse=True, params=["datei", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    yield from beide_ablagen(request, tmp_path, monkeypatch, entwurf,
                             ["entwurf"])


def _nur(ablage, welche):
    if ablage[0].ABLAGE != welche:
        pytest.skip(f"prueft nur die Ablage {welche!r}")


def test_neuer_entwurf_liegt_sofort_auf_der_platte(tmp_path, ablage):
    _nur(ablage, "datei")
    neu = entwurf.anlegen(tmp_path)

    assert (tmp_path / "entwuerfe" / f"{neu['kennung']}.json").exists()
    assert neu["schritt"] == 1
    assert neu["daten"] == {}


def test_werte_ueberleben_den_naechsten_schritt(tmp_path):
    neu = entwurf.anlegen(tmp_path)

    entwurf.schritt_speichern(tmp_path, neu["kennung"], 1,
                              {"name": "IT-Partner", "sprache": "de"})
    entwurf.schritt_speichern(tmp_path, neu["kennung"], 2, {"usp": ["schnell"]})
    geladen = entwurf.laden(tmp_path, neu["kennung"])

    assert geladen["daten"]["name"] == "IT-Partner"      # Schritt 1 noch da
    assert geladen["daten"]["usp"] == ["schnell"]
    assert geladen["schritt"] == 2


def test_zurueckgehen_vergisst_nicht_wie_weit_man_war(tmp_path):
    # Wer von Schritt 4 auf 2 zurueckspringt, soll wieder vorwaerts
    # klicken koennen, ohne alles neu auszufuellen.
    neu = entwurf.anlegen(tmp_path)
    entwurf.schritt_speichern(tmp_path, neu["kennung"], 4, {"a": 1})

    zurueck = entwurf.schritt_speichern(tmp_path, neu["kennung"], 2, {"b": 2})

    assert zurueck["schritt"] == 2
    assert zurueck["hoechster_schritt"] == 4
    assert zurueck["daten"] == {"a": 1, "b": 2}


def test_unbekannter_entwurf_sagt_es_verstaendlich(tmp_path):
    with pytest.raises(FileNotFoundError, match="neu starten"):
        entwurf.schritt_speichern(tmp_path, "gibtsnicht", 1, {})


def test_schritt_ausserhalb_der_sechs_wird_abgelehnt(tmp_path):
    neu = entwurf.anlegen(tmp_path)

    with pytest.raises(ValueError, match="gibt es nicht"):
        entwurf.schritt_speichern(tmp_path, neu["kennung"], 9, {})


def test_kaputter_entwurf_gilt_als_weg_statt_als_fehler(tmp_path, ablage):
    _nur(ablage, "datei")
    neu = entwurf.anlegen(tmp_path)
    (tmp_path / "entwuerfe" / f"{neu['kennung']}.json").write_text("{kaputt")

    assert entwurf.laden(tmp_path, neu["kennung"]) is None


def test_speichern_hinterlaesst_keine_halbe_datei(tmp_path, ablage):
    _nur(ablage, "datei")
    neu = entwurf.anlegen(tmp_path)
    entwurf.schritt_speichern(tmp_path, neu["kennung"], 1, {"x": "y"})

    ordner = tmp_path / "entwuerfe"
    assert list(ordner.glob("*.tmp")) == []
    json.loads((ordner / f"{neu['kennung']}.json").read_text())


def test_entwuerfe_kommen_neueste_zuerst(tmp_path):
    entwurf.anlegen(tmp_path, kennung="20260810-100000")
    entwurf.anlegen(tmp_path, kennung="20260812-100000")
    entwurf.anlegen(tmp_path, kennung="20260811-100000")

    kennungen = [e["kennung"] for e in entwurf.alle(tmp_path)]

    assert kennungen == ["20260812-100000", "20260811-100000", "20260810-100000"]


def test_loeschen_raeumt_auf(tmp_path):
    neu = entwurf.anlegen(tmp_path)

    assert entwurf.loeschen(tmp_path, neu["kennung"]) is True
    assert entwurf.laden(tmp_path, neu["kennung"]) is None
    assert entwurf.loeschen(tmp_path, neu["kennung"]) is False


def test_kennung_kann_keine_fremden_dateien_treffen(tmp_path):
    # "../users.yaml" darf nicht aus dem Entwurfsordner herausfuehren.
    with pytest.raises(ValueError, match="Ungültige"):
        entwurf.laden(tmp_path, "../../")


# --- found 05.11.2026 on the real folder ---------------------------------

def test_die_firmenliste_eines_laufs_ist_kein_entwurf(tmp_path, ablage):
    # web/routen/assistent.py legt <kennung>-firmen.json in denselben
    # Ordner. alle() las sie als Entwurf und brach an der ersten Liste ab.
    _nur(ablage, "datei")
    entwurf.anlegen(tmp_path, kennung="20260810-100000")
    (tmp_path / "entwuerfe" / "20260810-100000-firmen.json").write_text(
        json.dumps([{"domain": "a.de"}]), encoding="utf-8")

    assert [e["kennung"] for e in entwurf.alle(tmp_path)] == ["20260810-100000"]
    assert entwurf.laden(tmp_path, "20260810-100000-firmen") is None


def test_gleiche_sekunde_gleiche_reihenfolge(tmp_path, ablage, monkeypatch):
    # Zwei Entwuerfe aus derselben Sekunde: die Kennung entscheidet, nicht
    # das Dateisystem (auf dem Mac und unter Windows verschieden).
    for kennung in ("b", "c", "a"):
        entwurf.anlegen(tmp_path, kennung=kennung)
        e = entwurf.laden(tmp_path, kennung)
        e["angelegt"] = "2026-11-05T12:00:00"
        entwurf.speichern(tmp_path, e)

    assert [e["kennung"] for e in entwurf.alle(tmp_path)] == ["c", "b", "a"]


# --- Postgres only (step 6d) ---------------------------------------------

def test_postgres_schreibt_keine_datei_mehr(tmp_path, ablage):
    _nur(ablage, "postgres")
    neu = entwurf.anlegen(tmp_path)
    entwurf.schritt_speichern(tmp_path, neu["kennung"], 1, {"x": "y"})

    assert not (tmp_path / "entwuerfe" / f"{neu['kennung']}.json").exists()
    assert entwurf.laden(tmp_path, neu["kennung"])["daten"] == {"x": "y"}


def test_ohne_postgres_ist_der_entwurf_nicht_einfach_weg(
        tmp_path, ablage, monkeypatch):
    # None hiesse fuer den Assistenten "geloescht, neu anfangen" - und das
    # waere gelogen, solange der Entwurf in der Datenbank liegt.
    _nur(ablage, "postgres")
    neu = entwurf.anlegen(tmp_path)
    monkeypatch.setattr(entwurf, "URL",
                        "postgresql://niemand:x@127.0.0.1:1/nichts")

    with pytest.raises(entwurf.betrieb_pg.NichtErreichbar):
        entwurf.laden(tmp_path, neu["kennung"])


def test_umzug_laesst_geaendert_stehen(tmp_path, ablage):
    _nur(ablage, "postgres")
    alt = {"kennung": "20260812-134742", "angelegt": "2026-08-12T13:47:42",
           "geaendert": "2026-08-12T14:00:00", "schritt": 4,
           "hoechster_schritt": 4, "daten": {"name": "Test"}}

    entwurf.pg_uebernehmen([alt])

    assert entwurf.laden(tmp_path, alt["kennung"]) == alt
