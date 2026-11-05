"""Phase 6, Schritt 4a: die Firmen LESEN - aus beiden Ablagen gleich.

Dafina, 03.11.2026: "master.db duhet ne postgres edhe kjo asnje gje sbon
me u rujt mo ne sqlite".

Warum zuerst das Lesen und nicht das Schreiben: Postgres ist heute ein
GEPRUEFTER Spiegel von master.db - am 03.11.2026 Zeile fuer Zeile
verglichen, 44.825 / 3.808 / 58.068, keine Abweichung. Solange das so
ist, kann derselbe Export aus beiden Ablagen laufen und Zeile fuer Zeile
verglichen werden. Erst das Schreiben umzustellen hiesse, diese
Vergleichsmoeglichkeit wegzuwerfen, bevor sie benutzt wurde.

## Was dieses Modul loest

Drei Werkzeuge und der Excel-Export fragen heute alle gleich:

    SELECT * FROM companies ORDER BY ...
    SELECT ... FROM company_sources   WHERE company_id = ?
    SELECT * FROM decision_makers     WHERE company_id = ?

Zwei Dinge gehen so in Postgres nicht:

  1. `companies.id` gibt es dort nicht. Der Schluessel ist `firma_uid` -
     und das ist Absicht (siehe AGENTS.md): `companies.id` ist eine
     Zeilennummer und wandert bei jedem Neubau. Darum nimmt dieses Modul
     die FIRMA selbst als Schluessel, nicht ihre Nummer, und kein
     Aufrufer muss wissen, welche Spalte gerade die Identitaet traegt.

  2. Eine Abfrage JE FIRMA sind bei 44.825 Firmen rund 90.000 kleine
     Abfragen. Auf einer Datei ist das traege, ueber eine Verbindung
     unbrauchbar. Darum holt dieses Modul alles mit DREI Abfragen und
     gruppiert selbst - in beiden Ablagen gleich, damit die Reihenfolge
     nicht von der Ablage abhaengt.

Die Reihenfolge INNERHALB einer Firma bleibt die alte (`ORDER BY id`):
daran haengt, welcher Entscheider im Export Spalte A bekommt und welcher
B. Wuerde sie sich aendern, bekaeme Oliver dieselben Leute in anderen
Spalten - eine Aenderung, die niemand als Fehler erkennt.
"""
from __future__ import annotations

import re
import sqlite3

import pytest

PLZ_NAME = "plz_name"

FIRMEN = [
    # (kennung, firma_uid, name, plz, ...) - zwei Firmen, damit sich
    # Gruppierung und Reihenfolge ueberhaupt zeigen koennen.
    {"kennung": "zweite.example", "firma_uid": "f-lesen-zwei",
     "name": "Zweite GmbH", "plz": "44444", "ort": "Bochum",
     "sektor": "IT", "keywords": "netzwerk", "telefon": "0234-1",
     "email_allgemein": "info@zweite.example", "website": "https://zweite.example",
     "strasse": "Weg 2", "land": "Deutschland", "ceo_owner": "Zoe Zweite"},
    # Derselbe Name wie der naechste, andere Firma. 288 solche Namen
    # stehen in den echten Daten, dazu 77 Firmen GANZ OHNE Namen.
    #
    # Diese Zeile steht absichtlich VOR ihrem Partner, obwohl ihre uid
    # dahinter kommt: so widerspricht die Einfuegereihenfolge der
    # uid-Reihenfolge. Standen sie gleich, koennte der Test unten nichts
    # zeigen - er bestand dann auch ohne die Sortierung im Modul. (So
    # hatte ich ihn am 05.11.2026 zuerst geschrieben.)
    {"kennung": "erste-zwei.example", "firma_uid": "f-lesen-eins-b",
     "name": "Erste GmbH", "plz": "33333", "ort": "Bielefeld",
     "sektor": "IT", "keywords": "server", "telefon": "0521-9",
     "email_allgemein": "info@erste-zwei.example",
     "website": "https://erste-zwei.example",
     "strasse": "Weg 1b", "land": "Deutschland", "ceo_owner": "Bert Erste"},
    {"kennung": "erste.example", "firma_uid": "f-lesen-eins",
     "name": "Erste GmbH", "plz": "33333", "ort": "Bielefeld",
     "sektor": "IT", "keywords": "server", "telefon": "0521-1",
     "email_allgemein": "info@erste.example", "website": "https://erste.example",
     "strasse": "Weg 1", "land": "Deutschland", "ceo_owner": "Anna Erste"},
    # DER entscheidende Datensatz: bei einem Umlaut sind Byte-Ordnung und
    # Sprach-Ordnung sich uneinig. Nach Bytes kommt "Ä" (C3 84) NACH "Z",
    # nach en_US.utf8 direkt neben "A". Ohne diese Zeile saehe der
    # Vergleich beider Ablagen gleich aus, obwohl die Ordnung es nicht
    # ist - genau das ist am 05.11.2026 im echten Export passiert.
    {"kennung": "aepfel.example", "firma_uid": "f-lesen-drei",
     "name": "Äpfel GmbH", "plz": "55555", "ort": "Essen",
     "sektor": "IT", "keywords": "obst", "telefon": "0201-1",
     "email_allgemein": "info@aepfel.example", "website": "https://aepfel.example",
     "strasse": "Weg 3", "land": "Deutschland", "ceo_owner": "Ümit Drei"},
]

# Je Firma mehrere Zeilen, in einer Reihenfolge, die NICHT die
# alphabetische ist - sonst koennte ein Fehler in der Reihenfolge wie ein
# Erfolg aussehen.
PERSONEN = [
    ("f-lesen-eins", {"name": "Bea Beta", "rolle": "IT-Leitung",
                      "email": "bea@erste.example", "bereich": "IT",
                      "telefon": "0521-2"}),
    ("f-lesen-eins", {"name": "Ada Alpha", "rolle": "Geschaeftsfuehrung",
                      "email": "ada@erste.example", "bereich": "GF",
                      "telefon": "0521-3"}),
    ("f-lesen-zwei", {"name": "Cem Gamma", "rolle": "Einkauf",
                      "email": "cem@zweite.example", "bereich": "Einkauf",
                      "telefon": "0234-2"}),
]

QUELLEN = [
    ("f-lesen-eins", {"provider": "google_maps", "herkunft": "zona33",
                      "collected_at": "2026-10-01"}),
    ("f-lesen-eins", {"provider": "overpass", "herkunft": "zona33",
                      "collected_at": "2026-10-02"}),
    ("f-lesen-zwei", {"provider": "google_maps", "herkunft": "zona44",
                      "collected_at": "2026-10-03"}),
]


def _pg_url():
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


def _sqlite_befuellen(pfad):
    """master.db mit dem ECHTEN Schema, nicht mit einer Kopie davon."""
    from pipeline.master_db import _SCHEMA

    db = sqlite3.connect(pfad)
    db.executescript(_SCHEMA)
    for firma in FIRMEN:
        spalten = ", ".join(firma)
        platz = ", ".join("?" * len(firma))
        db.execute(f"INSERT INTO companies ({spalten}) VALUES ({platz})",
                   tuple(firma.values()))
    nach_id = {u: i for u, i in db.execute(
        "SELECT firma_uid, id FROM companies")}
    for tabelle, zeilen in (("decision_makers", PERSONEN),
                            ("company_sources", QUELLEN)):
        for uid, felder in zeilen:
            voll = {"company_id": nach_id[uid], **felder}
            db.execute(
                f"INSERT INTO {tabelle} ({', '.join(voll)}) "
                f"VALUES ({', '.join('?' * len(voll))})", tuple(voll.values()))
    db.commit()
    db.close()


def _postgres_befuellen(db, schema):
    with db.cursor() as c:
        c.execute(f"CREATE SCHEMA {schema}")
        for ziel, quelle in (("firma", "kern.firma"),
                             ("entscheider", "kern.entscheider"),
                             ("firma_quelle", "kern.firma_quelle")):
            c.execute(f"CREATE TABLE {schema}.{ziel} "
                      f"(LIKE {quelle} INCLUDING ALL)")
        for firma in FIRMEN:
            c.execute(f"INSERT INTO {schema}.firma ({', '.join(firma)}) "
                      f"VALUES ({', '.join(['%s'] * len(firma))})",
                      tuple(firma.values()))
        for ziel, zeilen in (("entscheider", PERSONEN),
                             ("firma_quelle", QUELLEN)):
            for uid, felder in zeilen:
                voll = {"firma_uid": uid, **felder}
                c.execute(
                    f"INSERT INTO {schema}.{ziel} ({', '.join(voll)}) "
                    f"VALUES ({', '.join(['%s'] * len(voll))})",
                    tuple(voll.values()))
    db.commit()


@pytest.fixture(params=["sqlite", "postgres"])
def lesen(request, tmp_path, monkeypatch):
    """Ein offener Lesezugriff, einmal je Ablage - mit denselben Daten."""
    from pipeline import firmen_lesen, firmen_speicher

    if request.param == "sqlite":
        (tmp_path / "daten").mkdir()
        _sqlite_befuellen(tmp_path / "daten" / "master.db")
        monkeypatch.setattr(firmen_speicher, "ABLAGE",
                            firmen_speicher.SQLITE)
        with firmen_lesen.oeffnen(tmp_path) as f:
            yield f
        return

    psycopg = pytest.importorskip("psycopg")
    url = _pg_url()
    if not url:
        pytest.skip("POSTGRES_URL steht nicht in .env")
    try:
        db = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError as fehler:
        pytest.skip(f"Postgres nicht erreichbar ({fehler})")

    schema = "lesentest_" + re.sub(r"[^a-z0-9]+", "_",
                                   request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        _postgres_befuellen(db, schema)
        monkeypatch.setattr(firmen_speicher, "ABLAGE",
                            firmen_speicher.POSTGRES)
        monkeypatch.setattr(firmen_speicher, "SCHEMA", schema)
        monkeypatch.setattr(firmen_speicher, "URL", url)
        with firmen_lesen.oeffnen(tmp_path) as f:
            yield f
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


# ----------------------------------------------------------- die Firmen

def test_alle_firmen_nach_name(lesen):
    """Nach BYTES, nicht nach Sprachregeln - und darum "Äpfel" zuletzt.

    Das ist die Ordnung, die Oliver heute bekommt: SQLite vergleicht
    Zeichenketten binaer, und "Ä" (C3 84) kommt damit NACH "Z".

    EHRLICH DAZU: dieser eine Fall unterscheidet die zwei Ablagen auf
    unserer Maschine NICHT. Das Postgres-Abbild ist postgres:16-alpine,
    und musl-libc hat keine echten Locale-Daten - en_US.utf8 verhaelt
    sich dort wie C, also auch binaer. Am 05.11.2026 nachgemessen: beide
    Seiten liefern ['Erste GmbH', 'Zweite GmbH', 'apfel', 'Äpfel GmbH'].

    Die Zeile bleibt als Wache fuer den SERVER: laeuft dort ein
    glibc-Abbild mit echten Locale-Daten, sortiert Postgres "Äpfel"
    neben "Apfel" - und dieser Test faellt, statt dass Oliver
    irgendwann eine anders sortierte Liste bekommt.

    Was die 4.535 verschiedenen Zellen im echten Export vom 05.11.2026
    wirklich verursacht hat, steht im Test darunter: der GLEICHSTAND.
    """
    assert [f["name"] for f in lesen.alle()] == [
        "Erste GmbH", "Erste GmbH", "Zweite GmbH", "Äpfel GmbH"]


def test_alle_firmen_nach_plz_dann_name(lesen):
    """Die Zonen-Werkzeuge sortieren nach PLZ - Oliver liest die Liste
    gebietsweise."""
    assert [f["plz"] for f in lesen.alle(PLZ_NAME)] == [
        "33333", "33333", "44444", "55555"]


def test_gleiche_namen_stehen_immer_in_derselben_reihenfolge(lesen):
    """DER Fund vom 05.11.2026. Gleichstand wird ueber die firma_uid
    gebrochen, nicht ueber die Zeilennummer.

    Beim ersten Vergleich des echten Exports aus beiden Ablagen kamen
    4.535 Zellen verschieden heraus - und in Zeile 2 stand gar nicht
    dieselbe Firma. Keine falschen Daten: eine andere Reihenfolge, und
    zwar bei den Zeilen, deren Name sich nicht unterscheidet.

    In den echten Daten sind das 77 Firmen GANZ OHNE Namen und 288
    Namen, die mehr als einmal vorkommen. Bei Gleichstand entscheidet
    ohne weitere Regel die Ablage - und die zwei entscheiden verschieden.

    Es ist auch heute schon nicht stabil: die Zeilennummer wandert bei
    JEDEM Neubau (08.09.2026 gemessen, zwei Neubauten: alle 10.183
    Nummern anders, 0 uids anders). Oliver bekam diese Zeilen also
    ohnehin bei jeder Lieferung in anderer Reihenfolge, ohne Grund.

    Mit der uid als Entscheider steht sie fest. Das ist eine Aenderung
    gegenueber heute - und zwar die, die ein wanderndes Ergebnis
    stilllegt.
    """
    erste = [f for f in lesen.alle() if f["name"] == "Erste GmbH"]
    assert [f["firma_uid"] for f in erste] == ["f-lesen-eins",
                                              "f-lesen-eins-b"]


def test_eine_unbekannte_ordnung_wird_abgewiesen(lesen):
    """Die Ordnung landet in SQL-Text, ein Platzhalter geht dort nicht.
    Also wird sie geprueft, statt vertraut."""
    with pytest.raises(ValueError):
        lesen.alle("name; DROP TABLE companies")


def test_die_firma_traegt_alle_felder_die_der_export_braucht(lesen):
    firma = lesen.alle()[0]
    for feld in ("firma_uid", "kennung", "name", "sektor", "keywords",
                 "beschreibung", "mitarbeiter", "ceo_owner", "strasse",
                 "ort", "plz", "bundesland", "land", "telefon",
                 "email_allgemein", "website", "completeness",
                 "campaign_eligible", "it_profil"):
        assert feld in firma, f"dem Export fehlt {feld}"


def test_leere_felder_kommen_als_none_oder_leer_nicht_als_fehler(lesen):
    """`beschreibung` ist in keiner Testfirma gesetzt. Der Export macht
    daraus `firma["beschreibung"] or ""` - das darf nicht werfen."""
    assert (lesen.alle()[0]["beschreibung"] or "") == ""


# ------------------------------------------------ Personen und Quellen

def test_personen_je_firma_in_der_alten_reihenfolge(lesen):
    """ORDER BY id, NICHT nach Name.

    Daran haengt, wer im Export Spalte A bekommt und wer B. Die
    Testdaten stehen absichtlich nicht alphabetisch: 'Bea' wurde zuerst
    angelegt. Sortierte dieses Modul nach Namen, kaeme 'Ada' zuerst -
    und Oliver bekaeme dieselben Leute in anderen Spalten, was niemand
    als Fehler erkennt.
    """
    erste = [f for f in lesen.alle()
             if f["firma_uid"] == "f-lesen-eins"][0]
    assert [p["name"] for p in lesen.personen(erste)] == ["Bea Beta",
                                                          "Ada Alpha"]


def test_quellen_je_firma_in_der_alten_reihenfolge(lesen):
    erste = [f for f in lesen.alle()
             if f["firma_uid"] == "f-lesen-eins"][0]
    assert [q["provider"] for q in lesen.quellen(erste)] == ["google_maps",
                                                             "overpass"]
    assert lesen.quellen(erste)[0]["herkunft"] == "zona33"
    assert lesen.quellen(erste)[0]["collected_at"] == "2026-10-01"


def test_personen_gehoeren_der_richtigen_firma(lesen):
    """Der eigentliche Grund, warum die Firma selbst der Schluessel ist.

    Haengte die Gruppierung an einer Zeilennummer, wuerde eine
    verschobene Nummer die Leute der einen Firma unter die andere
    schreiben - und die Offerte ginge an die falsche Firma. Dasselbe
    Argument wie bei firma_uid in AGENTS.md.
    """
    zweite = [f for f in lesen.alle()
              if f["firma_uid"] == "f-lesen-zwei"][0]
    assert [p["name"] for p in lesen.personen(zweite)] == ["Cem Gamma"]
    assert [q["herkunft"] for q in lesen.quellen(zweite)] == ["zona44"]


def test_eine_firma_ohne_personen_und_ohne_quellen_gibt_leere_listen(lesen):
    """Keine KeyError, keine None: der Export zaehlt `len(personen)`."""
    class Ohne(dict):
        pass
    ohne = Ohne(lesen.alle()[0])
    ohne["firma_uid"] = "f-gibt-es-nicht"
    assert lesen.personen(ohne) == []
    assert lesen.quellen(ohne) == []


def test_drei_abfragen_nicht_eine_je_firma(lesen):
    """Die Gruppierung passiert im Modul, nicht durch Nachfragen.

    Geprueft ueber das Verhalten, nicht ueber das Zaehlen von Abfragen:
    zweimal dieselbe Frage muss dieselbe Antwort geben, ohne dass die
    Verbindung noch einmal gebraucht wird. Darum wird sie hier
    geschlossen - und danach muss es weiter gehen.
    """
    firmen = lesen.alle()
    personen_vorher = [[p["name"] for p in lesen.personen(f)] for f in firmen]
    lesen.schliessen()
    personen_nachher = [[p["name"] for p in lesen.personen(f)] for f in firmen]
    assert personen_nachher == personen_vorher


# ------------------------------------------- Die Sortierregel fuer sich
#
# Ein Teil der Regel laesst sich mit den echten Daten nicht zeigen: am
# 05.11.2026 gemessen hat KEINE Firma name = NULL (77 haben name = '',
# und das ist ein anderer Fall). Die Regel steht trotzdem im Modul, weil
# SQLite NULL vor allem anderen einordnet und die Ordnung die bleiben
# soll, die Oliver bekommt. Damit das kein ungeprueftes Versprechen ist,
# wird sie hier direkt geprueft.

def test_null_kommt_vor_dem_leeren_text():
    """NULL und '' sind zwei Faelle, nicht einer - so ordnet SQLite."""
    from pipeline.firmen_lesen import NAME, _sortieren

    # Die uids stehen absichtlich GEGEN das erwartete Ergebnis: die
    # NULL-Zeile hat die letzte uid. Waere NULL hier dasselbe wie '',
    # entschiede der Gleichstand ueber die uid - und die NULL-Zeile
    # landete HINTEN. So zeigt der Test die Regel; mit gleichlaufenden
    # uids bestand er auch ohne sie (am 05.11.2026 an der Mutationsprobe
    # gesehen).
    zeilen = [{"name": "", "firma_uid": "f-a"},
              {"name": "Abc", "firma_uid": "f-c"},
              {"name": None, "firma_uid": "f-z"}]
    assert [z["firma_uid"] for z in _sortieren(zeilen, NAME)] == \
        ["f-z", "f-a", "f-c"]


def test_sortiert_nach_bytes_nicht_nach_sprachregeln():
    """"Ä" (C3 84) kommt nach "Z" - binaer, wie in SQLite. Eine
    sprachbewusste Ordnung stellte "Äpfel" neben "Apfel"."""
    from pipeline.firmen_lesen import NAME, _sortieren

    # Der Umlaut allein reicht als Probe NICHT: Python vergleicht
    # Zeichenketten nach Codepunkten, und "ä" (U+00E4) liegt ohnehin
    # hinter "z". Erst ein Paar, das sich nur in der GROSS-/
    # Kleinschreibung unterscheidet, zeigt den Unterschied: binaer kommt
    # "ABC" (41) vor "abc" (61), eine Ordnung, die die Schreibweise
    # einebnet, macht daraus einen Gleichstand.
    zeilen = [{"name": "Äpfel", "firma_uid": "f-1"},
              {"name": "abc", "firma_uid": "f-2"},
              {"name": "Zebra", "firma_uid": "f-3"},
              {"name": "ABC", "firma_uid": "f-4"},
              {"name": "Apfel", "firma_uid": "f-5"}]
    assert [z["name"] for z in _sortieren(zeilen, NAME)] == \
        ["ABC", "Apfel", "Zebra", "abc", "Äpfel"]


def test_der_gleichstand_entscheidet_sich_an_der_uid_nicht_am_zufall():
    """Zwei Firmen, gleicher Name, in der "falschen" Reihenfolge
    uebergeben: heraus kommt trotzdem die uid-Reihenfolge."""
    from pipeline.firmen_lesen import NAME, _sortieren

    zeilen = [{"name": "Gleich", "firma_uid": "f-zweit"},
              {"name": "Gleich", "firma_uid": "f-erst"}]
    assert [z["firma_uid"] for z in _sortieren(zeilen, NAME)] == \
        ["f-erst", "f-zweit"]


def test_alle_firmen_nach_kennung(lesen):
    """Die dritte Ordnung, fuer werkzeuge/audit-not-automation.py.

    Dort haengt mehr daran als die Anzeige: die Stichprobe wird mit
    festem Startwert gezogen, also entscheidet die Reihenfolge, WELCHE
    Firmen geprueft werden. Eine andere Ordnung waere eine andere
    Stichprobe - ein Pruefergebnis, das sich still verschiebt.

    Dieses Werkzeug ist mir bei der Umstellung am 05.11.2026 zuerst
    durchgegangen; gefunden beim Nachzaehlen, welcher Code ueberhaupt
    noch SQLite oeffnet.
    """
    from pipeline import firmen_lesen

    assert [f["kennung"] for f in lesen.alle(firmen_lesen.KENNUNG)] == [
        "aepfel.example", "erste-zwei.example", "erste.example",
        "zweite.example"]
