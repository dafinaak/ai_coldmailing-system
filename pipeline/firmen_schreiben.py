"""Die Firmen schreiben - nach master.db oder nach Postgres.

Phase 6, Schritt 4b (05.11.2026). Dafina: "master.db duhet ne postgres
edhe kjo asnje gje sbon me u rujt mo ne sqlite", und dazu: es soll
"genauso funktionieren wie in SQLite".

`pipeline/master_db.py::bauen()` stellt die Zeilen zusammen - 743 Zeilen
Geschaeftsregeln, die hier nicht angefasst werden. Dieses Modul nimmt nur
die FERTIGEN Zeilen und legt sie ab. Der Aufrufer nennt dabei nie eine
Zeilennummer, sondern immer die `firma_uid`:

    schreiber = firmen_schreiben.oeffnen(stempel)
    for ...:
        schreiber.firma({...})
        schreiber.quelle(uid, {...})
        schreiber.person(uid, {...})
    zahlen = schreiber.fertig()

## Der Unterschied, den die zwei Ablagen nicht wegdiskutieren koennen

SQLite: `DROP TABLE` + neu anlegen. Was nicht neu geschrieben wird, ist
weg.

Postgres: Firmen werden NIE geloescht - `historie.kontakt`, `.uebergabe`
und `.opt_out` zeigen mit ON DELETE RESTRICT auf `kern.firma`. Eine
herausgefallene Firma bleibt stehen, und das ist richtig: sonst fiele mit
ihr ihr Widerspruch.

Damit der Export trotzdem dasselbe zeigt, traegt jede Firma den
Zeitstempel ihres Baus (`zuletzt_gebaut`, siehe
deploy/postgres/08-firmen-bau.sql) und `pipeline/firmen_lesen` nimmt nur
den letzten. Nicht in der Liste, aber in der Tabelle.

## Alles in EINER Transaktion

Der Postgres-Schreiber sammelt und schreibt erst bei `fertig()`, in einer
Transaktion. Bricht der Bau vorher ab, steht noch der vorige,
VOLLSTAENDIGE Bau. Das ist besser als heute: in SQLite hat der Neubau
sein DROP schon ausgefuehrt, wenn er in der Mitte abbricht, und
master.db ist dann halb.

## Die Umrechnungen, und warum sie hier stehen

Drei Spalten sehen in Postgres anders aus als in SQLite:

    campaign_eligible   boolean       <- INTEGER 1/0
    created_at/updated_at timestamptz <- Text "2026-11-05T10:00:00"
    felder (Quelle)     jsonb         <- Text mit JSON

Geschrieben wird umgerechnet, gelesen wird ZURUECKgerechnet (in
pipeline/firmen_lesen). Der Grund ist derselbe wie beim CRM in Schritt 1
und bei der Historie in Schritt 2: Gleichheit vor Eleganz. Ein
Datums-Objekt oder ein dict statt einer Zeichenkette waere schoener und
wuerde jeden Vergleich und jede Anzeige anders machen - und zwar leise.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.firmen_speicher import FirmenNichtErreichbar  # noqa: F401

# Die Zeiten in den Lauf-Dateien sind Ortszeit ohne Zone (so schreibt
# datetime.now().isoformat()). timestamptz braucht eine Zone, sonst
# nimmt Postgres die der Sitzung - und die haengt daran, wer gerade
# verbindet. Dieselbe Festlegung wie in pipeline/pg_sync.
ORTSZEIT = ZoneInfo("Europe/Berlin")

FIRMA_SPALTEN = (
    "firma_uid", "kennung", "name", "domain", "website",
    "strasse", "plz", "ort", "bundesland", "telefon", "email_allgemein",
    "sektor", "keywords", "beschreibung", "mitarbeiter", "ceo_owner",
    "offers_automation_services", "automation_check_reason",
    "automation_checked_at", "it_profil", "it_profil_grund",
    "campaign_eligible", "ineligibility_reason", "completeness",
    "created_at", "updated_at", "last_enriched_at",
)
QUELLE_SPALTEN = ("provider", "herkunft", "collected_at", "felder")
PERSON_SPALTEN = (
    "name", "vorname", "nachname", "rolle", "email", "email_art",
    "telefon", "linkedin", "quelle", "status", "bereich", "created_at",
)

# Welche Spalten umgerechnet werden - einmal benannt, nicht an jeder
# Stelle wieder.
ZEITSPALTEN = ("created_at", "updated_at")
WAHRHEITSSPALTEN = ("campaign_eligible",)


def _zeit(wert):
    """"2026-11-05T10:00:00" -> timestamptz in Ortszeit. Leer -> NULL."""
    if not wert:
        return None
    if isinstance(wert, datetime):
        return wert if wert.tzinfo else wert.replace(tzinfo=ORTSZEIT)
    try:
        return datetime.fromisoformat(str(wert)).replace(tzinfo=ORTSZEIT)
    except ValueError:
        # Ein unlesbares Datum wird NICHT stillschweigend zu "jetzt" oder
        # zu NULL gemacht: dann stuende dort ein erfundener Wert. Lieber
        # laut.
        raise ValueError(f"Kein lesbarer Zeitstempel: {wert!r}")


class _Schreiber:
    def __init__(self, stempel: str):
        self._stempel = stempel
        self._firmen: list[dict] = []
        self._quellen: list[tuple] = []
        self._personen: list[tuple] = []

    def firma(self, werte: dict) -> None:
        fehlt = set(FIRMA_SPALTEN) - set(werte)
        if fehlt:
            # Eine fehlende Spalte wuerde sonst als NULL durchlaufen und
            # im Export als leere Zelle erscheinen - ohne Hinweis.
            raise ValueError(f"Der Firmenzeile fehlen Spalten: "
                             f"{sorted(fehlt)}")
        if not werte.get("firma_uid"):
            raise ValueError("Eine Firmenzeile ohne firma_uid kann nicht "
                             "abgelegt werden - sie haette keine Identitaet")
        self._firmen.append(werte)

    def quelle(self, firma_uid: str, werte: dict) -> None:
        self._quellen.append((firma_uid, werte))

    def person(self, firma_uid: str, werte: dict) -> None:
        self._personen.append((firma_uid, werte))

    def _zahlen(self, pfad: str) -> dict:
        return {
            "firmen": len(self._firmen),
            "entscheider": len(self._personen),
            "kampagnenfaehig": sum(1 for f in self._firmen
                                   if f.get("campaign_eligible")),
            "quellen_belege": len(self._quellen),
            "pfad": pfad,
        }

    def fertig(self) -> dict:
        raise NotImplementedError


class SchreiberSqlite(_Schreiber):
    """Wie bisher: DROP + CREATE, dann einfuegen."""

    def __init__(self, stempel: str, daten_dir):
        super().__init__(stempel)
        self._ziel = Path(daten_dir) / "daten/master.db"

    def fertig(self) -> dict:
        from pipeline.master_db import _SCHEMA

        self._ziel.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self._ziel)
        try:
            db.executescript(_SCHEMA)
            nach_id = {}
            for werte in self._firmen:
                cursor = db.execute(
                    f"INSERT INTO companies ({', '.join(FIRMA_SPALTEN)}) "
                    f"VALUES ({', '.join('?' * len(FIRMA_SPALTEN))})",
                    tuple(werte.get(s) for s in FIRMA_SPALTEN))
                nach_id[werte["firma_uid"]] = cursor.lastrowid
            for tabelle, spalten, zeilen in (
                    ("company_sources", QUELLE_SPALTEN, self._quellen),
                    ("decision_makers", PERSON_SPALTEN, self._personen)):
                db.executemany(
                    f"INSERT INTO {tabelle} "
                    f"(company_id, {', '.join(spalten)}) "
                    f"VALUES ({', '.join('?' * (len(spalten) + 1))})",
                    [(nach_id[uid],) + tuple(w.get(s) for s in spalten)
                     for uid, w in zeilen if uid in nach_id])
            db.commit()
        finally:
            db.close()
        return self._zahlen(str(self._ziel))


class SchreiberPostgres(_Schreiber):
    """UPSERT, Kinder je Firma ersetzen, Firmen NIE loeschen."""

    def fertig(self) -> dict:
        import psycopg

        from pipeline import firmen_speicher

        schema = firmen_speicher.schema()
        try:
            db = psycopg.connect(firmen_speicher.url(), connect_timeout=10)
        except psycopg.OperationalError as fehler:
            raise FirmenNichtErreichbar(
                f"Postgres ist nicht erreichbar: {fehler}") from fehler
        try:
            with db, db.cursor() as c:
                self._firmen_schreiben(c, schema)
                self._kinder_schreiben(c, schema)
        finally:
            db.close()
        return self._zahlen(f"postgres:{schema}")

    def _firmen_schreiben(self, c, schema: str) -> None:
        spalten = list(FIRMA_SPALTEN) + ["zuletzt_gebaut"]
        # firma_uid wird NICHT mitaktualisiert: sie ist der Schluessel.
        gesetzt = ", ".join(f"{s} = EXCLUDED.{s}"
                            for s in spalten if s != "firma_uid")
        zeilen = []
        for werte in self._firmen:
            zeile = []
            for s in FIRMA_SPALTEN:
                wert = werte.get(s)
                if s in ZEITSPALTEN:
                    wert = _zeit(wert)
                elif s in WAHRHEITSSPALTEN:
                    wert = bool(wert)
                zeile.append(wert)
            zeilen.append(tuple(zeile) + (self._stempel,))
        if not zeilen:
            return
        c.executemany(
            f"INSERT INTO {schema}.firma ({', '.join(spalten)}) "
            f"VALUES ({', '.join(['%s'] * len(spalten))}) "
            f"ON CONFLICT (firma_uid) DO UPDATE SET {gesetzt}, "
            f"synced_at = now()", zeilen)

    def _kinder_schreiben(self, c, schema: str) -> None:
        """Je Firma ersetzen: erst weg, dann neu.

        Nur fuer die Firmen DIESES Baus - die Kinder einer
        herausgefallenen Firma bleiben bei ihr. Loeschen ist hier
        erlaubt: kern.entscheider und kern.firma_quelle haengen mit ON
        DELETE CASCADE an der Firma, es zeigt keine Historie auf sie.
        """
        uids = [f["firma_uid"] for f in self._firmen]
        if not uids:
            return
        for ziel, spalten, zeilen in (
                ("firma_quelle", QUELLE_SPALTEN, self._quellen),
                ("entscheider", PERSON_SPALTEN, self._personen)):
            c.execute(f"DELETE FROM {schema}.{ziel} "
                      f"WHERE firma_uid = ANY(%s)", (uids,))
            fertig = []
            for uid, werte in zeilen:
                zeile = [uid]
                for s in spalten:
                    wert = werte.get(s)
                    if s in ZEITSPALTEN:
                        wert = _zeit(wert)
                    zeile.append(wert)
                fertig.append(tuple(zeile))
            if fertig:
                c.executemany(
                    f"INSERT INTO {schema}.{ziel} "
                    f"(firma_uid, {', '.join(spalten)}) "
                    f"VALUES ({', '.join(['%s'] * (len(spalten) + 1))})",
                    fertig)


def oeffnen(stempel: str | None = None, daten_dir=None):
    """Die Ablage waehlt pipeline/firmen_speicher - fuer beide Richtungen.

    `stempel` kennzeichnet diesen Bau. Ohne Angabe die aktuelle Zeit; ein
    Test gibt seine eigene, damit zwei Baeufe sich unterscheiden lassen.
    """
    from pipeline import firmen_speicher

    stempel = stempel or datetime.now().isoformat(timespec="seconds")
    if firmen_speicher.ablage() == firmen_speicher.POSTGRES:
        return SchreiberPostgres(stempel)
    return SchreiberSqlite(
        stempel, daten_dir if daten_dir is not None
        else firmen_speicher.DATEN_DIR)
