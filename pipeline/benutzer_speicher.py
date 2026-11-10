"""The interface users - in Postgres or in users.yaml.

Phase 6, step 6c (05.11.2026). Read by web/auth.py at every login,
written by werkzeuge/passwort-setzen.py.

The shape stays the file's: a list of {"name", "passwort_hash"} in the
order the file had. `speichern()` replaces the WHOLE list, in one
transaction - the same contract as the blocklist store, so the password
tool changes one hash by saving the list with that hash changed.

Postgres being down is a LOUD error here (NichtErreichbar), never an
empty list. An empty list would show "wrong name or password" to a person
who typed both correctly; web/app.py turns the error into its own page.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml

from pipeline import betrieb_pg

DATEINAME = "users.yaml"

ABLAGE = betrieb_pg.POSTGRES
SCHEMA = "betrieb"
URL = None          # None: from the environment
_WAS = "Die Anmeldung (Benutzerliste)"

NichtErreichbar = betrieb_pg.NichtErreichbar

# Which roles exist. 'team' is everything as before and the default, so
# nothing changes for the accounts that were there (10.11.2026).
# 'berichte' is Oliver's: only the report page, enforced in web/auth.py.
ROLLEN = ("team", "berichte")
ROLLE_STANDARD = "team"


def _pruefen(inhalt, herkunft) -> list[dict]:
    """The checks web/auth.py made on the file - for both storages."""
    if not isinstance(inhalt, list):
        raise RuntimeError(
            f"{DATEINAME} in {herkunft} ist falsch aufgebaut: erwartet wird "
            f"eine Liste von Einträgen wie in users.yaml.example, gefunden "
            f"wurde stattdessen: {type(inhalt).__name__}."
        )
    gesehen = set()
    for i, eintrag in enumerate(inhalt):
        if (
            not isinstance(eintrag, dict)
            or not eintrag.get("name")
            or not eintrag.get("passwort_hash")
        ):
            raise RuntimeError(
                f"{DATEINAME} in {herkunft} ist falsch aufgebaut: Eintrag "
                f"Nr. {i + 1} braucht beide Felder 'name' und "
                f"'passwort_hash' (siehe users.yaml.example), gefunden: "
                f"{eintrag!r}."
            )
        rolle = eintrag.get("rolle", ROLLE_STANDARD)
        if rolle not in ROLLEN:
            # A typo must NOT pass as "some unknown role". Unknown here
            # would mean the middleware has to guess, and guessing on the
            # side of "allowed" is how someone ends up at the campaigns.
            raise RuntimeError(
                f"{DATEINAME} in {herkunft}: {eintrag['name']!r} hat die "
                f"Rolle {rolle!r}, die es nicht gibt. Erlaubt: "
                f"{', '.join(ROLLEN)}.")
        # Write it back, so EVERY path - file or database - hands out
        # entries that carry a role. Otherwise the caller needs a default
        # of its own, and the one place that forgets it is the hole.
        eintrag["rolle"] = rolle
        if eintrag["name"] in gesehen:
            raise RuntimeError(
                f"{DATEINAME} in {herkunft}: der Name {eintrag['name']!r} "
                f"steht zweimal - angemeldet wird nur mit dem ersten, das "
                f"zweite Passwort gilt nie.")
        gesehen.add(eintrag["name"])
    return inhalt


# ----------------------------------------------------------------- file

def _laden_datei(daten_dir) -> list[dict]:
    pfad = Path(daten_dir) / DATEINAME
    if not pfad.exists():
        return []
    inhalt = yaml.safe_load(pfad.read_text(encoding="utf-8")) or []
    return _pruefen(inhalt, pfad)


def _speichern_datei(daten_dir, nutzer: list[dict]) -> None:
    daten_dir = Path(daten_dir)
    daten_dir.mkdir(parents=True, exist_ok=True)
    tmp_pfad = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", dir=daten_dir, prefix=f".{DATEINAME}-", suffix=".tmp",
                delete=False, encoding="utf-8") as tmp:
            yaml.safe_dump(nutzer, tmp, allow_unicode=True, sort_keys=False)
            tmp_pfad = Path(tmp.name)
        os.replace(tmp_pfad, daten_dir / DATEINAME)
        tmp_pfad = None
    finally:
        if tmp_pfad is not None and tmp_pfad.exists():
            tmp_pfad.unlink()


# ------------------------------------------------------------- Postgres

def _laden_pg() -> list[dict]:
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT name, passwort_hash, rolle "
                      f"FROM {schema}.benutzer ORDER BY id")
            return [{"name": n, "passwort_hash": h, "rolle": r}
                    for n, h, r in c.fetchall()]
    finally:
        db.close()


def _speichern_pg(nutzer: list[dict]) -> None:
    """All out, all in - in ONE transaction, or the list is empty for a
    moment and every login in that moment fails."""
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            c.execute(f"DELETE FROM {schema}.benutzer")
            if nutzer:
                c.executemany(
                    f"INSERT INTO {schema}.benutzer "
                    f"(name, passwort_hash, rolle) VALUES (%s, %s, %s)",
                    [(e["name"], e["passwort_hash"],
                      e.get("rolle", ROLLE_STANDARD)) for e in nutzer])
    finally:
        db.close()


# ----------------------------------------------------------- one place

def laden(daten_dir=".") -> list[dict]:
    if betrieb_pg.ablage_pruefen(ABLAGE) == betrieb_pg.POSTGRES:
        return _pruefen(_laden_pg(), f"{SCHEMA}.benutzer")
    return _laden_datei(daten_dir)


def speichern(daten_dir, nutzer) -> None:
    """Replaces the WHOLE list. Checks first, writes after."""
    # `rolle` MUST travel with the entry. This function deletes the whole
    # list and writes it again, so a field dropped here is a field gone
    # from the database - and werkzeuge/passwort-setzen.py calls it. Before
    # 10.11.2026 only two fields survived; adding `rolle` without this line
    # would have meant: every password change silently turns Oliver back
    # into a team member with access to the campaigns.
    nutzer = [{"name": e["name"], "passwort_hash": e["passwort_hash"],
               "rolle": e.get("rolle", ROLLE_STANDARD)}
              for e in _pruefen(list(nutzer), "der neuen Liste")]
    if betrieb_pg.ablage_pruefen(ABLAGE) == betrieb_pg.POSTGRES:
        _speichern_pg(nutzer)
        return
    _speichern_datei(daten_dir, nutzer)
