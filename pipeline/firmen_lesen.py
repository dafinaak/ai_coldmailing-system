"""Die Firmen lesen - aus master.db oder aus Postgres, gleich.

Phase 6, Schritt 4a (05.11.2026). Dafina: "master.db duhet ne postgres
edhe kjo asnje gje sbon me u rujt mo ne sqlite".

Vier Stellen fragen heute die Firmen ab - der Excel-Export in
pipeline/master_db.py und die drei Zonen-Werkzeuge - und alle vier
fragen gleich:

    SELECT * FROM companies ORDER BY ...
    SELECT ... FROM company_sources   WHERE company_id = ?
    SELECT * FROM decision_makers     WHERE company_id = ?

Zwei Dinge gehen so in Postgres nicht, und beide sind der Grund fuer
dieses Modul:

  1. **`companies.id` gibt es dort nicht.** Der Schluessel ist
     `firma_uid`. Das ist Absicht und steht in AGENTS.md: `companies.id`
     ist eine Zeilennummer und wandert, sobald eine Firma dazukommt oder
     wegfaellt - am 08.09.2026 nachgemessen, zwei Neubauten, alle 10.183
     Nummern anders und 0 uids anders.

     Darum nimmt dieses Modul die FIRMA selbst als Schluessel, nicht ihre
     Nummer. Kein Aufrufer muss wissen, welche Spalte gerade die
     Identitaet traegt - und keiner kann sie verwechseln.

  2. **Eine Abfrage je Firma waeren bei 44.825 Firmen rund 90.000
     Abfragen.** Auf einer Datei traege, ueber eine Verbindung
     unbrauchbar. Also drei Abfragen und die Gruppierung hier, in beiden
     Ablagen gleich - sonst haengt die Reihenfolge an der Ablage.

Die Reihenfolge INNERHALB einer Firma bleibt die alte (`ORDER BY id`):
daran haengt, welcher Entscheider im Export Spalte A bekommt und welcher
B. Aenderte sie sich, bekaeme Oliver dieselben Leute in anderen Spalten -
eine Aenderung, die niemand als Fehler erkennt.

## Warum es hier eine Vorgabe "sqlite" gibt

Dies ist der LESE-Schritt. Geschrieben wird noch nach master.db, und
Postgres ist der geprueften Spiegel davon (03.11.2026: 44.825 / 3.808 /
58.068, Zeile fuer Zeile verglichen, keine Abweichung). Solange das so
ist, kann derselbe Export aus beiden Ablagen laufen und verglichen
werden - genau das ist der Beweis, auf den dieser Schritt baut. Erst
Schritt 4b dreht das Schreiben um, und dann fallen Vorgabe und
master.db zusammen weg.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.firmen_speicher import FirmenNichtErreichbar  # noqa: F401

# Dieselbe Festlegung wie beim Schreiben (pipeline/firmen_schreiben) und
# in pipeline/pg_sync: die Zeiten der Lauf-Dateien sind Ortszeit.
ORTSZEIT = ZoneInfo("Europe/Berlin")

# Drei Spalten sehen in Postgres anders aus als in SQLite. Hier werden
# sie ZURUECKgerechnet, damit aus beiden Ablagen dasselbe herauskommt.
#
# Der Export selbst merkt den Unterschied nicht - er macht aus
# campaign_eligible ein "ja"/"nein" und liest die Zeitstempel gar nicht.
# Aber der naechste Aufrufer, der `== 1` schreibt oder das Datum
# formatiert, merkt ihn sehr wohl, und dann liegt der Fehler weit weg von
# hier. Gleichheit vor Eleganz - dieselbe Lehre wie beim CRM in
# Schritt 1 und bei der Historie in Schritt 2.
_ZEITSPALTEN = ("created_at", "updated_at")
_WAHRHEITSSPALTEN = ("campaign_eligible",)
_JSON_SPALTEN = ("felder",)

# Zu `felder` eine Einschraenkung, die man kennen muss: aus beiden
# Ablagen kommt eine Zeichenkette, aber NICHT dieselbe Zeichenkette.
# `jsonb` ist ein Binaerformat und ordnet die Schluessel um. Beim
# Vergleich der zwei echten Baeufe am 05.11.2026 sahen deshalb alle
# 58.118 Belege verschieden aus, bei identischem Inhalt.
#
# Nicht normalisiert (etwa mit sort_keys), weil das 58.118 JSON-Werte je
# Lesevorgang parsen wuerde - fuer ein Feld, das keine Stelle
# zurueckliest; es ist Herkunftsnachweis. Wer es doch vergleicht,
# vergleicht es GEPARST. Festgehalten in
# tests/test_firmen_schreiben.py::test_die_rohfelder_einer_quelle_bleiben_text.


def _zurueck(zeile: dict) -> dict:
    """Postgres-Werte in die Form, die SQLite liefert."""
    for spalte in _ZEITSPALTEN:
        wert = zeile.get(spalte)
        if isinstance(wert, datetime):
            zeile[spalte] = wert.astimezone(ORTSZEIT).replace(
                tzinfo=None).isoformat(timespec="seconds")
    for spalte in _WAHRHEITSSPALTEN:
        if isinstance(zeile.get(spalte), bool):
            zeile[spalte] = int(zeile[spalte])
    for spalte in _JSON_SPALTEN:
        wert = zeile.get(spalte)
        if wert is not None and not isinstance(wert, str):
            zeile[spalte] = json.dumps(wert, ensure_ascii=False)
    return zeile

DB_NAME = "daten/master.db"

# WELCHE Ablage, welches Schema, welche Adresse: alles in
# pipeline/firmen_speicher - eine Stelle fuer Lesen UND Schreiben. Zwei
# Schalter koennten auseinanderlaufen, und dann kaeme die Liste fuer
# Oliver vom vorletzten Bau, ohne eine Fehlermeldung.

# Die erlaubten Sortierungen - eine feste Liste, keine durchgereichte
# Zeichenkette.
NAME = "name"
PLZ_NAME = "plz_name"
# KENNUNG braucht werkzeuge/audit-not-automation.py. Dort haengt mehr
# daran als die Anzeige: die Stichprobe wird mit festem Startwert
# gezogen, also entscheidet die Reihenfolge, WELCHE Firmen geprueft
# werden. Eine andere Ordnung waere eine andere Stichprobe - und das
# Ergebnis einer Pruefung, das sich still verschiebt.
KENNUNG = "kennung"
_ORDNUNGEN = {NAME: ("name",), PLZ_NAME: ("plz", "name"),
              KENNUNG: ("kennung",)}


def _felder(schluessel: str) -> tuple:
    if schluessel not in _ORDNUNGEN:
        raise ValueError(
            f"Unbekannte Ordnung {schluessel!r} - erlaubt sind "
            f"{sorted(_ORDNUNGEN)}")
    return _ORDNUNGEN[schluessel]


def _sortieren(zeilen: list[dict], schluessel: str) -> list[dict]:
    """Sortiert HIER, in Python - nicht in der Datenbank.

    Zwei Gruende, beide am 05.11.2026 am echten Export gemessen:

    1. **Gleichstand.** 77 Firmen haben gar keinen Namen und 288 Namen
       kommen mehr als einmal vor. Ohne weitere Regel entscheidet bei
       Gleichstand die Ablage, und die zwei entscheiden verschieden: beim
       ersten Vergleich beider Ablagen kamen 4.535 Zellen anders heraus,
       und in Zeile 2 stand nicht einmal dieselbe Firma. Keine falschen
       Daten - eine andere Liste fuer Oliver, die niemand als Fehler
       erkennt.

       Entschieden wird darum zuletzt immer ueber die `firma_uid`. Die
       ist eindeutig, also ist die Ordnung vollstaendig bestimmt. Und sie
       wandert nicht: `companies.id` wandert bei jedem Neubau (08.09.2026
       gemessen, zwei Neubauten: alle 10.183 Nummern anders, 0 uids
       anders), die uid nie.

    2. **Sortierregeln.** SQLite vergleicht binaer. Postgres sortiert
       nach der Collation der Datenbank. Auf unserer Maschine ist das
       postgres:16-alpine, und musl-libc hat keine echten Locale-Daten -
       dort verhaelt sich en_US.utf8 wie C, also auch binaer. Auf einem
       glibc-Abbild NICHT: da stuende "Äpfel" neben "Apfel" statt hinter
       "Zebra". Die Ordnung soll nicht davon abhaengen, welches Abbild
       gerade laeuft.

    Die Regel ist die, die Oliver heute bekommt: nach UTF-8-Bytes, NULL
    zuerst (so ordnet SQLite). Geaendert wird gegenueber heute nur der
    Gleichstand - und zwar von "wandert" zu "steht fest".
    """
    felder = _felder(schluessel)

    def wert(zeile, feld):
        v = zeile.get(feld)
        # NULL vor allem anderen, wie in SQLite. '' ist NICHT NULL und
        # kommt danach - zwei Faelle, nicht einer.
        if v is None:
            return (0, b"")
        return (1, str(v).encode("utf-8"))

    return sorted(
        zeilen,
        key=lambda z: tuple(wert(z, f) for f in felder)
        + (wert(z, "firma_uid"),))


class _Lesen:
    """Gemeinsamer Teil: gruppieren und nach der Firma nachschlagen.

    Die Unterklassen holen die drei Listen, dieser Teil haelt sie - und
    beide Ablagen gruppieren damit NACH DERSELBEN Regel.
    """

    def __init__(self):
        self._firmen: dict[str, list] = {}
        self._personen = defaultdict(list)
        self._quellen = defaultdict(list)

    # -- von den Unterklassen zu fuellen ------------------------------
    def _laden(self) -> list[dict]:
        """Alle Firmen, Reihenfolge egal - sortiert wird hier oben."""
        raise NotImplementedError

    def alle(self, ordnung: str = NAME) -> list[dict]:
        _felder(ordnung)            # prueft den Schluessel, bevor geladen wird
        if ordnung not in self._firmen:
            self._firmen[ordnung] = _sortieren(self._laden(), ordnung)
        return self._firmen[ordnung]

    def personen(self, firma) -> list[dict]:
        return self._personen.get(firma["firma_uid"], [])

    def quellen(self, firma) -> list[dict]:
        return self._quellen.get(firma["firma_uid"], [])

    def schliessen(self) -> None:
        raise NotImplementedError

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.schliessen()
        return False


class FirmenSqlite(_Lesen):
    def __init__(self, daten_dir):
        super().__init__()
        pfad = Path(daten_dir) / DB_NAME
        if not pfad.exists():
            raise FirmenNichtErreichbar(f"{pfad} gibt es nicht")
        self._db = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)
        self._db.row_factory = sqlite3.Row
        # Die Zeilennummer wird GENAU HIER und nur hier benutzt: um die
        # beiden Untertabellen ihrer Firma zuzuordnen. Nach aussen geht
        # sie nicht - Aufrufer bekommen die firma_uid.
        nach_uid = {z["id"]: z["firma_uid"] for z in self._db.execute(
            "SELECT id, firma_uid FROM companies")}
        for tabelle, ziel in (("decision_makers", self._personen),
                              ("company_sources", self._quellen)):
            for z in self._db.execute(
                    f"SELECT * FROM {tabelle} ORDER BY company_id, id"):
                uid = nach_uid.get(z["company_id"])
                if uid:
                    ziel[uid].append(dict(z))

    def _laden(self) -> list[dict]:
        return [dict(z) for z in self._db.execute("SELECT * FROM companies")]

    def schliessen(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None


class FirmenPostgres(_Lesen):
    def __init__(self):
        super().__init__()
        import psycopg

        from pipeline import firmen_speicher

        self._schema = firmen_speicher.schema()
        try:
            self._db = psycopg.connect(firmen_speicher.url(),
                                       connect_timeout=5)
        except psycopg.OperationalError as fehler:
            raise FirmenNichtErreichbar(
                f"Postgres ist nicht erreichbar: {fehler}") from fehler
        try:
            for tabelle, ziel in (("entscheider", self._personen),
                                  ("firma_quelle", self._quellen)):
                for zeile in self._zeilen(
                        f"SELECT * FROM {self._schema}.{tabelle} "
                        f"ORDER BY firma_uid, id"):
                    ziel[zeile["firma_uid"]].append(zeile)
        except Exception:
            self._db.close()
            raise

    def _zeilen(self, sql: str, *args) -> list[dict]:
        with self._db.cursor() as c:
            c.execute(sql, args or None)
            namen = [d.name for d in c.description]
            return [_zurueck(dict(zip(namen, z))) for z in c.fetchall()]

    def _laden(self) -> list[dict]:
        """Nur die Firmen des LETZTEN Baus.

        Firmen werden hier nie geloescht (die Historie zeigt mit ON
        DELETE RESTRICT auf sie). Eine herausgefallene Firma bleibt also
        stehen - ohne diese Einschraenkung tauchte sie im Export wieder
        auf, als waere sie ein aktueller Lead, und die Zeile saehe aus
        wie jede andere. Siehe deploy/postgres/08-firmen-bau.sql.

        Hat NOCH KEIN Bau gestempelt (alle NULL), kommen alle - das ist
        der Zustand, in dem Postgres nur der Spiegel aus Phase 5 ist.
        Eine leere Liste waere dort das falsche Ergebnis: sie saehe aus
        wie "keine Firmen" und nicht wie "noch kein Bau".
        """
        with self._db.cursor() as c:
            c.execute(f"SELECT max(zuletzt_gebaut) FROM {self._schema}.firma")
            letzter = c.fetchone()[0]
        if letzter is None:
            return self._zeilen(f"SELECT * FROM {self._schema}.firma")
        return self._zeilen(
            f"SELECT * FROM {self._schema}.firma WHERE zuletzt_gebaut = %s",
            letzter)

    def schliessen(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None


def oeffnen(daten_dir=None):
    """Die Ablage waehlt pipeline/firmen_speicher - fuer beide Richtungen.

    Als Sitzung gedacht, nicht als Aufruf je Firma:

        with firmen_lesen.oeffnen(daten_dir) as f:
            for firma in f.alle(firmen_lesen.PLZ_NAME):
                for person in f.personen(firma):
                    ...
    """
    from pipeline import firmen_speicher

    if firmen_speicher.ablage() == firmen_speicher.POSTGRES:
        return FirmenPostgres()
    return FirmenSqlite(daten_dir if daten_dir is not None
                        else firmen_speicher.DATEN_DIR)
