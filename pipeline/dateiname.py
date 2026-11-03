"""Aus einem Namen einen Dateinamen-Teil machen, der kein Pfad wird.

Dafinas Zone 665 heisst "Neunkirchen/Saar" - so schreibt die Stadt sich
selbst. Am 16.10.2026 baute der Excel-Export daraus
"zona665-neunkirchen/saar-hapi1-....xlsx", der Schraegstrich wurde zum
Ordnertrenner, und das Werkzeug fiel mit FileNotFoundError um. Dreimal
hintereinander, denn an jedem Versuch aenderte sich nichts.

Ersetzt wird nur, was einen Pfad bilden oder eine Datei unbrauchbar
machen kann. Umlaute und Klammern bleiben: die Dateinamen dieses
Projekts tragen sie seit August, und sie zu entfernen wuerde alte Namen
brechen, ohne irgendetwas sicherer zu machen.
"""
from __future__ import annotations

import re

# Ordnertrenner und die Zeichen, die Windows und macOS in Dateinamen
# nicht mitmachen.
_GEFAEHRLICH = re.compile(r'[/\\:*?"<>|\x00-\x1f]+')


def sicherer_teil(name: str, ersatz: str = "-") -> str:
    """Der Name als ein einziger Dateinamen-Teil, nie als Pfad."""
    teil = _GEFAEHRLICH.sub(ersatz, str(name or "")).strip()
    # Fuehrende Punkte machen auf Unix versteckte Dateien und ".." einen
    # Schritt nach oben. Abwechselnd abschneiden, bis sich nichts mehr
    # aendert: "../../x" wird sonst zu "..-..-x" und nach einem einzigen
    # Durchgang bleibt wieder ein ".." vorne stehen.
    vorher = None
    while teil != vorher:
        vorher = teil
        teil = teil.lstrip(". ").strip(ersatz + " ")
    return teil or "pa-emer"
