"""Wo die Daten und die Schluessel liegen - hier und auf dem Server.

Gefunden am 05.11.2026, beim Vorbereiten des Server-Umzugs: die vier
Umzugs-Werkzeuge (pg-sync, crm-ne-postgres, identiteti-ne-postgres,
sperrliste-ne-postgres) suchten `daten/` und `.env` INNERHALB des
Code-Ordners. Hier stimmt das, auf dem Server nicht:

    /opt/coldmailing/app/      der Code (rsync aus dem Projektordner)
    /opt/coldmailing/daten/    kunden/, laeufe/, sperrliste, users.yaml
    /opt/coldmailing/.env      die Schluessel

Alle vier haetten dort nach /opt/coldmailing/app/daten/master.db
gegriffen - das gibt es nicht. Sie waeren LAUT gescheitert, also kein
stiller Fehler, aber unbenutzbar. Und zwar mitten im Umzug.

DATEN_DIR ist die Variable, die der Server schon benutzt (siehe
deploy/DEPLOY.md, web/main.py) - also dieselbe hier, keine zweite.

Zwei Regeln, beide mit Absicht:

  * Ein DATEN_DIR, das es nicht gibt, ist ein FEHLER und kein Grund,
    auf den Projektordner zurueckzufallen. Ein Tippfehler wuerde sonst
    heissen: das Werkzeug arbeitet auf dem falschen Ordner und meldet
    Erfolg.
  * `woher()` sagt, welche Dateien gegriffen haben. Bei einem Umzug muss
    man das sehen koennen - eine falsche .env hiesse: Schluessel von
    woanders.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent


def daten_dir() -> Path:
    """Der Ordner mit kunden/, laeufe/, sperrliste, users.yaml, daten/."""
    roh = os.environ.get("DATEN_DIR")
    if not roh:
        return PROJEKT
    pfad = Path(roh).expanduser()
    if not pfad.is_dir():
        raise FileNotFoundError(
            f"DATEN_DIR zeigt auf {pfad}, aber den Ordner gibt es nicht. "
            f"Nicht stillschweigend auf {PROJEKT} zurueckgefallen: dann "
            f"wuerde auf dem falschen Ordner gearbeitet und Erfolg "
            f"gemeldet.")
    return pfad


def _kandidaten() -> list[Path]:
    aus_umgebung = os.environ.get("ENV_DATEI")
    if aus_umgebung:
        return [Path(aus_umgebung).expanduser()]
    daten = daten_dir()
    # Reihenfolge: im Datenordner, darueber (der Server-Fall), im Code.
    return [daten / ".env", daten.parent / ".env", PROJEKT / ".env"]


def env_datei() -> Path:
    """Die .env mit den Schluesseln.

    Ohne sie gibt es keine Zugangsdaten. Ein leeres Weiter waere der
    Lauf, der ohne Schluessel anfaengt und erst spaeter scheitert - dann
    weiter weg von der Ursache.
    """
    kandidaten = _kandidaten()
    for pfad in kandidaten:
        if pfad.is_file():
            return pfad
    raise FileNotFoundError(
        "Keine .env gefunden. Gesucht wurde in dieser Reihenfolge:\n  "
        + "\n  ".join(str(p) for p in kandidaten)
        + "\nAuf dem Server liegt sie neben daten/ (/opt/coldmailing/.env); "
          "mit ENV_DATEI laesst sie sich auch direkt angeben.")


def woher() -> str:
    """Eine Zeile fuer die Ausgabe eines Werkzeugs: welche Orte gelten."""
    daten = daten_dir()
    try:
        env = str(env_datei())
    except FileNotFoundError:
        env = "(pa .env)"
    return f"Daten: {daten}   .env: {env}"
