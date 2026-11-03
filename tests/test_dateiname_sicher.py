"""Ein Ortsname darf keinen Dateinamen zerreissen (16.10.2026).

Die Zone 665 heisst "Neunkirchen/Saar" - mit Schraegstrich, so schreibt
die Stadt sich selbst. Der Excel-Export baut den Dateinamen aus diesem
Namen, und der Schraegstrich wurde zum Ordnertrenner: das Werkzeug
versuchte nach "zona665-neunkirchen/saar-hapi1-....xlsx" zu schreiben
und fiel mit FileNotFoundError um. Drei Versuche, drei Mal dasselbe.

Der bezahlte Maps-Lauf blieb dabei heil - nur der Export fiel aus. Aber
die Zone war damit nicht fertig, und ohne diese Regel bleibt jeder
kuenftige Ortsname mit "/" dieselbe Falle.
"""
import pytest

from pipeline.dateiname import sicherer_teil


@pytest.mark.parametrize("roh, erwartet", [
    ("Neunkirchen/Saar", "Neunkirchen-Saar"),
    ("zona665-neunkirchen/saar", "zona665-neunkirchen-saar"),
    ("Stolberg (Rheinland)", "Stolberg (Rheinland)"),
    ("Schwäbisch Gmünd", "Schwäbisch Gmünd"),
    ("a\\b", "a-b"),
    ("a:b", "a-b"),
])
def test_gefaehrliche_zeichen_werden_ersetzt(roh, erwartet):
    assert sicherer_teil(roh) == erwartet


def test_kein_pfad_kann_entstehen():
    """Weder Ordnertrenner noch ".." duerfen uebrig bleiben."""
    for roh in ("../../etc/passwd", "a/b/c", "..", "/"):
        teil = sicherer_teil(roh)
        assert "/" not in teil and "\\" not in teil, teil
        assert teil != ".." and not teil.startswith(".."), teil


def test_leerer_name_gibt_etwas_brauchbares():
    """Ein leerer Dateiname waere genauso kaputt wie ein Pfad."""
    assert sicherer_teil("")
    assert sicherer_teil("///")
