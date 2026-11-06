"""The customers (offers) - in Postgres or as kunden/<name>.yaml.

Phase 6, step 8 (05.11.2026).

## The key stays the file name

A customer is known everywhere as "kunden/<name>.yaml": in kunde_pfad.json
and auftrag_meta.json of every run folder, in the wizard drafts, as the
argument of the pipeline subprocess. That string stays. What changes is
where the content behind it is read from. `name_aus_pfad()` turns any form
of it (relative, absolute, under any data directory) into "<name>".

pipeline.config.load_kunde() asks this module first, so every caller that
loads a customer by its file name - the run, the run manager, the
approval page before sending - reads the same place without knowing it.

## Old files in Postgres mode

Like the run state (pipeline/lauf_zustand.py), two loud stops instead of
a silent wrong answer:

* the file exists, Postgres does not know the customer -> not moved yet
  (`KundeNichtUmgezogen`). Otherwise the customer would look missing,
  and a run could not be sent - or be started without its offer.
* the file exists and was CHANGED after the move (its sha256 differs from
  the one recorded when moving) -> `KundeDateiGeaendert`. Someone edited
  the old original by hand; Postgres would silently ignore that edit,
  and a send mode or recipient list changed there would not count.
"""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

import yaml

from pipeline import betrieb_pg

ORDNER = "kunden"

ABLAGE = betrieb_pg.POSTGRES
SCHEMA = "betrieb"
URL = None          # None: from the environment
_WAS = "Die Kunden (Angebote)"

NichtErreichbar = betrieb_pg.NichtErreichbar
_NAME = re.compile(r"^[0-9A-Za-z_-][0-9A-Za-z._-]*$")


class KundeNichtUmgezogen(RuntimeError):
    """A customer file exists that Postgres does not know."""


class KundeDateiGeaendert(RuntimeError):
    """The old customer file was edited after the move."""


def _in_postgres() -> bool:
    return betrieb_pg.ablage_pruefen(ABLAGE) == betrieb_pg.POSTGRES


def name_aus_pfad(pfad) -> str | None:
    """'kunden/acme.yaml' in any form -> 'acme'; anything else -> None."""
    p = Path(str(pfad))
    if p.parent.name != ORDNER or p.suffix != ".yaml":
        return None
    return p.stem if _NAME.match(p.stem) else None


def handle(name: str) -> str:
    """'acme' -> 'kunden/acme.yaml', the form stored everywhere."""
    return f"{ORDNER}/{name}.yaml"


def _datei(daten_dir, name) -> Path:
    return Path(daten_dir) / ORDNER / f"{name}.yaml"


def _hash(pfad: Path) -> str:
    return hashlib.sha256(pfad.read_bytes()).hexdigest()


def _yaml_lesen(pfad: Path) -> dict:
    inhalt = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    if not isinstance(inhalt, dict):
        raise ValueError(f"{pfad} ist falsch aufgebaut: erwartet wird eine "
                         f"Zuordnung von Feldern, gefunden "
                         f"{type(inhalt).__name__}")
    return inhalt


# ------------------------------------------------------------- Postgres

def _pg_zeile(name: str):
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT inhalt, datei_hash FROM {schema}.kunde "
                      f"WHERE name = %s", (name,))
            return c.fetchone()
    finally:
        db.close()


def _pg_namen() -> list:
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT name FROM {schema}.kunde")
            return [z[0] for z in c.fetchall()]
    finally:
        db.close()


def _pg_schreiben(name: str, daten: dict, datei_hash: str | None = None,
                  nur_neu: bool = False) -> None:
    from psycopg.types.json import Jsonb

    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            if nur_neu:
                c.execute(f"INSERT INTO {schema}.kunde (name, inhalt, datei_hash) "
                          f"VALUES (%s, %s, %s)", (name, Jsonb(daten), datei_hash))
            else:
                # datei_hash stays what the move recorded - it describes
                # the old original, not this write.
                c.execute(f"INSERT INTO {schema}.kunde (name, inhalt) "
                          f"VALUES (%s, %s) ON CONFLICT (name) DO UPDATE "
                          f"SET inhalt = EXCLUDED.inhalt, geaendert_am = now()",
                          (name, Jsonb(daten)))
    finally:
        db.close()


def _pruefen_gegen_datei(name: str, datei: Path | None, zeile) -> None:
    if datei is None or not datei.exists():
        return
    if zeile is None:
        raise KundeNichtUmgezogen(
            f"Die Kundendatei {datei} liegt noch da, Postgres kennt den Kunden "
            f"{name!r} aber nicht. Erst umziehen: "
            f"werkzeuge/betrieb-ne-postgres.py kunden")
    if zeile[1] and _hash(datei) != zeile[1]:
        raise KundeDateiGeaendert(
            f"Die alte Kundendatei {datei} wurde nach dem Umzug geaendert. "
            f"Seit dem Umzug gilt der Kunde in Postgres - diese Aenderung "
            f"wuerde still ignoriert. Bitte in der Oberflaeche (Angebote) "
            f"eintragen und die Datei wieder auf den alten Stand bringen.")


# ----------------------------------------------------------- one place

def roh_laden(daten_dir, name: str, datei: Path | None = None) -> dict | None:
    """The customer's fields as the YAML had them, or None if unknown.

    `datei`: where the old file would be, if not <daten_dir>/kunden/ -
    pipeline.config.load_kunde passes the path it was given.
    """
    if not _NAME.match(str(name or "")):
        return None
    datei = Path(datei) if datei is not None else _datei(daten_dir, name)
    if not _in_postgres():
        return _yaml_lesen(datei) if datei.exists() else None
    zeile = _pg_zeile(name)
    _pruefen_gegen_datei(name, datei, zeile)
    return dict(zeile[0]) if zeile else None


def existiert(daten_dir, name: str) -> bool:
    try:
        return roh_laden(daten_dir, name) is not None
    except (ValueError, yaml.YAMLError):
        # A broken file is still a customer that exists (the edit form
        # shows its own error for it).
        return True


def namen(daten_dir) -> list:
    """All customer names, sorted - the list page and the order dialog."""
    if not _in_postgres():
        ordner = Path(daten_dir) / ORDNER
        return sorted(p.stem for p in ordner.glob("*.yaml")) if ordner.is_dir() else []
    bekannt = set(_pg_namen())
    ordner = Path(daten_dir) / ORDNER
    if ordner.is_dir():
        # A file Postgres does not know would silently be missing from the
        # list - the same stop as in roh_laden().
        for p in ordner.glob("*.yaml"):
            if p.stem not in bekannt and _NAME.match(p.stem):
                _pruefen_gegen_datei(p.stem, p, None)
    return sorted(bekannt)


def speichern(daten_dir, name: str, daten: dict) -> None:
    """Write the customer's fields. Callers validate first (load_kunde's
    rules via pipeline.config.kunde_aus_daten)."""
    if not _NAME.match(str(name or "")):
        raise ValueError(f"Kein gueltiger Kundenname: {name!r}")
    if not isinstance(daten, dict):
        raise ValueError("Ein Kunde ist eine Zuordnung von Feldern.")
    if _in_postgres():
        _pg_schreiben(name, daten)
        return
    ziel = _datei(daten_dir, name)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp_pfad = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", dir=ziel.parent, prefix=f".{name}-", suffix=".yaml.tmp",
                delete=False, encoding="utf-8") as tmp:
            yaml.safe_dump(daten, tmp, allow_unicode=True, sort_keys=False)
            tmp_pfad = Path(tmp.name)
        os.replace(tmp_pfad, ziel)
        tmp_pfad = None
    finally:
        if tmp_pfad is not None:
            tmp_pfad.unlink(missing_ok=True)


def pg_umziehen(daten_dir, name: str) -> dict:
    """Move one customer file, recording its hash. For the move tool only.
    Only into an empty slot: an existing customer is never overwritten."""
    datei = _datei(daten_dir, name)
    daten = _yaml_lesen(datei)
    _pg_schreiben(name, daten, datei_hash=_hash(datei), nur_neu=True)
    return daten


def pg_stand(name: str):
    """(inhalt, datei_hash) or None - for the move tool."""
    return _pg_zeile(name)
