"""Olivers Ansicht und die Rolle am Benutzer (Phase 8, 10.11.2026).

Dafina: "vetem ato per fushate" - gefiltert wird in der DATENBANK, nicht
auf der Seite. Ein Fehler im Seitencode kann damit keine Firma zeigen,
die nicht hineingehoert, weil sie in dieser Ansicht gar nicht vorkommt.
"""
import psycopg
import pytest

VORSILBE = "f-bertest"


def _spalten(db, name):
    with db.cursor() as c:
        c.execute("""SELECT column_name FROM information_schema.columns
                      WHERE table_schema='public' AND table_name=%s
                      ORDER BY ordinal_position""", (name,))
        return [z[0] for z in c.fetchall()]


@pytest.fixture
def firmen(admin):
    """Zwei Firmen: eine kampagnenfaehige und eine nicht."""
    def weg():
        with admin.cursor() as c:
            c.execute("DELETE FROM kern.firma WHERE firma_uid LIKE %s",
                      (VORSILBE + "%",))
        admin.commit()

    weg()
    with admin.cursor() as c:
        c.execute(
            "INSERT INTO kern.firma (firma_uid, kennung, name, "
            "campaign_eligible, ineligibility_reason) VALUES "
            "(%s,%s,%s,true,''), (%s,%s,%s,false,'it_profile_no')",
            (f"{VORSILBE}-ja", "bertest-ja.example", "Darf Firma",
             f"{VORSILBE}-nein", "bertest-nein.example", "Darf Nicht Firma"))
    admin.commit()
    yield
    weg()


# ------------------------------------------------------------ die Falle

def test_beide_ansichten_haben_dieselben_spalten(admin):
    """`SELECT *` friert die Spaltenliste beim ANLEGEN ein.

    public.datawarehouse_kampagne ist mit `SELECT * FROM
    public.datawarehouse` gebaut. Wer spaeter in der grossen Ansicht eine
    Spalte hinzufuegt oder entfernt - so wie
    18-datawarehouse-datum.sql es getan hat - und diese hier nicht
    mit-erneuert, zeigt Oliver still die alten Spalten.

    Faellt dieser Test, ist 19-berichte-rolle.sql noch einmal
    einzuspielen - auf BEIDEN Maschinen.
    """
    gross = _spalten(admin, "datawarehouse")
    olivers = _spalten(admin, "datawarehouse_kampagne")
    assert olivers == gross, (
        "Die Ansichten sind auseinandergelaufen. Fehlen bei Oliver: "
        f"{[s for s in gross if s not in olivers]}; zu viel: "
        f"{[s for s in olivers if s not in gross]}")


# -------------------------------------------------- nur kampagnenfaehige

def test_eine_kampagnenfaehige_firma_steht_drin(admin, firmen):
    with admin.cursor() as c:
        c.execute('SELECT count(*) FROM public.datawarehouse_kampagne '
                  'WHERE "ID" = %s', (f"{VORSILBE}-ja",))
        assert c.fetchone()[0] == 1


def test_eine_nicht_kampagnenfaehige_firma_steht_nicht_drin(admin, firmen):
    """Der eigentliche Zweck der Ansicht.

    Geprueft wird mit einer echten Zeile, nicht mit einer Zahl: eine
    Zaehlung koennte auch stimmen, wenn die Bedingung zufaellig passt.
    """
    with admin.cursor() as c:
        c.execute('SELECT count(*) FROM public.datawarehouse_kampagne '
                  'WHERE "ID" = %s', (f"{VORSILBE}-nein",))
        assert c.fetchone()[0] == 0
        # ... in der grossen Ansicht steht sie aber sehr wohl.
        c.execute('SELECT count(*) FROM public.datawarehouse '
                  'WHERE "ID" = %s', (f"{VORSILBE}-nein",))
        assert c.fetchone()[0] == 1


def test_in_der_ganzen_ansicht_ist_keine_ungeeignete_firma(admin):
    with admin.cursor() as c:
        c.execute("SELECT count(*) FROM public.datawarehouse_kampagne "
                  "WHERE NOT campaign_eligible")
        assert c.fetchone()[0] == 0


# ------------------------------------------------------------ die Rechte

def test_der_leser_darf_olivers_ansicht_lesen(leser):
    with leser.cursor() as c:
        c.execute("SELECT count(*) FROM public.datawarehouse_kampagne")
        assert c.fetchone()[0] >= 0


def test_der_leser_darf_olivers_ansicht_nicht_beschreiben(leser):
    with pytest.raises((psycopg.errors.InsufficientPrivilege,
                        psycopg.errors.ObjectNotInPrerequisiteState,
                        psycopg.errors.FeatureNotSupported)):
        with leser.cursor() as c:
            c.execute("DELETE FROM public.datawarehouse_kampagne")
    leser.rollback()


def test_der_leser_kommt_nicht_an_die_benutzer(leser):
    """Die Rolle steht bei den Benutzern - und die liest er nicht.

    Sonst koennte wer seine Zugangsdaten hat die Passwort-Hashes des
    Teams lesen.
    """
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with leser.cursor() as c:
            c.execute("SELECT count(*) FROM betrieb.benutzer")
    leser.rollback()


# ------------------------------------------------------- die Rolle selbst

def test_neue_benutzer_sind_team(admin):
    """Default 'team' - sonst waere nach dem Update niemand mehr drin."""
    with admin.cursor() as c:
        c.execute("INSERT INTO betrieb.benutzer (name, passwort_hash) "
                  "VALUES ('bertest-neu', 'x') RETURNING rolle")
        assert c.fetchone()[0] == "team"
    admin.rollback()


def test_eine_rolle_die_es_nicht_gibt_lehnt_die_datenbank_ab(admin):
    """Nicht nur Python prueft das - die Datenbank auch.

    Ein Tippfehler per Hand (UPDATE ... SET rolle='bericht') soll hier
    scheitern, nicht erst beim naechsten Login auffallen.
    """
    with pytest.raises(psycopg.errors.CheckViolation):
        with admin.cursor() as c:
            c.execute("INSERT INTO betrieb.benutzer "
                      "(name, passwort_hash, rolle) "
                      "VALUES ('bertest-falsch', 'x', 'bericht')")
    admin.rollback()
