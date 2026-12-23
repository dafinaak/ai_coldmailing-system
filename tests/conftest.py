"""Gemeinsame Vorgaben für alle Tests.

## Warum es diese Datei gibt (21.08.2026)

Seit die Automatisierungs-Prüfung Pflicht ist (Dafinas Auftrag), muss
JEDE Firma ein Urteil haben, bevor ein bezahlter Schritt passieren darf.
Wer nicht eindeutig als "keine Automatisierung" beurteilt werden kann,
gilt als unsicher und kommt in keine Kampagne - genau das war vorher das
Leck.

Für die Kaskaden-Tests (Hunter, Dropcontact, Impressum, info@-Regel,
Schnelllauf ...) ist diese Prüfung nur ein Tor davor, nicht ihr Thema.
Damit sie weiter das prüfen, wofür sie geschrieben wurden, tut diese
Datei so, als hätte die Pool-Klassifikation (Phase 2) bereits ALLE
Firmen als "keine Automatisierung" beurteilt. Das ist keine Abkürzung um
die Regel herum, sondern der normale Produktionsfall: die Datei
`daten/automation-klassifikation.json` kennt heute 4.964 Firmen.

Die Tests, in denen die Prüfung SELBST das Thema ist
(`test_automation_pflicht.py`, `test_wettbewerber_ausschluss.py`),
überschreiben das - sie setzen `laden` selbst auf einen leeren Stand und
sehen damit das echte Verhalten.

Wer eine neue Kaskaden-Prüfung schreibt, muss also wissen: hier gilt
standardmäßig "alle schon geprüft, alle unbedenklich".
"""
# Before anything else is imported: the old chain's real Postgres is out
# of reach for every test (16.12.2026, see tests/old_postgres_guard.py).
import os

from tests.old_postgres_guard import close_old_postgres

close_old_postgres(os.environ)

# The same for the Lead Engine (23.12.2026, see tests/lead_engine_guard.py):
# a test that names no database reaches none, and neither does a program it
# starts.
from tests.lead_engine_guard import close_real_lead_engine  # noqa: E402

close_real_lead_engine(os.environ)

import pytest  # noqa: E402

import pipeline.automation_klassifikation as _klassifikation  # noqa: E402


UNBEDENKLICH = {"offers_automation_services": "no",
                "automation_check_reason": "Testvorgabe (tests/conftest.py)",
                "automation_check_source": "test",
                "automation_checked_at": "2026-08-21T00:00:00"}


class _PoolMitVorgabe(dict):
    """Der Pool-Stand des Tests, plus 'unbekannt = unbedenklich'.

    Es bleibt ein echtes dict: `items()` liefert genau das, was der Test
    selbst hinterlegt hat (pipeline.master_db mischt darüber die
    Pool-Urteile ein). Nur die Nachfrage nach einer NICHT hinterlegten
    Firma bekommt die Vorgabe.
    """

    def get(self, kennung, default=None):
        if dict.__contains__(self, kennung):
            return dict.__getitem__(self, kennung)
        return {"name": kennung, **UNBEDENKLICH}


@pytest.fixture(autouse=True)
def _pool_kennt_alle_firmen(monkeypatch):
    echt = _klassifikation.laden

    def _laden(daten_dir="."):
        # Der ECHTE Projekt-Pool (daten/automation-klassifikation.json,
        # 1,8 MB, 4.964 Firmen) hat in Tests nichts verloren - Tests
        # dürfen nicht von gewachsenen Echtdaten abhängen. Legt ein Test
        # selbst einen Stand an (tmp_path), wird der gelesen.
        stand = {} if str(daten_dir) == "." else echt(daten_dir)
        return _PoolMitVorgabe(stand)

    monkeypatch.setattr(_klassifikation, "laden", _laden)


# --------------------------------------------------------------------------
# Wo die Historie liegt (03.11.2026, Phase 6 Schritt 2)
#
# Seit diesem Tag liest pipeline/config.py die Widersprueche aus Postgres.
# Im Betrieb ist das richtig und soll bei fehlendem Postgres auch LAUT
# scheitern: eine leere Liste von Widerspruechen sieht genau aus wie
# "niemand hat widersprochen", und unter dieser Annahme wird versendet.
#
# Die rund 1.600 Tests dieser Suite brauchen aber kein Postgres - sie
# haben nie eines gebraucht, und sie sollen weiterhin ohne Docker laufen.
# Darum steht die Vorgabe HIER, in der Test-Einrichtung, und nicht als
# Rueckfall im Produktionscode. Der Unterschied ist der ganze Punkt:
#
#   * hier  -> "diese Tests benutzen die SQLite-Historie, sofern nichts
#              anderes gesagt ist" - sichtbar, an einer Stelle
#   * dort  -> ein stilles Ausweichen, das im Betrieb zuschlaegt und
#              niemandem auffaellt
#
# Tests, in denen die Ablage SELBST das Thema ist, ueberschreiben das:
# tests/test_historie_db.py laeuft mit seiner `hist`-Fixture gegen beide,
# und test_die_sperrliste_schweigt_nicht_wenn_die_historie_fehlt prueft
# genau den Abbruch. Dasselbe Muster wie bei der Pool-Vorgabe darueber.

@pytest.fixture(autouse=True)
def _historie_liegt_in_sqlite(monkeypatch):
    from pipeline import historie_db, historie_speicher

    monkeypatch.setattr(historie_speicher, "UEBERSCHRIEBEN", historie_db)


# --------------------------------------------------------------------------
# Wo die Identitaet liegt (03.11.2026, Phase 6 Schritt 3)
#
# Dieselbe Vorgabe und derselbe Grund wie bei der Historie darueber:
# im Betrieb liegt der Stamm in Postgres und soll bei fehlendem Postgres
# LAUT scheitern (eine selbst erfundene firma_uid waere schlimmer als ein
# Abbruch). Die Suite braucht aber kein Postgres.
#
# master_db.bauen() fragt hier durch - 76 Aufrufe in zwoelf Dateien.
# Ohne diese Vorgabe braeuchte jeder davon einen Container.
#
# tests/test_stamm_db.py ueberschreibt das mit seiner `st`-Fixture und
# laeuft damit gegen beide Ablagen.

@pytest.fixture(autouse=True)
def _stamm_liegt_in_sqlite(monkeypatch):
    from pipeline import stamm_db, stamm_speicher

    monkeypatch.setattr(stamm_speicher, "UEBERSCHRIEBEN", stamm_db)


# --------------------------------------------------------------------------
# Wo die Firmen liegen (05.11.2026, Phase 6 Schritt 4b)
#
# Seit diesem Tag sind die Firmen in Postgres - bauen() schreibt dorthin,
# der Export liest von dort. Im Betrieb ist das richtig und soll bei
# fehlendem Postgres auch laut scheitern.
#
# bauen() wird in dieser Suite an 76 Stellen gerufen, in zwoelf Dateien.
# Ohne diese Vorgabe braeuchte jeder davon einen Container. Darum steht
# sie HIER, in der Test-Einrichtung, und nicht als Rueckfall im
# Produktionscode - derselbe Unterschied wie bei der Historie und beim
# Stamm darueber.
#
# tests/test_firmen_lesen.py und tests/test_firmen_schreiben.py
# ueberschreiben das und laufen gegen beide Ablagen.

@pytest.fixture(autouse=True)
def _firmen_liegen_in_sqlite(monkeypatch):
    from pipeline import firmen_speicher

    monkeypatch.setattr(firmen_speicher, "ABLAGE", firmen_speicher.SQLITE)


# --------------------------------------------------------------------------
# Wo die Sperrliste liegt (05.11.2026, Phase 6 Schritt 6a)
#
# Seit diesem Tag liegt sie in Postgres - vorher sperrliste-global.yaml.
# Im Betrieb ist das richtig und soll bei fehlendem Postgres laut
# scheitern: eine leere Sperrliste sieht aus wie "niemand ist gesperrt".
#
# Die Suite braucht kein Postgres. Vorgabe darum HIER, wie bei der
# Historie, beim Stamm und bei den Firmen darueber.
#
# tests/test_sperrliste_speicher.py ueberschreibt das und laeuft gegen
# beide Ablagen.

@pytest.fixture(autouse=True)
def _sperrliste_liegt_in_der_datei(monkeypatch):
    from pipeline import sperrliste_speicher

    monkeypatch.setattr(sperrliste_speicher, "ABLAGE",
                        sperrliste_speicher.DATEI)


# --------------------------------------------------------------------------
# Wo der Betriebszustand liegt (05.11.2026, Phase 6 Schritte 6b ff.)
#
# Dieselbe Vorgabe und derselbe Grund wie bei der Sperrliste darueber:
# im Betrieb liegen diese Ablagen in Postgres, die Suite braucht keines.
# Jede Ablage, die nach Postgres zieht, kommt in diese eine Liste - ein
# vergessener Eintrag hier hiesse, dass ein Test ins echte Postgres
# schreibt (oder ohne Docker scheitert).
#
# Ihre eigenen Testdateien ueberschreiben das und laufen gegen beide
# (tests/betrieb_hilfe.py).

_BETRIEB_ABLAGEN = (
    "pipeline.guthaben",
    "pipeline.benutzer_speicher",
    "pipeline.assistent_entwurf",
    "pipeline.automation_klassifikation",
    "pipeline.bundesland",
    "pipeline.lauf_zustand",
    "web.antwort_freigabe",
    "pipeline.kunden_speicher",
)


@pytest.fixture(autouse=True)
def _betrieb_liegt_in_dateien(monkeypatch):
    import importlib

    for name in _BETRIEB_ABLAGEN:
        monkeypatch.setattr(importlib.import_module(name), "ABLAGE", "datei")


# --------------------------------------------------------------------------
# How firm websites are visited in tests (10.12.2026, pipeline.host_limiter)
#
# In production every page visit queues per web server, pauses 1.5 seconds
# after each request to the same server and looks the server's address up
# by name. A test must do neither: it would wait for seconds on made-up
# hosts and ask a real name server about "firma.de". So every test gets a
# limiter that keeps the queues and the three tries, but never waits and
# never looks a name up (each name is its own server).
#
# tests/test_host_limiter.py builds its own limiters with a made-up clock
# and so sees the real waiting; tests/test_page_visits_limited.py puts a
# recording limiter in this place to prove who goes through it.

@pytest.fixture(autouse=True)
def _page_visits_neither_wait_nor_look_up_names(monkeypatch):
    from pipeline import host_limiter

    monkeypatch.setattr(host_limiter, "_shared", host_limiter.HostLimiter(
        min_gap=0, waits=(0, 0), resolve=lambda host: []))


# --------------------------------------------------------------------------
# Backups of the Lead Engine in tests (23.12.2026, tests/lead_engine_guard.py)
#
# On 23.12.2026 the full suite made 22 backups of the real Lead Engine
# database into laeufe/lead-engine/backups/. A backup in a test is of a test
# database and goes into a folder of the test; anything else fails the test
# by name. tests/test_lead_engine_guard.py proves the guard; a test that
# replaces the backup itself (the 'backups' fixture) is not affected.

@pytest.fixture(autouse=True)
def _no_backup_of_the_real_lead_engine(monkeypatch):
    from tests.lead_engine_guard import guard_backups

    guard_backups(monkeypatch)
