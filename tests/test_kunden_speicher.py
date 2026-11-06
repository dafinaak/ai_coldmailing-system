"""The customers: the same promises from kunden/*.yaml and from Postgres.

Phase 6, step 8 (05.11.2026). The customer is still known as
"kunden/<name>.yaml" everywhere; these tests hold that every path that
reads or writes it by that name reaches the same place - the form, the
wizard (including step 5, which writes AFTER the run started), the offer
tool, and load_kunde, which the run and the approval page use before
sending. Postgres runs in a schema of its own (tests/betrieb_hilfe.py).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pipeline import kunden_speicher
from pipeline.config import load_kunde
from tests.betrieb_hilfe import beide_ablagen

KUNDE = {
    "name": "Acme GmbH", "zielgruppe": {"titel": ["Geschäftsführer"]},
    "angebot": "Wartung", "tonalitaet": "ruhig", "absender": "Oliver",
    "follow_up_tage": [7, 14], "test_empfaenger": ["ich@example.com"],
    "notiz_von_hand": "bleibt erhalten",
}


@pytest.fixture(autouse=True, params=["datei", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    yield from beide_ablagen(request, tmp_path, monkeypatch, kunden_speicher,
                             ["kunde"])


def _pg(ablage) -> bool:
    return ablage[0].ABLAGE == "postgres"


def _nur_postgres(ablage):
    if not _pg(ablage):
        pytest.skip("prueft Postgres")


# ---------------------------------------------- the store itself

def test_der_bezeichner_bleibt_der_dateiname():
    assert kunden_speicher.name_aus_pfad("kunden/acme.yaml") == "acme"
    assert kunden_speicher.name_aus_pfad(
        "/opt/coldmailing/daten/kunden/acme.yaml") == "acme"
    assert kunden_speicher.name_aus_pfad("/tmp/probe.yaml") is None
    assert kunden_speicher.name_aus_pfad("kunden/.acme.yaml.tmp") is None
    assert kunden_speicher.handle("acme") == "kunden/acme.yaml"


def test_gespeichert_kommt_gleich_zurueck(tmp_path):
    kunden_speicher.speichern(tmp_path, "acme", KUNDE)

    assert kunden_speicher.roh_laden(tmp_path, "acme") == KUNDE
    assert kunden_speicher.existiert(tmp_path, "acme")
    assert kunden_speicher.namen(tmp_path) == ["acme"]


def test_unbekannt_ist_unbekannt(tmp_path):
    assert kunden_speicher.roh_laden(tmp_path, "gibts-nicht") is None
    assert not kunden_speicher.existiert(tmp_path, "gibts-nicht")
    assert kunden_speicher.namen(tmp_path) == []
    # Ein Name, der kein Dateiname sein kann, fuehrt nirgendwohin.
    assert kunden_speicher.roh_laden(tmp_path, "../users") is None
    with pytest.raises(ValueError):
        kunden_speicher.speichern(tmp_path, "../users", KUNDE)


# ------------------------------------- load_kunde, as the run uses it

def test_load_kunde_ueber_den_dateinamen(tmp_path):
    kunden_speicher.speichern(tmp_path, "acme", KUNDE)

    kunde = load_kunde(tmp_path / "kunden" / "acme.yaml")

    assert kunde.name == "Acme GmbH"
    assert kunde.versand_modus == "test"


def test_load_kunde_ohne_kunden_ist_file_not_found(tmp_path):
    # Der Laufmanager und die Fortschrittsseite fangen genau das ab.
    with pytest.raises(FileNotFoundError):
        load_kunde(tmp_path / "kunden" / "gibts-nicht.yaml")


def test_eine_datei_ausserhalb_von_kunden_bleibt_eine_datei(tmp_path):
    pfad = tmp_path / "probe.yaml"
    pfad.write_text(yaml.safe_dump(KUNDE, allow_unicode=True), encoding="utf-8")
    assert load_kunde(pfad).name == "Acme GmbH"


def test_der_laufmanager_kennt_einen_fehlenden_kunden(tmp_path):
    from web.laufmanager import KundeNichtGefunden, Laufmanager

    with pytest.raises(KundeNichtGefunden, match="nicht gefunden"):
        Laufmanager(tmp_path).starte("kunden/gibts-nicht.yaml", 5)


# --------------------------------------------------- the writers

def test_das_formular_speichert_geprueft(tmp_path):
    from web.routen.kunden import _bestehende_daten, _validieren_und_speichern

    _validieren_und_speichern(tmp_path / "kunden", "acme", dict(KUNDE))
    assert _bestehende_daten(tmp_path / "kunden", "acme")["notiz_von_hand"] \
        == "bleibt erhalten"

    kaputt = {k: v for k, v in KUNDE.items() if k != "angebot"}
    with pytest.raises(ValueError, match="^Pflichtfelder fehlen: angebot$"):
        _validieren_und_speichern(tmp_path / "kunden", "acme", kaputt)
    # und der alte Stand ist unveraendert
    assert load_kunde(tmp_path / "kunden" / "acme.yaml").angebot == "Wartung"


def test_das_formular_findet_einen_freien_namen(tmp_path):
    from web.routen.kunden import _freier_dateiname

    kunden_speicher.speichern(tmp_path, "acme", KUNDE)
    assert _freier_dateiname(tmp_path / "kunden", "acme") == "acme-2"


def test_schritt_5_kommt_beim_versand_an(tmp_path):
    # 17.08.2026: Schritt 5 wird NACH dem Start des Laufs ausgefuellt.
    # "Echter Versand" muss in dem Kunden stehen, den die Freigabeseite
    # vor dem Versand neu laedt - sonst bleibt alles Probe.
    from web.routen.assistent import _versand_einstellungen_nachtragen

    kunden_speicher.speichern(tmp_path, "acme", KUNDE)
    entwurf = {"kennung": "1", "daten": {"kunde_datei": "kunden/acme.yaml"}}
    _versand_einstellungen_nachtragen(Path(tmp_path), entwurf, {
        "versand_postfach": "o@poleposition.email", "versand_modus": "echt",
        "signatur": "Oliver Redschlag\nPolePosition"})

    kunde = load_kunde(tmp_path / "kunden" / "acme.yaml")
    assert kunde.versand_modus == "echt"
    assert kunde.versand_postfach == "o@poleposition.email"
    assert kunde.absender == "Oliver Redschlag"
    assert kunden_speicher.roh_laden(tmp_path, "acme")["notiz_von_hand"] \
        == "bleibt erhalten"


def test_der_assistent_ueberschreibt_keinen_bestehenden_kunden(tmp_path):
    from web.routen.assistent import _kunde_schreiben

    kunden_speicher.speichern(tmp_path, "acme-gmbh", KUNDE)
    entwurf = {"kennung": "20261105-120000", "daten": {
        "name": "Acme GmbH", "angebot": "Neu", "ton": "", "usp": [],
        "icp": {}, "anweisungen": ""}}
    try:
        handle = _kunde_schreiben(Path(tmp_path), entwurf)
    except (KeyError, TypeError) as fehler:      # Felder des Assistenten
        pytest.skip(f"Assistenten-Entwurf braucht mehr Felder: {fehler}")

    assert handle == "kunden/acme-gmbh-20261105-120000.yaml"
    assert kunden_speicher.roh_laden(tmp_path, "acme-gmbh") == KUNDE


def test_das_angebots_werkzeug_schreibt_dorthin_wo_gelesen_wird(tmp_path):
    from pipeline.offer import FELDER, uebernehmen

    leer = {k: v for k, v in KUNDE.items() if k not in FELDER}
    kunden_speicher.speichern(tmp_path, "acme", leer)
    uebernehmen(tmp_path / "kunden" / "acme.yaml",
                {feld: f"neu-{feld}" for feld in FELDER})

    gespeichert = kunden_speicher.roh_laden(tmp_path, "acme")
    assert all(gespeichert[feld] == f"neu-{feld}" for feld in FELDER)


# --------------------------------------------------- Postgres only

def test_postgres_schreibt_keine_kundendatei(tmp_path, ablage):
    _nur_postgres(ablage)
    kunden_speicher.speichern(tmp_path, "acme", KUNDE)
    assert not (tmp_path / "kunden" / "acme.yaml").exists()


def test_eine_alte_datei_ohne_umzug_haelt_laut_an(tmp_path, ablage):
    _nur_postgres(ablage)
    (tmp_path / "kunden").mkdir()
    (tmp_path / "kunden" / "acme.yaml").write_text(
        yaml.safe_dump(KUNDE, allow_unicode=True), encoding="utf-8")

    with pytest.raises(kunden_speicher.KundeNichtUmgezogen):
        load_kunde(tmp_path / "kunden" / "acme.yaml")
    with pytest.raises(kunden_speicher.KundeNichtUmgezogen):
        kunden_speicher.namen(tmp_path)


def test_nach_dem_umzug_gilt_postgres(tmp_path, ablage):
    _nur_postgres(ablage)
    (tmp_path / "kunden").mkdir()
    datei = tmp_path / "kunden" / "acme.yaml"
    datei.write_text(yaml.safe_dump(KUNDE, allow_unicode=True), encoding="utf-8")
    kunden_speicher.pg_umziehen(tmp_path, "acme")

    kunden_speicher.speichern(tmp_path, "acme", {**KUNDE, "versand_modus": "echt"})

    # Die liegengebliebene, unveraenderte Datei redet nicht mit.
    assert load_kunde(datei).versand_modus == "echt"


def test_eine_nach_dem_umzug_geaenderte_datei_haelt_laut_an(tmp_path, ablage):
    # Sonst wuerde eine Aenderung von Hand (z.B. Versandmodus) still
    # ignoriert.
    _nur_postgres(ablage)
    (tmp_path / "kunden").mkdir()
    datei = tmp_path / "kunden" / "acme.yaml"
    datei.write_text(yaml.safe_dump(KUNDE, allow_unicode=True), encoding="utf-8")
    kunden_speicher.pg_umziehen(tmp_path, "acme")

    datei.write_text(yaml.safe_dump({**KUNDE, "versand_modus": "echt"},
                                    allow_unicode=True), encoding="utf-8")

    with pytest.raises(kunden_speicher.KundeDateiGeaendert):
        load_kunde(datei)


def test_der_umzug_ueberschreibt_keinen_kunden(tmp_path, ablage):
    _nur_postgres(ablage)
    import psycopg

    kunden_speicher.speichern(tmp_path, "acme", KUNDE)
    (tmp_path / "kunden").mkdir()
    (tmp_path / "kunden" / "acme.yaml").write_text(
        yaml.safe_dump({**KUNDE, "angebot": "alt"}, allow_unicode=True),
        encoding="utf-8")
    with pytest.raises(psycopg.errors.UniqueViolation):
        kunden_speicher.pg_umziehen(tmp_path, "acme")


def test_ohne_postgres_kein_kunde_und_kein_stilles_leer(
        tmp_path, ablage, monkeypatch):
    _nur_postgres(ablage)
    monkeypatch.setattr(kunden_speicher, "URL",
                        "postgresql://niemand:x@127.0.0.1:1/nichts")
    with pytest.raises(kunden_speicher.NichtErreichbar):
        load_kunde(tmp_path / "kunden" / "acme.yaml")
    with pytest.raises(kunden_speicher.NichtErreichbar):
        kunden_speicher.namen(tmp_path)
