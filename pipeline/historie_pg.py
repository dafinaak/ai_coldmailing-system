"""Die Historie in Postgres - Phase 6, Schritt 2 (03.11.2026).

Dasselbe Versprechen wie pipeline/historie_db.py, nur eine Ablage
weiter: was einmal passiert ist, bleibt. Dieselben fuenf Funktionen,
dieselben Signaturen, dieselben Rueckgaben - damit die Aufrufer
(pipeline/config.py fuer die Sperrliste, pipeline/master_db.py fuer
Olivers Spalten) sich nicht aendern muessen und die zwei Module
austauschbar sind.

Dass die zwei sich wirklich gleich verhalten, prueft nicht dieser
Docstring, sondern tests/test_historie_db.py: die Zusicherungen vom
28.08.2026 laufen unveraendert gegen BEIDE.

Drei Stellen, wo Postgres anders ist als SQLite, und was hier damit
passiert:

  * `datum` ist hier eine echte `date`-Spalte, in SQLite ein Text. Die
    Lesefunktionen geben wieder "YYYY-MM-DD" als Zeichenkette zurueck.
    Ein Datums-Objekt waere schoener und wuerde die Zusicherungen
    brechen - Gleichheit vor Eleganz, wie beim CRM in Schritt 1.

  * Die Nummer eines Kontaktversuchs ist in der Ablage NICHT auf 1-3
    begrenzt (Vorgabe Dafina, 08.09.2026: ein vierter Kontakt soll
    gespeichert und nur ausgeblendet werden, nicht verloren gehen).
    `kontakt_eintragen` prueft 1-3 trotzdem, genau wie in SQLite: die
    Grenze gehoert dem Schreibweg, nicht dem Regal.

  * `kennung` ist hier eine eigene Spalte, und an ihr haengt die
    Einmaligkeit - siehe 06-historie-kennung.sql. Ohne sie ging der
    Widerspruch beim Umzug verloren.

KEIN stilles Ausweichen auf historie.db. Ist Postgres nicht da, gibt es
einen Fehler mit Grund. Ein stiller Rueckfall hiesse: zwei Orte, an denen
ein Widerspruch stehen koennte, und es haengt vom Zufall ab, welchen eine
Stelle im Code gerade fragt. Genau davor warnt der Kommentar in
pipeline/config.py seit dem 28.08.2026.
"""
from __future__ import annotations

import os
from datetime import date

from pipeline.historie_db import domain_normal      # EINE Schreibweise

# Tests setzen die zwei per monkeypatch, damit sie in einem eigenen
# Schema arbeiten und die echten Widersprueche gar nicht erreichen.
SCHEMA = "historie"
URL = None          # None heisst: aus der Umgebung


class HistorieNichtErreichbar(RuntimeError):
    """Postgres antwortet nicht, oder die Historie steht dort nicht."""


def _url() -> str:
    if URL:
        return URL
    url = os.environ.get("POSTGRES_SYNC_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        raise HistorieNichtErreichbar(
            "Die Historie liegt seit dem 03.11.2026 in Postgres, aber weder "
            "POSTGRES_SYNC_URL noch POSTGRES_URL ist gesetzt. Ohne sie kann "
            "kein Widerspruch gelesen werden - und ein ungeprueftes Versenden "
            "ist schlimmer als ein Abbruch. Siehe .env.example.")
    return url


def _schema_pruefen(name: str) -> str:
    """Der Schemaname landet in SQL-Text (ein Platzhalter geht dort nicht).

    Also wird er geprueft, statt vertraut: nur Buchstaben, Ziffern und
    Unterstrich. Beim CRM in Schritt 1 stand hier derselbe Satz.
    """
    if not name.replace("_", "").isalnum():
        raise ValueError(f"Kein gueltiger Schemaname: {name!r}")
    return name


def verbindung(daten_dir=None):
    """Eine Verbindung zur Historie.

    `daten_dir` wird angenommen und ignoriert - die Signatur bleibt die
    von historie_db, damit die zwei Module austauschbar sind. Ein Pfad
    hat hier nichts zu suchen, und eine andere Signatur haette jeden
    Aufrufer angefasst.

    Legt NICHTS an. In SQLite erzeugt `verbindung` die Datei, wenn sie
    fehlt; hier waere das falsch: fehlt die Tabelle, dann fehlt die
    Migration, und eine still angelegte zweite Ablage waere ein zweiter
    Ort fuer Widersprueche.
    """
    import psycopg

    schema = _schema_pruefen(SCHEMA)
    try:
        db = psycopg.connect(_url(), connect_timeout=5)
    except psycopg.OperationalError as fehler:
        raise HistorieNichtErreichbar(
            f"Postgres ist nicht erreichbar: {fehler}") from fehler
    try:
        with db.cursor() as c:
            c.execute("""SELECT count(*) FROM information_schema.tables
                         WHERE table_schema = %s
                           AND table_name IN ('kontakt','uebergabe','opt_out')
                      """, (schema,))
            gefunden = c.fetchone()[0]
        if gefunden != 3:
            raise HistorieNichtErreichbar(
                f"Im Schema {schema!r} stehen {gefunden} von 3 "
                f"Historie-Tabellen. Fehlt die Migration? "
                f"deploy/postgres/06-historie-kennung.sql")
    except Exception:
        db.close()
        raise
    return db


def _datum(wert) -> str:
    """Postgres gibt date, die Zusicherungen erwarten "YYYY-MM-DD"."""
    if isinstance(wert, date):
        return wert.isoformat()
    return str(wert or "")


# --------------------------------------------------------------- Schreiben
#
# Alle drei haengen nur an - kein UPDATE, kein DELETE. Die Rolle
# coldmail_sync darf hier auch nichts anderes (02-rollen.sh), der Schutz
# steht also nicht nur in diesem Modul.

def uebergabe_eintragen(daten_dir, kennung: str, name: str, datum: str,
                        art_der_person: str = "", notiz: str = "") -> None:
    if not (kennung and name and datum):
        raise ValueError("uebergabe braucht kennung, name und datum")
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            c.execute(
                f"""INSERT INTO {schema}.uebergabe
                    (kennung, firma_uid, name, art_der_person, datum, notiz)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (kennung, name, datum) DO NOTHING""",
                (domain_normal(kennung) or kennung, None, name,
                 art_der_person, datum, notiz))
    finally:
        db.close()


def kontakt_eintragen(daten_dir, kennung: str, nummer: int, datum: str,
                      person_email: str = "", produkt: str = "",
                      durch_wen: str = "", weg: str = "",
                      resultat: str = "", absender_email: str = "") -> None:
    """Die Grenze 1-3 gilt hier wie in SQLite - siehe Modulkopf."""
    if nummer not in (1, 2, 3):
        raise ValueError(f"kontakt-nummer muss 1, 2 oder 3 sein, war {nummer}")
    if not (kennung and datum):
        raise ValueError("kontakt braucht kennung und datum")
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            c.execute(
                f"""INSERT INTO {schema}.kontakt
                    (kennung, firma_uid, person_email, nummer, produkt,
                     durch_wen, weg, resultat, datum, absender_email)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (kennung, person_email, nummer) DO NOTHING""",
                (domain_normal(kennung) or kennung, None,
                 (person_email or "").lower(), nummer, produkt, durch_wen,
                 weg, resultat, datum, absender_email))
    finally:
        db.close()


def opt_out_eintragen(daten_dir, datum: str, weg: str = "",
                      domain: str = "", email: str = "",
                      notiz: str = "") -> None:
    """Der Eintrag, um den es hier eigentlich geht."""
    domain, email = domain_normal(domain), (email or "").strip().lower()
    if not (domain or email):
        raise ValueError("opt-out braucht domain oder email")
    if not datum:
        raise ValueError("opt-out braucht ein datum")
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db, db.cursor() as c:
            c.execute(
                f"""INSERT INTO {schema}.opt_out
                    (kennung, firma_uid, email, datum, weg, notiz)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (kennung, email) DO NOTHING""",
                (domain, None, email, datum, weg, notiz))
    finally:
        db.close()


# ----------------------------------------------------------------- Lesen

def opt_outs(daten_dir=None) -> list[dict]:
    """Alle Widersprueche, in der Form der Sperrlisten-Eintraege."""
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    try:
        with db.cursor() as c:
            c.execute(f"SELECT kennung, email, datum, weg, notiz "
                      f"FROM {schema}.opt_out ORDER BY id")
            zeilen = c.fetchall()
    finally:
        db.close()
    return [{"domain": k or "", "email": e or "", "datum": _datum(d),
             "weg": w or "", "notiz": n or ""}
            for k, e, d, w, n in zeilen]


def historie(daten_dir=None) -> dict:
    """Alles je Firma: {kennung: {uebergaben, kontakte, opt_out}}."""
    schema = _schema_pruefen(SCHEMA)
    db = verbindung(daten_dir)
    ergebnis: dict[str, dict] = {}

    def eintrag(kennung):
        return ergebnis.setdefault(
            kennung, {"uebergaben": [], "kontakte": [], "opt_out": None})

    try:
        with db.cursor() as c:
            c.execute(f"""SELECT kennung, name, art_der_person, datum, notiz
                          FROM {schema}.uebergabe WHERE kennung <> ''
                          ORDER BY datum, id""")
            for kennung, name, art, datum, notiz in c.fetchall():
                eintrag(kennung)["uebergaben"].append({
                    "name": name, "art_der_person": art or "",
                    "datum": _datum(datum), "notiz": notiz or ""})

            c.execute(f"""SELECT kennung, nummer, person_email, produkt,
                                 durch_wen, weg, resultat, datum,
                                 absender_email
                          FROM {schema}.kontakt WHERE kennung <> ''
                          ORDER BY nummer, id""")
            for (kennung, nummer, person_email, produkt, durch_wen, weg,
                 resultat, datum, absender) in c.fetchall():
                eintrag(kennung)["kontakte"].append({
                    "nummer": nummer, "person_email": person_email or "",
                    "produkt": produkt or "", "durch_wen": durch_wen or "",
                    "weg": weg or "", "resultat": resultat or "",
                    "datum": _datum(datum), "absender_email": absender or ""})

            # Wie in SQLite: nur Widersprueche MIT Firma stehen hier. Der
            # Fall "nur eine Person" gehoert nicht unter eine Firma - er
            # wirkt ueber opt_outs() in der Sperrliste.
            c.execute(f"""SELECT kennung, datum, weg, notiz
                          FROM {schema}.opt_out WHERE kennung <> ''
                          ORDER BY id""")
            for kennung, datum, weg, notiz in c.fetchall():
                eintrag(kennung)["opt_out"] = {
                    "datum": _datum(datum), "weg": weg or "",
                    "notiz": notiz or ""}
    finally:
        db.close()
    return ergebnis
