"""Pool-Klassifikation: Bietet die Firma selbst Automatisierung an?

Phase 2 (Oliver, 20.08.2026): jede Firma im Bestand bekommt EINMAL das
Automatisierungs-Urteil (webseite + KI, Kriterien in
pipeline.branchen_filter.WETTBEWERBER_SYSTEM):

    yes        bietet selbst Prozess-/KI-Automatisierung als Leistung
    no         normaler IT-Dienstleister
    uncertain  Webseite nicht lesbar oder Befund mehrdeutig - NIE geraten

Das Ergebnis liegt als eigene Datei neben den Sammlungen
(daten/automation-klassifikation.json, je Firma unter ihrer Kennung).
Die Quell-Sammlungen werden NICHT angefasst; die Master-Datenbank und
die Wettbewerber-Pruefung im Kampagnen-Lauf lesen die Datei und sparen
sich damit jeden zweiten KI-Aufruf.

Wiederaufnehmbar: alle 50 Firmen wird gespeichert; ein Abbruch kostet
hoechstens die letzten 50 Urteile. Bereits beurteilte Firmen werden
uebersprungen (mit --neu-pruefen faellt diese Schonung weg).
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from pipeline.ki_fehler import ist_infrastruktur_fehler

DATEI = "daten/automation-klassifikation.json"


def _kennung(firma: dict) -> str:
    return (firma.get("domain") or firma.get("name") or "").lower()


def laden(daten_dir=".") -> dict:
    pfad = Path(daten_dir) / DATEI
    if not pfad.exists():
        return {}
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _speichern(daten_dir, stand: dict) -> None:
    pfad = Path(daten_dir) / DATEI
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(stand, ensure_ascii=False, indent=1),
                    encoding="utf-8")


def _bestand(daten_dir) -> list:
    firmen, gesehen = [], set()
    wurzel = Path(daten_dir) / "laeufe" / "leadquellen"
    for pfad in sorted(wurzel.glob("*/firmen.json")) if wurzel.exists() else []:
        try:
            liste = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for firma in liste if isinstance(liste, list) else []:
            kennung = _kennung(firma)
            if kennung and kennung not in gesehen:
                gesehen.add(kennung)
                firmen.append(firma)
    return firmen


def _eintrag(urteil: dict, name: str) -> dict:
    return {
        "name": name,
        "offers_automation_services":
            "uncertain" if urteil.get("unsicher")
            else ("yes" if urteil.get("wettbewerber") else "no"),
        "automation_check_reason": urteil.get("belege", ""),
        "automation_check_source": urteil.get("quelle", "webseite+ki"),
        "automation_checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def unsicheres_urteil(grund: str, quelle: str = "nicht-pruefbar") -> dict:
    """Das Urteil, das NICHT durchlaesst - fuer jeden Fall, in dem wir
    nicht eindeutig 'keine Automatisierung' sagen koennen."""
    return {"wettbewerber": False, "unsicher": True,
            "belege": grund, "quelle": quelle}


def urteile_je_firma(firmen: list, ki, *, vorwissen=None, text_lesen=None,
                     gleichzeitig: int = 8, log=print) -> dict:
    """Ein Automatisierungs-Urteil fuer JEDE Firma - niemals ein Loch.

    Rueckgabe: {index: {"wettbewerber": bool, "unsicher": bool,
                        "belege": str, "quelle": str}} fuer alle
    uebergebenen Firmen.

    Pflichtpruefung seit 21.08.2026 (Dafinas Auftrag). Vorher gab es
    Wege, auf denen diese Pruefung lautlos ausfiel und dann JEDE Firma
    durchkam - fehlender KI-Baustein, abgeschalteter Schalter, ein
    Ausfuehrungsweg der sie gar nicht kannte. Deshalb gilt jetzt in
    JEDEM dieser Faelle: unsicher, und damit keine Kampagne.

    Reihenfolge je Firma, vom Billigsten zum Teuersten:
      1. Pool-Klassifikation (`vorwissen`) - kostet nichts;
      2. Webseiten-Text + KI;
      3. geht beides nicht -> unsicher.
    """
    from pipeline.branchen_filter import ist_wettbewerber

    if not firmen:
        return {}
    # Bewusst "is None" statt "or {}": ein Pool-Stand darf auch ein
    # leeres, aber antwortendes Objekt sein.
    vorwissen = {} if vorwissen is None else vorwissen
    if text_lesen is None:
        from pipeline.website import fetch_text as text_lesen

    # Schritt 1: der Pool-Stand. Kostet nichts und braucht keine KI -
    # deshalb ZUERST. Wer hier schon ein Urteil hat, ist fertig.
    urteile: dict = {}
    offen = []
    for nummer, firma in enumerate(firmen):
        bekannt = vorwissen.get(_kennung(firma)) or {}
        offers = bekannt.get("offers_automation_services")
        if offers in ("yes", "no", "uncertain"):
            urteile[nummer] = {
                "wettbewerber": offers == "yes",
                "unsicher": offers == "uncertain",
                "belege": bekannt.get("automation_check_reason", ""),
                "quelle": "pool-klassifikation"}
        else:
            offen.append((nummer, firma))

    if not offen:
        return urteile

    # Schritt 2: fuer den Rest braucht es Webseiten-Text UND eine KI.
    # Fehlt eines davon, wird NICHT geraten - frueher gab es hier ein
    # leeres Urteil und damit freie Fahrt fuer jede Firma.
    if ki is None:
        log(f"Automatisierungs-Prüfung: für {len(offen)} noch nicht "
            f"beurteilte Firmen fehlt der KI-Baustein. Es wird NICHT "
            f"geraten - sie gelten als unsicher und bekommen weder "
            f"Anreicherung noch Kampagne.")
        for nummer, _ in offen:
            urteile[nummer] = unsicheres_urteil(
                "kein KI-Baustein in dieser Kaskade", "keine-ki")
        return urteile

    def eine(nummer_firma):
        nummer, firma = nummer_firma
        text = ""
        if firma.get("website"):
            try:
                text = text_lesen(firma["website"]) or ""
            except Exception:      # noqa: BLE001
                text = ""
        if not text.strip():
            # Aus dem Namen zu urteilen waere geraten (Eichung
            # 20.08.2026) - also unsicher, gespeichert, keine Kampagne.
            return nummer, unsicheres_urteil(
                "keine Webseite hinterlegt" if not firma.get("website")
                else "Webseite nicht lesbar", "keine-webseite")
        try:
            return nummer, ist_wettbewerber(firma, text, ki)
        except Exception as fehler:      # noqa: BLE001 - eine kaputte
            # Antwort darf nicht als "unbedenklich" durchgehen
            # Leeres Guthaben oder ein falscher Schluessel trifft jede
            # weitere Anfrage - dann ist jedes "unsicher" eine Luege ueber
            # den Bestand, nicht ueber eine Firma (21./22.10.2026).
            infra, grund = ist_infrastruktur_fehler(fehler)
            if infra:
                raise RuntimeError(
                    f"KI nicht nutzbar: {grund}. Lauf angehalten, damit "
                    f"keine ungepruefte Firma ein Urteil bekommt. "
                    f"Fehler war: {fehler}") from fehler
            return nummer, unsicheres_urteil(f"Fehler: {fehler}", "fehler")

    with ThreadPoolExecutor(
            max_workers=min(max(1, gleichzeitig), len(offen))) as pool:
        for nummer, urteil in pool.map(eine, offen):
            urteile[nummer] = urteil
    return urteile


def klassifizieren(daten_dir=".", ki=None, fetch=None, limit=None,
                   arbeiter=8, neu_pruefen=False, log=print) -> dict:
    """Den ganzen Bestand (oder `limit` Firmen) klassifizieren.

    ki und fetch sind injizierbar (Tests); Standard: der echte
    KI-Baustein und pipeline.website.fetch_text.
    """
    from pipeline.branchen_filter import ist_wettbewerber

    if fetch is None:
        from pipeline.website import fetch_text as fetch
    stand = {} if neu_pruefen else laden(daten_dir)
    offen = [f for f in _bestand(daten_dir)
             if neu_pruefen or _kennung(f) not in stand]
    if limit:
        offen = offen[:limit]
    log(f"Automatisierungs-Klassifikation: {len(offen)} Firmen offen, "
        f"{len(stand)} schon beurteilt.")
    if not offen:
        return stand

    lokal = threading.local()

    def _ki():
        if ki is not None:
            return ki
        eigene = getattr(lokal, "ki", None)
        if eigene is None:
            from pipeline.ki import KI
            eigene = lokal.ki = KI()
        return eigene

    def eine(firma):
        text = ""
        if firma.get("website"):
            try:
                text = fetch(firma["website"], max_zeichen=8000) or ""
            except Exception:      # noqa: BLE001
                text = ""
        if not text.strip():
            # Kein lesbarer Text -> kein Namens-Urteil (Benchmark
            # 20.08.2026): unsicher, gespeichert, keine Kampagne.
            grund = ("keine Webseite hinterlegt" if not firma.get("website")
                     else "Webseite nicht lesbar")
            return _kennung(firma), _eintrag(
                {"unsicher": True, "belege": grund,
                 "quelle": "keine-webseite"}, firma.get("name", ""))
        try:
            urteil = ist_wettbewerber(firma, text, _ki())
        except Exception as fehler:      # noqa: BLE001 - eine kaputte
            # KI-Antwort darf den Pool-Lauf nicht stoppen. Ein leeres
            # Guthaben schon: sonst bekommt der ganze Bestand "unsicher"
            # und niemand merkt, dass nie geurteilt wurde.
            infra, grund = ist_infrastruktur_fehler(fehler)
            if infra:
                raise RuntimeError(
                    f"KI nicht nutzbar: {grund}. Lauf angehalten. "
                    f"Fehler war: {fehler}") from fehler
            urteil = {"unsicher": True, "belege": f"Fehler: {fehler}"}
        return _kennung(firma), _eintrag(urteil, firma.get("name", ""))

    fertig = 0
    with ThreadPoolExecutor(max_workers=max(1, arbeiter)) as pool:
        for kennung, eintrag in pool.map(eine, offen):
            stand[kennung] = eintrag
            fertig += 1
            if fertig % 50 == 0 or fertig == len(offen):
                _speichern(daten_dir, stand)
                log(f"  beurteilt: {fertig}/{len(offen)}")
    zahlen = {"yes": 0, "no": 0, "uncertain": 0}
    for eintrag in stand.values():
        zahlen[eintrag["offers_automation_services"]] = \
            zahlen.get(eintrag["offers_automation_services"], 0) + 1
    log(f"Stand gesamt: {zahlen['yes']} Anbieter, {zahlen['no']} sauber, "
        f"{zahlen['uncertain']} unsicher -> {Path(daten_dir) / DATEI}")
    return stand
