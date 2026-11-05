"""Wo die Daten und die Schluessel liegen - hier und auf dem Server.

Gefunden am 05.11.2026, beim Vorbereiten des Server-Umzugs: die vier
Umzugs-Werkzeuge suchen `daten/` und `.env` INNERHALB des Code-Ordners.
Hier stimmt das, auf dem Server nicht:

    /opt/coldmailing/app/      der Code (rsync aus dem Projektordner)
    /opt/coldmailing/daten/    kunden/, laeufe/, sperrliste, users.yaml
    /opt/coldmailing/.env      die Schluessel

Alle vier haetten dort nach /opt/coldmailing/app/daten/master.db und
/opt/coldmailing/app/.env gegriffen - beides gibt es nicht. Sie waeren
LAUT gescheitert ("nuk ekziston"), also kein stiller Fehler, aber
unbenutzbar. Gefunden durch Nachdenken ueber den Server, nicht durch
einen Lauf - der Lauf haette es auf dem Server gezeigt, mitten im Umzug.

Die Reihenfolge der Suche ist absichtlich explizit und wird gemeldet:
bei einem Umzug muss man sehen koennen, WELCHE Datei benutzt wurde.
Eine falsche .env hiesse: Schluessel von woanders.
"""
from __future__ import annotations

import pytest


def test_ohne_umgebung_gilt_der_projektordner(monkeypatch, tmp_path):
    from pipeline import orte

    monkeypatch.delenv("DATEN_DIR", raising=False)
    monkeypatch.setattr(orte, "PROJEKT", tmp_path)
    assert orte.daten_dir() == tmp_path


def test_daten_dir_aus_der_umgebung_gewinnt(monkeypatch, tmp_path):
    """Die Variable, die der Server schon benutzt (siehe DEPLOY.md)."""
    from pipeline import orte

    ziel = tmp_path / "daten-woanders"
    ziel.mkdir()
    monkeypatch.setenv("DATEN_DIR", str(ziel))
    assert orte.daten_dir() == ziel


def test_ein_daten_dir_das_es_nicht_gibt_wird_gemeldet(monkeypatch, tmp_path):
    """Nicht stillschweigend auf den Projektordner zurueckfallen.

    Ein Tippfehler in DATEN_DIR wuerde sonst heissen: das Werkzeug
    arbeitet auf dem falschen Ordner und meldet Erfolg.
    """
    from pipeline import orte

    monkeypatch.setenv("DATEN_DIR", str(tmp_path / "gibts-nicht"))
    with pytest.raises(FileNotFoundError):
        orte.daten_dir()


def test_die_env_datei_wird_neben_den_daten_gefunden(monkeypatch, tmp_path):
    """Der Server-Fall: /opt/coldmailing/.env liegt NEBEN daten/,
    nicht darin und nicht im Code-Ordner."""
    from pipeline import orte

    oben = tmp_path / "coldmailing"
    daten = oben / "daten"
    daten.mkdir(parents=True)
    (oben / ".env").write_text("A=1\n", encoding="utf-8")
    monkeypatch.setenv("DATEN_DIR", str(daten))
    monkeypatch.delenv("ENV_DATEI", raising=False)
    assert orte.env_datei() == oben / ".env"


def test_eine_env_im_datenordner_gewinnt_vor_der_darueber(monkeypatch,
                                                          tmp_path):
    from pipeline import orte

    oben = tmp_path / "coldmailing"
    daten = oben / "daten"
    daten.mkdir(parents=True)
    (oben / ".env").write_text("A=oben\n", encoding="utf-8")
    (daten / ".env").write_text("A=innen\n", encoding="utf-8")
    monkeypatch.setenv("DATEN_DIR", str(daten))
    monkeypatch.delenv("ENV_DATEI", raising=False)
    assert orte.env_datei() == daten / ".env"


def test_env_datei_aus_der_umgebung_gewinnt_vor_allem(monkeypatch, tmp_path):
    from pipeline import orte

    eigen = tmp_path / "eigene.env"
    eigen.write_text("A=1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("A=2\n", encoding="utf-8")
    monkeypatch.setenv("ENV_DATEI", str(eigen))
    monkeypatch.setattr(orte, "PROJEKT", tmp_path)
    monkeypatch.delenv("DATEN_DIR", raising=False)
    assert orte.env_datei() == eigen


def test_eine_fehlende_env_wird_gemeldet_und_nicht_erfunden(monkeypatch,
                                                            tmp_path):
    """Ohne .env gibt es keine Schluessel. Ein leeres Weiter waere der
    Lauf, der ohne Zugangsdaten anfaengt und erst spaeter scheitert -
    und dann weiter weg von der Ursache."""
    from pipeline import orte

    monkeypatch.delenv("ENV_DATEI", raising=False)
    monkeypatch.delenv("DATEN_DIR", raising=False)
    monkeypatch.setattr(orte, "PROJEKT", tmp_path)
    with pytest.raises(FileNotFoundError):
        orte.env_datei()


def test_woher_sagt_welche_dateien_benutzt_werden(monkeypatch, tmp_path):
    """Beim Umzug muss man sehen koennen, WELCHE .env gegriffen hat -
    eine falsche hiesse: Schluessel von woanders."""
    from pipeline import orte

    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    monkeypatch.delenv("DATEN_DIR", raising=False)
    monkeypatch.delenv("ENV_DATEI", raising=False)
    monkeypatch.setattr(orte, "PROJEKT", tmp_path)
    text = orte.woher()
    assert str(tmp_path) in text
    assert ".env" in text
