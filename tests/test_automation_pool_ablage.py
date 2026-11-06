"""Where the paid automation judgements live: file and Postgres alike.

Phase 6, step 6e (05.11.2026). tests/test_automation_klassifikation.py
holds what the judgements MEAN; this file holds that both storages keep
them the same way. Every Postgres test runs in a schema of its own
(tests/betrieb_hilfe.py) - the real pool holds 4.964 paid judgements.
"""
from __future__ import annotations

import json

import pytest

import pipeline.automation_klassifikation as klass
from tests.betrieb_hilfe import beide_ablagen

# Captured at import, before tests/conftest.py replaces `laden` for the
# suite with "every unknown firm is harmless". Here the real one is the
# subject.
ECHT_LADEN = klass.laden

ZWEI = {
    "robo.de": {"name": "Robo GmbH", "offers_automation_services": "yes",
                "automation_check_reason": "RPA",
                "automation_check_source": "webseite+ki",
                "automation_checked_at": "2026-08-20T18:00:00"},
    "frag.de": {"name": "Frag GmbH", "offers_automation_services": "uncertain",
                "automation_check_reason": "Webseite nicht lesbar",
                "automation_check_source": "keine-webseite",
                "automation_checked_at": "2026-08-20T18:01:00"},
}


@pytest.fixture(autouse=True, params=["datei", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    monkeypatch.setattr(klass, "laden", ECHT_LADEN)
    yield from beide_ablagen(request, tmp_path, monkeypatch, klass,
                             ["automation_urteil"])


def _nur(ablage, welche):
    if ablage[0].ABLAGE != welche:
        pytest.skip(f"prueft nur die Ablage {welche!r}")


def _sammlung(daten_dir, firmen):
    ziel = daten_dir / "laeufe" / "leadquellen" / "s1"
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / "firmen.json").write_text(json.dumps(firmen), encoding="utf-8")


class _KI:
    def __init__(self):
        self.fragen = 0

    def frage(self, system, prompt):
        self.fragen += 1
        if "robo.de" in prompt:
            return '{"einstufung": "automation", "belege": "RPA"}'
        return '{"einstufung": "keine_automation"}'


class _NieKI:
    def frage(self, system, prompt):
        raise AssertionError("KI darf hier nicht gefragt werden")


def _seite(url, max_zeichen=8000):
    return f"Seite {url}"


# ------------------------------------------------- the contract, both

def test_leerer_pool(tmp_path):
    assert klass.laden(tmp_path) == {}


def test_was_gespeichert_wird_kommt_gleich_zurueck(tmp_path):
    klass._speichern(tmp_path, ZWEI)
    assert klass.laden(tmp_path) == ZWEI


def test_ein_neues_urteil_ersetzt_das_alte(tmp_path):
    klass._speichern(tmp_path, ZWEI)
    neu = {**ZWEI["frag.de"], "offers_automation_services": "no",
           "automation_check_reason": "jetzt lesbar"}
    klass._speichern(tmp_path, {**ZWEI, "frag.de": neu}, {"frag.de": neu})

    assert klass.laden(tmp_path)["frag.de"] == neu
    assert klass.laden(tmp_path)["robo.de"] == ZWEI["robo.de"]


def test_klassifizieren_speichert_und_nimmt_ohne_neue_kosten_wieder_auf(
        tmp_path):
    _sammlung(tmp_path, [
        {"name": "Robo GmbH", "domain": "robo.de", "website": "https://robo.de"},
        {"name": "Sauber GmbH", "domain": "sauber.de",
         "website": "https://sauber.de"},
        {"name": "Ohne Web", "domain": "ohne.de"},
    ])
    ki = _KI()
    klass.klassifizieren(tmp_path, ki=ki, fetch=_seite, log=lambda *_: None)

    gespeichert = klass.laden(tmp_path)
    assert {k: v["offers_automation_services"] for k, v in gespeichert.items()} \
        == {"robo.de": "yes", "sauber.de": "no", "ohne.de": "uncertain"}
    assert ki.fragen == 2

    # Wiederaufnahme aus der Ablage: nichts offen, kein KI-Aufruf.
    klass.klassifizieren(tmp_path, ki=_NieKI(), fetch=_seite,
                         log=lambda *_: None)


def test_ueber_fuenfzig_wird_zwischendurch_gespeichert(tmp_path):
    # Ein Abbruch kostet hoechstens die letzten 50 Urteile - auch dann,
    # wenn Postgres nur die geaenderten Zeilen bekommt.
    _sammlung(tmp_path, [{"name": f"F{i}", "domain": f"f{i}.de",
                          "website": f"https://f{i}.de"} for i in range(120)])
    klass.klassifizieren(tmp_path, ki=_KI(), fetch=_seite, arbeiter=1,
                         log=lambda *_: None)

    assert len(klass.laden(tmp_path)) == 120


# ------------------------------------------------------- Postgres only

def test_postgres_schreibt_keine_datei(tmp_path, ablage):
    _nur(ablage, "postgres")
    klass._speichern(tmp_path, ZWEI)
    assert not (tmp_path / klass.DATEI).exists()


def test_ohne_postgres_bricht_es_laut_ab_statt_alles_neu_zu_bezahlen(
        tmp_path, ablage, monkeypatch):
    # Die Datei gab hier still {} zurueck: jede Firma waere neu bei der KI
    # gelandet, also neu bezahlt.
    _nur(ablage, "postgres")
    monkeypatch.setattr(klass, "URL",
                        "postgresql://niemand:x@127.0.0.1:1/nichts")
    with pytest.raises(klass.betrieb_pg.NichtErreichbar):
        klass.laden(tmp_path)


def test_neu_pruefen_verliert_keine_urteile_ausserhalb_des_bestands(
        tmp_path, ablage):
    # In der Datei ueberschrieb --neu-pruefen den ganzen Pool mit den neu
    # geprueften Firmen. In Postgres bleibt ein bezahltes Urteil stehen.
    _nur(ablage, "postgres")
    klass._speichern(tmp_path, ZWEI)
    _sammlung(tmp_path, [{"name": "Sauber GmbH", "domain": "sauber.de",
                          "website": "https://sauber.de"}])

    klass.klassifizieren(tmp_path, ki=_KI(), fetch=_seite, neu_pruefen=True,
                         log=lambda *_: None)

    assert set(klass.laden(tmp_path)) == {"robo.de", "frag.de", "sauber.de"}


def test_ein_unbekannter_wert_kommt_nicht_hinein(tmp_path, ablage):
    # Ein anderer Wert als yes/no/uncertain faellt in urteile_je_firma()
    # durchs Raster und wuerde still neu bezahlt.
    _nur(ablage, "postgres")
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        klass._speichern(tmp_path, {"x.de": {**ZWEI["robo.de"],
                                             "offers_automation_services": "ja"}})
