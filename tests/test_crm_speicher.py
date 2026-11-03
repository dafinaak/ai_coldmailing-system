"""Der Vertrag des CRM-Speichers - gepruefen gegen BEIDE Speicher.

Seit dem 03.11.2026 (Phase 6, Schritt 1) gibt es die CRM-Kontakte
zweimal: in kontakte.db (SQLite, wie seit Juli) und in crm.kontakt
(Postgres, das neue Zuhause). Dafina: "postgras duhet me qene baza e
vertet dhe atje duhet me shku te dhenat" - und dazu: "ki kujdes qe mos
me fail projekti".

Genau dafuer laufen diese Tests jetzt zweimal, einmal je Speicher. Die
Pruefungen darin sind unveraendert die vom Juli; nur woher der Speicher
kommt, ist neu. Verhaelt sich Postgres irgendwo anders als SQLite,
faellt hier ein Test - nicht der Betrieb. Umgestellt wird erst danach.

Die Postgres-Fassung laeuft in einem EIGENEN Schema je Testlauf. Der
Grund ist handfest: diese Tests zaehlen Zeilen (`len(s.kontakte()) == 1`),
muessten also vorher alles leerraeumen - und wuerden damit echte
Kontakte loeschen, sobald welche in crm.kontakt stehen. Mit eigenem
Schema koennen sie die echten Zeilen gar nicht erreichen.

Die Tabelle im Testschema entsteht aus der ECHTEN DDL in
deploy/postgres/05-crm.sql, nicht aus einer abgeschriebenen Kopie:
aendert sich dort eine Spalte, laufen diese Tests darueber.
"""
import re
from pathlib import Path

import pytest

from web.crm_speicher import STUFEN, KontakteSpeicher

PROJEKT = Path(__file__).resolve().parent.parent
MIGRATION = PROJEKT / "deploy/postgres/05-crm.sql"
UHR = "2026-07-29T12:00:00"


def _pg_url():
    """Die URL aus .env, ohne os.environ anzufassen.

    Geliehen aus tests/postgres/conftest.py - dort steht auch, warum
    nicht lade_dotenv() benutzt wird: das schriebe die ganze .env nach
    os.environ, und Tests, die "kein Schluessel gesetzt" pruefen, haetten
    ploetzlich einen.
    """
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


def _tabelle_im_schema(db, schema: str) -> None:
    """Die echte CREATE TABLE aus 05-crm.sql, in ein eigenes Schema."""
    sql = MIGRATION.read_text(encoding="utf-8")
    anfang = sql.index("CREATE TABLE IF NOT EXISTS crm.kontakt")
    ende = sql.index(");", anfang) + 2
    ddl = sql[anfang:ende].replace("crm.kontakt", f"{schema}.kontakt")
    # Die CONSTRAINT-Namen muessen je Schema eigene sein.
    ddl = ddl.replace("CONSTRAINT kontakt_stufe_bekannt",
                      f"CONSTRAINT {schema}_stufe_bekannt")
    with db.cursor() as c:
        c.execute(f"CREATE SCHEMA {schema}")
        c.execute(ddl)
    db.commit()


@pytest.fixture(params=["sqlite", "postgres"])
def mach_speicher(request, tmp_path):
    """Gibt eine Fabrik zurueck: mach_speicher(uhr=...) -> Speicher.

    Eine Fabrik und nicht der Speicher selbst, weil ein Test eine eigene
    Uhr braucht (der Zeitstempel beim Stufenwechsel).
    """
    if request.param == "sqlite":
        yield lambda uhr=None: KontakteSpeicher(
            tmp_path / "kontakte.db", uhr=uhr or (lambda: UHR))
        return

    psycopg = pytest.importorskip(
        "psycopg", reason="psycopg ist nicht installiert")
    url = _pg_url()
    if not url:
        pytest.skip("POSTGRES_URL steht nicht in .env")
    try:
        db = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError as fehler:
        pytest.skip(
            "Postgres nicht erreichbar - starten mit: docker compose "
            f"--env-file .env -f deploy/docker-compose.postgres.yml up -d "
            f"({fehler})")

    from web.crm_speicher_pg import KontaktePostgres

    # Der Name traegt die Test-Id, damit zwei Laeufe sich nicht begegnen.
    schema = "crmtest_" + re.sub(r"[^a-z0-9]+", "_",
                                 request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        _tabelle_im_schema(db, schema)
        yield lambda uhr=None: KontaktePostgres(
            url, uhr=uhr or (lambda: UHR), schema=schema)
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


def test_kontakt_anlegen_und_lesen(mach_speicher):
    s = mach_speicher()
    neu = s.kontakt_anlegen("m.ehlers@itanix.de", name="Malte Ehlers",
                            firma="ITANIX GmbH", kampagne="partnerschaft-it")
    assert neu is True
    k, = s.kontakte()
    assert k["email"] == "m.ehlers@itanix.de"
    assert k["name"] == "Malte Ehlers"
    assert k["firma"] == "ITANIX GmbH"
    assert k["kampagne"] == "partnerschaft-it"
    assert k["stufe"] == "neuer_lead"          # Einstiegs-Stufe
    assert k["angelegt_am"] == UHR


def test_doppelte_email_wird_nicht_doppelt_angelegt(mach_speicher):
    # Entscheidung 29.07.: je E-Mail-Adresse genau ein Kontakt.
    s = mach_speicher()
    assert s.kontakt_anlegen("a@b.de", name="A", firma="B", kampagne="k1")
    assert s.kontakt_anlegen("a@b.de", name="Anders", firma="B",
                             kampagne="k1") is False
    assert len(s.kontakte()) == 1
    assert s.kontakte()[0]["name"] == "A"      # Erstes gewinnt, nichts weg


def test_stufe_wechseln_mit_zeitstempel_und_nur_gueltige_stufen(mach_speicher):
    zeiten = iter(["2026-07-29T12:00:00", "2026-07-30T09:00:00"])
    s = mach_speicher(uhr=lambda: next(zeiten))
    s.kontakt_anlegen("a@b.de", name="A", firma="B", kampagne="k1")
    s.stufe_setzen("a@b.de", "angebot")
    k, = s.kontakte()
    assert k["stufe"] == "angebot"
    assert k["stufe_geaendert_am"] == "2026-07-30T09:00:00"
    with pytest.raises(ValueError, match="Unbekannte Stufe"):
        s.stufe_setzen("a@b.de", "raketenstart")


def test_filter_und_zaehler_je_kampagne(mach_speicher):
    # Entscheidung 29.07.: mehrere Kampagnen von Beginn an - Brett je
    # Kampagne, Zaehler je Stufe.
    s = mach_speicher()
    s.kontakt_anlegen("a@x.de", name="A", firma="X", kampagne="partnerschaft")
    s.kontakt_anlegen("b@y.de", name="B", firma="Y", kampagne="partnerschaft")
    s.kontakt_anlegen("c@z.de", name="C", firma="Z", kampagne="seo")
    s.stufe_setzen("b@y.de", "gewonnen")
    assert len(s.kontakte(kampagne="partnerschaft")) == 2
    assert len(s.kontakte(kampagne="partnerschaft", stufe="gewonnen")) == 1
    z = s.zaehler(kampagne="partnerschaft")
    assert z["alle"] == 2
    assert z["neuer_lead"] == 1 and z["gewonnen"] == 1
    assert z["verloren"] == 0
    assert s.zaehler()["alle"] == 3            # ohne Filter: alle Kampagnen


def test_kampagnen_kommen_sortiert_und_ohne_doppelte(mach_speicher):
    """kampagnen() baut die Kampagnen-Auswahl der CRM-Seite.

    Stand bisher ohne eigenen Test da - und ist genau die Art Methode,
    bei der zwei Speicher leicht auseinanderlaufen (DISTINCT und
    Sortierung).
    """
    s = mach_speicher()
    s.kontakt_anlegen("a@x.de", kampagne="seo")
    s.kontakt_anlegen("b@y.de", kampagne="partnerschaft")
    s.kontakt_anlegen("c@z.de", kampagne="seo")
    assert s.kampagnen() == ["partnerschaft", "seo"]


def test_die_reihenfolge_ist_neueste_zuerst_dann_nach_email(mach_speicher):
    """Die Reihenfolge, in der die CRM-Seite die Zeilen zeigt.

    Stand bisher in keinem Test - und ohne ihn koennten die zwei
    Speicher verschieden sortieren, ohne dass es auffaellt: SQLite und
    Postgres geben ohne ORDER BY beide "irgendeine" Reihenfolge zurueck,
    nur eben nicht dieselbe. Auf der Seite waere das eine Liste, die
    nach dem Umstellen anders aussieht, ohne dass jemand etwas geaendert
    hat.

    Gleicher Zeitstempel -> nach E-Mail, damit zwei am selben Tag
    angelegte Kontakte nicht springen.
    """
    zeiten = iter(["2026-07-29T12:00:00",     # alt
                   "2026-07-31T08:00:00",     # neu
                   "2026-07-31T08:00:00"])    # neu, gleiche Zeit
    s = mach_speicher(uhr=lambda: next(zeiten))
    s.kontakt_anlegen("alt@x.de", kampagne="k")
    s.kontakt_anlegen("zweite@x.de", kampagne="k")
    s.kontakt_anlegen("erste@x.de", kampagne="k")

    assert [k["email"] for k in s.kontakte()] == [
        "erste@x.de",      # neuster Tag, E-Mail vor "zweite"
        "zweite@x.de",     # neuster Tag
        "alt@x.de",        # aelter, darum zuletzt
    ]


def test_stufen_sind_die_sechs_deutschen_wholix_stufen():
    assert list(STUFEN) == ["neuer_lead", "demo_termin", "nachfassen",
                            "angebot", "gewonnen", "verloren"]
