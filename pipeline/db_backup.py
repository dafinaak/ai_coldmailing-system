"""Sicherungen von stamm.db und historie.db - angelegt UND nachgerechnet.

Diese zwei Dateien sind die einzigen im Projekt, die sich nicht wieder
herstellen lassen. Fuer `stamm.db` steht es so in AGENTS.md: "stamm.db
duhet të ketë kopje ruajtjeje. Kjo nuk është zgjedhje." `historie.db`
haelt die Kontakthistorie, die kein Sammellauf zurueckbringt.

Der Verlust von `stamm.db` ist das Gefaehrliche daran, weil er LEISE
ist: `firma_uid` ist ein Hash der `kennung`, also kaeme sie fuer eine
nicht zusammengelegte Firma auch ohne die Datei wieder heraus. Fuer eine
zusammengelegte nicht - nach `set_alias()` traegt eine Kennung die uid
einer anderen, und diese Verbindung rechnet niemand nach. Wer die Datei
verliert und die uids "wiederherstellt", loest jede Zusammenlegung auf,
und niemand sieht es.

Drei Entscheidungen:

**`VACUUM INTO` statt `cp`.** Eine SQLite-Datei, die gerade geschrieben
wird, ergibt kopiert eine kaputte Datei - die Kopie faengt mitten in
einer Transaktion an. VACUUM INTO schreibt eine in sich schluessige
Datei, auch wenn parallel geschrieben wird.

**Die Pruefung laeuft auf der KOPIE.** Ein `integrity_check` auf dem
Original beweist nichts ueber die Sicherung.

**Gezaehlt wird Tabelle fuer Tabelle.** Eine Gesamtzahl koennte eine
fehlende und eine zusaetzliche Zeile gegeneinander aufheben.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path


class BackupFehler(RuntimeError):
    """Die Sicherung gilt nicht. Niemals stillschweigend weitergehen."""


def _lesen(pfad: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)


def _zeilen(pfad: str) -> dict:
    """{tabelle: zahl} - Tabelle fuer Tabelle, nicht als Gesamtsumme."""
    db = _lesen(pfad)
    try:
        namen = [n for (n,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: db.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0]
                for n in namen}
    finally:
        db.close()


def summe(pfad: str) -> str:
    """sha256 der Datei - das, was nach dem Hochladen verglichen wird."""
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for stueck in iter(lambda: f.read(1024 * 1024), b""):
            h.update(stueck)
    return h.hexdigest()


def pruefen(quelle: str, kopie: str) -> dict:
    """Haelt an, wenn die Kopie nicht dasselbe enthaelt wie die Quelle."""
    if not Path(kopie).exists():
        raise BackupFehler(f"Die Kopie {kopie} ist nicht da")
    try:
        db = _lesen(kopie)
        try:
            urteil = db.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            db.close()
    except sqlite3.DatabaseError as fehler:
        raise BackupFehler(
            f"Die Kopie {kopie} ist keine lesbare SQLite-Datei: {fehler}"
        ) from fehler
    if urteil != "ok":
        raise BackupFehler(f"integrity_check auf {kopie}: {urteil}")

    soll, ist = _zeilen(quelle), _zeilen(kopie)
    schief = []
    for tabelle, zahl in soll.items():
        if tabelle not in ist:
            schief.append(f"{tabelle}: fehlt in der Kopie")
        elif ist[tabelle] != zahl:
            schief.append(f"{tabelle}: Quelle {zahl}, Kopie {ist[tabelle]}")
    for tabelle in ist:
        if tabelle not in soll:
            schief.append(f"{tabelle}: steht nur in der Kopie")
    if schief:
        raise BackupFehler("Die Kopie stimmt nicht mit der Quelle ueberein - "
                           + "; ".join(schief))
    return {"integritaet": urteil, "tabellen": ist}


def sichern(quelle: str, kopie: str) -> dict:
    """Eine schluessige Kopie anlegen und sofort nachrechnen."""
    q = Path(quelle)
    if not q.exists():
        raise BackupFehler(f"{quelle} ist nicht da")
    k = Path(kopie)
    k.parent.mkdir(parents=True, exist_ok=True)
    if k.exists():
        k.unlink()        # VACUUM INTO schreibt nur in eine neue Datei

    db = _lesen(quelle)
    try:
        # Der Pfad kommt als Wert, nicht in den SQL-Text: ein Apostroph
        # im Ordnernamen wuerde die Anweisung sonst zerreissen, und
        # "AI Coldmailing system" liegt unter Documents, wo so etwas
        # vorkommt.
        db.execute("VACUUM INTO ?", (str(k),))
    except sqlite3.Error as fehler:
        raise BackupFehler(f"VACUUM INTO {kopie} scheiterte: {fehler}"
                           ) from fehler
    finally:
        db.close()

    bericht = pruefen(quelle, kopie)
    bericht["summe"] = summe(kopie)
    bericht["bytes"] = k.stat().st_size
    return bericht
