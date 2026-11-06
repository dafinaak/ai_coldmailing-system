"""Der zuletzt gesehene Dropcontact-Guthabenstand.

Die Gefahr hier ist nicht, dass die Zahl fehlt - sondern dass sie
selbstsicher falsch dasteht. Deshalb: nie raten, nie ohne Zeitpunkt,
und ein Schreibfehler darf niemals einen bezahlten Lauf mitreissen.
"""
import json

import pytest

from pipeline.guthaben import merken, stand, verbrauch, verlauf
from pipeline.sources.dropcontact import DropcontactSource
from tests.betrieb_hilfe import beide_ablagen
from tests.test_dropcontact import FakeResponse, FakeSession


# Phase 6, step 6b (05.11.2026): every test here runs against the files
# AND against Postgres. The assertions are the old ones, untouched; only
# where the balance is kept changes. Two tests are about the file itself
# (a broken file, a half-written file) and run on the file only.
@pytest.fixture(autouse=True, params=["datei", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    from pipeline import guthaben
    yield from beide_ablagen(request, tmp_path, monkeypatch, guthaben,
                             ["dropcontact_guthaben"])


def _nur_datei(ablage):
    modul, _ = ablage
    if modul.ABLAGE != "datei":
        pytest.skip("prueft die Datei selbst")


def test_ohne_gesehene_zahl_gibt_es_keine(tmp_path):
    assert stand(tmp_path) is None


def test_gemerkter_stand_kommt_mit_zeitpunkt_zurueck(tmp_path):
    merken(187, tmp_path)

    ergebnis = stand(tmp_path)

    assert ergebnis["credits_left"] == 187
    assert ergebnis["stand_text"] != "unbekannt"


def test_neuer_stand_ersetzt_den_alten(tmp_path):
    merken(200, tmp_path)
    merken(150, tmp_path)

    assert stand(tmp_path)["credits_left"] == 150


def test_unsinnige_werte_werden_nicht_gemerkt(tmp_path):
    merken(None, tmp_path)
    merken("viele", tmp_path)

    assert stand(tmp_path) is None


def test_kaputte_datei_gilt_als_unbekannt(tmp_path, ablage):
    _nur_datei(ablage)
    merken(100, tmp_path)
    (tmp_path / "dropcontact-guthaben.json").write_text("{kaputt")

    assert stand(tmp_path) is None


def test_keine_halbe_datei(tmp_path, ablage):
    _nur_datei(ablage)
    merken(100, tmp_path)

    assert list(tmp_path.glob("*.tmp")) == []
    json.loads((tmp_path / "dropcontact-guthaben.json").read_text())


def test_dropcontact_merkt_sich_den_stand_beim_abgeben(tmp_path, monkeypatch):
    # Der Wert kommt als Beiprodukt jeder angenommenen Anfrage - genau so
    # soll er auch eingesammelt werden, ohne eigene Abfrage.
    monkeypatch.chdir(tmp_path)
    session = FakeSession([FakeResponse(200, {
        "error": False, "request_id": "r1", "success": True, "credits_left": 42})])
    quelle = DropcontactSource("key", session=session, batch_wartezeit=0)

    quelle.batch_abgeben([{"first_name": "Anna", "last_name": "Muster",
                           "website": "https://a.de"}])

    assert stand(tmp_path)["credits_left"] == 42


# --- Verbrauch je Auftrag (Jira AP-216, 10.09.2026) -----------------------
# Bis hier wusste das Projekt nur den LETZTEN Stand. Was ein einzelner
# Lauf gekostet hat, stand nirgends. Dropcontact rechnet erst beim
# Bearbeiten ab ("pay on success"), also zeigt der Stand beim Abgeben
# eines Auftrags das Guthaben VOR ihm - und der Stand beim naechsten
# Auftrag das Guthaben danach. Die Anzahl gefundener Mails ist dafuer
# kein Ersatz: am 03.09.2026 kosteten 7 Mails 20 Credits.


def test_jeder_gesehene_stand_kommt_in_den_verlauf(tmp_path):
    merken(200, tmp_path, request_id="r1")
    merken(150, tmp_path, request_id="r2")

    assert [(e["request_id"], e["credits_left"]) for e in verlauf(tmp_path)] \
        == [("r1", 200), ("r2", 150)]


def test_verbrauch_ist_der_abstand_zum_naechsten_auftrag(tmp_path):
    merken(200, tmp_path, request_id="r1")
    merken(150, tmp_path, request_id="r2")
    merken(150, tmp_path, request_id="r3")

    assert verbrauch("r1", tmp_path) == 50
    assert verbrauch("r2", tmp_path) == 0


def test_verbrauch_bleibt_offen_solange_nichts_danach_kam(tmp_path):
    # Der letzte Auftrag ist erst bekannt, wenn der naechste abgegeben
    # wird - bis dahin ist die Antwort ehrlich "offen", nicht 0.
    merken(200, tmp_path, request_id="r1")

    assert verbrauch("r1", tmp_path) is None
    assert verbrauch("gibt-es-nicht", tmp_path) is None


def test_aufgeladenes_guthaben_ist_kein_negativer_verbrauch(tmp_path):
    # Zwischen zwei Auftraegen wurde nachgekauft: der Abstand sagt dann
    # nichts ueber den Auftrag - lieber offen als eine falsche Zahl.
    merken(100, tmp_path, request_id="r1")
    merken(600, tmp_path, request_id="r2")

    assert verbrauch("r1", tmp_path) is None


def test_dropcontact_kennt_seinen_letzten_stand(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    session = FakeSession([FakeResponse(200, {
        "error": False, "request_id": "r1", "success": True, "credits_left": 42})])
    quelle = DropcontactSource("key", session=session, batch_wartezeit=0)

    quelle.batch_abgeben([{"first_name": "Anna", "last_name": "Muster",
                           "website": "https://a.de"}])

    assert quelle.credits_left == 42
    assert verlauf(tmp_path)[-1]["request_id"] == "r1"


def test_fehlende_zahl_stoert_den_lauf_nicht(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    session = FakeSession([FakeResponse(200, {
        "error": False, "request_id": "r1", "success": True})])
    quelle = DropcontactSource("key", session=session, batch_wartezeit=0)

    request_id, _ = quelle.batch_abgeben([{"first_name": "Anna",
                                           "last_name": "Muster",
                                           "website": "https://a.de"}])

    assert request_id == "r1"
    assert stand(tmp_path) is None


# --- Postgres only (step 6b) -----------------------------------------------

def _nur_postgres(ablage):
    modul, _ = ablage
    if modul.ABLAGE != "postgres":
        pytest.skip("prueft Postgres")


def test_postgres_schreibt_keine_datei_mehr(tmp_path, ablage):
    # Zwei Buecher waeren genau das, was dieser Schritt abschafft.
    _nur_postgres(ablage)
    merken(100, tmp_path, request_id="r1")

    assert list(tmp_path.iterdir()) == []
    assert stand(tmp_path)["credits_left"] == 100


def test_der_letzte_stand_ist_die_letzte_zeile_des_verlaufs(tmp_path, ablage):
    _nur_postgres(ablage)
    merken(300, tmp_path, request_id="r1")
    merken(250, tmp_path, request_id="r2")

    assert stand(tmp_path)["credits_left"] == verlauf(tmp_path)[-1]["credits_left"] == 250


def test_ohne_postgres_ist_der_stand_unbekannt_und_der_lauf_geht_weiter(
        tmp_path, ablage, monkeypatch):
    # Der Wert bewacht nichts - er ist eine Notiz neben einer Zahl. Ein
    # bezahlter Auftrag darf an ihm nicht scheitern, und "unbekannt" ist
    # die ehrliche Antwort, wenn niemand gefragt werden kann.
    modul, _ = ablage
    _nur_postgres(ablage)
    monkeypatch.setattr(modul, "URL",
                        "postgresql://niemand:x@127.0.0.1:1/nichts")

    merken(100, tmp_path, request_id="r1")      # wirft nicht

    assert stand(tmp_path) is None
    assert verlauf(tmp_path) == []
    assert verbrauch("r1", tmp_path) is None
