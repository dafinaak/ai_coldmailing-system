"""Die Identitaet in Postgres - Phase 6, Schritt 3 (03.11.2026).

Dasselbe Versprechen wie pipeline/stamm_db.py, nur eine Ablage weiter:

    eine kennung = eine firma_uid
    KEIN automatisches Zusammenlegen - nicht nach Name, nicht nach
    Name + PLZ
    zusammengelegt wird nur von Hand, ueber set_alias()

Dieselben Funktionen, dieselben Signaturen, dieselben Rueckgaben, damit
die Aufrufer sich nicht aendern. Dass die zwei sich wirklich gleich
verhalten, prueft tests/test_stamm_db.py: die Zusicherungen vom
08.09.2026 laufen unveraendert gegen BEIDE.

## Die Nummer wird hier berechnet, nicht von Postgres vergeben

`_abgeleitet` und `_normal` kommen per import aus stamm_db - EINE Formel,
nicht zwei. Postgres hat auf stamm.firma_uid keine Identity, keinen
Default und keine Sequenz (siehe 07-stamm.sql). Zwei Stellen, die Ids
erzeugen, heissen nach der ersten Wiederherstellung zwei Wahrheiten
darueber, welche Firma welche ist.

## Warum die Aliase komplett in den Speicher geholt werden

Die SQLite-Fassung folgt der Alias-Kette mit einer Abfrage je Schritt.
Bei einer Datei ist das umsonst; ueber eine Netzverbindung waeren das
fuer die 44.825 kennungen eines Neubaus 44.825 Hin- und Rueckwege. Die
alias-Tabelle ist dagegen winzig und soll es bleiben - sie wird nur von
Hand gefuellt (am 03.11.2026: 0 Zeilen). Also: einmal holen, im Speicher
aufloesen, dann EINE Abfrage fuer die Nummern und EIN Schreiben.

## Kein stilles Ausweichen auf stamm.db

Fehlt Postgres, gibt es einen Fehler mit Grund. Ein Rueckfall waere hier
besonders teuer: er wuerde Nummern aus einer zweiten Ablage austeilen,
und ab da gaebe es zwei Buecher darueber, welche Firma welche ist.
"""
from __future__ import annotations

import os

from pipeline.stamm_db import DB_NAME, _MAX_KETTE, _abgeleitet, _jetzt, _normal

# Tests setzen die zwei per monkeypatch, damit sie in einem eigenen
# Schema arbeiten und die echten 44.825 Zeilen gar nicht erreichen.
SCHEMA = "stamm"
URL = None          # None heisst: aus der Umgebung


class StammNichtErreichbar(RuntimeError):
    """Postgres antwortet nicht, oder die Identitaet steht dort nicht."""


def _url() -> str:
    if URL:
        return URL
    url = os.environ.get("POSTGRES_SYNC_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        raise StammNichtErreichbar(
            "Die Identitaet liegt seit dem 03.11.2026 in Postgres, aber "
            "weder POSTGRES_SYNC_URL noch POSTGRES_URL ist gesetzt. Ohne sie "
            "gibt es keine firma_uid - und eine selbst erfundene waere "
            "schlimmer als ein Abbruch. Siehe .env.example.")
    return url


def _schema_pruefen(name: str) -> str:
    """Der Schemaname landet in SQL-Text (ein Platzhalter geht dort nicht)."""
    if not name.replace("_", "").isalnum():
        raise ValueError(f"Kein gueltiger Schemaname: {name!r}")
    return name


def verbindung(daten_dir=None):
    """Eine Verbindung zur Identitaet.

    `daten_dir` wird angenommen und ignoriert - die Signatur bleibt die
    von stamm_db, damit die zwei Module austauschbar sind.

    Legt NICHTS an. In SQLite erzeugt `verbindung` die Datei, wenn sie
    fehlt; hier waere das falsch: fehlt die Tabelle, fehlt die Migration,
    und eine still angelegte zweite Ablage waere ein zweites Buch
    darueber, welche Firma welche ist.
    """
    import psycopg

    schema = _schema_pruefen(SCHEMA)
    try:
        db = psycopg.connect(_url(), connect_timeout=5)
    except psycopg.OperationalError as fehler:
        raise StammNichtErreichbar(
            f"Postgres ist nicht erreichbar: {fehler}") from fehler
    try:
        with db.cursor() as c:
            c.execute("""SELECT count(*) FROM information_schema.tables
                         WHERE table_schema = %s
                           AND table_name IN ('firma_uid','alias')""",
                      (schema,))
            gefunden = c.fetchone()[0]
        if gefunden != 2:
            raise StammNichtErreichbar(
                f"Im Schema {schema!r} stehen {gefunden} von 2 "
                f"Stamm-Tabellen. Fehlt die Migration? "
                f"deploy/postgres/07-stamm.sql")
    except Exception:
        db.close()
        raise
    return db


# ------------------------------------------------------- die Alias-Kette

def _alle_aliase(c, schema: str) -> dict[str, str]:
    c.execute(f"SELECT kennung, ziel FROM {schema}.alias")
    return dict(c.fetchall())


def _ziel(aliase: dict[str, str], kennung: str) -> str:
    """Folgt der Kette bis zum Ende: a -> b -> c gibt c.

    Dieselbe Grenze und dieselbe Fehlermeldung wie in stamm_db: eine
    weglaufende Kette kann nur eine von Hand bearbeitete Ablage sein.
    """
    start = kennung
    gesehen = {kennung}
    for _ in range(_MAX_KETTE):
        weiter = aliase.get(kennung)
        if weiter is None:
            return kennung
        kennung = weiter
        if kennung in gesehen:
            break
        gesehen.add(kennung)
    raise ValueError(
        f"The alias chain starting at '{start}' loops or is too long. "
        f"Look at the alias table in {DB_NAME}.")


def _uids_lesen(c, schema: str, kennungen) -> dict[str, str]:
    """Die gespeicherten Nummern - eine Abfrage, nicht eine je kennung."""
    liste = list(kennungen)
    if not liste:
        return {}
    c.execute(f"SELECT kennung, firma_uid FROM {schema}.firma_uid "
              f"WHERE kennung = ANY(%s)", (liste,))
    return dict(c.fetchall())


# --------------------------------------------------------------- Schreiben

def uid_fuer(daten_dir, kennung: str) -> str:
    """The firma_uid of a company - created on first sight, then kept.

    This never merges anything. Two kennungen that look alike stay two
    companies until a human says otherwise with set_alias().
    """
    kennung = _normal(kennung)
    if not kennung:
        raise ValueError("uid_fuer needs a kennung")
    return uids_fuer(daten_dir, [kennung])[kennung]


def uids_fuer(daten_dir, kennungen) -> dict[str, str]:
    """uid_fuer() for a whole list - one round trip, not thousands.

    Same rules as uid_fuer(): nothing is merged that a human did not
    merge by hand, and an empty kennung is skipped, never invented.

    The answer is keyed by the string the caller passed in, NOT by the
    cleaned-up one. master_db lowercases its kennung but does not strip
    it, so 'eq24pay.de ' really does turn up in the real run files. A
    caller must find its own key back, otherwise one stray space in one
    file stops the whole rebuild.
    """
    roh_je_kennung: dict[str, list[str]] = {}
    for roh in kennungen:
        kennung = _normal(roh)
        if kennung:
            roh_je_kennung.setdefault(kennung, []).append(roh)
    if not roh_je_kennung:
        return {}

    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            aliase = _alle_aliase(c, schema)
            ziele = {k: _ziel(aliase, k) for k in roh_je_kennung}
            gespeichert = _uids_lesen(c, schema, set(ziele.values()))

            ergebnis, neu = {}, []
            jetzt = _jetzt()
            for kennung, rohformen in roh_je_kennung.items():
                ziel = ziele[kennung]
                uid = gespeichert.get(ziel) or _abgeleitet(ziel)
                for roh in rohformen:
                    ergebnis[roh] = uid
                neu.append((ziel, uid, jetzt))
            # ON CONFLICT DO NOTHING ist das Gegenstueck zu INSERT OR
            # IGNORE: eine schon bekannte kennung behaelt ihre Nummer UND
            # ihr Datum. Ein UPDATE hier wuerde beides neu schreiben, und
            # "seit wann kennen wir diese Firma" waere verloren.
            c.executemany(
                f"INSERT INTO {schema}.firma_uid "
                f"(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s) "
                f"ON CONFLICT (kennung) DO NOTHING", neu)
    finally:
        db.close()
    return ergebnis


def set_alias(daten_dir, kennung: str, ziel_kennung: str,
              notiz: str = "") -> str:
    """Say by hand that two kennungen are the same company.

    The only way two rows ever end up under one firma_uid. `notiz` is
    what makes a merge explainable months later - who decided it, and on
    what grounds. Undo it with alias_loesen().
    """
    kennung, ziel_kennung = _normal(kennung), _normal(ziel_kennung)
    if not kennung or not ziel_kennung:
        raise ValueError("set_alias needs both kennung and ziel_kennung")
    if kennung == ziel_kennung:
        raise ValueError(f"'{kennung}' cannot be an alias of itself.")

    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            aliase = _alle_aliase(c, schema)

            # Would this close a circle? a -> b and then b -> a would
            # leave no company to point at.
            lauf, gesehen = ziel_kennung, {ziel_kennung}
            for _ in range(_MAX_KETTE):
                weiter = aliase.get(lauf)
                if weiter is None:
                    break
                lauf = weiter
                if lauf == kennung:
                    raise ValueError(
                        f"'{kennung}' -> '{ziel_kennung}' would close a "
                        f"circle: '{ziel_kennung}' already points at "
                        f"'{kennung}'.")
                if lauf in gesehen:
                    break
                gesehen.add(lauf)

            jetzt = _jetzt()
            c.execute(
                f"INSERT INTO {schema}.alias "
                f"(kennung, ziel, notiz, gesetzt_am) VALUES (%s,%s,%s,%s) "
                f"ON CONFLICT (kennung) DO UPDATE SET "
                f"  ziel = EXCLUDED.ziel, notiz = EXCLUDED.notiz, "
                f"  gesetzt_am = EXCLUDED.gesetzt_am",
                (kennung, ziel_kennung, notiz, jetzt))

            aliase[kennung] = ziel_kennung
            ziel = _ziel(aliase, kennung)
            uid = (_uids_lesen(c, schema, [ziel]).get(ziel)
                   or _abgeleitet(ziel))
            c.execute(
                f"INSERT INTO {schema}.firma_uid "
                f"(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s) "
                f"ON CONFLICT (kennung) DO NOTHING", (ziel, uid, jetzt))
            # The old row of `kennung` now points at the target's uid, so
            # a reader that never resolves aliases still sees the merge.
            c.execute(f"UPDATE {schema}.firma_uid SET firma_uid = %s "
                      f"WHERE kennung = %s", (uid, kennung))
    finally:
        db.close()
    return uid


def alias_loesen(daten_dir, kennung: str) -> bool:
    """Undo one merge. Returns False if there was nothing to undo.

    A merge nobody can undo is a merge nobody dares to make - darum hat
    coldmail_sync auf stamm.alias ein DELETE und auf stamm.firma_uid
    keines (siehe 07-stamm.sql).
    """
    kennung = _normal(kennung)
    if not kennung:
        raise ValueError("alias_loesen needs a kennung")

    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            c.execute(f"DELETE FROM {schema}.alias WHERE kennung = %s",
                      (kennung,))
            geloescht = c.rowcount
            c.execute(f"UPDATE {schema}.firma_uid SET firma_uid = %s "
                      f"WHERE kennung = %s", (_abgeleitet(kennung), kennung))
    finally:
        db.close()
    return bool(geloescht)


# ------------------------------------------------------------------ Lesen

def alle(daten_dir=None) -> dict[str, str]:
    """{kennung: firma_uid} for everything the stamm knows."""
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db.cursor() as c:
            aliase = _alle_aliase(c, schema)
            c.execute(f"SELECT kennung FROM {schema}.firma_uid")
            kennungen = {k for (k,) in c.fetchall()} | set(aliase)
            ziele = {k: _ziel(aliase, k) for k in kennungen}
            gespeichert = _uids_lesen(c, schema, set(ziele.values()))
    finally:
        db.close()
    return {k: gespeichert.get(ziele[k]) or _abgeleitet(ziele[k])
            for k in sorted(kennungen)}


def aliase(daten_dir=None) -> dict[str, dict]:
    """Every merge made by hand: {kennung: {ziel, notiz, gesetzt_am}}.

    Dafinas Regel: diese Liste gehoert aufgeschrieben. Eine
    Zusammenlegung laesst sich NICHT aus der kennung nachrechnen - sie
    ist das eine, was bei einem Verlust wirklich weg waere.
    """
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT kennung, ziel, notiz, gesetzt_am "
                      f"FROM {schema}.alias ORDER BY kennung")
            zeilen = c.fetchall()
    finally:
        db.close()
    return {k: {"ziel": z, "notiz": n or "", "gesetzt_am": g}
            for k, z, n, g in zeilen}
