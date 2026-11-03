"""Dieselben CRM-Kontakte, in Postgres statt in kontakte.db.

Phase 6, Schritt 1 (03.11.2026). Dafina: "postgras duhet me qene baza e
vertet dhe atje duhet me shku te dhenat".

Die Klasse hat GENAU die Schnittstelle von web.crm_speicher.
KontakteSpeicher - fuenf Methoden, gleiche Namen, gleiche Rueckgaben,
gleiche Sortierung, gleiche Fehler. Das ist nicht Hoeflichkeit, sondern
die Absicherung: tests/test_crm_speicher.py laeuft gegen BEIDE Speicher,
und weicht einer ab, faellt der Test. Umgestellt wird erst, wenn beide
sich gleich verhalten.

Zwei Stellen, an denen die schoenere Loesung die falsche waere:

- **Zeitstempel bleiben Text.** crm.kontakt speichert ISO-Text ohne Zone,
  wie kontakte.db, obwohl timestamptz hier richtiger waere. Die Tests
  pruefen die Zeichenkette genau ("2026-07-29T12:00:00"); ein
  timestamptz gaebe ein datetime zurueck und braeche den Vertrag.
- **kontakt_anlegen gibt False zurueck, es wirft nicht.** Eine doppelte
  Adresse ist kein Fehler, sondern eine Antwort - so war es in SQLite,
  und die Seite verlaesst sich darauf.

Die Verbindung kommt als URL und wird je Aufruf geoeffnet, wie in der
SQLite-Fassung je Aufruf eine Datei geoeffnet wurde. Fuer ein
Einzelnutzer-Interface reicht das; ein Pool waere eine eigene
Entscheidung, nicht Teil dieses Schritts.
"""
from __future__ import annotations

import re
from datetime import datetime

from web.crm_speicher import STUFEN

SPALTEN = ("email", "name", "firma", "kampagne", "stufe",
           "angelegt_am", "stufe_geaendert_am")

# Nur Buchstaben, Ziffern und Unterstrich: ein Schema-Name muss in den
# SQL-Text, dort gibt es keinen Platzhalter fuer ihn.
_SCHEMA_NAME = re.compile(r"[a-z_][a-z0-9_]*")


class CrmNichtErreichbar(RuntimeError):
    """Postgres antwortet nicht.

    Eigene Klasse, damit die Seite eine klare Meldung zeigen kann statt
    eines Stacktrace - und damit niemand auf die Idee kommt, bei einem
    Verbindungsfehler still auf kontakte.db zurueckzufallen. Genau diese
    Art leiser Umweg hat dieses Projekt im Oktober sechsmal Geld und
    Daten gekostet.
    """


def _jetzt_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def geteilten_speicher(app, uhr=_jetzt_iso):
    """Der CRM-Speicher dieser App: der injizierte, sonst Postgres.

    Gleiches Muster wie web.instantly_leser.geteilten_leser - Tests
    setzen `app.state.crm_speicher` selbst und gewinnen damit vor allem
    anderen. Anders als dort ohne Lock: hier gibt es keinen Cache zu
    teilen (jede Methode oeffnet ihre eigene Verbindung), ein zweites
    Objekt kostet also nichts.

    Gebaut wird erst beim BEDARF, nicht beim App-Start. Sonst nimmt ein
    fehlendes Postgres die ganze Oberflaeche mit - Kampagnen, Postfach,
    Freigaben -, obwohl nur das CRM es braucht. Dieselbe Abwaegung wie
    "Zuverlaessigkeit zuerst" in AGENTS.md: lieber eine Seite mit klarer
    Meldung als alle Seiten tot.
    """
    vorhanden = getattr(app.state, "crm_speicher", None)
    if vorhanden is not None:
        return vorhanden
    import os
    url = (os.environ.get("POSTGRES_SYNC_URL")
           or os.environ.get("POSTGRES_URL"))
    if not url:
        raise CrmNichtErreichbar(
            "POSTGRES_SYNC_URL fehlt in der Umgebung. Die CRM-Kontakte "
            "liegen seit dem 03.11.2026 in Postgres (crm.kontakt), nicht "
            "mehr in kontakte.db. Lokal startet ./start-web.sh die .env "
            "mit; im Container kommt sie per env_file.")
    return KontaktePostgres(url, uhr=uhr)


class KontaktePostgres:
    def __init__(self, url: str, uhr=_jetzt_iso, schema: str = "crm"):
        """schema ist fuer die Tests da, nicht fuer den Betrieb.

        Der lokale Postgres haelt echte Daten. Die Vertragstests zaehlen
        Zeilen (`len(s.kontakte()) == 1`), muessten also vorher alles
        leerraeumen - und wuerden damit echte Kontakte loeschen, sobald
        welche drinstehen. Mit einem eigenen Schema je Testlauf koennen
        sie die echten Zeilen gar nicht erreichen.

        Der Name wird geprueft, weil er in den SQL-Text muss (fuer einen
        Schema-Namen gibt es keinen Platzhalter). Er kommt aus dem Code,
        nicht von aussen - geprueft wird er trotzdem.
        """
        if not _SCHEMA_NAME.fullmatch(schema):
            raise ValueError(
                f"Kein gueltiger Schema-Name: {schema!r}")
        self.url = url
        self.uhr = uhr
        self.schema = schema

    @property
    def tabelle(self) -> str:
        return f"{self.schema}.kontakt"

    def _verbindung(self):
        try:
            import psycopg
        except ImportError as fehler:          # pragma: no cover
            raise CrmNichtErreichbar(
                "psycopg fehlt - pip install 'psycopg[binary]'") from fehler
        try:
            return psycopg.connect(self.url, connect_timeout=10,
                                   row_factory=psycopg.rows.dict_row)
        except Exception as fehler:            # noqa: BLE001
            raise CrmNichtErreichbar(
                f"Die Datenbank antwortet nicht: {fehler}") from fehler

    def kontakt_anlegen(self, email: str, name: str = "", firma: str = "",
                        kampagne: str = "") -> bool:
        """Wie in SQLite: True angelegt, False gab es schon."""
        jetzt = self.uhr()
        with self._verbindung() as v, v.cursor() as c:
            c.execute(
                f"INSERT INTO {self.tabelle} (email, name, firma, kampagne, "
                "stufe, angelegt_am, stufe_geaendert_am) "
                "VALUES (%s, %s, %s, %s, 'neuer_lead', %s, %s) "
                "ON CONFLICT (email) DO NOTHING",
                (email, name, firma, kampagne, jetzt, jetzt))
            return c.rowcount == 1

    def stufe_setzen(self, email: str, stufe: str) -> None:
        # Die Pruefung bleibt in Python, obwohl die Tabelle einen CHECK
        # hat: der CHECK wuerde eine psycopg-Ausnahme werfen, die Tests
        # und die Seite erwarten einen ValueError mit dieser Meldung.
        if stufe not in STUFEN:
            raise ValueError(
                f"Unbekannte Stufe {stufe!r} - erlaubt: {', '.join(STUFEN)}")
        with self._verbindung() as v, v.cursor() as c:
            c.execute(f"UPDATE {self.tabelle} SET stufe = %s, "
                      "stufe_geaendert_am = %s WHERE email = %s",
                      (stufe, self.uhr(), email))

    def kontakte(self, kampagne: str | None = None,
                 stufe: str | None = None) -> list:
        abfrage = ("SELECT " + ", ".join(SPALTEN)
               + f" FROM {self.tabelle} WHERE true")
        werte = []
        if kampagne is not None:
            abfrage += " AND kampagne = %s"
            werte.append(kampagne)
        if stufe is not None:
            abfrage += " AND stufe = %s"
            werte.append(stufe)
        # Dieselbe Sortierung wie in SQLite - die Seite zeigt die Zeilen
        # in dieser Reihenfolge, und ein Test prueft sie.
        abfrage += " ORDER BY angelegt_am DESC, email"
        with self._verbindung() as v, v.cursor() as c:
            c.execute(abfrage, werte or None)
            return [dict(zeile) for zeile in c.fetchall()]

    def zaehler(self, kampagne: str | None = None) -> dict:
        abfrage = (f"SELECT stufe, COUNT(*) AS anzahl "
               f"FROM {self.tabelle}")
        werte = []
        if kampagne is not None:
            abfrage += " WHERE kampagne = %s"
            werte.append(kampagne)
        abfrage += " GROUP BY stufe"
        ergebnis = {stufe: 0 for stufe in STUFEN}
        with self._verbindung() as v, v.cursor() as c:
            c.execute(abfrage, werte or None)
            for zeile in c.fetchall():
                ergebnis[zeile["stufe"]] = zeile["anzahl"]
        ergebnis["alle"] = sum(ergebnis[stufe] for stufe in STUFEN)
        return ergebnis

    def kampagnen(self) -> list:
        with self._verbindung() as v, v.cursor() as c:
            c.execute(f"SELECT DISTINCT kampagne FROM {self.tabelle} "
                      "ORDER BY kampagne")
            return [zeile["kampagne"] for zeile in c.fetchall()]
