"""Rights on the working-state tables (Phase 6, steps 6b onwards).

The promises these tables make are in the database, not only in a
comment. Each prohibition comes with a counter-test of what IS allowed -
otherwise a broken connection would pass every "may not" test and prove
nothing about the rights.

Nothing here writes a row that stays: every write happens in a
transaction that is rolled back.
"""
import psycopg
import pytest

VERBOTEN = psycopg.errors.InsufficientPrivilege


# ------------------------------------------- 6b: Dropcontact balance

def test_sync_darf_den_guthabenverlauf_anhaengen(sync):
    with sync.cursor() as c:
        c.execute("INSERT INTO betrieb.dropcontact_guthaben "
                  "(zeit, credits_left, request_id) "
                  "VALUES ('2026-11-05T12:00:00', 1, 'rechtetest')")
    sync.rollback()


@pytest.mark.parametrize("befehl", [
    "UPDATE betrieb.dropcontact_guthaben SET credits_left = 0",
    "DELETE FROM betrieb.dropcontact_guthaben",
    "TRUNCATE betrieb.dropcontact_guthaben",
])
def test_sync_darf_den_guthabenverlauf_nicht_umschreiben(sync, befehl):
    # Ein nachtraeglich geaenderter Stand schriebe den Verbrauch eines
    # frueheren Auftrags still um (pipeline.guthaben.verbrauch).
    with pytest.raises(VERBOTEN), sync.cursor() as c:
        c.execute(befehl)


def test_leser_darf_den_guthabenverlauf_lesen(leser):
    with leser.cursor() as c:
        c.execute("SELECT count(*) FROM betrieb.dropcontact_guthaben")


# ------------------------------------------------------ 6c: the users

def test_leser_darf_die_passwort_hashes_nicht_lesen(leser):
    # coldmail_read ist Olivers Lese-Rolle. Er braucht die Hashes fuer
    # nichts, und ein bcrypt-Hash laesst sich offline angreifen.
    with pytest.raises(VERBOTEN), leser.cursor() as c:
        c.execute("SELECT passwort_hash FROM betrieb.benutzer")


def test_sync_darf_die_benutzer_lesen_und_schreiben(sync):
    with sync.cursor() as c:
        c.execute("SELECT count(*) FROM betrieb.benutzer")
        c.execute("INSERT INTO betrieb.benutzer (name, passwort_hash) "
                  "VALUES ('rechtetest', 'x')")
        c.execute("DELETE FROM betrieb.benutzer WHERE name = 'rechtetest'")
    sync.rollback()


# ------------------------------------------------------ 6d: the drafts

def test_leser_darf_die_entwuerfe_nicht_lesen(leser):
    # Ein Entwurf ist halbfertiger Kampagnentext, kein Firmendatum.
    with pytest.raises(VERBOTEN), leser.cursor() as c:
        c.execute("SELECT inhalt FROM betrieb.entwurf")


def test_sync_darf_entwuerfe_schreiben_und_loeschen(sync):
    with sync.cursor() as c:
        c.execute("INSERT INTO betrieb.entwurf (kennung, inhalt) "
                  "VALUES ('rechtetest', '{\"kennung\": \"rechtetest\"}')")
        c.execute("DELETE FROM betrieb.entwurf WHERE kennung = 'rechtetest'")
    sync.rollback()


def test_kennung_im_dokument_und_in_der_spalte_sind_gleich(sync):
    with pytest.raises(psycopg.errors.CheckViolation), sync.cursor() as c:
        c.execute("INSERT INTO betrieb.entwurf (kennung, inhalt) "
                  "VALUES ('a', '{\"kennung\": \"b\"}')")


# ------------------------------------- 6e: the paid automation judgements

def test_sync_darf_ein_urteil_ueberschreiben(sync):
    with sync.cursor() as c:
        c.execute("INSERT INTO betrieb.automation_urteil "
                  "(kennung, offers_automation_services) "
                  "VALUES ('rechtetest.de', 'no') ON CONFLICT (kennung) "
                  "DO UPDATE SET offers_automation_services = 'uncertain'")
    sync.rollback()


@pytest.mark.parametrize("befehl", [
    "DELETE FROM betrieb.automation_urteil",
    "TRUNCATE betrieb.automation_urteil",
])
def test_sync_darf_bezahlte_urteile_nicht_loeschen(sync, befehl):
    with pytest.raises(VERBOTEN), sync.cursor() as c:
        c.execute(befehl)


def test_leser_darf_die_urteile_lesen(leser):
    with leser.cursor() as c:
        c.execute("SELECT count(*) FROM betrieb.automation_urteil")


# --------------------------------- 7: approval and dispatch of a run

LAUF = "rechtetest/20000101-000000"


def _zeile(db, name, inhalt='{"campaign_id": "c-1", "freigegeben_von": "x"}'):
    with db.cursor() as c:
        c.execute("INSERT INTO betrieb.lauf_zustand (lauf, name, inhalt) "
                  "VALUES (%s, %s, %s)", (LAUF, name, inhalt))


def test_sync_darf_eine_textfreigabe_zuruecknehmen(sync):
    # --neu-ab: die Freigabe gilt den alten Texten und muss weg koennen.
    _zeile(sync, "freigabe", '{"am": "x", "von": "y"}')
    with sync.cursor() as c:
        c.execute("DELETE FROM betrieb.lauf_zustand WHERE lauf = %s", (LAUF,))
        assert c.rowcount == 1
    sync.rollback()


def test_sync_darf_eine_versandfreigabe_widerrufen(sync):
    _zeile(sync, "versand_freigabe")
    with sync.cursor() as c:
        c.execute("UPDATE betrieb.lauf_zustand SET inhalt = inhalt || "
                  "'{\"widerrufen\": true}' WHERE lauf = %s", (LAUF,))
    sync.rollback()


@pytest.mark.parametrize("name", ["abgelehnt", "versand", "versand_komplett",
                                  "_umgezogen"])
@pytest.mark.parametrize("befehl", [
    "DELETE FROM betrieb.lauf_zustand WHERE lauf = %s",
    "UPDATE betrieb.lauf_zustand SET inhalt = '{\"campaign_id\": \"z\"}' "
    "WHERE lauf = %s",
])
def test_veto_und_uebergabe_bleiben_auch_fuer_den_eigentuemer(
        admin, name, befehl):
    # Der Trigger gilt fuer jeden - auch fuer coldmail selbst.
    _zeile(admin, name)
    with pytest.raises(VERBOTEN), admin.cursor() as c:
        c.execute(befehl, (LAUF,))
    admin.rollback()


def test_der_laufzustand_wird_nicht_geleert(admin):
    with pytest.raises(VERBOTEN), admin.cursor() as c:
        c.execute("TRUNCATE betrieb.lauf_zustand")
    admin.rollback()


@pytest.mark.parametrize("name,inhalt", [
    ("versand_freigabe", '{"campaign_id": "c-1"}'),          # ohne Menschen
    ("versand_freigabe", '{"freigegeben_von": "Dafina"}'),   # ohne Kampagne
    ("versand", '{}'),
    ("versand_komplett", '{"campaign_id": ""}'),
    ("unbekannt", '{}'),
])
def test_unvollstaendige_zustaende_kommen_nicht_hinein(sync, name, inhalt):
    with pytest.raises(psycopg.errors.CheckViolation):
        _zeile(sync, name, inhalt)
    sync.rollback()


@pytest.mark.parametrize("tabelle", ["lauf_zustand", "antwort_verbraucht"])
def test_leser_sieht_die_versandsteuerung_nicht(leser, tabelle):
    with pytest.raises(VERBOTEN), leser.cursor() as c:
        c.execute(f"SELECT * FROM betrieb.{tabelle}")


def test_eine_verbrauchte_antwortfreigabe_wird_nie_wieder_frei(sync):
    with sync.cursor() as c:
        c.execute("INSERT INTO betrieb.antwort_verbraucht (digest) "
                  "VALUES (%s)", ("a" * 64,))
    with pytest.raises(VERBOTEN), sync.cursor() as c:
        c.execute("DELETE FROM betrieb.antwort_verbraucht")
    sync.rollback()


# ------------------------------------------------- 8: the customers

def test_sync_darf_kunden_anlegen_und_aendern(sync):
    with sync.cursor() as c:
        c.execute("INSERT INTO betrieb.kunde (name, inhalt) VALUES "
                  "('rechtetest', '{\"name\": \"x\"}')")
        c.execute("UPDATE betrieb.kunde SET inhalt = '{\"name\": \"y\"}' "
                  "WHERE name = 'rechtetest'")
    sync.rollback()


@pytest.mark.parametrize("befehl", ["DELETE FROM betrieb.kunde",
                                    "TRUNCATE betrieb.kunde"])
def test_sync_darf_keinen_kunden_loeschen(sync, befehl):
    # Laufordner zeigen auf ihren Kunden; die Freigabeseite laedt ihn vor
    # dem Versand neu.
    with pytest.raises(VERBOTEN), sync.cursor() as c:
        c.execute(befehl)


def test_leser_sieht_die_angebote_nicht(leser):
    with pytest.raises(VERBOTEN), leser.cursor() as c:
        c.execute("SELECT inhalt FROM betrieb.kunde")


@pytest.mark.parametrize("name,inhalt", [
    ("../users", '{}'), (".versteckt", '{}'), ("acme", '[1, 2]'),
])
def test_ein_kunde_ist_ein_dateiname_und_ein_objekt(sync, name, inhalt):
    with pytest.raises(psycopg.errors.CheckViolation), sync.cursor() as c:
        c.execute("INSERT INTO betrieb.kunde (name, inhalt) VALUES (%s, %s)",
                  (name, inhalt))
    sync.rollback()
