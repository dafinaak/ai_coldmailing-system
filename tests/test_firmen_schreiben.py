"""Phase 6, Schritt 4b: die Firmen SCHREIBEN - in beide Ablagen gleich.

Dafina, 03.11.2026: "master.db duhet ne postgres edhe kjo asnje gje sbon
me u rujt mo ne sqlite", und dazu: es soll "genauso funktionieren wie in
SQLite".

Geprueft wird gegen BEIDE Ablagen, und zurueckgelesen wird mit
pipeline/firmen_lesen - also durch denselben Weg, den der Export nimmt.
Was hier steht, ist darum nicht "das Schreiben hat nicht geworfen",
sondern "der Export sieht hinterher das Richtige".

## Der Unterschied, den die zwei Ablagen nicht wegdiskutieren koennen

SQLite: `bauen()` ist DROP + CREATE. Was nicht neu geschrieben wird, ist
weg.

Postgres: Firmen werden NIE geloescht - die Historie zeigt mit ON DELETE
RESTRICT auf sie. Eine herausgefallene Firma bleibt also stehen.

Damit der Export trotzdem dasselbe zeigt, traegt jede Firma
`zuletzt_gebaut` (siehe deploy/postgres/08-firmen-bau.sql) und der Export
nimmt nur den letzten Bau. Die Tests unten pruefen BEIDES: dass die Firma
aus der Liste verschwindet UND dass sie in Postgres noch da ist.
"""
from __future__ import annotations

import json
import re

import pytest

STEMPEL_EINS = "2026-11-05T10:00:00"
STEMPEL_ZWEI = "2026-11-05T11:00:00"


def _firma(uid, kennung, name, **extra):
    """Eine Firmenzeile wie bauen() sie zusammenstellt."""
    satz = {
        "firma_uid": uid, "kennung": kennung, "name": name,
        "domain": kennung, "website": f"https://{kennung}",
        "strasse": "Weg 1", "plz": "33333", "ort": "Bielefeld",
        "bundesland": "Nordrhein-Westfalen", "telefon": "0521-1",
        "email_allgemein": f"info@{kennung}", "sektor": "IT",
        "keywords": "server", "beschreibung": "", "mitarbeiter": "",
        "ceo_owner": "Anna Chefin",
        "offers_automation_services": "no",
        "automation_check_reason": "geprueft", "automation_checked_at":
        "2026-10-01T00:00:00",
        "it_profil": "yes", "it_profil_grund": "IT-Dienstleister",
        "campaign_eligible": 1, "ineligibility_reason": "",
        "completeness": 80,
        "created_at": "2026-11-05T10:00:00",
        "updated_at": "2026-11-05T10:00:00",
        "last_enriched_at": "2026-10-01T00:00:00",
    }
    satz.update(extra)
    return satz


def _person(name, email, **extra):
    satz = {"name": name, "vorname": name.split()[0],
            "nachname": name.split()[-1], "rolle": "Geschaeftsfuehrung",
            "email": email, "email_art": "persoenlich", "telefon": "",
            "linkedin": "", "quelle": "dropcontact", "status": "valid",
            "bereich": "GF", "created_at": "2026-11-05T10:00:00"}
    satz.update(extra)
    return satz


def _quelle(provider="google_maps", herkunft="zona33", **extra):
    satz = {"provider": provider, "herkunft": herkunft,
            "collected_at": "2026-10-01", "felder": json.dumps({"a": 1})}
    satz.update(extra)
    return satz


def _pg_url():
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


@pytest.fixture(params=["sqlite", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    """Richtet eine leere Ablage ein und gibt ihren Namen zurueck.

    Schreiben und Lesen laufen danach ueber dieselbe eine Stelle
    (pipeline/firmen_speicher), genau wie im Betrieb.
    """
    from pipeline import firmen_speicher

    monkeypatch.setattr(firmen_speicher, "DATEN_DIR", str(tmp_path))
    if request.param == "sqlite":
        monkeypatch.setattr(firmen_speicher, "ABLAGE", firmen_speicher.SQLITE)
        yield request.param
        return

    psycopg = pytest.importorskip("psycopg")
    url = _pg_url()
    if not url:
        pytest.skip("POSTGRES_URL steht nicht in .env")
    try:
        db = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError as fehler:
        pytest.skip(f"Postgres nicht erreichbar ({fehler})")

    schema = "bautest_" + re.sub(r"[^a-z0-9]+", "_",
                                 request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            c.execute(f"CREATE SCHEMA {schema}")
            for ziel, quelle in (("firma", "kern.firma"),
                                 ("entscheider", "kern.entscheider"),
                                 ("firma_quelle", "kern.firma_quelle")):
                c.execute(f"CREATE TABLE {schema}.{ziel} "
                          f"(LIKE {quelle} INCLUDING ALL)")
        db.commit()
        monkeypatch.setattr(firmen_speicher, "ABLAGE",
                            firmen_speicher.POSTGRES)
        monkeypatch.setattr(firmen_speicher, "SCHEMA", schema)
        monkeypatch.setattr(firmen_speicher, "URL", url)
        yield request.param
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


def _bauen(firmen_mit_kindern, stempel=STEMPEL_EINS):
    """Ein kompletter Bau, wie bauen() ihn fahren wuerde."""
    from pipeline import firmen_schreiben

    schreiber = firmen_schreiben.oeffnen(stempel)
    for firma, personen, quellen in firmen_mit_kindern:
        schreiber.firma(firma)
        for q in quellen:
            schreiber.quelle(firma["firma_uid"], q)
        for p in personen:
            schreiber.person(firma["firma_uid"], p)
    return schreiber.fertig()


def _gelesen():
    from pipeline import firmen_lesen

    with firmen_lesen.oeffnen() as lesen:
        firmen = lesen.alle()
        return [(f, lesen.personen(f), lesen.quellen(f)) for f in firmen]


# ------------------------------------------------------- ein einfacher Bau

def test_was_geschrieben_wird_sieht_der_export(ablage):
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"),
             [_person("Ada Alpha", "ada@a.example")],
             [_quelle()])])
    (firma, personen, quellen), = _gelesen()
    assert firma["kennung"] == "a.example"
    assert firma["name"] == "Alpha GmbH"
    assert [p["name"] for p in personen] == ["Ada Alpha"]
    assert [q["provider"] for q in quellen] == ["google_maps"]


def test_die_kinder_gehoeren_der_richtigen_firma(ablage):
    _bauen([
        (_firma("f-a", "a.example", "Alpha GmbH"),
         [_person("Ada Alpha", "ada@a.example")], [_quelle()]),
        (_firma("f-b", "b.example", "Beta GmbH"),
         [_person("Bea Beta", "bea@b.example"),
          _person("Cem Beta", "cem@b.example")],
         [_quelle(herkunft="zona44"), _quelle(provider="overpass")]),
    ])
    nach_kennung = {f["kennung"]: (p, q) for f, p, q in _gelesen()}
    assert [p["name"] for p in nach_kennung["a.example"][0]] == ["Ada Alpha"]
    assert [p["name"] for p in nach_kennung["b.example"][0]] == ["Bea Beta",
                                                                 "Cem Beta"]
    assert len(nach_kennung["b.example"][1]) == 2


def test_die_zahlen_stimmen(ablage):
    zahlen = _bauen([
        (_firma("f-a", "a.example", "Alpha GmbH", campaign_eligible=1),
         [_person("Ada Alpha", "ada@a.example")], [_quelle()]),
        (_firma("f-b", "b.example", "Beta GmbH", campaign_eligible=0),
         [], [_quelle(), _quelle(provider="overpass")]),
    ])
    assert zahlen["firmen"] == 2
    assert zahlen["entscheider"] == 1
    assert zahlen["kampagnenfaehig"] == 1
    assert zahlen["quellen_belege"] == 3


# ------------------------------------- der Fall, der die zwei unterscheidet

def test_eine_herausgefallene_firma_steht_nicht_mehr_in_der_liste(ablage):
    """DER Fall.

    Bau 1 kennt zwei Firmen, Bau 2 nur noch eine - weil eine Regel sich
    geaendert hat, zum Beispiel die IT-Profil-Regel vom 31.08.2026.

    In SQLite ist die zweite danach weg (DROP + CREATE). In Postgres kann
    sie nicht weg sein, die Historie zeigt auf sie. Ohne den Stempel
    `zuletzt_gebaut` wuerde sie im Export WIEDER AUFTAUCHEN, als waere
    sie ein aktueller Lead - und die Zeile sieht aus wie jede andere.
    """
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"), [], [_quelle()]),
            (_firma("f-b", "b.example", "Beta GmbH"), [], [_quelle()])])
    assert len(_gelesen()) == 2

    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"), [], [_quelle()])],
           stempel=STEMPEL_ZWEI)
    assert [f["kennung"] for f, _, _ in _gelesen()] == ["a.example"]


def test_in_postgres_ist_die_herausgefallene_firma_noch_da(ablage):
    """Die andere Haelfte derselben Sache: nicht in der Liste, aber in
    der Tabelle. Sonst fiele mit der Firma ihr Widerspruch."""
    if ablage != "postgres":
        pytest.skip("in SQLite ist sie weg - das ist dort richtig")
    import psycopg

    from pipeline import firmen_speicher

    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"), [], [_quelle()]),
            (_firma("f-b", "b.example", "Beta GmbH"), [], [_quelle()])])
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"), [], [_quelle()])],
           stempel=STEMPEL_ZWEI)

    with psycopg.connect(firmen_speicher.url()) as db, db.cursor() as c:
        c.execute(f"SELECT count(*) FROM {firmen_speicher.schema()}.firma")
        assert c.fetchone()[0] == 2, "die Firma wurde geloescht"
        c.execute(f"SELECT zuletzt_gebaut FROM "
                  f"{firmen_speicher.schema()}.firma WHERE kennung = %s",
                  ("b.example",))
        assert c.fetchone()[0] == STEMPEL_EINS


def test_ein_zweiter_bau_aktualisiert_statt_zu_verdoppeln(ablage):
    """Dieselbe Firma, neuer Name: eine Zeile, der neue Name."""
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"),
             [_person("Ada Alpha", "ada@a.example")], [_quelle()])])
    _bauen([(_firma("f-a", "a.example", "Alpha AG"),
             [_person("Ada Alpha", "ada@a.example")], [_quelle()])],
           stempel=STEMPEL_ZWEI)
    gelesen = _gelesen()
    assert len(gelesen) == 1
    firma, personen, quellen = gelesen[0]
    assert firma["name"] == "Alpha AG"
    # Die Kinder werden je Firma ersetzt, nicht angehaengt - sonst
    # waechst die Liste bei jedem Bau.
    assert len(personen) == 1
    assert len(quellen) == 1


# ------------------------------------------------- die Form der Werte bleibt

def test_campaign_eligible_kommt_als_zahl_zurueck(ablage):
    """In Postgres ist die Spalte `boolean`, in SQLite `INTEGER`.

    Der Export macht daraus `"ja" if ... else "nein"` und merkt den
    Unterschied nicht - aber der naechste Aufrufer, der `== 1` schreibt,
    schon. Also kommt aus beiden Ablagen dasselbe heraus.
    """
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH", campaign_eligible=1),
             [], []),
            (_firma("f-b", "b.example", "Beta GmbH", campaign_eligible=0),
             [], [])])
    nach_kennung = {f["kennung"]: f for f, _, _ in _gelesen()}
    assert nach_kennung["a.example"]["campaign_eligible"] == 1
    assert nach_kennung["b.example"]["campaign_eligible"] == 0


def test_die_zeitstempel_bleiben_zeichenketten(ablage):
    """created_at/updated_at sind in Postgres `timestamptz`, in SQLite
    Text. Dieselbe Lehre wie beim CRM in Schritt 1 und bei der Historie
    in Schritt 2: Gleichheit vor Eleganz - ein Datums-Objekt wuerde jede
    Anzeige und jeden Vergleich anders machen."""
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH",
                    created_at="2026-11-05T10:00:00",
                    updated_at="2026-11-05T10:00:00"), [], [])])
    firma, _, _ = _gelesen()[0]
    assert firma["created_at"] == "2026-11-05T10:00:00"
    assert firma["updated_at"] == "2026-11-05T10:00:00"


def test_die_rohfelder_einer_quelle_bleiben_text(ablage):
    """`felder` ist in Postgres `jsonb`, in SQLite Text. Zurueck kommt
    aus beiden eine ZEICHENKETTE - sonst bekaeme ein Aufrufer hier ein
    dict und dort einen Text.

    WAS NICHT ZUGESICHERT IST: dass die Zeichenkette Zeichen fuer
    Zeichen dieselbe ist. `jsonb` ist ein Binaerformat und ordnet die
    Schluessel um; beim Vergleich der zwei echten Baeufe am 05.11.2026
    sahen alle 58.118 Belege darum verschieden aus, bei identischem
    Inhalt. `felder` ist Herkunftsnachweis und wird von keiner Stelle
    zurueckgelesen (am 05.11.2026 nachgezaehlt).

    Verglichen wird er also GEPARST, nicht als Text - und dieser Test
    sagt das, damit es nicht jemand als Fehler jagt oder, schlimmer, als
    Gleichheit annimmt.
    """
    inhalt = {"b": 2, "a": 1, "z": {"tief": [1, 2]}}
    _bauen([(_firma("f-a", "a.example", "Alpha GmbH"), [],
             [_quelle(felder=json.dumps(inhalt))])])
    _, _, quellen = _gelesen()[0]
    assert isinstance(quellen[0]["felder"], str)
    assert json.loads(quellen[0]["felder"]) == inhalt


# --------------------------------------------------- nur EIN Schalter

def test_es_gibt_nur_einen_schalter(ablage):
    """Schreiben und Lesen muessen derselben Stelle folgen.

    Haetten die zwei Richtungen je einen Schalter, koennte der Bau nach
    Postgres schreiben und der Export aus master.db lesen - beide Seiten
    fuer sich in Ordnung, und die Liste fuer Oliver kaeme vom vorletzten
    Bau. Ohne Fehlermeldung.

    Geprueft ueber das Verhalten: nach dem Schreiben muss derselbe
    Schalterstand auch beim Lesen gelten, ohne dass hier etwas
    Zusaetzliches umgestellt wird. Genau das tun die Tests oben alle -
    dieser hier sagt, dass es Absicht ist.
    """
    from pipeline import firmen_lesen, firmen_schreiben, firmen_speicher

    for modul in (firmen_lesen, firmen_schreiben):
        assert not hasattr(modul, "ABLAGE"), (
            f"{modul.__name__} hat einen eigenen Schalter - es darf nur "
            f"den in firmen_speicher geben")
        assert not hasattr(modul, "UEBERSCHRIEBEN"), (
            f"{modul.__name__} hat einen eigenen Schalter")
    assert firmen_speicher.ablage() in (firmen_speicher.SQLITE,
                                        firmen_speicher.POSTGRES)
