"""The interface users: checked equality between users.yaml and Postgres.

Phase 6, step 6c (05.11.2026). Every contract test runs against both
storages; the Postgres one in a schema of its own (tests/betrieb_hilfe.py),
so no test ever touches the real login.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from passlib.context import CryptContext

from tests.betrieb_hilfe import beide_ablagen

PWD = CryptContext(schemes=["bcrypt"], deprecated="auto")
ZWEI = [
    {"name": "Lena Hartmann", "passwort_hash": "$2b$12$aaaaaaaaaaaaaaaaaaaaaa"},
    {"name": "Keti", "passwort_hash": "$2b$12$bbbbbbbbbbbbbbbbbbbbbb"},
]


@pytest.fixture(params=["datei", "postgres"])
def speicher(request, tmp_path, monkeypatch):
    from pipeline import benutzer_speicher
    yield from beide_ablagen(request, tmp_path, monkeypatch,
                             benutzer_speicher, ["benutzer"])


# ---------------------------------------------------- the contract, both

def test_ohne_nutzer_kann_sich_niemand_anmelden_die_app_startet_trotzdem(
        speicher):
    s, ordner = speicher
    assert s.laden(ordner) == []


def test_was_gespeichert_wird_kommt_gleich_zurueck(speicher):
    s, ordner = speicher
    s.speichern(ordner, ZWEI)
    assert s.laden(ordner) == ZWEI


def test_die_reihenfolge_bleibt(speicher):
    s, ordner = speicher
    s.speichern(ordner, list(reversed(ZWEI)))
    assert [e["name"] for e in s.laden(ordner)] == ["Keti", "Lena Hartmann"]


def test_speichern_ersetzt_die_ganze_liste(speicher):
    # So aendert werkzeuge/passwort-setzen.py einen Hash und so verschwindet
    # ein Konto: die Liste ohne es speichern.
    s, ordner = speicher
    s.speichern(ordner, ZWEI)
    s.speichern(ordner, ZWEI[:1])
    assert s.laden(ordner) == ZWEI[:1]


def test_ein_eintrag_ohne_hash_wird_nicht_gespeichert(speicher):
    s, ordner = speicher
    s.speichern(ordner, ZWEI)
    with pytest.raises(RuntimeError, match="passwort_hash"):
        s.speichern(ordner, [{"name": "Ohne"}])
    # und die alte Liste ist noch ganz da
    assert s.laden(ordner) == ZWEI


def test_zwei_gleiche_namen_werden_abgelehnt(speicher):
    # pruefe_passwort() nimmt den ersten Treffer - das zweite Passwort
    # gaelte nie, und niemand wuesste warum.
    s, ordner = speicher
    with pytest.raises(RuntimeError, match="zweimal"):
        s.speichern(ordner, [ZWEI[0], dict(ZWEI[0])])


def test_die_anmeldung_prueft_gegen_die_ablage(speicher):
    from web.auth import lade_nutzer, pruefe_passwort

    s, ordner = speicher
    s.speichern(ordner, [{"name": "Lena", "passwort_hash": PWD.hash("geheim1234")}])

    nutzer = lade_nutzer(ordner)
    assert pruefe_passwort(nutzer, "Lena", "geheim1234")
    assert not pruefe_passwort(nutzer, "Lena", "falsch")


# ------------------------------------------------------- Postgres only

def _nur_postgres(speicher):
    if speicher[0].ABLAGE != "postgres":
        pytest.skip("prueft Postgres")


def test_postgres_liest_keine_users_yaml_mehr(speicher):
    # Eine liegengebliebene Datei darf nicht still mitreden: sonst gaelte
    # ein altes Passwort weiter, das laengst ersetzt ist.
    _nur_postgres(speicher)
    s, ordner = speicher
    (ordner / "users.yaml").write_text(
        "- name: Alt\n  passwort_hash: x\n", encoding="utf-8")
    assert s.laden(ordner) == []


def test_ohne_postgres_kommt_ein_fehler_und_keine_leere_liste(
        speicher, monkeypatch):
    _nur_postgres(speicher)
    s, ordner = speicher
    monkeypatch.setattr(s, "URL", "postgresql://niemand:x@127.0.0.1:1/nichts")
    with pytest.raises(s.NichtErreichbar):
        s.laden(ordner)


def test_login_ohne_postgres_sagt_das_und_nicht_falsches_passwort(
        speicher, monkeypatch):
    _nur_postgres(speicher)
    from web.app import create_app

    s, ordner = speicher
    monkeypatch.setenv("WEB_SECRET", "test-geheimnis-nur-fuer-tests")
    monkeypatch.setenv("WEB_COOKIE_SECURE", "0")
    monkeypatch.setattr(s, "URL", "postgresql://niemand:x@127.0.0.1:1/nichts")

    antwort = TestClient(create_app(ordner)).post(
        "/login", data={"name": "Lena", "passwort": "richtig"},
        follow_redirects=False)

    assert antwort.status_code == 503
    assert "Datenbank" in antwort.text
    assert "stimmt nicht" not in antwort.text
