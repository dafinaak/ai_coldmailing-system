"""EINE Stelle entscheidet, wo die Historie liegt - Phase 6, Schritt 2.

Seit dem 03.11.2026 ist das Postgres (`historie.kontakt`, `.uebergabe`,
`.opt_out`). Vorher war es `daten/historie.db`.

Warum diese Datei und nicht ein `import` an jeder Stelle: ein Opt-Out
darf nicht an zwei Orten stehen koennen. Steht es an zwei, haengt der
Schutz davon ab, welchen Ort eine Stelle im Code gerade fragt - und
niemand sieht, dass der falsche gefragt wurde. Genau davor warnt der
Kommentar in pipeline/config.py seit dem 28.08.2026 ("Es darf KEINEN
zweiten, parallelen Schutz geben").

KEIN stiller Rueckfall auf historie.db. Fehlt Postgres, gibt es einen
Fehler mit Grund. Ein Rueckfall waere der bequeme Weg und der falsche:
er liefert eine LEERE Liste von Widerspruechen, und eine leere Liste
sieht genau aus wie "niemand hat widersprochen". Das ist der Fehler, der
im Oktober sechsmal in diesem Projekt passiert ist, und hier waere der
Preis nicht eine verlorene Zone, sondern eine Mail an jemanden, der Nein
gesagt hat.

Was NOCH NICHT hier durchgeht: pipeline/master_db.py liest die Historie
weiter direkt aus historie.db. Das ist eine Entscheidung, keine
Nachlaessigkeit -- siehe den Kommentar dort und
tests/test_historie_db.py::test_master_db_liest_die_historie_noch_aus_sqlite.
"""
from __future__ import annotations

# Tests setzen das hier per monkeypatch auf pipeline.historie_db, um die
# Zusicherungen vom 28.08.2026 gegen BEIDE Ablagen laufen zu lassen.
# Absichtlich eine Variable und kein Umgebungsschalter: ein Schalter
# waere im Betrieb umstellbar, und das soll er nicht sein.
UEBERSCHRIEBEN = None


def modul():
    """Das Modul, das die Historie haelt. Immer dasselbe fuer alle."""
    if UEBERSCHRIEBEN is not None:
        return UEBERSCHRIEBEN
    from pipeline import historie_pg
    return historie_pg
