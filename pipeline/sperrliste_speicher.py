"""Die Sperrliste - in Postgres oder in sperrliste-global.yaml.

Phase 6, Schritt 6a (05.11.2026).

## Der Riss, den dieser Schritt schliesst

pipeline/config.py baut die Sperrliste aus ZWEI Quellen:

    historie.opt_out        - seit dem 03.11.2026 in Postgres
    sperrliste-global.yaml  - eine Datei im Projektordner

Die Liste, an der haengt WEM NICHT GESCHRIEBEN WIRD, lag damit in zwei
Buechern - und der Riss ist bei Schritt 2 entstanden, als die
Widerspruch-Haelfte umzog. Der Kommentar in config.py warnt seit dem
28.08.2026 davor ("Es darf KEINEN zweiten, parallelen Schutz geben").

Eine Datei ist dafuer auch sonst der falsche Ort: die Oberflaeche
schreibt sie bei jedem Hinzufuegen, Bearbeiten und Entfernen, und der
Versand liest sie. Wird sie halb geschrieben, ist die Liste leer - und
eine leere Sperrliste sieht genau aus wie "niemand ist gesperrt".

## Was NICHT hier liegt

Die Widersprueche. Die bleiben in `historie.opt_out`, mit ihrer eigenen
Zusage: coldmail_sync darf sie dort nicht aendern und nicht loeschen.
Diese Ablage ist die andere Haelfte - Kunden, Partner, Konkurrenten -,
und die darf ein Mensch ueber die Oberflaeche entfernen. Zwei Inhalte,
zwei Zusagen, zwei Tabellen.

## Die Form bleibt die der Datei

`laden()` gibt genau zurueck, was die YAML-Datei enthielt: Dicts mit
`domain`/`email`/`reason`/`comment`, und fuer alte Eintraege eine blanke
Zeichenkette. `speichern()` ersetzt die GANZE Liste - so entfernt die
Oberflaeche einen Eintrag, indem sie die Liste ohne ihn speichert.

Eine schoenere Form (eigene Felder, eigene Methoden zum Entfernen) waere
ein zweiter Umbau an derselben Stelle. Gleichheit vor Eleganz, dieselbe
Lehre wie beim CRM, bei der Historie und beim Stamm.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import yaml

DATEINAME = "sperrliste-global.yaml"

DATEI = "datei"
POSTGRES = "postgres"

# Tests setzen das per monkeypatch (tests/conftest.py fuer die Suite).
# Im Betrieb ist die Sperrliste in Postgres.
ABLAGE = POSTGRES
SCHEMA = "betrieb"
URL = None          # None heisst: aus der Umgebung

SPALTEN = ("domain", "email", "grund", "kommentar", "legacy")


class SperrlisteNichtErreichbar(RuntimeError):
    """Die Ablage antwortet nicht.

    Wird NICHT zu einer leeren Liste gemacht: eine leere Sperrliste sieht
    aus wie "niemand ist gesperrt", und unter dieser Annahme wird
    versendet.
    """


def _schema() -> str:
    if not SCHEMA.replace("_", "").isalnum():
        raise ValueError(f"Kein gueltiger Schemaname: {SCHEMA!r}")
    return SCHEMA


def _url() -> str:
    if URL:
        return URL
    gefunden = (os.environ.get("POSTGRES_SYNC_URL")
                or os.environ.get("POSTGRES_URL"))
    if not gefunden:
        raise SperrlisteNichtErreichbar(
            "Die Sperrliste liegt seit dem 05.11.2026 in Postgres, aber "
            "weder POSTGRES_SYNC_URL noch POSTGRES_URL ist gesetzt. Ohne "
            "sie ist nicht feststellbar, wem nicht geschrieben werden "
            "darf - und ein Versand unter dieser Unklarheit ist schlimmer "
            "als ein Abbruch.")
    return gefunden


# --------------------------------------------------------------- pruefen

def _zerlegen(eintrag) -> dict:
    """Ein Eintrag der Liste -> die Spalten. Prueft dabei mit.

    Geprueft wird VOR dem ersten Schreiben, nicht waehrenddessen: sonst
    waere die halbe Liste schon ersetzt, wenn der zehnte Eintrag auffaellt.
    """
    if isinstance(eintrag, str):
        wert = eintrag.strip()
        if not wert:
            raise ValueError("Ein leerer Eintrag sperrt niemanden")
        return {"domain": wert, "email": "", "grund": "", "kommentar": "",
                "legacy": True}
    if not isinstance(eintrag, dict):
        raise ValueError(f"Kein gueltiger Sperrlisten-Eintrag: {eintrag!r}")
    domain = str(eintrag.get("domain") or "").strip()
    email = str(eintrag.get("email") or "").strip()
    if not (domain or email):
        raise ValueError(
            "Ein Sperrlisten-Eintrag braucht 'domain' oder 'email' - ohne "
            "beides sperrt er niemanden")
    return {"domain": domain, "email": email,
            "grund": str(eintrag.get("reason") or ""),
            "kommentar": str(eintrag.get("comment") or ""),
            "legacy": False}


def _zeilen_pruefen(eintraege) -> list[dict]:
    zeilen = [_zerlegen(e) for e in eintraege]
    gesehen = set()
    for zeile in zeilen:
        schluessel = (zeile["domain"], zeile["email"])
        if schluessel in gesehen:
            raise ValueError(
                f"Der Eintrag {schluessel[0] or schluessel[1]!r} steht "
                f"zweimal in der Liste - eine Zeile zu viel ist kein "
                f"Schutz mehr")
        gesehen.add(schluessel)
    return zeilen


def _zusammenbauen(zeile: dict):
    """Die Spalten -> die Form, die die Datei hatte."""
    if zeile["legacy"]:
        return zeile["domain"]
    fertig = {}
    if zeile["domain"]:
        fertig["domain"] = zeile["domain"]
    if zeile["email"]:
        fertig["email"] = zeile["email"]
    fertig["reason"] = zeile["grund"]
    fertig["comment"] = zeile["kommentar"]
    return fertig


# ----------------------------------------------------------------- Datei

def _laden_datei(daten_dir) -> list:
    pfad = Path(daten_dir) / DATEINAME
    if not pfad.exists():
        return []
    inhalt = yaml.safe_load(pfad.read_text(encoding="utf-8")) or []
    if not isinstance(inhalt, list):
        raise ValueError(
            f"{DATEINAME} in {pfad} ist falsch aufgebaut: erwartet wird "
            f"eine Liste, gefunden {type(inhalt).__name__}")
    return inhalt


def _speichern_datei(daten_dir, eintraege) -> None:
    """Atomar ueber eine Temp-Datei - wie bisher in web/routen/sperrliste.

    Ohne os.replace waere die Liste mitten im Schreiben halb, und halb
    heisst hier: ein Teil der Gesperrten ist nicht mehr gesperrt.
    """
    daten_dir = Path(daten_dir)
    daten_dir.mkdir(parents=True, exist_ok=True)
    ziel = daten_dir / DATEINAME
    tmp_pfad = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", dir=daten_dir, prefix=f".{DATEINAME}-", suffix=".tmp",
                delete=False, encoding="utf-8") as tmp:
            yaml.safe_dump(eintraege, tmp, allow_unicode=True,
                           sort_keys=False)
            tmp_pfad = Path(tmp.name)
        os.replace(tmp_pfad, ziel)
        tmp_pfad = None
    finally:
        if tmp_pfad is not None and tmp_pfad.exists():
            tmp_pfad.unlink()


# -------------------------------------------------------------- Postgres

def _verbindung():
    import psycopg

    try:
        return psycopg.connect(_url(), connect_timeout=5)
    except psycopg.OperationalError as fehler:
        raise SperrlisteNichtErreichbar(
            f"Postgres ist nicht erreichbar: {fehler}") from fehler


def _laden_pg() -> list:
    schema = _schema()
    db = _verbindung()
    try:
        with db.cursor() as c:
            c.execute(f"SELECT {', '.join(SPALTEN)} "
                      f"FROM {schema}.sperrliste ORDER BY id")
            return [_zusammenbauen(dict(zip(SPALTEN, z)))
                    for z in c.fetchall()]
    finally:
        db.close()


def _speichern_pg(zeilen: list[dict]) -> None:
    """Alles weg, alles neu - in EINER Transaktion.

    Ohne die Transaktion waere die Liste zwischen dem DELETE und dem
    letzten INSERT leer. Ein Versand in diesem Moment wuerde an alle
    Gesperrten schreiben, und hinterher saehe die Liste wieder richtig
    aus - ein Fehler, der keine Spur hinterlaesst.
    """
    schema = _schema()
    db = _verbindung()
    try:
        with db, db.cursor() as c:
            c.execute(f"DELETE FROM {schema}.sperrliste")
            if zeilen:
                c.executemany(
                    f"INSERT INTO {schema}.sperrliste "
                    f"({', '.join(SPALTEN)}) "
                    f"VALUES ({', '.join(['%s'] * len(SPALTEN))})",
                    [tuple(z[s] for s in SPALTEN) for z in zeilen])
    finally:
        db.close()


# ------------------------------------------------------------ eine Stelle

def ablage() -> str:
    if ABLAGE not in (DATEI, POSTGRES):
        raise ValueError(f"Unbekannte Ablage: {ABLAGE!r}")
    return ABLAGE


def laden(daten_dir=".") -> list:
    """Die Sperrliste in der Form, die die Datei hatte."""
    if ablage() == POSTGRES:
        return _laden_pg()
    return _laden_datei(daten_dir)


def speichern(daten_dir, eintraege) -> None:
    """Ersetzt die GANZE Liste. Prueft zuerst, schreibt dann."""
    zeilen = _zeilen_pruefen(eintraege)
    if ablage() == POSTGRES:
        _speichern_pg(zeilen)
        return
    _speichern_datei(daten_dir, [_zusammenbauen(z) for z in zeilen])
