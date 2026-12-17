"""Welche Sammel-Ordner einer Zone gehoeren zu welcher Zielgruppe?

Die Ordner einer Zone liegen alle nebeneinander in laeufe/leadquellen:

    zona8-muenchen-2026-10-08        IT (nach der Stadt benannt)
    zona8-overpass-2026-10-08        IT
    zona8-prozess-2026-10-15         Prozessberater
    zona8-ub-overpass-2026-10-21     Unternehmensberater

Die IT-Ordner tragen keinen eigenen Namensteil - sie heissen nach der
Stadt. Ein Muster "nimm alles von Zone 8" nimmt deshalb auch die beiden
anderen Zielgruppen mit: am 21.10.2026 standen so 1.581 Firmen aus drei
Profilen in einer einzigen Zonen-Excel. Wer sie oeffnet, sieht IT-Firmen
in der Beraterliste und umgekehrt.

Die Regel ist darum negativ formuliert: zur IT gehoert, was zur Zone
gehoert und NICHT mit dem Namensteil einer anderen Zielgruppe beginnt.

Der Bindestrich am Ende ist kein Schmuck. Ohne ihn zoege Zone "45" den
Ordner "zona452-ub-..." mit herein, denn "zona452" faengt mit "zona45"
an - genau die Verwechslung, die im Oktober schon drei Tore kaputt
gemacht hat.
"""
from __future__ import annotations

import re
from pathlib import Path

from pipeline.zielgruppen import STANDARD, ZIELGRUPPEN, zielgruppe

# "zona8-..." is one zone; "zonat40-45-..." a run for the zones 40 to 45.
_ZONEN_ORDNER = re.compile(r"^(?:zona\d+|zonat\d+-\d+)(-.*)$")


def profile_of_folder(ordner_name: str) -> str:
    """The profile whose judgements a collection folder holds (16.12.2026).

    The same rule as gehoert_zu(), for one folder without its zone: a
    folder belongs to another profile when its name goes on with that
    profile's part right after the zone ("zona8-ub-...",
    "zonat40-45-prozess-..."). Everything else is IT's - the IT folders
    are named after the city, and before the other profiles came every
    folder was IT's.
    """
    gefunden = _ZONEN_ORDNER.match(ordner_name)
    if gefunden:
        rest = gefunden.group(1)
        for schluessel, zg in ZIELGRUPPEN.items():
            if zg.ordner_teil and rest.startswith(zg.ordner_teil + "-"):
                return schluessel
    return STANDARD


def gehoert_zu(ordner_name: str, zone: str, schluessel: str = "it") -> bool:
    """Gehoert dieser Ordner zu dieser Zone UND dieser Zielgruppe?"""
    for k, zg in ZIELGRUPPEN.items():
        if k == schluessel or not zg.ordner_teil:
            continue
        if ordner_name.startswith(f"zona{zone}{zg.ordner_teil}-"):
            return False
    return ordner_name.startswith(
        f"zona{zone}{zielgruppe(schluessel).ordner_teil}-")


def quell_ordner(ordner_namen, zone: str, schluessel: str = "it") -> list:
    """Die Ordner dieser Zone und Zielgruppe, sortiert."""
    return sorted(o for o in ordner_namen if gehoert_zu(o, zone, schluessel))


# "-2026-10-21" am Ende eines Ordnernamens, und ein Rest, der NUR ein
# Datum ist. Beides getrennt, weil "zona45-ub-*" sonst auch
# "zona45-ub-overpass-2026-10-21" einsammelt - der Overpass-Ordner
# wuerde als Maps-Ordner gelesen.
_DATUM_AM_ENDE = re.compile(r"-\d{4}-\d{2}-\d{2}$")
_NUR_EIN_DATUM = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def dated_runs(leadquellen_dir, zone: str, schluessel: str, art: str) -> list:
    """The runs of one kind ("overture", "overpass" ...) of this zone and
    profile that hold a firmen.json, oldest first (10.12.2026).

    The name is built by the profile (Zielgruppe.lauf_ordner), so the
    consultants' "zona30-ub-overture-..." is never taken for IT, and the
    dash after the number keeps "zona30-..." out of zone 3. A run folder
    ends in its date - the same rule as aufloesen() below: a copy made by
    hand ("...-overture-test") is no run."""
    stamm = zielgruppe(schluessel).lauf_ordner(zone, art, "")
    return sorted(
        o.name for o in Path(leadquellen_dir).glob(f"{stamm}*")
        if _NUR_EIN_DATUM.match(o.name[len(stamm):])
        and (o / "firmen.json").is_file())


def aufloesen(ordner_namen, leadquellen_dir) -> list:
    """Jeden Namen auf den Ordner bringen, der wirklich da ist.

    Die Werkzeuge tragen ihre Quellen mit vollem Datum ein. Laeuft eine
    Sammlung ueber Mitternacht oder wird eine Zone an einem anderen Tag
    nachgeholt, heisst der Ordner anders - und die Liste entsteht ohne
    ihn. Am 09.10.2026 verlor Zone 72 so 16 Firmen und Zone 86 ganze 46,
    und beide Listen sahen fertig aus.

    Gefunden wird nur, was denselben Stamm und ein Datum traegt. Findet
    sich nichts, bleibt der eingetragene Name stehen: dann soll
    fehlende_quellen() laut werden, nicht diese Funktion still raten.
    """
    basis = Path(leadquellen_dir)
    aufgeloest = []
    for name in ordner_namen:
        if (basis / name / "firmen.json").exists():
            aufgeloest.append(name)
            continue
        if not _DATUM_AM_ENDE.search(name):
            aufgeloest.append(name)
            continue
        stamm = _DATUM_AM_ENDE.sub("", name)
        kandidaten = sorted(
            o.name for o in basis.glob(f"{stamm}-*")
            if _NUR_EIN_DATUM.match(o.name[len(stamm) + 1:])
            and (o / "firmen.json").exists())
        aufgeloest.append(kandidaten[-1] if kandidaten else name)
    return aufgeloest
