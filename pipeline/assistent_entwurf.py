"""The half-filled state of the campaign wizard.

The wizard has six steps and the middle one waits minutes for data.
Nobody should lose what they typed because a browser tab closed, a
laptop slept, or the server restarted - so every step writes what it
knows the moment it is submitted, and the wizard is picked up again
from there.

Since 05.11.2026 (Phase 6, step 6d) one row per draft in Postgres
(`betrieb.entwurf`). Before that, and still in the test suite
(tests/conftest.py), one file per draft under <daten_dir>/entwuerfe/,
written atomically: a half-written draft that a crash left behind would
be worse than none, because it looks complete. In Postgres the
transaction gives the same.

The company lists `<kennung>-firmen.json` that web/routen/assistent.py
writes into the same folder are NOT drafts. They are the input of a
pipeline run (`--firmen-datei`) and stay files, like the run folders.
Before this step they also broke alle(): it read them as drafts and
failed on the first list (found 05.11.2026 on the real folder).

A draft nobody can read counts as gone (None), in both storages - the
wizard then offers a fresh start. Postgres not answering is NOT that: it
raises, because "your draft is gone" would be a lie.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from pipeline import betrieb_pg

ORDNER = "entwuerfe"
SCHRITTE = 6

ABLAGE = betrieb_pg.POSTGRES
SCHEMA = "betrieb"
URL = None          # None: from the environment
_WAS = "Die Entwuerfe des Kampagnen-Assistenten"


def _in_postgres() -> bool:
    return betrieb_pg.ablage_pruefen(ABLAGE) == betrieb_pg.POSTGRES


def _sauber(kennung) -> str:
    sauber = re.sub(r"[^0-9A-Za-z_-]", "", str(kennung or ""))
    if not sauber:
        raise ValueError("Ungültige Entwurfs-Kennung.")
    return sauber


def _ist_entwurf(inhalt) -> bool:
    return isinstance(inhalt, dict) and bool(inhalt.get("kennung"))


def _neueste_zuerst(entwuerfe: list) -> list:
    """Newest first, the same in both storages.

    `angelegt` has seconds only, so two drafts started in the same second
    tie. The kennung breaks the tie - without it the order was whatever
    the file system returned, and it differed between Mac and Windows.
    """
    return sorted(entwuerfe,
                  key=lambda e: (e.get("angelegt", ""), e.get("kennung", "")),
                  reverse=True)


def _ordner(daten_dir) -> Path:
    ordner = Path(daten_dir) / ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


def _pfad(daten_dir, kennung: str) -> Path:
    return _ordner(daten_dir) / f"{_sauber(kennung)}.json"


# ------------------------------------------------------------- Postgres

def _pg_laden(kennung: str) -> dict | None:
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT inhalt FROM {schema}.entwurf WHERE kennung = %s",
                      (_sauber(kennung),))
            zeile = c.fetchone()
    finally:
        db.close()
    return zeile[0] if zeile and _ist_entwurf(zeile[0]) else None


def _pg_speichern(entwurf: dict) -> None:
    from psycopg.types.json import Jsonb

    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            c.execute(
                f"INSERT INTO {schema}.entwurf (kennung, angelegt, inhalt) "
                f"VALUES (%s, %s, %s) ON CONFLICT (kennung) DO UPDATE "
                f"SET angelegt = EXCLUDED.angelegt, inhalt = EXCLUDED.inhalt",
                (_sauber(entwurf["kennung"]), entwurf.get("angelegt", ""),
                 Jsonb(entwurf)))
    finally:
        db.close()


def _pg_alle() -> list:
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            # Sorted in Python, not here: the same order from both storages.
            c.execute(f"SELECT inhalt FROM {schema}.entwurf")
            return [z[0] for z in c.fetchall() if _ist_entwurf(z[0])]
    finally:
        db.close()


def _pg_loeschen(kennung: str) -> bool:
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            c.execute(f"DELETE FROM {schema}.entwurf WHERE kennung = %s",
                      (_sauber(kennung),))
            return c.rowcount > 0
    finally:
        db.close()


# ----------------------------------------------------------- one place

def neue_kennung(jetzt: datetime | None = None) -> str:
    return (jetzt or datetime.now()).strftime("%Y%m%d-%H%M%S")


def anlegen(daten_dir, kennung: str | None = None) -> dict:
    """Start a fresh draft and write it straight away."""
    entwurf = {
        "kennung": kennung or neue_kennung(),
        "angelegt": datetime.now().isoformat(timespec="seconds"),
        "schritt": 1,
        "hoechster_schritt": 1,
        "daten": {},
    }
    speichern(daten_dir, entwurf)
    return entwurf


def laden(daten_dir, kennung: str) -> dict | None:
    if _in_postgres():
        return _pg_laden(kennung)
    pfad = _pfad(daten_dir, kennung)
    if not pfad.exists():
        return None
    try:
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        # A draft nobody can read is treated as gone rather than as an
        # error page - the wizard then offers a fresh start.
        return None
    return inhalt if _ist_entwurf(inhalt) else None


def speichern(daten_dir, entwurf: dict) -> Path | None:
    """Write the draft so that it is either fully old or fully new.

    Returns the file path in the file storage, None in Postgres (no
    caller uses the value).
    """
    entwurf["geaendert"] = datetime.now().isoformat(timespec="seconds")
    if _in_postgres():
        _pg_speichern(entwurf)
        return None
    pfad = _pfad(daten_dir, entwurf["kennung"])
    vorlaeufig = pfad.with_suffix(".json.tmp")
    vorlaeufig.write_text(
        json.dumps(entwurf, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(vorlaeufig, pfad)
    return pfad


def schritt_speichern(daten_dir, kennung: str, schritt: int,
                      werte: dict) -> dict:
    """Store one step's values and remember how far the wizard got."""
    if not 1 <= int(schritt) <= SCHRITTE:
        raise ValueError(f"Schritt {schritt} gibt es nicht (1 bis {SCHRITTE}).")
    entwurf = laden(daten_dir, kennung)
    if entwurf is None:
        raise FileNotFoundError(
            f"Der Entwurf '{kennung}' wurde nicht gefunden. Vermutlich wurde "
            f"er gelöscht - bitte den Assistenten neu starten.")
    entwurf["daten"].update(werte or {})
    entwurf["schritt"] = int(schritt)
    entwurf["hoechster_schritt"] = max(
        entwurf.get("hoechster_schritt", 1), int(schritt))
    speichern(daten_dir, entwurf)
    return entwurf


def alle(daten_dir) -> list:
    """All drafts, newest first - for 'continue where you left off'."""
    if _in_postgres():
        return _neueste_zuerst(_pg_alle())
    entwuerfe = []
    for pfad in _ordner(daten_dir).glob("*.json"):
        entwurf = laden(daten_dir, pfad.stem)
        if entwurf:
            entwuerfe.append(entwurf)
    return _neueste_zuerst(entwuerfe)


def loeschen(daten_dir, kennung: str) -> bool:
    if _in_postgres():
        return _pg_loeschen(kennung)
    pfad = _pfad(daten_dir, kennung)
    if not pfad.exists():
        return False
    pfad.unlink()
    return True


def pg_uebernehmen(entwuerfe: list) -> None:
    """Write drafts into Postgres AS THEY ARE - for the migration tool.

    speichern() stamps a fresh `geaendert`; moving a draft must not
    change when it was last touched.
    """
    for entwurf in entwuerfe:
        _pg_speichern(entwurf)
