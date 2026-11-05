"""Phase 6, Schritt 3: die Identitaet zieht nach Postgres.

Dafina, 03.11.2026: "master.db duhet ne postgres edhe kjo asnje gje sbon
me u rujt mo ne sqlite". Die Firmen koennen aber nicht vor der
Identitaet gehen: jede Firmenzeile traegt eine `firma_uid`, und die kommt
aus stamm.db. Lagen die Firmen in Postgres und die Nummern weiter in
einer SQLite-Datei, waere "nichts mehr in SQLite" nicht wahr und der
Neubau haengte weiter an dieser Datei.

Die Regeln von Dafina (08.09.2026) gelten unveraendert weiter:

    eine kennung = eine firma_uid
    KEIN automatisches Zusammenlegen - nicht nach Name, nicht nach
    Name + PLZ
    zusammengelegt wird nur von Hand, ueber set_alias()

Zwei Dinge macht Postgres hier BESSER als die Datei, und darum stehen
sie in dieser Datei als Test:

  1. "stamm wird nie geloescht" war bisher ein Satz im Kommentar und ein
     Test, der den Schema-TEXT liest. Hier wird es ein RECHT: die Rolle
     coldmail_sync hat auf stamm.firma_uid kein DELETE. Ein falsches
     Skript kann die Identitaet nicht mehr wegraeumen, auch wenn jemand
     den Kommentar nicht liest.

  2. Die Nummern bleiben trotzdem in Python berechnet
     ("f-" + sha256(kennung)[:12]). Postgres vergibt NIE selbst eine Id -
     dieselbe Zusage wie in 01-schema.sql fuer kern.firma. Zwei Stellen,
     die Ids erzeugen, heissen nach der ersten Wiederherstellung zwei
     Wahrheiten darueber, welche Firma welche ist.

Eigenes Schema `stamm`, nicht eine Tabelle in `kern`: `kern` ist der
Spiegel von master.db und jederzeit neu baubar, die Identitaet ist es
nicht. Dieselbe Begruendung wie bei den drei getrennten SQLite-Dateien -
die Trennung soll nicht davon abhaengen, dass jemand beim naechsten
Umbau an etwas denkt.

Gemessen am 03.11.2026, vor dem Umzug: 44.825 Zeilen, 0 Aliase, und
0 Nummern, die sich nicht aus ihrer kennung nachrechnen lassen. Darum ist
dieser Umzug vollstaendig pruefbar, ohne der Datei zu glauben.
"""
from __future__ import annotations

import hashlib

import pytest

psycopg = pytest.importorskip("psycopg")

VERBOTEN = psycopg.errors.InsufficientPrivilege

# Eigene kennungen, damit kein Test die echten 44.825 Zeilen beruehrt.
# ".example" ist eine reservierte Endung - eine echte kennung kann nie so
# lauten.
TEST_KENNUNG = "stammtest-eins.example"
TEST_KENNUNG_2 = "stammtest-zwei.example"


def _eine(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        zeile = c.fetchone()
        return zeile[0] if zeile else None


def _abgeleitet(kennung: str) -> str:
    return "f-" + hashlib.sha256(kennung.encode("utf-8")).hexdigest()[:12]


@pytest.fixture
def sauber(admin):
    """Die Test-kennungen vor und nach jedem Test weg.

    Geht nur mit `admin` - genau weil coldmail_sync das nicht darf, und
    das ist der Sinn der Sache.
    """
    def weg():
        with admin.cursor() as c:
            for t in ("stamm.alias", "stamm.firma_uid"):
                c.execute(f"DELETE FROM {t} WHERE kennung LIKE %s",
                          ("%.example",))
        admin.commit()
    weg()
    yield
    weg()


# ------------------------------------------------------------- das Schema

def test_es_gibt_das_schema_stamm(admin):
    assert _eine(admin, "SELECT count(*) FROM information_schema.tables "
                        "WHERE table_schema='stamm' AND table_name "
                        "IN ('firma_uid','alias')") == 2


@pytest.mark.parametrize("tabelle", ["firma_uid", "alias"])
def test_die_kennung_ist_der_schluessel(admin, tabelle):
    """Eine kennung kann nur einmal vorkommen - das ist die halbe Regel
    "eine kennung = eine firma_uid". Die andere Haelfte ist, dass nichts
    von selbst zusammengelegt wird."""
    assert _eine(admin, """
        SELECT string_agg(a.attname, ',' ORDER BY a.attname)
          FROM pg_constraint c
          JOIN pg_attribute a ON a.attrelid = c.conrelid
                             AND a.attnum = ANY(c.conkey)
         WHERE c.conrelid = ('stamm.' || %s)::regclass
           AND c.contype = 'p'""", tabelle) == "kennung"


def test_firma_uid_ist_absichtlich_nicht_eindeutig(admin, sauber):
    """Ein UNIQUE dort saehe sauber aus und machte set_alias() - das
    einzige Zusammenlegen, das es gibt - unmoeglich. Nach einem Alias
    zeigen zwei kennungen auf dieselbe uid."""
    uid = _abgeleitet(TEST_KENNUNG)
    with admin.cursor() as c:
        for kennung in (TEST_KENNUNG, TEST_KENNUNG_2):
            c.execute("INSERT INTO stamm.firma_uid "
                      "(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s)",
                      (kennung, uid, "2026-11-03T09:00:00"))
        c.execute("SELECT count(*) FROM stamm.firma_uid WHERE firma_uid = %s",
                  (uid,))
        assert c.fetchone()[0] == 2
    admin.rollback()


def test_stamm_haengt_nicht_an_kern_firma(admin):
    """KEIN Fremdschluessel auf kern.firma - und das ist richtig: eine
    kennung bekommt ihre Nummer, BEVOR es irgendeine Firmenzeile gibt.
    Umgekehrt zeigt kern.firma auf die Nummer, nicht die Nummer auf die
    Firma."""
    assert _eine(admin, """
        SELECT count(*) FROM pg_constraint
         WHERE conrelid = 'stamm.firma_uid'::regclass AND contype = 'f'""") == 0


# ------------------------------------- "wird nie geloescht" als RECHT
#
# Bisher ein Satz im Kommentar plus ein Test, der den Schema-Text liest.
# Ein Satz haelt niemanden auf. Ein fehlendes Recht schon.

def test_sync_darf_die_identitaet_nicht_loeschen(sync, sauber):
    """DER Test dieser Datei.

    Geht die Identitaet verloren und rechnet jemand die Nummern neu, dann
    sind alle von Hand gemachten Zusammenlegungen lautlos aufgeloest -
    und Postgres zeigt auf Nummern, die keine Rechnung mehr erzeugt. Der
    Schaden ist still und teilweise falsch, und das ist schlimmer als ein
    lauter.
    """
    with pytest.raises(VERBOTEN):
        with sync.cursor() as c:
            c.execute("DELETE FROM stamm.firma_uid")
    sync.rollback()


def test_sync_darf_die_identitaet_nicht_leeren(sync, sauber):
    """TRUNCATE ist kein DELETE und braucht sein eigenes Verbot."""
    with pytest.raises(VERBOTEN):
        with sync.cursor() as c:
            c.execute("TRUNCATE stamm.firma_uid")
    sync.rollback()


def test_sync_darf_eine_neue_nummer_anlegen(sync, sauber):
    """Was er DARF - sonst beweist das Verbot oben nichts ueber die
    Rechte, sondern nur, dass die Verbindung kaputt ist."""
    with sync.cursor() as c:
        c.execute("INSERT INTO stamm.firma_uid "
                  "(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s)",
                  (TEST_KENNUNG, _abgeleitet(TEST_KENNUNG),
                   "2026-11-03T09:00:00"))
        assert c.rowcount == 1
    sync.rollback()


def test_sync_darf_eine_nummer_umhaengen(sync, sauber):
    """set_alias() schreibt die alte Zeile auf die uid des Ziels um -
    damit ein Leser, der Aliase nicht aufloest, die Zusammenlegung
    trotzdem sieht. Ohne UPDATE waere der Umzug nicht moeglich."""
    with sync.cursor() as c:
        c.execute("INSERT INTO stamm.firma_uid "
                  "(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s)",
                  (TEST_KENNUNG, _abgeleitet(TEST_KENNUNG),
                   "2026-11-03T09:00:00"))
        c.execute("UPDATE stamm.firma_uid SET firma_uid = %s "
                  "WHERE kennung = %s",
                  (_abgeleitet(TEST_KENNUNG_2), TEST_KENNUNG))
        assert c.rowcount == 1
    sync.rollback()


def test_sync_darf_einen_alias_wieder_loesen(sync, sauber):
    """alias_loesen() muss gehen: "Eine Zusammenlegung, die niemand
    zurueckdrehen kann, ist eine, die niemand zu machen wagt."

    Darum steht das DELETE-Verbot auf firma_uid und NICHT auf alias -
    die zwei Tabellen haben verschiedene Zusagen.
    """
    with sync.cursor() as c:
        c.execute("INSERT INTO stamm.alias "
                  "(kennung, ziel, notiz, gesetzt_am) VALUES (%s,%s,%s,%s)",
                  (TEST_KENNUNG, TEST_KENNUNG_2, "Probe",
                   "2026-11-03T09:00:00"))
        c.execute("DELETE FROM stamm.alias WHERE kennung = %s",
                  (TEST_KENNUNG,))
        assert c.rowcount == 1
    sync.rollback()


@pytest.mark.parametrize("befehl", [
    "INSERT INTO stamm.firma_uid (kennung, firma_uid, angelegt_am) "
    "VALUES ('x.example','f-x','2026-11-03')",
    "UPDATE stamm.firma_uid SET firma_uid='f-y'",
    "DELETE FROM stamm.alias",
])
def test_leser_darf_die_identitaet_nur_lesen(leser, befehl):
    with pytest.raises(VERBOTEN):
        with leser.cursor() as c:
            c.execute(befehl)
    leser.rollback()


def test_leser_darf_die_identitaet_lesen(leser):
    """Die Gegenprobe - ohne sie koennte oben auch ein fehlendes SELECT
    als bestandener Test durchgehen."""
    assert _eine(leser, "SELECT count(*) FROM stamm.firma_uid") is not None
