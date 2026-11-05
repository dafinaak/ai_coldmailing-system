"""EINE Stelle entscheidet, wo die Identitaet liegt - Phase 6, Schritt 3.

Seit dem 03.11.2026 ist das Postgres (Schema `stamm`). Vorher war es
`daten/stamm.db`.

Warum diese Datei und nicht ein `import` an jeder Stelle: eine firma_uid
darf nicht aus zwei Buechern kommen koennen. Kaemen sie aus zwei, dann
gaebe es zwei Wahrheiten darueber, welche Firma welche ist - und
Postgres zeigte auf Nummern, die das andere Buch nicht kennt. Dieselbe
Begruendung wie in 01-schema.sql dafuer, dass Postgres NIE selbst eine Id
vergibt.

KEIN stiller Rueckfall auf stamm.db. Fehlt Postgres, gibt es einen
Fehler mit Grund. Ein Rueckfall waere hier besonders teuer: er wuerde
Nummern aus einer zweiten Ablage austeilen, und das faellt niemandem
auf - die Nummern sehen richtig aus, weil sie dieselbe Formel benutzen.
Erst eine von Hand gemachte Zusammenlegung wuerde fehlen, und genau die
ist das eine, was sich nicht nachrechnen laesst.
"""
from __future__ import annotations

# Tests setzen das hier per monkeypatch auf pipeline.stamm_db, um die
# Zusicherungen vom 08.09.2026 gegen BEIDE Ablagen laufen zu lassen.
# Absichtlich eine Variable und kein Umgebungsschalter: ein Schalter
# waere im Betrieb umstellbar, und das soll er nicht sein.
UEBERSCHRIEBEN = None


def modul():
    """Das Modul, das die Identitaet haelt. Immer dasselbe fuer alle."""
    if UEBERSCHRIEBEN is not None:
        return UEBERSCHRIEBEN
    from pipeline import stamm_pg
    return stamm_pg
