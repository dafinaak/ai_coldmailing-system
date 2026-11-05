"""EINE Stelle entscheidet, wo die Firmen liegen - Lesen UND Schreiben.

Phase 6, Schritt 4 (05.11.2026).

Warum eine Stelle fuer beide Richtungen und nicht je eine: zwei Schalter
koennen auseinanderlaufen. Stuende der eine auf Postgres und der andere
auf SQLite, wuerde der Bau nach Postgres schreiben und der Export aus
master.db lesen - und beide Seiten waeren fuer sich in Ordnung. Die
Liste fuer Oliver kaeme dann vom vorletzten Bau, und niemand saehe eine
Fehlermeldung. Dasselbe Argument wie bei pipeline/historie_speicher und
pipeline/stamm_speicher, nur hier noch schaerfer, weil es Lesen und
Schreiben derselben Sache betrifft.

tests/test_firmen_schreiben.py::test_es_gibt_nur_einen_schalter haelt
das fest: ein Umstellen hier muss BEIDE Richtungen bewegen.

## Umgeschaltet am 05.11.2026

Postgres ist jetzt die geschriebene Ablage. master.db wird nicht mehr
geschrieben und bleibt als geprueftes Original liegen - geloescht wird
sie nicht, das ist Dafinas Entscheidung.

Vorher nachgewiesen, mit den echten Daten und demselben bauen() in beide
Ablagen:

    1.484.635 Felder verglichen           0 Unterschiede
    2.375.778 Zellen im Excel-Export      0 Unterschiede
    44.825 / 3.808 / 1.336 / 58.118       dieselben Zahlen

Der Preis, bewusst bezahlt: ohne laufendes Postgres gibt es keinen Bau
und keinen Export mehr. Dafuer gibt es auch keine zwei Buecher.

Die Vorgabe im Code ist darum POSTGRES - der Code soll sagen, was wahr
ist. Die ~1.750 Tests brauchen kein Postgres und sollen weiter ohne
Docker laufen; ihre Vorgabe steht in tests/conftest.py und nicht als
Rueckfall hier. Dieselbe Trennung wie bei pipeline/historie_speicher und
pipeline/stamm_speicher, und aus demselben Grund: ein Rueckfall im
Produktionscode schlaegt im Betrieb zu und faellt niemandem auf.
"""
from __future__ import annotations

SQLITE = "sqlite"
POSTGRES = "postgres"

# Tests setzen das per monkeypatch (tests/conftest.py). Absichtlich eine
# Variable und kein Umgebungsschalter: ein Schalter waere im Betrieb
# umstellbar, und das soll er nicht sein - welche Ablage gilt, ist eine
# Entscheidung im Code und in der Projektgeschichte, nicht eine
# Einstellung.
ABLAGE = POSTGRES

# Wo in Postgres. Tests arbeiten in einem EIGENEN Schema je Test - sonst
# muessten sie die echten 44.825 Firmen anfassen, und ein Test, der
# zaehlt, muesste vorher leerraeumen.
SCHEMA = "kern"
URL = None          # None heisst: aus der Umgebung

# Das Datenverzeichnis fuer die SQLite-Seite. Steht hier, damit beide
# Richtungen dieselbe Datei nehmen.
DATEN_DIR = "."


class FirmenNichtErreichbar(RuntimeError):
    """Die Ablage antwortet nicht."""


def ablage() -> str:
    if ABLAGE not in (SQLITE, POSTGRES):
        raise ValueError(f"Unbekannte Ablage: {ABLAGE!r}")
    return ABLAGE


def schema() -> str:
    """Der Schemaname landet in SQL-Text (ein Platzhalter geht dort
    nicht). Also wird er geprueft, statt vertraut."""
    name = SCHEMA
    if not name.replace("_", "").isalnum():
        raise ValueError(f"Kein gueltiger Schemaname: {name!r}")
    return name


def url() -> str:
    import os

    if URL:
        return URL
    gefunden = (os.environ.get("POSTGRES_SYNC_URL")
                or os.environ.get("POSTGRES_URL"))
    if not gefunden:
        raise FirmenNichtErreichbar(
            "Die Firmen liegen in Postgres, aber weder POSTGRES_SYNC_URL "
            "noch POSTGRES_URL ist gesetzt. Siehe .env.example.")
    return gefunden
