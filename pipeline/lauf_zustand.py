"""Approval and dispatch state of a run - in Postgres or as files in the
run folder.

Phase 6, step 7 (05.11.2026). This is the state that decides WHETHER
anything goes out:

    freigabe               texts approved           (FREIGABE.txt)
    freigabe_status        ticks per recipient/step (freigabe-status.json)
    abgelehnt              veto                     (abgelehnt.json)
    versand_freigabe       a human releases THE SENDING (versand-freigabe.json)
    versand                campaign created at Instantly (versand.json)
    versand_komplett       leads handed over = "went out" (versand_komplett.json)
    versand_ausgeschlossen generic addresses left out
    aktiviert              who started the campaign (aktiviert.json)

The run folders themselves stay files (decision on step 5). Only this
state moves. Every reader and writer goes through this module - a single
place that still looks at a file would be a silent way around it.

## A run's name

"<kunde-slug>/<timestamp>": the last two parts of its folder, never the
full path. The same run lives under different paths on the Mac and on
the server; its approval has to be the same one. The test-mail jobs
(`ansichts-proben/<kennung>`) fit the same form.

## Old files in Postgres mode - the safety net

Before the move a run folder holds these files. If the new code ran on
such a folder before `werkzeuge/betrieb-ne-postgres.py` moved them,
Postgres would know nothing - and "nothing" reads as "never approved,
never rejected, never sent". A sent campaign would be offered for
approval again; a vetoed run would lose its veto.

So in Postgres mode: if Postgres has no entry for a state, but the old
file is in the folder, and the run is not marked as moved
(`_umgezogen`), this module raises `ZustandNichtUmgezogen`. Loud, before
anything is decided. After the move the files stay as originals; the
mark tells this module to ignore them.

## Unchangeable states

`abgelehnt`, `versand` and `versand_komplett` cannot be changed or
deleted - by a trigger in Postgres (15-lauf-zustand.sql), so it holds
for every caller. Writing one of them a second time is an error.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from pipeline import betrieb_pg

ABLAGE = betrieb_pg.POSTGRES
SCHEMA = "betrieb"
URL = None          # None: from the environment
_WAS = "Freigabe und Versand (Laufzustand)"

NichtErreichbar = betrieb_pg.NichtErreichbar

# name -> (file in the run folder, how the file was written)
DATEIEN = {
    "freigabe": ("FREIGABE.txt", "text"),
    "freigabe_status": ("freigabe-status.json", "status"),
    "abgelehnt": ("abgelehnt.json", "kompakt"),
    "versand_freigabe": ("versand-freigabe.json", "eins"),
    "versand": ("versand.json", "zwei"),
    "versand_komplett": ("versand_komplett.json", "zwei"),
    "versand_ausgeschlossen": ("versand_ausgeschlossen.json", "zwei"),
    "aktiviert": ("aktiviert.json", "kompakt"),
}
UNVERAENDERLICH = frozenset({"abgelehnt", "versand", "versand_komplett"})
# The ones pipeline.run_store hands over to this module.
RUNSTORE_NAMEN = frozenset({"versand", "versand_komplett",
                            "versand_ausgeschlossen"})
_MARKE = "_umgezogen"


class ZustandNichtUmgezogen(RuntimeError):
    """An old state file lies in a run folder Postgres knows nothing about."""


class ZustandUnlesbar(ValueError):
    """A state file exists but cannot be read."""


def _name_pruefen(name: str) -> str:
    if name not in DATEIEN:
        raise ValueError(f"Unbekannter Laufzustand: {name!r}")
    return name


def _in_postgres() -> bool:
    return betrieb_pg.ablage_pruefen(ABLAGE) == betrieb_pg.POSTGRES


def lauf_kennung(lauf_dir) -> str:
    pfad = Path(lauf_dir).resolve()
    kunde, stempel = pfad.parent.name, pfad.name
    if not kunde or not stempel:
        raise ValueError(f"Kein Laufordner: {lauf_dir}")
    return f"{kunde}/{stempel}"


# ------------------------------------------------------------- files

def _datei(lauf_dir, name) -> Path:
    return Path(lauf_dir) / DATEIEN[name][0]


def datei_lesen(lauf_dir, name):
    """The old file, read the way its writer wrote it. None if absent.

    Public for the move (werkzeuge/betrieb-ne-postgres.py), which must
    read the files whatever ABLAGE says.
    """
    pfad = _datei(lauf_dir, name)
    if not pfad.exists():
        return None
    try:
        text = pfad.read_text(encoding="utf-8")
    except OSError as fehler:
        raise ZustandUnlesbar(f"{pfad} ist nicht lesbar: {fehler}") from fehler
    if DATEIEN[name][1] == "text":
        am, von = None, None
        for zeile in text.splitlines():
            if zeile.startswith("Freigegeben am "):
                am = zeile[len("Freigegeben am "):].strip()
            elif zeile.startswith("Freigegeben von "):
                von = zeile[len("Freigegeben von "):].strip()
        return {"am": am, "von": von}
    try:
        return json.loads(text)
    except ValueError as fehler:
        raise ZustandUnlesbar(f"{pfad} ist kein gueltiges JSON") from fehler


def _als_text(name, inhalt) -> str:
    art = DATEIEN[name][1]
    if art == "text":
        zeilen = [f"Freigegeben am {inhalt['am']}"]
        if inhalt.get("von"):
            zeilen.append(f"Freigegeben von {inhalt['von']}")
        return "\n".join(zeilen) + "\n"
    if art == "kompakt":
        return json.dumps(inhalt, ensure_ascii=False)
    if art == "eins":
        return json.dumps(inhalt, ensure_ascii=False, indent=1)
    if art == "status":
        return json.dumps(inhalt, ensure_ascii=False, indent=2, sort_keys=True)
    return json.dumps(inhalt, ensure_ascii=False, indent=2)


def _datei_schreiben(lauf_dir, name, inhalt) -> None:
    """Either the old content or the new one, never half - for every
    state, not only for freigabe-status.json as before."""
    ziel = _datei(lauf_dir, name)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp_pfad = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", dir=ziel.parent, prefix=f".{ziel.name}-", suffix=".tmp",
                delete=False, encoding="utf-8") as tmp:
            tmp.write(_als_text(name, inhalt))
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_pfad = Path(tmp.name)
        os.replace(tmp_pfad, ziel)
        tmp_pfad = None
    finally:
        if tmp_pfad is not None:
            tmp_pfad.unlink(missing_ok=True)


def _alte_dateien(lauf_dir) -> set:
    return {name for name, (datei, _) in DATEIEN.items()
            if (Path(lauf_dir) / datei).exists()}


# ---------------------------------------------------------- Postgres

def _pg_zeilen(laeufe: list[str], name: str | None = None) -> dict:
    """{lauf: {name: inhalt}} for the given runs, marks included."""
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db.cursor() as c:
            if name is None:
                c.execute(f"SELECT lauf, name, inhalt FROM {schema}.lauf_zustand "
                          f"WHERE lauf = ANY(%s)", (laeufe,))
            else:
                c.execute(f"SELECT lauf, name, inhalt FROM {schema}.lauf_zustand "
                          f"WHERE lauf = ANY(%s) AND name IN (%s, %s)",
                          (laeufe, name, _MARKE))
            ergebnis: dict = {}
            for lauf, n, inhalt in c.fetchall():
                ergebnis.setdefault(lauf, {})[n] = inhalt
            return ergebnis
    finally:
        db.close()


def _sicherheitsnetz(lauf_dir, bekannt: dict, namen) -> None:
    """Raise if an old file stands for a state Postgres does not know."""
    if _MARKE in bekannt:
        return
    fehlt = sorted(n for n in namen
                   if n not in bekannt and _datei(lauf_dir, n).exists())
    if fehlt:
        raise ZustandNichtUmgezogen(
            f"Im Laufordner {lauf_dir} liegen noch alte Zustandsdateien "
            f"({', '.join(DATEIEN[n][0] for n in fehlt)}), die Postgres nicht "
            f"kennt. Ohne sie saehe dieser Lauf aus wie nie freigegeben, nie "
            f"abgelehnt, nie versendet. Erst umziehen: "
            f"werkzeuge/betrieb-ne-postgres.py lauf_zustand")


def _pg_schreiben(kennung: str, name: str, inhalt) -> None:
    from psycopg.types.json import Jsonb

    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            if name in UNVERAENDERLICH or name == _MARKE:
                # Plain INSERT: a second write is a conflict, loud.
                c.execute(f"INSERT INTO {schema}.lauf_zustand (lauf, name, inhalt) "
                          f"VALUES (%s, %s, %s)", (kennung, name, Jsonb(inhalt)))
            else:
                c.execute(f"INSERT INTO {schema}.lauf_zustand (lauf, name, inhalt) "
                          f"VALUES (%s, %s, %s) ON CONFLICT (lauf, name) DO UPDATE "
                          f"SET inhalt = EXCLUDED.inhalt, geschrieben_am = now()",
                          (kennung, name, Jsonb(inhalt)))
    finally:
        db.close()


# ------------------------------------------------------- one place

def lesen(lauf_dir, name: str):
    """The state's content, or None when the run does not have it.

    File storage: an unreadable file raises ZustandUnlesbar - the callers
    decide what that means for them (a broken veto file still counts as a
    veto through existiert()).
    """
    _name_pruefen(name)
    if not _in_postgres():
        return datei_lesen(lauf_dir, name)
    kennung = lauf_kennung(lauf_dir)
    bekannt = _pg_zeilen([kennung], name).get(kennung, {})
    _sicherheitsnetz(lauf_dir, bekannt, [name])
    return bekannt.get(name)


def existiert(lauf_dir, name: str) -> bool:
    _name_pruefen(name)
    if not _in_postgres():
        return _datei(lauf_dir, name).exists()
    return name in namen_je_lauf([lauf_dir])[Path(lauf_dir)]


def namen_je_lauf(lauf_dirs) -> dict:
    """{lauf_dir: set of states it has} for many runs in ONE query.

    For the pages that look at every run (the waiting counter on each
    page, the duplicate check across all campaigns): one query per run
    would be hundreds per page view.
    """
    lauf_dirs = [Path(p) for p in lauf_dirs]
    if not _in_postgres():
        return {p: _alte_dateien(p) for p in lauf_dirs}
    kennungen = {p: lauf_kennung(p) for p in lauf_dirs}
    zeilen = _pg_zeilen(sorted(set(kennungen.values()))) if lauf_dirs else {}
    ergebnis = {}
    for pfad, kennung in kennungen.items():
        bekannt = zeilen.get(kennung, {})
        _sicherheitsnetz(pfad, bekannt, DATEIEN)
        ergebnis[pfad] = {n for n in bekannt if n != _MARKE}
    return ergebnis


def schreiben(lauf_dir, name: str, inhalt) -> None:
    _name_pruefen(name)
    if not _in_postgres():
        _datei_schreiben(lauf_dir, name, inhalt)
        return
    _pg_schreiben(lauf_kennung(lauf_dir), name, inhalt)


def loeschen(lauf_dir, name: str) -> bool:
    """Remove a state. Never one of the unchangeable ones."""
    _name_pruefen(name)
    if name in UNVERAENDERLICH:
        raise ValueError(f"Der Laufzustand {name!r} wird nie geloescht.")
    if not _in_postgres():
        pfad = _datei(lauf_dir, name)
        if not pfad.exists():
            return False
        pfad.unlink()
        return True
    kennung = lauf_kennung(lauf_dir)
    bekannt = _pg_zeilen([kennung], name).get(kennung, {})
    _sicherheitsnetz(lauf_dir, bekannt, [name])
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            c.execute(f"DELETE FROM {schema}.lauf_zustand "
                      f"WHERE lauf = %s AND name = %s", (kennung, name))
            return c.rowcount > 0
    finally:
        db.close()


# --------------------------------------------------------- the move

def pg_umziehen(lauf_dir, zustaende: dict) -> None:
    """Write a run's old states and its mark - ONE transaction.

    For werkzeuge/betrieb-ne-postgres.py only. Either the run is fully
    moved and marked, or nothing of it is: a half-moved run without its
    mark would trip the safety net, which is the right outcome, but a
    half-moved run WITH its mark would silently lose the rest.
    """
    from psycopg.types.json import Jsonb

    kennung = lauf_kennung(lauf_dir)
    schema = betrieb_pg.schema_pruefen(SCHEMA)
    db = betrieb_pg.verbindung(URL, _WAS)
    try:
        with db, db.cursor() as c:
            for name, inhalt in zustaende.items():
                _name_pruefen(name)
                c.execute(f"INSERT INTO {schema}.lauf_zustand (lauf, name, inhalt) "
                          f"VALUES (%s, %s, %s)", (kennung, name, Jsonb(inhalt)))
            c.execute(f"INSERT INTO {schema}.lauf_zustand (lauf, name, inhalt) "
                      f"VALUES (%s, %s, %s)",
                      (kennung, _MARKE, Jsonb({"dateien": sorted(
                          DATEIEN[n][0] for n in zustaende)})))
    finally:
        db.close()


def pg_stand(lauf_dir) -> dict:
    """Everything Postgres holds for one run, mark included (for the move)."""
    kennung = lauf_kennung(lauf_dir)
    return _pg_zeilen([kennung]).get(kennung, {})
