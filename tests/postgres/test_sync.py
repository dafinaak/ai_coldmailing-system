"""Der Sync SQLite -> Postgres (Phase 5, 03.11.2026).

Dafinas Auftrag: jede Zeile muss ankommen, und nichts darf unterwegs
verschwinden. Das ist hier keine Floskel -- im Oktober hat genau diese
Projektwoche sechs Schritte gefunden, die lautlos ein falsches Ergebnis
geschrieben haben statt anzuhalten. Ein Sync, der "fertig" meldet und
3.000 Zeilen weggelassen hat, waere der siebte.

Darum laeuft jeder Lauf in einer Transaktion und wird danach GEZAEHLT:
`pruefen()` vergleicht beide Seiten Tabelle fuer Tabelle und gibt zurueck,
was nicht uebereinstimmt. Ein Lauf ohne diese Gegenrechnung gilt nicht
als fertig.

Die Testquellen tragen EXAKT das Schema der echten Dateien -- die DDL
wird aus daten/master.db und daten/stamm.db kopiert, nicht abgeschrieben.
Kommt in master.db eine Spalte dazu, laufen diese Tests darueber, statt
sie zu vergessen.
"""
import sqlite3

import pytest

psycopg = pytest.importorskip("psycopg")

from pipeline import pg_sync  # noqa: E402

pytestmark = pytest.mark.postgres

# Eigene Kennungen, damit ein Lauf die echten Daten nicht beruehrt und
# zwei Testlaeufe sich nicht ins Gehege kommen.
UID_A = "f-synctest-aaa"
UID_B = "f-synctest-bbb"
UID_C = "f-synctest-ccc"
ALLE_UIDS = (UID_A, UID_B, UID_C)

ECHTE_MASTER = "daten/master.db"
ECHTE_HISTORIE = "daten/historie.db"


def _ddl(pfad: str, tabellen=None) -> list:
    """Die CREATE-Anweisungen der echten Datei - keine abgeschriebene Kopie."""
    db = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)
    try:
        return [s for (s,) in db.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")
            if s and (tabellen is None
                      or any(t in s for t in tabellen))]
    finally:
        db.close()


@pytest.fixture
def quellen(tmp_path, admin):
    """Die Quellen des Syncs.

    Seit dem 03.11.2026 (Phase 6, Schritt 3) ist der Stamm KEINE Datei
    mehr: die Identitaet liegt in Postgres, und der Sync liest sie ueber
    dieselbe Verbindung. Darum legt diese Fixture nur noch master.db und
    historie.db an und gibt die Verbindung mit - eine stamm-Datei hier
    waere ein zweites Buch, das niemand liest.
    """
    pfade = {"pg": admin}
    for name, echt in (("master", ECHTE_MASTER),
                       ("historie", ECHTE_HISTORIE)):
        p = tmp_path / f"{name}.db"
        db = sqlite3.connect(p)
        for anweisung in _ddl(echt):
            try:
                db.execute(anweisung)
            except sqlite3.OperationalError:
                pass          # Index auf eine Tabelle, die wir nicht brauchen
        db.commit()
        db.close()
        pfade[name] = str(p)
    return pfade


def _firma(quellen, uid, kennung, name, **extra):
    """Eine Firma in master.db + ihre uid in stamm.db."""
    felder = {"firma_uid": uid, "kennung": kennung, "name": name}
    felder.update(extra)
    db = sqlite3.connect(quellen["master"])
    spalten = ", ".join(felder)
    platz = ", ".join("?" * len(felder))
    db.execute(f"INSERT INTO companies ({spalten}) VALUES ({platz})",
               tuple(felder.values()))
    zeilen_id = db.execute("SELECT id FROM companies WHERE firma_uid = ?",
                           (uid,)).fetchone()[0]
    db.commit()
    db.close()
    # Die Identitaet gehoert nach Postgres - dort liest der Sync sie.
    with quellen["pg"].cursor() as c:
        c.execute("INSERT INTO stamm.firma_uid "
                  "(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s) "
                  "ON CONFLICT (kennung) DO NOTHING",
                  (kennung, uid, "2026-11-03T09:00:00"))
    quellen["pg"].commit()
    return zeilen_id


def _entscheider(quellen, company_id, **felder):
    felder["company_id"] = company_id
    db = sqlite3.connect(quellen["master"])
    db.execute(f"INSERT INTO decision_makers ({', '.join(felder)}) "
               f"VALUES ({', '.join('?' * len(felder))})",
               tuple(felder.values()))
    db.commit()
    db.close()


def _quelle(quellen, company_id, **felder):
    felder["company_id"] = company_id
    db = sqlite3.connect(quellen["master"])
    db.execute(f"INSERT INTO company_sources ({', '.join(felder)}) "
               f"VALUES ({', '.join('?' * len(felder))})",
               tuple(felder.values()))
    db.commit()
    db.close()


@pytest.fixture
def sauber(admin):
    """Vor und nach jedem Test: die Test-Firmen aus Postgres raus."""
    def weg():
        with admin.cursor() as c:
            for t in ("historie.kontakt", "historie.uebergabe",
                      "historie.opt_out", "kern.entscheider",
                      "kern.firma_quelle"):
                c.execute(f"DELETE FROM {t} WHERE firma_uid = ANY(%s)",
                          (list(ALLE_UIDS),))
            # Seit dem 03.11.2026 kann eine Historie-Zeile firma_uid NULL
            # haben und trotzdem ihre Domain tragen (Phase 6 Schritt 2) -
            # nach uid allein bliebe sie liegen. ".example" ist eine
            # reservierte Endung, eine echte kennung kann nie so lauten.
            for t in ("historie.kontakt", "historie.uebergabe",
                      "historie.opt_out", "stamm.alias", "stamm.firma_uid"):
                c.execute(f"DELETE FROM {t} WHERE kennung LIKE %s",
                          ("%.example",))
            c.execute("UPDATE kern.firma SET zusammengelegt_in = NULL "
                      "WHERE firma_uid = ANY(%s)", (list(ALLE_UIDS),))
            c.execute("DELETE FROM kern.firma WHERE firma_uid = ANY(%s)",
                      (list(ALLE_UIDS),))
        admin.commit()
    weg()
    yield
    admin.rollback()
    weg()


def _eine(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        z = c.fetchone()
    return z[0] if z else None


# ---------------------------------------------------------------- die Schleuse

def test_ohne_die_passende_schema_version_laeuft_nichts(admin, quellen):
    """Schreiben in ein Schema, dem Spalten fehlen, waere der stille Weg.

    Die Version sagt, ob kern.firma it_profil kennt. Fehlt sie, haelt der
    Sync an und nennt die Datei - statt das Urteil wegzulassen.
    """
    with admin.cursor() as c:
        c.execute("SELECT MAX(version) FROM public.schema_version")
        echt = c.fetchone()[0]
    assert echt >= pg_sync.BRAUCHT_VERSION

    class ZuAlt:
        """Eine Datenbank, die sich als Version 2 ausgibt."""
        def cursor(self):
            return self
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def execute(self, *a, **k):
            return self
        def fetchone(self):
            return (pg_sync.BRAUCHT_VERSION - 1,)

    with pytest.raises(pg_sync.SyncFehler) as fehler:
        pg_sync.version_pruefen(ZuAlt())
    assert "04-it-profil.sql" in str(fehler.value)


# ------------------------------------------------------------- die Firma selbst

def test_eine_firma_kommt_mit_allen_feldern_an(admin, quellen, sauber):
    _firma(quellen, UID_A, "a.example", "Firma A",
           domain="a.example", plz="30159", ort="Hannover",
           it_profil="yes", it_profil_grund="reiner IT-Dienstleister",
           campaign_eligible=1, completeness=80,
           created_at="2026-10-22T09:43:04", updated_at="2026-10-22T09:43:04")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)

    with admin.cursor() as c:
        c.execute("""SELECT name, plz, ort, it_profil, it_profil_grund,
                            campaign_eligible, completeness
                     FROM kern.firma WHERE firma_uid = %s""", (UID_A,))
        zeile = c.fetchone()
    assert zeile == ("Firma A", "30159", "Hannover", "yes",
                     "reiner IT-Dienstleister", True, 80)


def test_das_it_profil_urteil_geht_nicht_verloren(admin, quellen, sauber):
    """Die Spalte, fuer die 04-it-profil.sql ueberhaupt geschrieben wurde."""
    _firma(quellen, UID_A, "a.example", "Firma A",
           it_profil="no", it_profil_grund="eigene Software")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT it_profil FROM kern.firma WHERE firma_uid=%s",
                 UID_A) == "no"


def test_null_und_eins_werden_echte_wahrheitswerte(admin, quellen, sauber):
    """SQLite kennt kein boolean; 0/1 muessen als false/true ankommen."""
    _firma(quellen, UID_A, "a.example", "Ja", campaign_eligible=1)
    _firma(quellen, UID_B, "b.example", "Nein", campaign_eligible=0)
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT campaign_eligible FROM kern.firma "
                        "WHERE firma_uid=%s", UID_A) is True
    assert _eine(admin, "SELECT campaign_eligible FROM kern.firma "
                        "WHERE firma_uid=%s", UID_B) is False


# ------------------------------------------- Entscheider und Quellen, per uid

def test_entscheider_haengen_an_der_uid_nicht_an_der_zeilennummer(
        admin, quellen, sauber):
    """companies.id wandert bei jedem Neuaufbau - firma_uid nie.

    Darum ist das die eine Uebersetzung, die der Sync machen muss. Ginge
    sie schief, haengte eine Person unter der falschen Firma - und das
    Angebot ginge an die falsche Adresse.
    """
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    id_b = _firma(quellen, UID_B, "b.example", "Firma B")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _entscheider(quellen, id_b, name="Bert B", email="bert@b.example")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)

    assert _eine(admin, "SELECT email FROM kern.entscheider "
                        "WHERE firma_uid=%s", UID_A) == "anna@a.example"
    assert _eine(admin, "SELECT email FROM kern.entscheider "
                        "WHERE firma_uid=%s", UID_B) == "bert@b.example"


def test_quellen_kommen_mit(admin, quellen, sauber):
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _quelle(quellen, id_a, provider="google_maps", herkunft="zona30",
            collected_at="2026-10-21T08:00:00")
    _quelle(quellen, id_a, provider="overpass", herkunft="zona30",
            collected_at="2026-10-21T08:05:00")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT count(*) FROM kern.firma_quelle "
                        "WHERE firma_uid=%s", UID_A) == 2


# ------------------------------------------------------- zweimal laufen lassen

def test_zweimal_laufen_verdoppelt_nichts(admin, quellen, sauber):
    """Der Spiegel wird oft neu gezogen - jeder Lauf muss dasselbe ergeben."""
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _quelle(quellen, id_a, provider="google_maps", herkunft="zona30")

    for _ in range(2):
        pg_sync.sync(admin, quellen["master"],
                     quellen["historie"], log=lambda *a: None)

    assert _eine(admin, "SELECT count(*) FROM kern.firma "
                        "WHERE firma_uid=%s", UID_A) == 1
    assert _eine(admin, "SELECT count(*) FROM kern.entscheider "
                        "WHERE firma_uid=%s", UID_A) == 1
    assert _eine(admin, "SELECT count(*) FROM kern.firma_quelle "
                        "WHERE firma_uid=%s", UID_A) == 1


def test_ein_geaenderter_name_kommt_nach(admin, quellen, sauber):
    _firma(quellen, UID_A, "a.example", "Alter Name")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    db = sqlite3.connect(quellen["master"])
    db.execute("UPDATE companies SET name='Neuer Name' WHERE firma_uid=?",
               (UID_A,))
    db.commit()
    db.close()
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT name FROM kern.firma WHERE firma_uid=%s",
                 UID_A) == "Neuer Name"


def test_ein_entscheider_der_in_sqlite_weg_ist_verschwindet_auch(
        admin, quellen, sauber):
    """kern ist ein Spiegel: was in master.db nicht mehr steht, steht hier
    auch nicht mehr. Fuer Entscheider und Quellen gilt das -- fuer die
    FIRMA nicht, die wird nie geloescht (eigener Test)."""
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _entscheider(quellen, id_a, name="Bert B", email="bert@a.example")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT count(*) FROM kern.entscheider "
                        "WHERE firma_uid=%s", UID_A) == 2

    db = sqlite3.connect(quellen["master"])
    db.execute("DELETE FROM decision_makers WHERE email='bert@a.example'")
    db.commit()
    db.close()
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT count(*) FROM kern.entscheider "
                        "WHERE firma_uid=%s", UID_A) == 1


# ----------------------------------------------------- die Historie ist heilig

def test_eine_firma_mit_historie_wird_nie_geloescht(admin, quellen, sauber):
    """Selbst wenn sie aus master.db faellt.

    historie.kontakt zeigt mit ON DELETE RESTRICT auf die Firma. Ein Sync,
    der kern einfach leerraeumt, wuerde hier scheitern -- und zwar mitten
    im Lauf. Darum loescht er Firmen gar nicht.
    """
    _firma(quellen, UID_A, "a.example", "Firma A")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("INSERT INTO historie.kontakt (firma_uid, nummer, datum) "
                  "VALUES (%s, 1, '2026-11-03')", (UID_A,))
    admin.commit()

    db = sqlite3.connect(quellen["master"])
    db.execute("DELETE FROM companies WHERE firma_uid=?", (UID_A,))
    db.commit()
    db.close()
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)

    assert _eine(admin, "SELECT count(*) FROM kern.firma "
                        "WHERE firma_uid=%s", UID_A) == 1
    assert _eine(admin, "SELECT count(*) FROM historie.kontakt "
                        "WHERE firma_uid=%s", UID_A) == 1


def test_eine_firma_die_bleibt_und_historie_hat_laesst_sich_weiter_spiegeln(
        admin, quellen, sauber):
    """Der normale Fall - und der, an dem "loeschen und neu schreiben" bricht.

    Die meisten Firmen bleiben in master.db stehen und sammeln mit der
    Zeit Historie an. Ein Sync, der die Firmen, die er schreiben will,
    vorher loescht, laeuft genau hier in den Fremdschluessel
    (ON DELETE RESTRICT) - mitten im Lauf, nach den ersten Zehntausend.
    Der Test davor deckt das nicht ab: dort war die Firma aus master.db
    schon verschwunden, die Loeschliste also leer.
    """
    _firma(quellen, UID_A, "a.example", "Firma A")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("INSERT INTO historie.kontakt (firma_uid, nummer, datum) "
                  "VALUES (%s, 1, '2026-11-03')", (UID_A,))
    admin.commit()

    # Die Firma steht weiter in master.db, nur ihr Name aendert sich.
    db = sqlite3.connect(quellen["master"])
    db.execute("UPDATE companies SET name='Firma A neu' WHERE firma_uid=?",
               (UID_A,))
    db.commit()
    db.close()
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)

    assert _eine(admin, "SELECT name FROM kern.firma WHERE firma_uid=%s",
                 UID_A) == "Firma A neu"
    assert _eine(admin, "SELECT count(*) FROM historie.kontakt "
                        "WHERE firma_uid=%s", UID_A) == 1


# ----------------------------------------------------- zusammengelegte Firmen

def test_ein_alias_wird_zur_zusammenlegung(admin, quellen, sauber):
    """stamm.db alias -> kern.firma.zusammengelegt_in (Phase 4).

    Der Zeiger geht auf eine ANDERE Firma, also koennen die Firmen nicht
    in einem Durchgang entstehen: erst alle Zeilen, dann die Zeiger.
    """
    _firma(quellen, UID_A, "a.example", "Firma A")
    _firma(quellen, UID_B, "b.example", "Firma B")
    with admin.cursor() as c:
        c.execute("INSERT INTO stamm.alias (kennung, ziel, notiz, gesetzt_am) "
                  "VALUES (%s,%s,%s,%s)",
                  ("b.example", "a.example", "dieselbe Firma", "2026-11-03"))
    admin.commit()
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert _eine(admin, "SELECT zusammengelegt_in FROM kern.firma "
                        "WHERE firma_uid=%s", UID_B) == UID_A


# -------------------------------------------------------------- die Gegenrechnung

def test_pruefen_ist_still_wenn_alles_stimmt(admin, quellen, sauber):
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _quelle(quellen, id_a, provider="google_maps", herkunft="zona30")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    assert pg_sync.pruefen(admin, quellen["master"]) == []


def test_pruefen_findet_eine_fehlende_firma(admin, quellen, sauber):
    """Die Gegenrechnung ist der Grund, warum ein Lauf als fertig gilt.

    Fehlt in Postgres eine Zeile, die in SQLite steht, muss sie genannt
    werden -- lautlos durchgehen darf das nicht.
    """
    _firma(quellen, UID_A, "a.example", "Firma A")
    _firma(quellen, UID_B, "b.example", "Firma B")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("DELETE FROM kern.firma WHERE firma_uid=%s", (UID_B,))
    admin.commit()

    gjetje = pg_sync.pruefen(admin, quellen["master"])
    assert gjetje, "eine fehlende Firma muss gefunden werden"
    assert any("firma" in g for g in gjetje)


def test_pruefen_findet_fehlende_entscheider(admin, quellen, sauber):
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _entscheider(quellen, id_a, name="Bert B", email="bert@a.example")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("DELETE FROM kern.entscheider WHERE email=%s",
                  ("bert@a.example",))
    admin.commit()
    gjetje = pg_sync.pruefen(admin, quellen["master"])
    assert any("entscheider" in g for g in gjetje)


def test_der_lauf_meldet_was_er_geschrieben_hat(admin, quellen, sauber):
    """Eine Zahl, die man gegen master.db halten kann."""
    id_a = _firma(quellen, UID_A, "a.example", "Firma A")
    _firma(quellen, UID_B, "b.example", "Firma B")
    _entscheider(quellen, id_a, name="Anna A", email="anna@a.example")
    _quelle(quellen, id_a, provider="google_maps", herkunft="zona30")
    bericht = pg_sync.sync(admin, quellen["master"],
                           quellen["historie"], log=lambda *a: None)
    assert bericht["firma"] == 2
    assert bericht["entscheider"] == 1
    assert bericht["firma_quelle"] == 1


def test_eine_firma_ohne_uid_wird_genannt_nicht_uebersprungen(
        admin, quellen, sauber):
    """Die eine Zeile, die der Sync nicht uebersetzen kann.

    Ohne firma_uid gibt es in Postgres keinen Platz fuer sie. Sie
    stillschweigend auszulassen waere genau der Fehler, den diese Woche
    sechsmal gekostet hat -- also wird sie gemeldet.

    `firma_uid` ist in master.db NOT NULL, aber der leere String kommt
    durch: NOT NULL verbietet ihn nicht. Das ist die Luecke, die hier
    geprueft wird - eine echte, keine erfundene.
    """
    db = sqlite3.connect(quellen["master"])
    db.execute("INSERT INTO companies (firma_uid, kennung, name) "
               "VALUES (?,?,?)", ("", "ohne.example", "Ohne UID"))
    db.commit()
    db.close()
    bericht = pg_sync.sync(admin, quellen["master"],
                           quellen["historie"], log=lambda *a: None)
    assert bericht["ohne_uid"] == 1
    assert any("ohne.example" in z for z in bericht["gemeldet"])


# ------------------------------------- Die Historie geht wirklich mit ueber
#
# Luecke, gefunden am 03.11.2026: KEIN Test hat je eine Historie-Zeile
# DURCH den Sync geschickt. Die Tests oben setzen sie direkt in Postgres
# ein, und die echte historie.db ist leer - also lief _historie() immer
# ueber null Zeilen. Dadurch haette ein falsches ON CONFLICT (es stand bis
# heute auf den alten Spalten) nicht einen einzigen Test gestoert.

def _historie_zeile(quellen, tabelle, **felder):
    db = sqlite3.connect(quellen["historie"])
    db.execute(f"INSERT INTO {tabelle} ({', '.join(felder)}) "
               f"VALUES ({', '.join('?' * len(felder))})",
               tuple(felder.values()))
    db.commit()
    db.close()


def test_die_historie_kommt_mit_firma_und_domain_an(admin, quellen, sauber):
    """Der normale Fall: die Firma ist bekannt, also stehen hinterher
    BEIDE da - die uid (darueber verbindet Olivers Ansicht) und die
    Domain (daran haengt die Einmaligkeit, wie in SQLite)."""
    _firma(quellen, UID_A, "a.example", "Firma A")
    _historie_zeile(quellen, "opt_out", kennung="a.example",
                    email="wer@a.example", datum="2026-11-03", weg="email",
                    erfasst_am="2026-11-03T09:00:00")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("SELECT firma_uid, kennung, email FROM historie.opt_out "
                  "WHERE kennung = %s", ("a.example",))
        assert c.fetchone() == (UID_A, "a.example", "wer@a.example")


def test_ein_widerspruch_ohne_bekannte_firma_behaelt_seine_domain(
        admin, quellen, sauber):
    """DER Fall, der den Fehler gekostet haette.

    Eine Firma sagt "nicht mehr anschreiben". Sie steht nicht in
    master.db - vielleicht nie gesammelt, vielleicht laengst
    rausgefallen. Es gibt kein persoenliches Postfach, nur die Domain.

    Vorher: firma_uid NULL, email '' - und damit mitten in die
    CHECK-Bedingung. Der Sync waere an diesem einen Widerspruch
    gescheitert. Waere die Bedingung weicher gewesen, waere er
    durchgelaufen und die Domain weg - und pipeline/config.py baut die
    Sperrliste aus genau dieser Domain.
    """
    _firma(quellen, UID_A, "a.example", "Firma A")
    _historie_zeile(quellen, "opt_out", kennung="niemals-gesammelt.example",
                    datum="2026-11-03", weg="telefon",
                    erfasst_am="2026-11-03T09:00:00")
    bericht = pg_sync.sync(admin, quellen["master"],
                           quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("SELECT firma_uid, kennung FROM historie.opt_out "
                  "WHERE kennung = %s", ("niemals-gesammelt.example",))
        zeile = c.fetchone()
    assert zeile, "der Widerspruch ist beim Umzug verloren gegangen"
    assert zeile == (None, "niemals-gesammelt.example")
    # Gemeldet, nicht verschwiegen: ohne Firma ist die Zeile in Ordnung,
    # aber jemand soll sie sehen.
    assert any("niemals-gesammelt.example" in z for z in bericht["gemeldet"])


def test_zwei_unbekannte_firmen_bleiben_zwei_widersprueche(admin, quellen,
                                                           sauber):
    """Beide ohne uid, beide ohne Postfach. Haengt die Einmaligkeit an
    (firma_uid, email), sind sie EINE Zeile - und mit ON CONFLICT DO
    NOTHING verschwindet der zweite lautlos. Das ist der Unterschied
    zwischen einem Fehler, den man sieht, und einem, den man nicht
    sieht."""
    for domain in ("erste.example", "zweite.example"):
        _historie_zeile(quellen, "opt_out", kennung=domain,
                        datum="2026-11-03", erfasst_am="2026-11-03T09:00:00")
    pg_sync.sync(admin, quellen["master"],
                 quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        c.execute("SELECT count(*) FROM historie.opt_out "
                  "WHERE kennung IN ('erste.example','zweite.example')")
        assert c.fetchone()[0] == 2


def test_der_sync_darf_zweimal_laufen_ohne_die_historie_zu_verdoppeln(
        admin, quellen, sauber):
    """Dafinas Regel: die Historie wird nur ergaenzt. Zweimal derselbe
    Lauf bleibt eine Zeile - sonst wuechse sie bei jedem Sync."""
    _firma(quellen, UID_A, "a.example", "Firma A")
    _historie_zeile(quellen, "kontakt_versuch", kennung="a.example",
                    person_email="wer@a.example", nummer=1,
                    datum="2026-11-03", erfasst_am="2026-11-03T09:00:00")
    _historie_zeile(quellen, "coldcaller_uebergabe", kennung="a.example",
                    name="Ein ColdCaller", datum="2026-11-03",
                    erfasst_am="2026-11-03T09:00:00")
    for _ in range(2):
        pg_sync.sync(admin, quellen["master"],
                     quellen["historie"], log=lambda *a: None)
    with admin.cursor() as c:
        for tabelle in ("historie.kontakt", "historie.uebergabe"):
            c.execute(f"SELECT count(*) FROM {tabelle} WHERE kennung = %s",
                      ("a.example",))
            assert c.fetchone()[0] == 1, f"{tabelle} hat sich verdoppelt"
