"""Die Sperrliste: gepruefte Gleichheit zwischen Datei und Postgres.

Phase 6, Schritt 6a (05.11.2026).

## Warum diese Haelfte jetzt umzieht

pipeline/config.py baut die Sperrliste aus ZWEI Quellen:

    historie.opt_out        - seit dem 03.11.2026 in Postgres
    sperrliste-global.yaml  - eine Datei im Projektordner

Die Liste, an der haengt WEM NICHT GESCHRIEBEN WIRD, liegt damit in zwei
Buechern - und der Riss ist bei Schritt 2 entstanden, als die
Widerspruch-Haelfte umzog. Der Kommentar in config.py warnt seit dem
28.08.2026 genau davor.

## Was NICHT hierher gehoert

Die Widersprueche. Die bleiben in historie.opt_out, mit ihrer eigenen
Zusage: coldmail_sync darf sie nicht aendern und nicht loeschen. Diese
Tabelle ist die andere Haelfte - Kunden, Partner, Konkurrenten -, und die
darf ein Mensch ueber die Oberflaeche entfernen.

Die Pruefungen hier sind die, die vorher gegen die Datei galten. Neu ist
nur, woher die Ablage kommt.
"""
from __future__ import annotations

import re

import pytest

ZEHN = [
    {"domain": "kunde-eins.de", "reason": "Kunde", "comment": "seit 2024"},
    {"domain": "*.konkurrent.de", "reason": "Konkurrent", "comment": ""},
    {"email": "nein@beispiel.de", "reason": "Sonstiges", "comment": "Anruf"},
]


def _pg_url():
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


@pytest.fixture(params=["datei", "postgres"])
def speicher(request, tmp_path, monkeypatch):
    """Das Sperrlisten-Modul, einmal je Ablage."""
    from pipeline import sperrliste_speicher as s

    if request.param == "datei":
        monkeypatch.setattr(s, "ABLAGE", s.DATEI)
        yield s, tmp_path
        return

    psycopg = pytest.importorskip("psycopg")
    url = _pg_url()
    if not url:
        pytest.skip("POSTGRES_URL steht nicht in .env")
    try:
        db = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError as fehler:
        pytest.skip(f"Postgres nicht erreichbar ({fehler})")

    # Eigenes Schema je Test: diese Tests LEEREN die Liste, und auf der
    # echten wuerde das jeden Schutz aufheben.
    schema = "sperrtest_" + re.sub(r"[^a-z0-9]+", "_",
                                   request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            c.execute(f"CREATE SCHEMA {schema}")
            c.execute(f"CREATE TABLE {schema}.sperrliste "
                      f"(LIKE betrieb.sperrliste INCLUDING ALL)")
        db.commit()
        monkeypatch.setattr(s, "ABLAGE", s.POSTGRES)
        monkeypatch.setattr(s, "SCHEMA", schema)
        monkeypatch.setattr(s, "URL", url)
        yield s, tmp_path
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


# ------------------------------------------------- der Vertrag, beide Wege

def test_eine_leere_ablage_gibt_eine_leere_liste(speicher):
    s, ordner = speicher
    assert s.laden(ordner) == []


def test_was_gespeichert_wird_kommt_gleich_zurueck(speicher):
    s, ordner = speicher
    s.speichern(ordner, ZEHN)
    assert s.laden(ordner) == ZEHN


def test_die_reihenfolge_bleibt(speicher):
    """Die Oberflaeche zeigt die Liste in der Reihenfolge, in der jemand
    sie angelegt hat (die Datei wurde mit sort_keys=False geschrieben).
    Eine andere Reihenfolge waere keine andere Liste, aber eine andere
    Seite - und niemand wuesste, warum sie sich bewegt hat."""
    s, ordner = speicher
    s.speichern(ordner, ZEHN)
    assert [e.get("domain") or e.get("email") for e in s.laden(ordner)] == [
        "kunde-eins.de", "*.konkurrent.de", "nein@beispiel.de"]


def test_ein_alter_eintrag_bleibt_eine_zeichenkette(speicher):
    """Alte Eintraege stehen in der Datei blank ("- konkurrent-ki.de").
    pipeline/config.py gibt sie mit legacy=True zurueck. Die FORM muss
    gleich bleiben, sonst sieht die Oberflaeche sie anders als vorher."""
    s, ordner = speicher
    s.speichern(ordner, ["konkurrent-ki.de", ZEHN[0]])
    geladen = s.laden(ordner)
    assert geladen[0] == "konkurrent-ki.de"
    assert geladen[1] == ZEHN[0]


def test_speichern_ersetzt_die_ganze_liste(speicher):
    """Die Oberflaeche entfernt einen Eintrag, indem sie die Liste ohne
    ihn speichert. Wuerde hier angehaengt, kaeme der entfernte Eintrag
    zurueck - und ein entfernter Kunde bliebe gesperrt."""
    s, ordner = speicher
    s.speichern(ordner, ZEHN)
    s.speichern(ordner, ZEHN[:1])
    assert s.laden(ordner) == ZEHN[:1]


def test_ein_eintrag_ohne_domain_und_ohne_email_wird_abgewiesen(speicher):
    """Er sperrt niemanden, also ist er ein Eintrag, der nur so aussieht."""
    s, ordner = speicher
    with pytest.raises(ValueError):
        s.speichern(ordner, [{"reason": "Kunde", "comment": "ohne alles"}])


def test_zweimal_dasselbe_wird_abgewiesen(speicher):
    """Eine Zeile zu viel ist kein Schutz mehr."""
    s, ordner = speicher
    with pytest.raises(ValueError):
        s.speichern(ordner, [ZEHN[0], dict(ZEHN[0])])


# ------------------------------------------ der Anschluss an den Versand

def test_die_sperrliste_sieht_beide_haelften(speicher):
    """DER Grund fuer diesen Schritt.

    Eine Haelfte sind die Widersprueche (historie.opt_out), die andere
    diese Liste. Der Versand fragt pipeline/config.py, und das muss
    BEIDE zurueckgeben - sonst haengt der Schutz daran, welche Haelfte
    gerade gefragt wurde.
    """
    from pipeline import historie_db, historie_speicher
    from pipeline.config import lade_globale_sperrlisten_eintraege

    s, ordner = speicher
    # Die Widerspruch-Haelfte ueber SQLite, damit dieser Test kein
    # Postgres fuer BEIDE Haelften braucht - geprueft wird hier das
    # Zusammenfuehren, nicht die Ablage der Historie.
    historie_speicher.UEBERSCHRIEBEN = historie_db
    historie_db.opt_out_eintragen(ordner, domain="widerspruch.de",
                                  datum="2026-11-05", weg="E-Mail")
    s.speichern(ordner, [ZEHN[0]])

    eintraege = lade_globale_sperrlisten_eintraege(str(ordner))
    domains = {e["domain"] for e in eintraege}
    assert "kunde-eins.de" in domains, "die Sperrliste fehlt"
    assert "widerspruch.de" in domains, "der Widerspruch fehlt"


def test_ein_fehler_beim_speichern_leert_die_liste_nicht(speicher):
    """Speichern heisst "alles weg, alles neu". Geht das in der Mitte
    schief, waere die Liste LEER - und eine leere Sperrliste sieht genau
    aus wie "niemand ist gesperrt".

    Darum passiert es in einer Transaktion (Postgres) bzw. ueber eine
    Temp-Datei mit os.replace (Datei). Hier wird das zweite Element
    absichtlich kaputt gemacht: das erste ist dann schon verarbeitet, und
    die alte Liste muss trotzdem stehen.
    """
    s, ordner = speicher
    s.speichern(ordner, ZEHN)
    with pytest.raises(ValueError):
        s.speichern(ordner, [ZEHN[0], {"reason": "kaputt"}])
    assert s.laden(ordner) == ZEHN, "die alte Liste ist verloren gegangen"


def test_die_sperrliste_schweigt_nicht_wenn_postgres_fehlt(tmp_path,
                                                           monkeypatch):
    """Der wichtigste Test dieser Datei.

    Ist die Sperrliste nicht erreichbar, darf NICHTS einfach leer
    weitermachen. Eine leere Sperrliste sieht genau aus wie "niemand ist
    gesperrt" - und unter dieser Annahme wird versendet.

    Geprueft wird der Weg, den der Versand nimmt: pipeline/config.py.
    """
    from pipeline import sperrliste_speicher as s
    from pipeline.config import lade_globale_sperrlisten_eintraege

    monkeypatch.setattr(s, "ABLAGE", s.POSTGRES)
    monkeypatch.setattr(s, "URL",
                        "postgresql://niemand:niemand@127.0.0.1:1/gibtsnicht")
    with pytest.raises(s.SperrlisteNichtErreichbar):
        lade_globale_sperrlisten_eintraege(str(tmp_path))


def test_ohne_postgres_url_gibt_es_einen_grund_und_keine_leere_liste(
        tmp_path, monkeypatch):
    """Dasselbe, einen Schritt davor: gar keine Adresse gesetzt."""
    from pipeline import sperrliste_speicher as s

    monkeypatch.setattr(s, "ABLAGE", s.POSTGRES)
    monkeypatch.setattr(s, "URL", None)
    monkeypatch.delenv("POSTGRES_SYNC_URL", raising=False)
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    with pytest.raises(s.SperrlisteNichtErreichbar):
        s.laden(tmp_path)
