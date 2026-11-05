"""Historie: das Gedaechtnis, das ein Neubau NICHT loeschen darf.

Entscheidung Dafina, 28.08.2026 (Weg A - zwei getrennte Datenbanken):
master.db bleibt ein Nachbau aus den Dateien und wird jedes Mal neu
gebaut. Was einmal passiert ist, gehoert dagegen hierher - Uebergabe an
ColdCaller, jeder Kontaktversuch, und vor allem der Widerspruch.

Der wichtigste Test dieser Datei ist der ueber die Sperrliste: ein
Opt-Out muss wirken. Geht er verloren, schreiben wir jemandem, der
ausdruecklich Nein gesagt hat - das ist kein Fehler mehr, das ist ein
Rechtsverstoss.

Seit dem 03.11.2026 (Phase 6, Schritt 2) liegt die Historie in Postgres.
Darum laufen die Zusicherungen von damals jetzt GEGEN BEIDE Ablagen -
unveraendert; neu ist nur, woher die Ablage kommt. Verhaelt sich Postgres
irgendwo anders als SQLite, faellt hier ein Test und nicht der Betrieb.

Die Postgres-Fassung arbeitet in einem EIGENEN Schema je Test. Der Grund
ist derselbe wie beim CRM in Schritt 1: diese Tests zaehlen Zeilen,
muessten also vorher leerraeumen - und wuerden damit echte Widersprueche
loeschen. Mit eigenem Schema erreichen sie die echten gar nicht.

Die Testtabellen entstehen mit `LIKE historie.x INCLUDING ALL` aus den
ECHTEN Tabellen, nicht aus einer abgeschriebenen Kopie: aendert sich dort
eine Spalte oder eine Bedingung, laufen diese Tests darueber. Der
Fremdschluessel auf kern.firma kommt dabei absichtlich NICHT mit - so
kann ein Test jede Domain schreiben, auch eine, die wir nie gesammelt
haben, und genau das ist der Fall, um den es hier geht.
"""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from pipeline import historie_db
from pipeline import historie_db as h      # die SQLite-eigenen Tests unten

HISTORIE_TABELLEN = ("kontakt", "uebergabe", "opt_out")


# ------------------------------------------------------------- die Ablagen

def _pg_url():
    """Die URL aus .env, ohne os.environ anzufassen.

    Geliehen aus tests/postgres/conftest.py - dort steht auch, warum
    nicht lade_dotenv() benutzt wird.
    """
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


def _tabellen_im_schema(db, schema: str) -> None:
    with db.cursor() as c:
        c.execute(f"CREATE SCHEMA {schema}")
        for tabelle in HISTORIE_TABELLEN:
            c.execute(f"CREATE TABLE {schema}.{tabelle} "
                      f"(LIKE historie.{tabelle} INCLUDING ALL)")
    db.commit()


@pytest.fixture(params=["sqlite", "postgres"])
def hist(request, tmp_path, monkeypatch):
    """Das Historie-Modul, einmal je Ablage.

    Setzt auch pipeline.historie_speicher.UEBERSCHRIEBEN - die eine
    Stelle, die im Betrieb entscheidet. Sonst koennte ein Test durch die
    eine Ablage schreiben und die Sperrliste aus der anderen lesen, und
    genau dieses Auseinanderlaufen soll hier auffallen.
    """
    from pipeline import historie_speicher

    if request.param == "sqlite":
        monkeypatch.setattr(historie_speicher, "UEBERSCHRIEBEN", historie_db)
        yield historie_db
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

    from pipeline import historie_pg

    schema = "histtest_" + re.sub(r"[^a-z0-9]+", "_",
                                  request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        _tabellen_im_schema(db, schema)
        monkeypatch.setattr(historie_pg, "SCHEMA", schema)
        monkeypatch.setattr(historie_pg, "URL", url)
        monkeypatch.setattr(historie_speicher, "UEBERSCHRIEBEN", historie_pg)
        yield historie_pg
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


# ------------------------------------------- Der Vertrag, gegen beide Ablagen

def test_zweites_oeffnen_loescht_nichts(hist, tmp_path):
    hist.opt_out_eintragen(tmp_path, domain="beispiel.de",
                           datum="2026-08-28", weg="E-Mail")
    hist.verbindung(tmp_path).close()          # noch einmal oeffnen
    assert len(hist.opt_outs(tmp_path)) == 1


def test_uebergabe_wird_gespeichert(hist, tmp_path):
    hist.uebergabe_eintragen(tmp_path, kennung="beispiel.de",
                             name="Max Mueller",
                             art_der_person="ColdCaller", datum="2026-08-28")
    eintraege = hist.historie(tmp_path)["beispiel.de"]["uebergaben"]
    assert eintraege[0]["name"] == "Max Mueller"
    assert eintraege[0]["art_der_person"] == "ColdCaller"


def test_kontaktversuche_bleiben_getrennt(hist, tmp_path):
    for nummer in (1, 2, 3):
        hist.kontakt_eintragen(tmp_path, kennung="beispiel.de", nummer=nummer,
                               produkt="IT-Wartung", durch_wen="Oliver",
                               weg="E-Mail", resultat="keine Antwort",
                               datum=f"2026-08-2{nummer}",
                               absender_email="oliver@uns.de")
    kontakte = hist.historie(tmp_path)["beispiel.de"]["kontakte"]
    assert [k["nummer"] for k in kontakte] == [1, 2, 3]
    assert kontakte[0]["absender_email"] == "oliver@uns.de"


def test_gleicher_versuch_zweimal_bleibt_einer(hist, tmp_path):
    """Ein Skript darf zweimal laufen, ohne die Historie zu verdoppeln."""
    for _ in range(2):
        hist.kontakt_eintragen(tmp_path, kennung="beispiel.de", nummer=1,
                               produkt="IT-Wartung", durch_wen="Oliver",
                               weg="E-Mail", resultat="keine Antwort",
                               datum="2026-08-21",
                               absender_email="oliver@uns.de")
    assert len(hist.historie(tmp_path)["beispiel.de"]["kontakte"]) == 1


def test_kontaktnummer_muss_1_bis_3_sein(hist, tmp_path):
    """Die Grenze gehoert dem Schreibweg, nicht dem Regal: in Postgres
    darf die ABLAGE jede Nummer halten (Vorgabe Dafina 08.09.2026, damit
    ein vierter Kontakt nicht verloren geht, sondern nur ausgeblendet
    wird) - wer hier schreibt, bekommt trotzdem dieselbe Grenze wie in
    SQLite."""
    with pytest.raises(ValueError):
        hist.kontakt_eintragen(tmp_path, kennung="beispiel.de", nummer=4,
                               datum="2026-08-28")


def test_opt_out_fuer_ganze_firma(hist, tmp_path):
    hist.opt_out_eintragen(tmp_path, domain="beispiel.de", datum="2026-08-28",
                           weg="E-Mail", notiz="Bitte keine Mails mehr")
    eintrag = hist.opt_outs(tmp_path)[0]
    assert eintrag["domain"] == "beispiel.de"
    assert eintrag["weg"] == "E-Mail"


def test_opt_out_fuer_einzelne_person(hist, tmp_path):
    hist.opt_out_eintragen(tmp_path, email="person@beispiel.de",
                           datum="2026-08-28", weg="Telefon")
    eintrag = hist.opt_outs(tmp_path)[0]
    assert eintrag["email"] == "person@beispiel.de"
    assert eintrag["domain"] == ""


def test_opt_out_braucht_domain_oder_email(hist, tmp_path):
    with pytest.raises(ValueError):
        hist.opt_out_eintragen(tmp_path, datum="2026-08-28", weg="E-Mail")


def test_opt_out_domain_wird_vereinheitlicht(hist, tmp_path):
    """'https://WWW.Beispiel.de/kontakt' und 'beispiel.de' sind dieselbe
    Firma. Wer widerspricht, darf nicht an der Schreibweise scheitern."""
    hist.opt_out_eintragen(tmp_path, domain="https://WWW.Beispiel.de/kontakt",
                           datum="2026-08-28", weg="E-Mail")
    assert hist.opt_outs(tmp_path)[0]["domain"] == "beispiel.de"


def test_opt_out_zweimal_bleibt_einer(hist, tmp_path):
    for _ in range(2):
        hist.opt_out_eintragen(tmp_path, domain="beispiel.de",
                               datum="2026-08-28", weg="E-Mail")
    assert len(hist.opt_outs(tmp_path)) == 1


def test_das_datum_bleibt_eine_zeichenkette(hist, tmp_path):
    """Postgres hat eine echte date-Spalte, SQLite einen Text. Kaeme hier
    ein Datums-Objekt zurueck, waere jeder Vergleich und jede Anzeige
    anders als vorher - dasselbe wie beim CRM in Schritt 1, wo die
    Zeitstempel bewusst Text geblieben sind. Gleichheit vor Eleganz."""
    hist.opt_out_eintragen(tmp_path, domain="beispiel.de",
                           datum="2026-08-28", weg="E-Mail")
    assert hist.opt_outs(tmp_path)[0]["datum"] == "2026-08-28"


def test_ein_widerspruch_fuer_eine_firma_die_wir_nie_hatten(hist, tmp_path):
    """Der Fall, der den Umzug beinahe gekostet haette.

    Eine Firma sagt "nicht mehr anschreiben". Sie steht nicht in
    master.db, und es gibt kein persoenliches Postfach - nur die Domain.
    In SQLite ist das der NORMALE Fall. In Postgres lief er bis zum
    03.11.2026 in eine CHECK-Bedingung, weil es dort nur firma_uid gab
    und keine kennung.
    """
    hist.opt_out_eintragen(tmp_path, domain="niemals-gesammelt.de",
                           datum="2026-11-03", weg="Telefon")
    assert [e["domain"] for e in hist.opt_outs(tmp_path)] \
        == ["niemals-gesammelt.de"]


# ------------------------------------------ Anschluss an die Sperrliste
#
# Der eigentliche Zweck. Dass ein Widerspruch gespeichert wird, schuetzt
# niemanden - er muss beim Versand WIRKEN.

def test_opt_out_wirkt_in_der_globalen_sperrliste(hist, tmp_path):
    """Es darf keinen zweiten, parallelen Schutz geben: wer hier
    widerspricht, muss ueber denselben Weg gesperrt sein wie bisher."""
    from pipeline.config import lade_globale_sperrlisten_eintraege

    (tmp_path / "sperrliste-global.yaml").write_text(
        "- domain: alt.de\n", encoding="utf-8")
    hist.opt_out_eintragen(tmp_path, domain="neu.de", datum="2026-08-28",
                           weg="E-Mail")

    domains = {e["domain"] for e in
               lade_globale_sperrlisten_eintraege(str(tmp_path))}
    assert {"alt.de", "neu.de"} <= domains


def test_opt_out_wirkt_auch_ohne_yaml_datei(hist, tmp_path):
    """Ohne sperrliste-global.yaml nimmt config.py einen anderen Weg
    (frueher Ausstieg). Auch der muss die Widersprueche mitbringen."""
    from pipeline.config import lade_globale_sperrlisten_eintraege

    hist.opt_out_eintragen(tmp_path, domain="nur-historie.de",
                           datum="2026-08-28", weg="E-Mail")
    domains = {e["domain"] for e in
               lade_globale_sperrlisten_eintraege(str(tmp_path))}
    assert "nur-historie.de" in domains


def test_die_sperrliste_schweigt_nicht_wenn_die_historie_fehlt(tmp_path,
                                                               monkeypatch):
    """DER wichtigste Test dieser Datei seit dem 03.11.2026.

    Ist die Historie nicht erreichbar, darf die Sperrliste NICHT einfach
    leer weitermachen. Eine leere Liste sieht genau aus wie "niemand hat
    widersprochen" - und unter dieser Annahme wird versendet.

    Vorher stand in config.py ein `except ImportError: return []`. Das
    war der bequeme Weg: aus einem kaputten Zugang wurde stillschweigend
    "keine Widersprueche".
    """
    from pipeline import historie_pg, historie_speicher
    from pipeline.config import lade_globale_sperrlisten_eintraege

    (tmp_path / "sperrliste-global.yaml").write_text(
        "- domain: alt.de\n", encoding="utf-8")
    monkeypatch.setattr(historie_speicher, "UEBERSCHRIEBEN", historie_pg)
    monkeypatch.setattr(historie_pg, "URL", "postgresql://"
                        "niemand:niemand@127.0.0.1:1/gibtsnicht")

    with pytest.raises(historie_pg.HistorieNichtErreichbar):
        lade_globale_sperrlisten_eintraege(str(tmp_path))


# ----------------------------------------------- Nur SQLite: Datei und Schema
#
# Diese vier gehoeren zu der Datei selbst, nicht zum Vertrag - sie haben
# in Postgres keine Entsprechung.

def test_datenbank_wird_angelegt(tmp_path):
    h.verbindung(tmp_path).close()
    assert (tmp_path / h.DB_NAME).exists()


def test_tabellen_sind_vollstaendig(tmp_path):
    db = h.verbindung(tmp_path)
    namen = {r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"coldcaller_uebergabe", "kontakt_versuch", "opt_out"} <= namen


def test_schema_enthaelt_kein_drop():
    """Die Sicherheit dieses Wegs haengt an genau einem Satz: hier wird
    nie geloescht. Steht irgendwann doch ein DROP im Schema, faellt es
    hier auf und nicht erst, wenn die Daten weg sind."""
    assert "DROP" not in h._SCHEMA.upper()
    assert "IF NOT EXISTS" in h._SCHEMA.upper()


def test_sperrliste_funktioniert_ohne_historie_datei(tmp_path, monkeypatch):
    """Alte Projektordner haben noch keine historie.db - das darf die
    Sperrliste nicht zum Absturz bringen. Gilt fuer die SQLite-Ablage:
    eine fehlende Datei heisst dort "noch nichts passiert". In Postgres
    gibt es diesen Fall nicht; fehlt dort die Tabelle, fehlt die
    Migration, und das ist etwas anderes - siehe den Test darueber."""
    from pipeline import historie_speicher
    from pipeline.config import lade_globale_sperrlisten_eintraege

    monkeypatch.setattr(historie_speicher, "UEBERSCHRIEBEN", historie_db)
    (tmp_path / "sperrliste-global.yaml").write_text(
        "- domain: alt.de\n", encoding="utf-8")
    assert lade_globale_sperrlisten_eintraege(str(tmp_path))


# --------------------------------------- Nur SQLite: der Neubau von master.db

def test_opt_out_ueberlebt_neubau_von_master_db(tmp_path):
    """Der Kern von Weg A. master.db wird komplett neu gebaut - der
    Widerspruch muss danach immer noch da sein."""
    from pipeline.master_db import bauen

    ziel = tmp_path / "laeufe" / "leadquellen" / "lauf1"
    ziel.mkdir(parents=True)
    (ziel / "firmen.json").write_text(json.dumps([{
        "name": "Beispiel GmbH", "domain": "beispiel.de",
        "website": "https://beispiel.de", "plz": "33602", "ort": "Bielefeld",
    }]), encoding="utf-8")

    h.opt_out_eintragen(tmp_path, domain="beispiel.de", datum="2026-08-28",
                        weg="E-Mail")
    for _ in range(3):
        bauen(str(tmp_path))

    assert [e["domain"] for e in h.opt_outs(tmp_path)] == ["beispiel.de"]


def test_historie_ueberlebt_auch_wenn_firma_verschwindet(tmp_path):
    """Eine Firma kann aus den Dateien fallen. Was ihr gegenueber passiert
    ist, bleibt trotzdem nachvollziehbar."""
    h.kontakt_eintragen(tmp_path, kennung="weg.de", nummer=1,
                        datum="2026-08-21", weg="E-Mail")
    from pipeline.master_db import bauen
    (tmp_path / "laeufe" / "leadquellen").mkdir(parents=True)
    bauen(str(tmp_path))
    assert "weg.de" in h.historie(tmp_path)


def test_master_db_liest_die_historie_noch_aus_sqlite(tmp_path):
    """Eine ENTSCHEIDUNG festgehalten, kein Wunsch.

    pipeline/config.py liest die Historie seit dem 03.11.2026 aus
    Postgres, pipeline/master_db.py noch aus historie.db. Das ist
    Absicht: bauen() laeuft an 76 Stellen in den Tests und in vier
    Werkzeugen (jeder Zonen-Export) - ein Pflicht-Postgres dort hiesse,
    kein Listen-Bau mehr ohne laufende Datenbank. Das ist Schritt 4, wo
    master.db ganz verschwindet.

    Der Schutz haengt nicht daran: gesperrt wird ueber config.py, und
    Olivers Ansicht rechnet diese Spalten in Postgres selbst aus.

    Faellt dieser Test, hat jemand die eine oder die andere Seite
    umgestellt - dann gehoert die Notiz in master_db.py mitgeaendert,
    nicht dieser Test geloescht.
    """
    from pipeline.master_db import bauen

    h.kontakt_eintragen(tmp_path, kennung="nur-sqlite.de", nummer=1,
                        datum="2026-11-03", weg="E-Mail")
    (tmp_path / "laeufe" / "leadquellen").mkdir(parents=True)
    # Laeuft ohne Postgres durch - das IST die Aussage. Waere master_db
    # umgestellt, kaeme hier HistorieNichtErreichbar.
    bauen(str(tmp_path))
    assert "nur-sqlite.de" in h.historie(tmp_path)
