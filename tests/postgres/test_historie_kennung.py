"""Phase 6, Schritt 2: die Historie bekommt ihre `kennung` zurueck.

Der Fund vom 03.11.2026, an der laufenden Datenbank nachgewiesen:

    historie.db ist ueber `kennung` geschluesselt - eine Domain, ohne
    Fremdschluessel, voellig unabhaengig von master.db. Ein Widerspruch
    fuer eine Firma, die wir nie gesammelt haben, ist dort der NORMALE
    Fall und funktioniert.

    Postgres kannte nur `firma_uid`. Also:

      1. Ein Opt-Out nur mit Domain (kein persoenliches Postfach) hat
         firma_uid = NULL und email = '' - und lief damit in
         `opt_out_braucht_firma_oder_email`. CheckViolation. Der Sync
         waere beim ersten solchen Widerspruch gescheitert.

      2. Selbst wo er durchkam, war die Domain weg: Postgres hatte keine
         Spalte dafuer. pipeline/config.py baut die Sperrliste aus
         `domain` - eine Firma, die nein gesagt hat, waere wieder
         anschreibbar geworden.

Das ist genau der Verlust, gegen den die Datei ueberhaupt existiert
("Geht ein Widerspruch verloren, schreiben wir jemandem, der Nein gesagt
hat."). Darum tragen die drei Tabellen die `kennung` jetzt selbst, und
die Einmaligkeit haengt an ihr - wie in SQLite.

Die Spalte `firma_uid` bleibt und wird weiter gefuellt, wo die Firma
bekannt ist: Olivers Ansicht verbindet darueber.

Warum JETZT: die drei Tabellen sind leer (0 Zeilen am 03.11.2026). Mit
Daten darin waere derselbe Umbau eine ganz andere Arbeit.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

DEPLOY = Path(__file__).resolve().parents[2] / "deploy/postgres"
TABELLEN = ("kontakt", "uebergabe", "opt_out")


def _eine(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        zeile = c.fetchone()
        return zeile[0] if zeile else None


# --------------------------------------------------------- die Spalte selbst

@pytest.mark.parametrize("tabelle", TABELLEN)
def test_kennung_steht_in_allen_drei_tabellen(admin, tabelle):
    """Alle drei - nicht nur opt_out.

    Ein Kontaktversuch oder eine Uebergabe fuer eine Firma, die heute
    nicht in master.db steht, ist derselbe Fall. Wuerde nur opt_out die
    Spalte tragen, waere der Schutz an einer Stelle da und an zwei
    anderen nicht, und niemand koennte der Datenbank ansehen, welche.
    """
    zeile = None
    with admin.cursor() as c:
        c.execute("""SELECT data_type, is_nullable, column_default
                     FROM information_schema.columns
                     WHERE table_schema='historie' AND table_name=%s
                       AND column_name='kennung'""", (tabelle,))
        zeile = c.fetchone()
    assert zeile, f"historie.{tabelle} hat keine Spalte kennung"
    typ, nullbar, vorgabe = zeile
    assert typ == "text"
    # NOT NULL DEFAULT '' wie in SQLite: "keine Domain" ist dort der
    # leere String, nicht NULL. Zwei Schreibweisen fuer dasselbe waeren
    # zwei Faelle, die jede Abfrage beide treffen muesste.
    assert nullbar == "NO", f"historie.{tabelle}.kennung muss NOT NULL sein"
    assert vorgabe is not None and "''" in vorgabe


# ------------------------------------------------- der Fall, der vorher fiel

def test_opt_out_nur_mit_domain_laesst_sich_speichern(admin):
    """DER Fund. Vorher: CheckViolation, der Widerspruch war verloren."""
    with admin.cursor() as c:
        c.execute("""INSERT INTO historie.opt_out (kennung, datum, weg)
                     VALUES (%s,%s,%s) RETURNING id""",
                  ("gar-nicht-gesammelt.example", "2026-11-03", "email"))
        assert c.fetchone()[0]
    admin.rollback()


def test_zwei_unbekannte_domains_bleiben_zwei_zeilen(admin):
    """Vorher: UniqueViolation, weil die Einmaligkeit an (firma_uid,
    email) hing und beide NULL/'' waren - der zweite Widerspruch fiel
    unter den Tisch. Mit ON CONFLICT DO NOTHING waere er still
    verschwunden, und das ist der schlimmere der beiden Faelle."""
    with admin.cursor() as c:
        for domain in ("erste-firma.example", "zweite-firma.example"):
            c.execute("""INSERT INTO historie.opt_out (kennung, datum)
                         VALUES (%s,%s) ON CONFLICT DO NOTHING""",
                      (domain, "2026-11-03"))
        c.execute("""SELECT COUNT(*) FROM historie.opt_out
                     WHERE kennung LIKE %s""", ("%-firma.example",))
        assert c.fetchone()[0] == 2
    admin.rollback()


def test_derselbe_widerspruch_bleibt_ein_eintrag(admin):
    """Ein Sync darf zweimal laufen. Wie in SQLite (INSERT OR IGNORE)."""
    with admin.cursor() as c:
        for _ in range(2):
            c.execute("""INSERT INTO historie.opt_out (kennung, datum)
                         VALUES (%s,%s) ON CONFLICT DO NOTHING""",
                      ("zweimal.example", "2026-11-03"))
        c.execute("SELECT COUNT(*) FROM historie.opt_out WHERE kennung=%s",
                  ("zweimal.example",))
        assert c.fetchone()[0] == 1
    admin.rollback()


def test_opt_out_ohne_firma_ohne_domain_ohne_email_bleibt_verboten(admin):
    """Die Gegenprobe zur Lockerung: ein Eintrag, den niemand zuordnen
    kann, schuetzt niemanden - der darf weiter nicht hinein. Ohne diesen
    Test koennte die neue Bedingung alles durchlassen und es faellt
    keinem auf."""
    with pytest.raises(psycopg.errors.CheckViolation):
        with admin.cursor() as c:
            c.execute("INSERT INTO historie.opt_out (datum) "
                      "VALUES ('2026-11-03')")
    admin.rollback()


# ------------------------------------- Kontakt und Uebergabe, derselbe Fall

def test_zwei_firmen_derselbe_kontaktversuch_bleiben_zwei(admin):
    """Vorher haetten zwei unbekannte Firmen mit demselben Versuch eine
    Zeile ergeben - der zweite waere verschwunden."""
    with admin.cursor() as c:
        for domain in ("k-eins.example", "k-zwei.example"):
            c.execute("""INSERT INTO historie.kontakt
                         (kennung, person_email, nummer, datum)
                         VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                      (domain, "wer@test.example", 1, "2026-11-03"))
        c.execute("SELECT COUNT(*) FROM historie.kontakt WHERE kennung LIKE %s",
                  ("k-%.example",))
        assert c.fetchone()[0] == 2
    admin.rollback()


def test_zwei_firmen_dieselbe_uebergabe_bleiben_zwei(admin):
    with admin.cursor() as c:
        for domain in ("u-eins.example", "u-zwei.example"):
            c.execute("""INSERT INTO historie.uebergabe
                         (kennung, name, datum)
                         VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                      (domain, "Derselbe ColdCaller", "2026-11-03"))
        c.execute("SELECT COUNT(*) FROM historie.uebergabe WHERE kennung LIKE %s",
                  ("u-%.example",))
        assert c.fetchone()[0] == 2
    admin.rollback()


# ----------------------------------------------- Olivers Ansicht findet ihn

def test_ansicht_findet_den_widerspruch_ueber_die_kennung(admin):
    """Der Weg, der vorher fehlte.

    Die Ansicht hatte zwei Wege zu einem Widerspruch: ueber firma_uid,
    und ueber die Domain der E-Mail. Ein Opt-Out, das NUR eine Domain
    hat (kein Postfach) und dessen Firma erst spaeter gesammelt wurde,
    fand keinen von beiden - Oliver haette die Firma als anschreibbar
    gesehen, obwohl dort jemand nein gesagt hat.
    """
    uid, kennung = "f-testkennung1", "kennung-probe.example"
    with admin.cursor() as c:
        c.execute("INSERT INTO kern.firma (firma_uid, kennung) VALUES (%s,%s)",
                  (uid, kennung))
        # firma_uid bewusst NULL: so kommt die Zeile aus historie.db,
        # wenn die Firma zum Zeitpunkt des Widerspruchs unbekannt war.
        c.execute("""INSERT INTO historie.opt_out (kennung, datum, weg)
                     VALUES (%s,%s,%s)""", (kennung, "2026-11-03", "telefon"))
        c.execute('SELECT "Opt-Out (Datum, Weg)" FROM public.datawarehouse '
                  'WHERE "ID" = %s', (uid,))
        gefunden = c.fetchone()[0]
    assert gefunden and "2026-11-03" in gefunden, (
        "Die Ansicht findet den Widerspruch nicht ueber die kennung")
    admin.rollback()


# ------------------------------------------- Schema und Migration im Einklang

def test_schema_und_migration_sind_sich_einig():
    """Die Spalte steht an zwei Stellen: 01-schema.sql fuer ein leeres
    Volume, 06-historie-kennung.sql fuer eine Datenbank, die es schon
    gibt. Dieser Test liest die zwei Dateien - er braucht kein Postgres.

    Dasselbe Muster wie test_it_profil_spalten.py: am 03.11.2026 ist mir
    genau hier ein Fehler durchgegangen (04 lief nach 03, die Ansicht
    zeigte Spalten, die es noch nicht gab). Zwei Stellen laufen
    auseinander, wenn nichts sie zusammenhaelt.
    """
    schema = (DEPLOY / "01-schema.sql").read_text(encoding="utf-8")
    migration = (DEPLOY / "06-historie-kennung.sql").read_text(encoding="utf-8")

    im_schema = re.findall(r"^\s+kennung\s+(text[^,;\n]*)", schema, re.M)
    in_migration = re.findall(
        r"ADD COLUMN IF NOT EXISTS\s+kennung\s+(text[^,;\n]*)", migration)

    # Drei Tabellen in der Migration, und in 01-schema.sql zusaetzlich
    # kern.firma.kennung - die ist dort NOT NULL ohne Default und
    # gehoert nicht dazu.
    assert len(in_migration) == 3, (
        f"06-historie-kennung.sql traegt {len(in_migration)} Spalten nach, "
        f"erwartet 3 (kontakt, uebergabe, opt_out)")
    historie_im_schema = [s.strip() for s in im_schema
                          if "DEFAULT ''" in s or 'DEFAULT ""' in s]
    assert len(historie_im_schema) == 3, (
        f"01-schema.sql hat {len(historie_im_schema)} Historie-kennung-Spalten, "
        f"erwartet 3")
    for gefunden in in_migration:
        assert gefunden.strip() in historie_im_schema, (
            f"kennung ist verschieden definiert: {gefunden.strip()!r} steht "
            f"in der Migration, 01-schema.sql hat {historie_im_schema}")
