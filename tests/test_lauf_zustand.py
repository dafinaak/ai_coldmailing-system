"""Approval and dispatch state: the same promises from files and Postgres.

Phase 6, step 7 (05.11.2026). These are the states that decide WHETHER
anything goes out. The tests go through the real paths - approve, veto,
hand-over to Instantly, the duplicate check across runs, the waiting
counter - not only through the store, once per storage. The Postgres one
runs in a schema of its own (tests/betrieb_hilfe.py).

The Postgres-only tests at the end hold the two things files never had to
do: the safety net for runs that were not moved yet, and the same run
under two different paths (Mac and server).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from pipeline import lauf_zustand
from pipeline.run_store import RunStore
from tests.betrieb_hilfe import beide_ablagen

TEXTE = [{"email": "anna@firma.de", "betreff": "B", "mail_1": "M1",
          "follow_up_1": "F1", "follow_up_2": "F2"}]


@pytest.fixture(autouse=True, params=["datei", "postgres"])
def ablage(request, tmp_path, monkeypatch):
    from web import antwort_freigabe

    gen = beide_ablagen(request, tmp_path, monkeypatch, lauf_zustand,
                        ["lauf_zustand", "antwort_verbraucht"])
    modul, ordner = next(gen)
    # Die Antwortfreigaben liegen in derselben Test-Ablage.
    for name in ("ABLAGE", "SCHEMA", "URL"):
        monkeypatch.setattr(antwort_freigabe, name, getattr(modul, name))
    yield modul, ordner
    for _ in gen:
        pass


def _pg(ablage) -> bool:
    return ablage[0].ABLAGE == "postgres"


def _nur_postgres(ablage):
    if not _pg(ablage):
        pytest.skip("prueft Postgres")


class _Sender:
    def __init__(self):
        self.angelegt, self.importiert = [], []

    def create_campaign(self, kunde, name=None, absender_emails=None,
                        betreffs=None):
        self.angelegt.append(name)
        return f"camp-{len(self.angelegt)}"

    def import_leads(self, campaign_id, texte):
        self.importiert.append((campaign_id, [t["email"] for t in texte]))


def _lauf(wurzel: Path, kunde="acme", echt=True) -> RunStore:
    kunde_datei = wurzel / f"{kunde}.yaml"
    kunde_datei.write_text(yaml.safe_dump({
        "name": kunde, "zielgruppe": {"titel": ["GF"]}, "angebot": "A",
        "tonalitaet": "ruhig", "absender": "O", "follow_up_tage": [7, 14],
        "test_empfaenger": ["ich@example.com"],
        "versand_modus": "echt" if echt else "test"}), encoding="utf-8")
    store = RunStore(wurzel / "laeufe", kunde)
    store.save_step("kunde_pfad", {"pfad": str(kunde_datei)})
    store.save_step("pruefung_ok", TEXTE)
    store.save_step("leads", [{"email": t["email"]} for t in TEXTE])
    return store


# ------------------------------------------------- the store itself

def test_ein_neuer_lauf_hat_keinen_zustand(tmp_path):
    store = _lauf(tmp_path)
    assert lauf_zustand.namen_je_lauf([store.run_dir])[store.run_dir] == set()
    assert lauf_zustand.lesen(store.run_dir, "abgelehnt") is None


def test_geschrieben_kommt_gleich_zurueck(tmp_path):
    store = _lauf(tmp_path)
    inhalt = {"von": "Dafina", "am": "05.11.2026, 12:00", "begruendung": "nein"}
    lauf_zustand.schreiben(store.run_dir, "abgelehnt", inhalt)

    assert lauf_zustand.lesen(store.run_dir, "abgelehnt") == inhalt
    assert lauf_zustand.existiert(store.run_dir, "abgelehnt")


def test_ein_unbekannter_zustand_wird_abgelehnt(tmp_path):
    store = _lauf(tmp_path)
    with pytest.raises(ValueError, match="Unbekannter"):
        lauf_zustand.schreiben(store.run_dir, "irgendwas", {})


@pytest.mark.parametrize("name", sorted(lauf_zustand.UNVERAENDERLICH))
def test_veto_und_uebergabe_werden_nie_geloescht(tmp_path, name):
    store = _lauf(tmp_path)
    with pytest.raises(ValueError, match="nie geloescht"):
        lauf_zustand.loeschen(store.run_dir, name)


# --------------------------------------------- the texts' approval

def test_freigabe_der_texte(tmp_path):
    from pipeline.approval import approve, freigabe_info, is_approved

    store = _lauf(tmp_path)
    assert not is_approved(store)
    assert freigabe_info(store) == {"am": None, "von": None}

    approve(store, name="Dafina")

    assert is_approved(store)
    assert freigabe_info(store)["von"] == "Dafina"
    assert freigabe_info(store)["am"]


def test_neu_ab_verwirft_die_alte_freigabe(tmp_path):
    # Eine Freigabe gilt den alten Texten. Nach --neu-ab darf nichts unter
    # ihr rausgehen.
    from pipeline.__main__ import _setze_schritte_zurueck
    from pipeline.approval import approve, is_approved

    store = _lauf(tmp_path)
    approve(store, name="Dafina")
    _setze_schritte_zurueck(store, "pruefung_ok")

    assert not is_approved(store)


# ------------------------------------------------- the hand-over

def test_ohne_freigabe_geht_nichts_raus(tmp_path):
    from pipeline.__main__ import SendenFehler, _versand_ausfuehren

    store, sender = _lauf(tmp_path), _Sender()
    with pytest.raises(SendenFehler, match="Keine Freigabe"):
        _versand_ausfuehren(store, sender)
    assert sender.angelegt == []


def test_das_veto_schlaegt_die_freigabe(tmp_path):
    from pipeline.__main__ import SendenFehler, _versand_ausfuehren
    from pipeline.approval import approve

    store, sender = _lauf(tmp_path), _Sender()
    approve(store, name="Dafina")
    lauf_zustand.schreiben(store.run_dir, "abgelehnt",
                           {"von": "Oliver", "am": "x", "begruendung": "nein"})

    with pytest.raises(SendenFehler, match="abgelehnt"):
        _versand_ausfuehren(store, sender)
    assert sender.angelegt == []


def test_uebergabe_einmal_und_nie_zweimal(tmp_path):
    from pipeline.__main__ import SendenFehler, _versand_ausfuehren
    from pipeline.approval import approve

    store, sender = _lauf(tmp_path), _Sender()
    approve(store, name="Dafina")

    assert _versand_ausfuehren(store, sender) == "camp-1"
    assert store.step_done("versand_komplett")
    assert store.load_step("versand_komplett") == {"campaign_id": "camp-1"}

    with pytest.raises(SendenFehler, match="bereits angelegt: camp-1"):
        _versand_ausfuehren(store, sender)
    assert sender.angelegt == ["acme"]


def test_nach_abgebrochenem_import_dieselbe_kampagne(tmp_path):
    # Kampagne angelegt, Import gescheitert: der naechste Versuch nimmt
    # dieselbe campaign_id, statt eine zweite Kampagne anzulegen.
    from pipeline.__main__ import _versand_ausfuehren
    from pipeline.approval import approve

    store = _lauf(tmp_path)
    approve(store, name="Dafina")
    store.save_step("versand", {"campaign_id": "camp-alt"})
    sender = _Sender()

    assert _versand_ausfuehren(store, sender) == "camp-alt"
    assert sender.angelegt == []
    assert sender.importiert == [("camp-alt", ["anna@firma.de"])]


def test_versand_freigabe_gilt_fuer_genau_eine_kampagne(tmp_path):
    from pipeline import versand_freigabe as vf

    store = _lauf(tmp_path)
    with pytest.raises(vf.VersandGesperrt):
        vf.pruefen(store.run_dir, "camp-1")

    vf.erteilen(store.run_dir, "camp-1", "Dafina")
    assert vf.pruefen(store.run_dir, "camp-1")["freigegeben_von"] == "Dafina"
    with pytest.raises(vf.VersandGesperrt, match="genau"):
        vf.pruefen(store.run_dir, "camp-2")

    vf.widerrufen(store.run_dir, "Dafina")
    with pytest.raises(vf.VersandGesperrt, match="widerrufen"):
        vf.pruefen(store.run_dir, "camp-1")
    assert not vf.ist_freigegeben(store.run_dir, "camp-1")


# --------------------------------------- what the web pages derive

def test_zustand_des_laufs_folgt_der_ablage(tmp_path):
    from pipeline.approval import approve
    from web.laufmanager import Laufmanager

    store = _lauf(tmp_path)
    manager = Laufmanager(tmp_path)
    assert manager.status(store.run_dir)["zustand"] == "wartet_auf_freigabe"

    approve(store, name="Dafina")
    assert manager.status(store.run_dir)["zustand"] == "freigegeben"

    store.save_step("versand_komplett", {"campaign_id": "camp-1"})
    assert manager.status(store.run_dir)["zustand"] == "uebergeben"

    lauf_zustand.schreiben(store.run_dir, "abgelehnt",
                           {"von": "O", "am": "x", "begruendung": "b"})
    assert manager.status(store.run_dir)["zustand"] == "abgelehnt"


def test_wartende_zaehlen(tmp_path):
    from pipeline.approval import approve
    from web.wartende import _ist_wartend_reine_dateipruefung, wartende_anzahl

    eins, zwei = _lauf(tmp_path, "acme"), _lauf(tmp_path, "beta")
    assert wartende_anzahl(tmp_path) == 2

    approve(zwei, name="Dafina")
    assert wartende_anzahl(tmp_path) == 1
    assert _ist_wartend_reine_dateipruefung(eins.run_dir)
    assert not _ist_wartend_reine_dateipruefung(zwei.run_dir)

    # Ein abgelehnter Lauf wartet auf nichts mehr - auch ohne Freigabe.
    drei = _lauf(tmp_path, "gamma")
    lauf_zustand.schreiben(drei.run_dir, "abgelehnt",
                           {"von": "O", "am": "x", "begruendung": "b"})
    assert wartende_anzahl(tmp_path) == 1
    assert not _ist_wartend_reine_dateipruefung(drei.run_dir)


def test_eine_kampagne_nur_mit_campaign_id_bleibt_ein_auftrag(tmp_path):
    # 17.08.2026: Ordner, die nur eine Kampagne festhalten, fielen aus der
    # Kampagnenliste - und das Postfach holte ihre Antworten nicht mehr ab.
    from web.laufmanager import ist_laufordner

    ordner = tmp_path / "laeufe" / "api-kampagne" / "20260817-100000"
    ordner.mkdir(parents=True)
    assert not ist_laufordner(ordner)

    lauf_zustand.schreiben(ordner, "versand_komplett", {"campaign_id": "c-277"})
    assert ist_laufordner(ordner)


def test_freigabestatus_je_empfaenger(tmp_path):
    from web.freigabe_status import FreigabeStatusStore

    store = _lauf(tmp_path)
    status = FreigabeStatusStore(store.run_dir)
    ansicht = status.ansicht(TEXTE)
    assert not ansicht["all_approved"]

    status.bestaetigungen_setzen(
        TEXTE, [ansicht["recipients"][0]["id"]], actor="Dafina",
        approved=True, revision=ansicht["revision"], step=None)

    # Ein neuer Leser - nichts haengt am Speicher des alten Objekts.
    assert FreigabeStatusStore(store.run_dir).alles_bestaetigt(TEXTE)


def test_geaenderter_text_nimmt_den_haken_zurueck(tmp_path):
    from web.freigabe_status import FreigabeStatusStore

    store = _lauf(tmp_path)
    status = FreigabeStatusStore(store.run_dir)
    ansicht = status.ansicht(TEXTE)
    status.bestaetigungen_setzen(
        TEXTE, [ansicht["recipients"][0]["id"]], actor="Dafina",
        approved=True, revision=ansicht["revision"], step=None)

    anders = [{**TEXTE[0], "mail_1": "ganz anders"}]
    assert not FreigabeStatusStore(store.run_dir).alles_bestaetigt(anders)


# ------------------------------------- across runs: who got mail

def test_nur_uebergebene_laeufe_zaehlen_als_angeschrieben(tmp_path):
    from pipeline.dedupe import _bekannte_emails as bekannt

    raus = _lauf(tmp_path, "acme")
    nie_dir = raus.run_dir.parent / "20000101-000000"
    nie_dir.mkdir()
    nie = RunStore.resume(nie_dir)
    nie.save_step("leads", [{"email": "nie@firma.de"}])
    raus.save_step("versand_komplett", {"campaign_id": "camp-1"})

    gefunden = bekannt(raus.run_dir.parent)

    assert "anna@firma.de" in gefunden
    assert "nie@firma.de" not in gefunden


# ------------------------------------------ reply approvals

def test_eine_antwortfreigabe_gilt_genau_einmal(tmp_path):
    from web.antwort_freigabe import (AntwortFreigabeBenutzt,
                                      verbrauche_antwort_freigabe)

    verbrauche_antwort_freigabe(tmp_path, "nonce-1")
    with pytest.raises(AntwortFreigabeBenutzt):
        verbrauche_antwort_freigabe(tmp_path, "nonce-1")
    verbrauche_antwort_freigabe(tmp_path, "nonce-2")


# ------------------------------------------------- Postgres only

def test_postgres_schreibt_keine_zustandsdatei(tmp_path, ablage):
    _nur_postgres(ablage)
    from pipeline.approval import approve

    store = _lauf(tmp_path)
    approve(store, name="Dafina")
    store.save_step("versand_komplett", {"campaign_id": "camp-1"})

    for datei, _ in lauf_zustand.DATEIEN.values():
        assert not (store.run_dir / datei).exists(), datei


@pytest.mark.parametrize("datei,inhalt", [
    ("versand_komplett.json", {"campaign_id": "camp-alt"}),
    ("abgelehnt.json", {"von": "Oliver", "am": "x", "begruendung": "nein"}),
    ("FREIGABE.txt", None),
])
def test_alte_datei_ohne_umzug_haelt_laut_an(tmp_path, ablage, datei, inhalt):
    # Ohne dieses Netz saehe ein laengst versendeter Lauf aus wie nie
    # versendet - und ein abgelehnter wie nie abgelehnt.
    _nur_postgres(ablage)
    from web.laufmanager import Laufmanager

    store = _lauf(tmp_path)
    (store.run_dir / datei).write_text(
        json.dumps(inhalt) if inhalt else "Freigegeben am 2026-08-01T10:00:00\n",
        encoding="utf-8")

    with pytest.raises(lauf_zustand.ZustandNichtUmgezogen):
        Laufmanager(tmp_path).status(store.run_dir)
    with pytest.raises(lauf_zustand.ZustandNichtUmgezogen):
        lauf_zustand.namen_je_lauf([store.run_dir])


def test_die_dublettenpruefung_haelt_auch_an(tmp_path, ablage):
    _nur_postgres(ablage)
    from pipeline.dedupe import _bekannte_emails as bekannt

    store = _lauf(tmp_path)
    (store.run_dir / "versand_komplett.json").write_text(
        '{"campaign_id": "alt"}', encoding="utf-8")
    with pytest.raises(lauf_zustand.ZustandNichtUmgezogen):
        bekannt(store.run_dir.parent)


def test_nach_dem_umzug_gilt_postgres_und_die_datei_ist_original(
        tmp_path, ablage):
    _nur_postgres(ablage)
    from pipeline.__main__ import _setze_schritte_zurueck
    from pipeline.approval import is_approved

    store = _lauf(tmp_path)
    (store.run_dir / "FREIGABE.txt").write_text(
        "Freigegeben am 2026-08-01T10:00:00\n", encoding="utf-8")
    lauf_zustand.pg_umziehen(store.run_dir, {
        "freigabe": lauf_zustand.datei_lesen(store.run_dir, "freigabe")})

    assert is_approved(store)
    _setze_schritte_zurueck(store, "pruefung_ok")
    # Weg in Postgres - die liegengebliebene Datei redet nicht mit.
    assert not is_approved(store)
    assert (store.run_dir / "FREIGABE.txt").exists()


def test_derselbe_lauf_unter_zwei_pfaden_ist_derselbe(tmp_path, ablage):
    # Auf dem Mac und auf dem Server liegt der Lauf woanders; seine
    # Uebergabe muss dieselbe sein.
    _nur_postgres(ablage)
    mac = tmp_path / "mac" / "laeufe" / "acme" / "20261105-120000"
    server = tmp_path / "server" / "daten" / "laeufe" / "acme" / "20261105-120000"
    mac.mkdir(parents=True)
    server.mkdir(parents=True)

    lauf_zustand.schreiben(mac, "versand_komplett", {"campaign_id": "camp-1"})

    assert lauf_zustand.lesen(server, "versand_komplett") == {"campaign_id": "camp-1"}


def test_die_uebergabe_wird_nicht_ueberschrieben(tmp_path, ablage):
    _nur_postgres(ablage)
    import psycopg

    store = _lauf(tmp_path)
    store.save_step("versand_komplett", {"campaign_id": "camp-1"})
    with pytest.raises(psycopg.errors.UniqueViolation):
        store.save_step("versand_komplett", {"campaign_id": "camp-2"})
    assert store.load_step("versand_komplett") == {"campaign_id": "camp-1"}


def test_ohne_postgres_kein_versand(tmp_path, ablage, monkeypatch):
    # Nicht erreichbar heisst nicht "nicht freigegeben, nicht abgelehnt" -
    # es heisst: anhalten.
    _nur_postgres(ablage)
    from pipeline.__main__ import _versand_ausfuehren

    store = _lauf(tmp_path)
    monkeypatch.setattr(lauf_zustand, "URL",
                        "postgresql://niemand:x@127.0.0.1:1/nichts")
    with pytest.raises(lauf_zustand.NichtErreichbar):
        _versand_ausfuehren(store, _Sender())
