"""Die Identitaet: eine Firma behaelt ihre Nummer fuer immer.

Entscheidung Dafina, 08.09.2026 (Phase 2):

    companies.id   changes on every rebuild of master.db - it is a row
                   number, not an identity.
    firma_uid      never changes. It is what an outside system (Oliver's
                   warehouse) is allowed to point at.

The rules this file guards:

    one kennung  = one firma_uid
    NO automatic merging - not by name, not by name + PLZ
    merging happens only by hand, through set_alias()
    the stamm is persistent: no DROP, no DELETE

Why no automatic merging: two firms can share a name and a postal code
and still be two firms. A wrong merge silently sends one offer to the
wrong company and there is no way to notice it afterwards. A missed
merge only costs a duplicate row, which a human can see and fix.

Seit dem 03.11.2026 (Phase 6, Schritt 3) liegt die Identitaet in
Postgres. Darum laufen diese Zusicherungen GEGEN BEIDE Ablagen -
unveraendert; neu ist nur, woher die Ablage kommt. Verhaelt sich Postgres
irgendwo anders als SQLite, faellt hier ein Test und nicht der Betrieb.

Die Postgres-Fassung arbeitet in einem EIGENEN Schema je Test: diese
Tests zaehlen und vergleichen alles (`alle()`), muessten also vorher
leerraeumen - und wuerden damit die echten 44.825 Nummern loeschen. Mit
eigenem Schema erreichen sie die echten gar nicht. Die Testtabellen
entstehen mit `LIKE stamm.x INCLUDING ALL` aus den ECHTEN Tabellen, nicht
aus einer abgeschriebenen Kopie.

Was in Postgres BESSER ist und darum dort geprueft wird
(tests/postgres/test_stamm.py): "wird nie geloescht" ist kein Kommentar
mehr, sondern ein fehlendes Recht - coldmail_sync hat auf
stamm.firma_uid kein DELETE.
"""
import re
import sqlite3

import pytest

from pipeline import stamm_db

STAMM_TABELLEN = ("firma_uid", "alias")


# ------------------------------------------------------------- die Ablagen

def _pg_url():
    """Die URL aus .env, ohne os.environ anzufassen."""
    from tests.postgres.conftest import _url
    return _url("POSTGRES_URL")


@pytest.fixture(params=["sqlite", "postgres"])
def st(request, tmp_path, monkeypatch):
    """Das Stamm-Modul, einmal je Ablage.

    Setzt auch pipeline.stamm_speicher.UEBERSCHRIEBEN - die eine Stelle,
    die im Betrieb entscheidet. Sonst koennte ein Test durch die eine
    Ablage schreiben und ein Aufrufer aus der anderen lesen, und genau
    dieses Auseinanderlaufen soll hier auffallen.
    """
    from pipeline import stamm_speicher

    if request.param == "sqlite":
        monkeypatch.setattr(stamm_speicher, "UEBERSCHRIEBEN", stamm_db)
        yield stamm_db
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

    from pipeline import stamm_pg

    schema = "stammtest_" + re.sub(r"[^a-z0-9]+", "_",
                                   request.node.name.lower())[:40]
    try:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            c.execute(f"CREATE SCHEMA {schema}")
            for tabelle in STAMM_TABELLEN:
                c.execute(f"CREATE TABLE {schema}.{tabelle} "
                          f"(LIKE stamm.{tabelle} INCLUDING ALL)")
        db.commit()
        monkeypatch.setattr(stamm_pg, "SCHEMA", schema)
        monkeypatch.setattr(stamm_pg, "URL", url)
        monkeypatch.setattr(stamm_speicher, "UEBERSCHRIEBEN", stamm_pg)
        yield stamm_pg
    finally:
        with db.cursor() as c:
            c.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        db.commit()
        db.close()


# --------------------------------------------- Der Vertrag, gegen beide

def test_new_kennung_gets_a_uid(st, tmp_path):
    uid = st.uid_fuer(tmp_path, "beispiel.de")
    assert uid


def test_same_kennung_gives_the_same_uid(st, tmp_path):
    erste = st.uid_fuer(tmp_path, "beispiel.de")
    zweite = st.uid_fuer(tmp_path, "beispiel.de")
    assert erste == zweite


def test_uid_survives_a_reopen(st, tmp_path):
    """The point of the whole file: the id outlives the process."""
    uid = st.uid_fuer(tmp_path, "beispiel.de")
    assert st.alle(tmp_path)["beispiel.de"] == uid


def test_different_kennungen_get_different_uids(st, tmp_path):
    a = st.uid_fuer(tmp_path, "a.de")
    b = st.uid_fuer(tmp_path, "b.de")
    assert a != b


def test_same_name_and_plz_are_not_merged(st, tmp_path):
    """No auto-merge. Two firms may share name and postal code."""
    a = st.uid_fuer(tmp_path, "mueller-it.de")
    b = st.uid_fuer(tmp_path, "mueller it gmbh")
    assert a != b


def test_kennung_is_matched_case_insensitively(st, tmp_path):
    """Safe to do: master_db already lowercases before we ever see it."""
    a = st.uid_fuer(tmp_path, "Beispiel.DE")
    b = st.uid_fuer(tmp_path, "beispiel.de")
    assert a == b


def test_a_stray_space_gets_its_own_uid(st, tmp_path):
    """Decision Dafina, 08.09.2026: the stamm never cleans up more than
    master_db does.

    master_db._kennung() lowercases but does NOT strip, so 'eq24pay.de '
    and 'eq24pay.de' are two separate rows in companies. If the stamm
    stripped, both rows would carry ONE firma_uid - two source rows
    under one id, and the Phase 6 upsert would silently keep whichever
    came last, with the winner depending on iteration order.

    So the space stays part of the identity. Putting the two together
    is Dafina's call, through set_alias().
    """
    assert st.uid_fuer(tmp_path, "eq24pay.de ") != \
        st.uid_fuer(tmp_path, "eq24pay.de")


def test_empty_kennung_is_refused(st, tmp_path):
    with pytest.raises(ValueError):
        st.uid_fuer(tmp_path, "")


def test_the_uid_is_the_hash_of_the_kennung(st, tmp_path):
    """Die Formel, nicht nur "irgendeine stabile Nummer".

    Die Nummer wird in PYTHON berechnet, nie von der Ablage vergeben -
    weder von SQLite noch von Postgres (07-stamm.sql hat darum keine
    Identity, keinen Default, keine Sequenz). Darum gibt eine frische
    Ablage dieselben Nummern wieder aus, und nur die von Hand gemachten
    Zusammenlegungen muessten neu gesetzt werden.

    Dieser Test ist die Fassung von test_uid_is_derived_from_the_kennung,
    die fuer BEIDE gilt: dort wird die Datei geloescht, und eine Datei
    gibt es hier nicht.
    """
    assert st.uid_fuer(tmp_path, "beispiel.de") \
        == stamm_db._abgeleitet("beispiel.de")


def test_uids_fuer_answers_for_a_whole_list(st, tmp_path):
    """master_db asks for 10.000 companies at once - not one at a time."""
    uids = st.uids_fuer(tmp_path, ["a.de", "b.de"])
    assert uids == {"a.de": st.uid_fuer(tmp_path, "a.de"),
                    "b.de": st.uid_fuer(tmp_path, "b.de")}


def test_uids_fuer_follows_aliases(st, tmp_path):
    st.set_alias(tmp_path, "a-alt.de", "a.de")
    uids = st.uids_fuer(tmp_path, ["a.de", "a-alt.de"])
    assert uids["a-alt.de"] == uids["a.de"]


def test_uids_fuer_ignores_empty_kennungen(st, tmp_path):
    assert list(st.uids_fuer(tmp_path, ["", None, "a.de"])) == ["a.de"]


def test_uids_fuer_answers_under_the_key_it_was_given(st, tmp_path):
    """Real data, 08.09.2026: master.db holds the kennung 'eq24pay.de '.

    Answering under a cleaned-up key means the caller looks up
    'eq24pay.de ' and gets a KeyError - one stray space in one run file
    stops the whole rebuild.
    """
    uids = st.uids_fuer(tmp_path, ["eq24pay.de ", "A.DE"])
    assert set(uids) == {"eq24pay.de ", "A.DE"}
    assert uids["A.DE"] == st.uid_fuer(tmp_path, "a.de")


def test_uids_fuer_stores_what_it_handed_out(st, tmp_path):
    """A uid that is not written down is not stable."""
    uids = st.uids_fuer(tmp_path, ["a.de", "b.de"])
    assert st.alle(tmp_path) == uids


# `angelegt_am` ist "seit wann kennen wir diese Firma". Wuerde ein zweiter
# Lauf die Zeile neu schreiben, traege die Spalte nur noch das Datum des
# letzten Neubaus und beantwortete die Frage nicht mehr, fuer die sie da
# ist.
#
# Das stand hier zuerst als EIN Test gegen beide Ablagen - und war
# falsch: er verglich `alle()`, und das gibt die NUMMER zurueck, nicht
# das Datum. Nummern aendern sich nie, also bestand er immer. Gefunden
# von der Mutationsprobe (03.11.2026), nicht vom Lesen. Jetzt zwei
# Tests, die wirklich in die Spalte schauen - je Ablage einer, weil es
# dafuer keinen gemeinsamen Weg im Modul gibt und ein erfundener nur
# wieder etwas anderes pruefen wuerde.

# Und noch ein Fund der Mutationsprobe, einen Schritt tiefer: auch mit
# Blick in die richtige Spalte bestand der Test weiter. `_jetzt()` liefert
# Sekunden-genau, und zwei Aufrufe in derselben Sekunde geben denselben
# Text - die Zeile WURDE neu geschrieben, nur mit demselben Wert. Ein
# Test, der das nicht sehen kann, prueft nichts. Also laeuft hier eine
# Uhr, die weitergeht.
#
# `_jetzt` muss je Modul gesetzt werden: stamm_pg holt den Namen mit
# `from ... import`, haelt also seine eigene Bindung. Ein Patch auf
# stamm_db allein wuerde die Postgres-Fassung nicht erreichen - und der
# Test waere wieder einer, der aussieht als pruefe er etwas.

class _Uhr:
    """Jeder Aufruf eine Sekunde spaeter."""

    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"2026-11-03T09:00:{self.n:02d}"


def test_sqlite_a_known_kennung_keeps_its_first_date(tmp_path, monkeypatch):
    monkeypatch.setattr(stamm_db, "_jetzt", _Uhr())

    def datum():
        db = sqlite3.connect(tmp_path / stamm_db.DB_NAME)
        try:
            return db.execute("SELECT angelegt_am FROM firma_uid "
                              "WHERE kennung='a.de'").fetchone()[0]
        finally:
            db.close()

    stamm_db.uids_fuer(tmp_path, ["a.de"])
    vorher = datum()
    stamm_db.uids_fuer(tmp_path, ["a.de"])
    assert datum() == vorher, (
        "die Zeile wurde neu geschrieben - 'seit wann kennen wir diese "
        "Firma' ist damit das Datum des letzten Neubaus")


def test_postgres_a_known_kennung_keeps_its_first_date(st, tmp_path,
                                                       monkeypatch):
    """Nur fuer die Postgres-Ablage - der SQLite-Fall steht darueber."""
    from pipeline import stamm_pg
    if st is not stamm_pg:
        pytest.skip("eigener Test fuer SQLite, siehe darueber")
    monkeypatch.setattr(stamm_pg, "_jetzt", _Uhr())

    def datum():
        db = st.verbindung(None)
        try:
            with db.cursor() as c:
                c.execute(f"SELECT angelegt_am FROM {st.SCHEMA}.firma_uid "
                          f"WHERE kennung = %s", ("a.de",))
                return c.fetchone()[0]
        finally:
            db.close()

    st.uids_fuer(tmp_path, ["a.de"])
    vorher = datum()
    st.uids_fuer(tmp_path, ["a.de"])
    assert datum() == vorher, (
        "die Zeile wurde neu geschrieben - 'seit wann kennen wir diese "
        "Firma' ist damit das Datum des letzten Neubaus")


# ------------------------------------------------------------- set_alias

def test_set_alias_gives_both_kennungen_one_uid(st, tmp_path):
    """The only merge there is - and a human has to ask for it."""
    st.uid_fuer(tmp_path, "8thsense.de")
    st.uid_fuer(tmp_path, "8thsense")
    ziel = st.uid_fuer(tmp_path, "8thsense.de")

    st.set_alias(tmp_path, "8thsense", "8thsense.de")

    assert st.uid_fuer(tmp_path, "8thsense") == ziel


def test_set_alias_works_for_a_kennung_seen_for_the_first_time(st, tmp_path):
    ziel = st.uid_fuer(tmp_path, "8thsense.de")
    st.set_alias(tmp_path, "8thsense", "8thsense.de")
    assert st.uid_fuer(tmp_path, "8thsense") == ziel


def test_set_alias_survives_a_reopen(st, tmp_path):
    ziel = st.uid_fuer(tmp_path, "8thsense.de")
    st.set_alias(tmp_path, "8thsense", "8thsense.de")
    assert st.alle(tmp_path)["8thsense"] == ziel


def test_set_alias_onto_itself_is_refused(st, tmp_path):
    st.uid_fuer(tmp_path, "a.de")
    with pytest.raises(ValueError):
        st.set_alias(tmp_path, "a.de", "a.de")


def test_set_alias_needs_both_sides(st, tmp_path):
    with pytest.raises(ValueError):
        st.set_alias(tmp_path, "", "a.de")
    with pytest.raises(ValueError):
        st.set_alias(tmp_path, "a.de", "")


def test_set_alias_is_recorded_with_a_reason(st, tmp_path):
    """Who merged what, and why - a merge must be explainable later."""
    st.uid_fuer(tmp_path, "8thsense.de")
    st.set_alias(tmp_path, "8thsense", "8thsense.de",
                 notiz="Dafina 08.09.2026: same firm, domain found later")

    eintrag = st.aliase(tmp_path)["8thsense"]
    assert eintrag["ziel"] == "8thsense.de"
    assert "Dafina" in eintrag["notiz"]


def test_alias_chain_is_followed_to_the_end(st, tmp_path):
    """a -> b -> c must land on c, not on b."""
    ziel = st.uid_fuer(tmp_path, "c.de")
    st.set_alias(tmp_path, "b.de", "c.de")
    st.set_alias(tmp_path, "a.de", "b.de")
    assert st.uid_fuer(tmp_path, "a.de") == ziel


def test_alias_cycle_is_refused_without_writing_anything(st, tmp_path):
    """a -> b and then b -> a would loop forever when resolved.

    Refusing is only half the job: if the row is written first and the
    error comes after, the stamm is left with a cycle in it and every
    later read of those two companies raises. So the check has to happen
    BEFORE the write, and this test only passes if it does.
    """
    st.set_alias(tmp_path, "a.de", "b.de")
    with pytest.raises(ValueError):
        st.set_alias(tmp_path, "b.de", "a.de")

    assert "b.de" not in st.aliase(tmp_path)
    assert st.uid_fuer(tmp_path, "a.de")
    assert st.uid_fuer(tmp_path, "b.de")


def test_alias_loesen_puts_the_kennung_back_on_its_own_uid(st, tmp_path):
    """A wrong merge has to be undoable, otherwise nobody dares to merge."""
    eigen = st.uid_fuer(tmp_path, "a.de")
    st.set_alias(tmp_path, "a.de", "b.de")
    assert st.uid_fuer(tmp_path, "a.de") != eigen

    st.alias_loesen(tmp_path, "a.de")
    assert st.uid_fuer(tmp_path, "a.de") == eigen


def test_alias_loesen_says_when_there_was_nothing_to_undo(st, tmp_path):
    assert st.alias_loesen(tmp_path, "nie-zusammengelegt.de") is False


def test_nothing_is_merged_without_set_alias(st, tmp_path):
    """The whole promise in one test: uid_fuer never merges on its own."""
    for kennung in ("mueller it gmbh", "mueller-it.de", "mueller it",
                    "müller it gmbh"):
        st.uid_fuer(tmp_path, kennung)
    assert len(set(st.alle(tmp_path).values())) == 4


# ------------------------------------------------- Nur SQLite: die Datei
#
# Diese vier gehoeren zu der Datei selbst, nicht zum Vertrag - in Postgres
# haben sie keine Entsprechung. Das Gegenstueck zum DROP/DELETE-Verbot
# steht als RECHT in tests/postgres/test_stamm.py.

def test_uid_is_derived_from_the_kennung(tmp_path):
    """Losing stamm.db must not renumber every company.

    The uid is a hash of the kennung, so a fresh database hands out the
    same ids again. Only the hand-made aliases would have to be redone.
    """
    uid = stamm_db.uid_fuer(tmp_path, "beispiel.de")
    (tmp_path / stamm_db.DB_NAME).unlink()
    assert stamm_db.uid_fuer(tmp_path, "beispiel.de") == uid


def test_schema_has_no_drop_and_no_delete():
    """Same guard as historie_db: this file must never be wiped."""
    schema = stamm_db._SCHEMA.upper()
    assert "DROP" not in schema
    assert "DELETE" not in schema


def test_alle_is_empty_without_a_database(tmp_path):
    assert stamm_db.alle(tmp_path) == {}


def test_database_file_is_created_next_to_the_others(tmp_path):
    stamm_db.uid_fuer(tmp_path, "a.de")
    assert (tmp_path / "daten" / "stamm.db").exists()


def test_schema_lets_two_kennungen_share_one_uid(tmp_path):
    """The schema must not forbid what set_alias is for.

    A UNIQUE on firma_uid would look tidy and would make every merge
    impossible. Written as a test so nobody adds it later. Die
    Postgres-Fassung steht in tests/postgres/test_stamm.py.
    """
    stamm_db.uid_fuer(tmp_path, "a.de")
    db = sqlite3.connect(tmp_path / stamm_db.DB_NAME)
    geteilt = db.execute(
        "SELECT firma_uid FROM firma_uid WHERE kennung='a.de'").fetchone()[0]
    db.execute("INSERT INTO firma_uid (kennung, firma_uid, angelegt_am) "
               "VALUES ('a-alt.de', ?, '2026-09-08')", (geteilt,))
    db.commit()
    db.close()


# ------------------------------------- Der Umschalter ist wirklich benutzt
#
# Luecke, die mir beim Schreiben aufgefallen ist: in den Tests zeigt der
# Umschalter auf stamm_db (siehe tests/conftest.py). Ginge master_db
# wieder direkt an stamm_db, waere das Ergebnis in JEDEM Test genau
# dasselbe - und kein Test wuerde es merken. Im Betrieb aber entstuenden
# die Nummern dann in SQLite, waehrend Postgres die Wahrheit ist: zwei
# Buecher darueber, welche Firma welche ist.

def test_master_db_fragt_durch_den_umschalter(tmp_path, monkeypatch):
    """bauen() muss pipeline/stamm_speicher benutzen, nicht stamm_db.

    Geprueft mit einem Modul, das nur mitschreibt und sonst alles an
    stamm_db weitergibt: wird es nicht gefragt, bleibt die Liste leer und
    dieser Test faellt.
    """
    import json
    import types

    from pipeline import stamm_speicher
    from pipeline.master_db import bauen

    gefragt = []

    spion = types.SimpleNamespace(
        uids_fuer=lambda daten_dir, kennungen: (
            gefragt.append(list(kennungen))
            or stamm_db.uids_fuer(daten_dir, kennungen)))
    monkeypatch.setattr(stamm_speicher, "UEBERSCHRIEBEN", spion)

    ziel = tmp_path / "laeufe" / "leadquellen" / "lauf1"
    ziel.mkdir(parents=True)
    (ziel / "firmen.json").write_text(json.dumps([{
        "name": "Beispiel GmbH", "domain": "beispiel.de",
        "website": "https://beispiel.de", "plz": "33602", "ort": "Bielefeld",
    }]), encoding="utf-8")

    bauen(str(tmp_path))

    assert gefragt, ("master_db.bauen() hat den Umschalter nicht gefragt - "
                     "es geht wieder direkt an eine Ablage")
    assert "beispiel.de" in gefragt[0]
