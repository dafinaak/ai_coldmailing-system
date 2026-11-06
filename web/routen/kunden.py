"""Route fuer den Kunden-Bereich: Liste, Anlegen/Bearbeiten-Formular,
Speichern und die Angebots-Ableitung von der Firmen-Webseite.

Speichern validiert NICHT mit eigener Logik, sondern schreibt die
eingetippten Daten in eine temporaere YAML-Datei und laedt sie mit
pipeline.config.load_kunde - dieselbe Funktion, die auch die Pipeline
beim Start eines Auftrags nutzt. So gibt es nur eine Wahrheit dafuer,
was ein gueltiger Kunde ist; die Web-Seite uebersetzt nur die
ValueError-Meldungen in einen sichtbaren Formular-Fehler.

Der Dateiname eines Kunden (Slug aus dem Namen, siehe pipeline.run_store)
steht mit dem Anlegen fest und aendert sich bei spaeteren Namensaenderungen
NICHT mehr - sonst wuerden Links/Auftraege auf den alten Dateinamen ins
Leere laufen."""
from __future__ import annotations

from pathlib import Path

import anthropic
import requests
import yaml
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from pipeline import kunden_speicher
from pipeline.config import load_kunde
from pipeline.offer import draft_offer
from pipeline.run_store import _slug
from pipeline.website import fetch_text
from web import auth
from web.nav import nav_kontext

router = APIRouter()

KUNDEN_ORDNER = "kunden"

FORMULAR_FELDER = [
    "name", "webseite",
    "zielgruppe_titel", "zielgruppe_region", "zielgruppe_firmengroesse",
    "angebot", "tonalitaet", "absender",
    "follow_up_tag_1", "follow_up_tag_2",
    "test_empfaenger", "sperrliste",
]

LEERE_WERTE = {feld: "" for feld in FORMULAR_FELDER}

# Alle Schluessel, die das Formular kennt und selbst steuert (Namen wie in
# pipeline.config.Kunde). Beim Bearbeiten duerfen NUR Schluessel ausserhalb
# dieser Menge aus der bestehenden YAML uebernommen werden - sonst wuerde
# ein im Formular geleertes Pflichtfeld stillschweigend den alten Wert
# behalten, statt die load_kunde-Pruefung ("Pflichtfelder fehlen") auszuloesen.
BEKANNTE_FELDER = {
    "name", "zielgruppe", "angebot", "tonalitaet", "absender",
    "follow_up_tage", "test_empfaenger", "sperrliste", "webseite",
}

VORSCHLAG_HINWEIS = "Vorschlag von der Webseite übernommen — nur leere Felder wurden ausgefüllt."

WEBSEITE_FEHLT_FEHLER = (
    "Trag zuerst die Webseite der Firma ein — daraus wird das Angebot abgeleitet."
)

KUNDE_DATEI_KAPUTT_FEHLER = (
    "Diese Angebots-Datei ist gerade nicht lesbar oder beschädigt. Bitte die Datei von Hand "
    "prüfen oder das Angebot neu anlegen."
)

ABLEITEN_FEHLER = (
    "Der Vorschlag von der Webseite hat gerade nicht geklappt. Es ist nichts "
    "gespeichert oder verändert worden — deine bisherigen Eingaben stehen unten "
    "weiterhin so, wie du sie eingetragen hast. Du kannst es gleich noch einmal "
    "versuchen oder Angebot und Tonalität von Hand eintragen."
)


# Hilfsfunktionen ---------------------------------------------------------

def _kunden_dir(daten_dir) -> Path:
    ordner = Path(daten_dir) / KUNDEN_ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


def _bestehende_daten(kunden_dir: Path, dateiname: str) -> dict:
    """Liest die aktuell gespeicherten Felder eines Kunden roh ein (ohne
    load_kunde-Validierung). Wird beim Bearbeiten als Grundlage genommen,
    damit Felder, die das Formular nicht kennt (z.B. spaeter von Hand
    ergaenzte Notizen), beim Speichern nicht verloren gehen.

    Seit dem 05.11.2026 ueber pipeline/kunden_speicher (im Betrieb
    Postgres). kunden_dir ist <daten_dir>/kunden."""
    try:
        return kunden_speicher.roh_laden(kunden_dir.parent, dateiname) or {}
    except (ValueError, yaml.YAMLError):
        return {}


def _gibt_es(kunden_dir: Path, dateiname: str) -> bool:
    return kunden_speicher.existiert(kunden_dir.parent, dateiname)


def _zielgruppe_text(zielgruppe: dict) -> str:
    teile = []
    titel = ", ".join(zielgruppe.get("titel") or [])
    region = ", ".join(zielgruppe.get("region") or [])
    groesse = ", ".join(zielgruppe.get("firmengroesse") or [])
    if titel:
        teile.append(titel)
    if region:
        teile.append(region)
    if groesse:
        teile.append(f"{groesse} Mitarbeiter")
    return " · ".join(teile) if teile else "Keine Zielgruppe hinterlegt"


def _liste_eintrag(pfad: Path) -> dict | None:
    try:
        kunde = load_kunde(pfad)
    except (ValueError, yaml.YAMLError):
        # Eine kaputte Kunden-Datei soll nicht die ganze Liste zum Absturz
        # bringen - sie fehlt dann einfach, bis sie im Formular repariert wird.
        return None
    return {
        "dateiname": pfad.stem,
        "name": kunde.name,
        "ziel_text": _zielgruppe_text(kunde.zielgruppe),
        "absender": kunde.absender,
        "sperr_text": ", ".join(kunde.sperrliste) if kunde.sperrliste else "keine",
    }


def _werte_aus_kunde(kunde) -> dict:
    tage = kunde.follow_up_tage or []
    return {
        "name": kunde.name,
        "webseite": kunde.webseite,
        "zielgruppe_titel": ", ".join(kunde.zielgruppe.get("titel") or []),
        "zielgruppe_region": ", ".join(kunde.zielgruppe.get("region") or []),
        "zielgruppe_firmengroesse": ", ".join(kunde.zielgruppe.get("firmengroesse") or []),
        "angebot": kunde.angebot,
        "tonalitaet": kunde.tonalitaet,
        "absender": kunde.absender,
        "follow_up_tag_1": str(tage[0]) if len(tage) > 0 else "",
        "follow_up_tag_2": str(tage[1]) if len(tage) > 1 else "",
        "test_empfaenger": "\n".join(kunde.test_empfaenger or []),
        "sperrliste": "\n".join(kunde.sperrliste or []),
    }


def _kommaliste(text: str) -> list:
    return [teil.strip() for teil in (text or "").split(",") if teil.strip()]


def _zeilenliste(text: str) -> list:
    return [zeile.strip() for zeile in (text or "").splitlines() if zeile.strip()]


def _zahl(text: str):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return text  # bleibt String - load_kunde meldet den Fehler dann klar


def _daten_fuer_load_kunde(werte: dict) -> dict:
    """Baut aus den Formular-Rohwerten ein Dict fuer load_kunde. Pflichtfelder,
    die leer geblieben sind, werden bewusst WEGGELASSEN (statt als leerer
    String uebergeben) - so greift dieselbe 'Pflichtfelder fehlen'-Meldung
    wie beim direkten Bearbeiten der YAML-Datei, ohne die Regel hier
    nochmal nachzubauen."""
    daten: dict = {}

    name = werte["name"].strip()
    if name:
        daten["name"] = name

    zielgruppe = {
        "titel": _kommaliste(werte["zielgruppe_titel"]),
        "region": _kommaliste(werte["zielgruppe_region"]),
        "firmengroesse": _kommaliste(werte["zielgruppe_firmengroesse"]),
    }
    if any(zielgruppe.values()):
        daten["zielgruppe"] = zielgruppe

    angebot = werte["angebot"].strip()
    if angebot:
        daten["angebot"] = angebot

    tonalitaet = werte["tonalitaet"].strip()
    if tonalitaet:
        daten["tonalitaet"] = tonalitaet

    absender = werte["absender"].strip()
    if absender:
        daten["absender"] = absender

    tage = [t for t in (_zahl(werte["follow_up_tag_1"]), _zahl(werte["follow_up_tag_2"]))
            if t is not None]
    if tage:
        daten["follow_up_tage"] = tage

    empfaenger = _zeilenliste(werte["test_empfaenger"])
    if empfaenger:
        daten["test_empfaenger"] = empfaenger

    daten["sperrliste"] = _zeilenliste(werte["sperrliste"])
    daten["webseite"] = werte["webseite"].strip()

    return daten


def _freier_dateiname(kunden_dir: Path, basis: str) -> str:
    basis = basis or "kunde"
    kandidat = basis
    zaehler = 2
    while _gibt_es(kunden_dir, kandidat):
        kandidat = f"{basis}-{zaehler}"
        zaehler += 1
    return kandidat


def _validieren_und_speichern(kunden_dir: Path, dateiname: str, daten: dict) -> None:
    """Erst mit den Regeln von load_kunde pruefen, dann speichern - wo,
    entscheidet pipeline/kunden_speicher (seit dem 05.11.2026 im Betrieb
    Postgres). Vorher lief die Pruefung ueber eine temporaere Datei; die
    Regeln sind dieselben (pipeline.config.kunde_aus_daten)."""
    from pipeline.config import kunde_aus_daten

    # Durch YAML und zurueck: dieselbe Form, die load_kunde aus einer
    # Datei bekommen haette (Zahlen, Listen, leere Werte).
    geprueft = yaml.safe_load(
        yaml.safe_dump(daten, allow_unicode=True, sort_keys=False)) or {}
    try:
        kunde_aus_daten(geprueft, "dem Angebot")
    except ValueError as fehler:
        # Dieselbe Meldung wie vorher, ohne den Teil "in <Quelle>".
        raise ValueError(_ohne_dateipfad(fehler, "dem Angebot")) from None
    kunden_speicher.speichern(kunden_dir.parent, dateiname, geprueft)


def _ohne_dateipfad(fehler: ValueError, pfad: Path) -> str:
    """load_kunde-Fehlertexte nennen den Pfad der geprueften Datei (z.B.
    'Pflichtfelder fehlen in /tmp/.../xy.yaml.tmp: angebot') - fuer die
    interne temporaere Datei beim Speichern ist das kein Detail, das der
    Nutzerin etwas sagt, und verraet nebenbei Server-Pfade. Die pipeline-
    Meldungen selbst bleiben unveraendert; hier wird nur fuer die Anzeige
    der Pfad-Teil herausgeschnitten."""
    return str(fehler).replace(f" in {pfad}", "").strip()


def _hole_ki(request: Request):
    ki = getattr(request.app.state, "ki", None)
    if ki is not None:
        return ki
    from pipeline.ki import KI  # spaeter Import: nur bei echtem Aufruf noetig

    return KI()


def _formular_antwort(
    request: Request, *, modus: str, dateiname: str | None, werte: dict,
    fehler: str | None = None, status_code: int = 200,
    vorschlag_hinweis: str | None = None,
    angebot_ist_vorschlag: bool = False, tonalitaet_ist_vorschlag: bool = False,
):
    return request.app.state.templates.TemplateResponse(
        request,
        "kunde_form.html",
        {
            "nutzer": auth.aktueller_nutzer(request),
            "nav": nav_kontext(request),
            "modus": modus,
            "dateiname": dateiname,
            "werte": werte,
            "fehler": fehler,
            "vorschlag_hinweis": vorschlag_hinweis,
            "angebot_ist_vorschlag": angebot_ist_vorschlag,
            "tonalitaet_ist_vorschlag": tonalitaet_ist_vorschlag,
        },
        status_code=status_code,
    )


def _ableiten_antwort(request: Request, *, modus: str, dateiname: str | None, werte: dict):
    if not werte["webseite"].strip():
        # Ohne Webseite gibt es nichts zu lesen - erst gar nicht bei der KI
        # nachfragen (unnoetiger Aufruf, unnoetige Wartezeit).
        return _formular_antwort(
            request, modus=modus, dateiname=dateiname, werte=werte,
            fehler=WEBSEITE_FEHLT_FEHLER,
        )

    angebot_leer = not werte["angebot"].strip()
    tonalitaet_leer = not werte["tonalitaet"].strip()

    try:
        ki = _hole_ki(request)
        text = fetch_text(werte["webseite"].strip())
        entwurf = draft_offer(text, ki)
    # E-Fix 5: vorher `except Exception` - das verschluckte auch echte
    # Programmierfehler und zeigte sie faelschlich als "hat gerade nicht
    # geklappt" an. Konkret erwartet: ValueError (draft_offer, "KI-Entwurf
    # unvollstaendig"), RuntimeError (KI.frage auf dem OpenRouter-Pfad bei
    # HTTP-Fehler, oder fehlender KI-Schluessel), requests.RequestException
    # (Netzwerk-/Timeout-Probleme auf dem OpenRouter-Pfad; fetch_text faengt
    # eigene Netzwerkfehler zwar schon selbst ab, aber defensiv hier
    # mitgefangen) sowie anthropic.AnthropicError (KI.frage auf dem
    # Anthropic-SDK-Pfad).
    except (ValueError, RuntimeError, requests.RequestException, anthropic.AnthropicError):
        return _formular_antwort(
            request, modus=modus, dateiname=dateiname, werte=werte, fehler=ABLEITEN_FEHLER,
        )

    neue_werte = dict(werte)
    angebot_wird_vorschlag = angebot_leer and bool(entwurf.get("angebot"))
    tonalitaet_wird_vorschlag = tonalitaet_leer and bool(entwurf.get("tonalitaet"))
    if angebot_wird_vorschlag:
        neue_werte["angebot"] = entwurf["angebot"]
    if tonalitaet_wird_vorschlag:
        neue_werte["tonalitaet"] = entwurf["tonalitaet"]

    hinweis = VORSCHLAG_HINWEIS if (angebot_wird_vorschlag or tonalitaet_wird_vorschlag) else None

    return _formular_antwort(
        request, modus=modus, dateiname=dateiname, werte=neue_werte,
        vorschlag_hinweis=hinweis,
        angebot_ist_vorschlag=angebot_wird_vorschlag,
        tonalitaet_ist_vorschlag=tonalitaet_wird_vorschlag,
    )


# Routen -------------------------------------------------------------------

@router.get("/kunden")
async def kunden_liste(request: Request):
    daten_dir = request.app.state.daten_dir
    dateien = [_kunden_dir(daten_dir) / f"{n}.yaml"
               for n in kunden_speicher.namen(daten_dir)]
    kunden = [e for e in (_liste_eintrag(p) for p in dateien) if e is not None]
    return request.app.state.templates.TemplateResponse(
        request,
        "kunden_liste.html",
        {
            "nutzer": auth.aktueller_nutzer(request),
            "nav": nav_kontext(request),
            "kunden": kunden,
        },
    )


@router.get("/kunden/neu")
async def kunde_neu_formular(request: Request):
    return _formular_antwort(request, modus="neu", dateiname=None, werte=dict(LEERE_WERTE))


@router.get("/kunden/{dateiname}/bearbeiten")
async def kunde_bearbeiten_formular(request: Request, dateiname: str):
    pfad = _kunden_dir(request.app.state.daten_dir) / f"{dateiname}.yaml"
    if not _gibt_es(pfad.parent, dateiname):
        raise HTTPException(status_code=404, detail="Angebot nicht gefunden.")
    # E-Fix 2a: eine kaputte/nicht mehr lesbare Kunden-Datei darf das
    # Bearbeiten-Formular nicht mit einem 500er abstuerzen lassen (gleiches
    # Prinzip wie web.routen.freigabe._lese_kontext) - stattdessen ein
    # sichtbarer deutscher Fehlerhinweis mit leeren Platzhalter-Feldern.
    try:
        kunde = load_kunde(pfad)
    except (ValueError, yaml.YAMLError):
        return _formular_antwort(
            request, modus="bearbeiten", dateiname=dateiname, werte=dict(LEERE_WERTE),
            fehler=KUNDE_DATEI_KAPUTT_FEHLER,
        )
    return _formular_antwort(
        request, modus="bearbeiten", dateiname=dateiname, werte=_werte_aus_kunde(kunde),
    )


@router.post("/kunden/neu")
async def kunde_neu_speichern(
    request: Request,
    name: str = Form(""), webseite: str = Form(""),
    zielgruppe_titel: str = Form(""), zielgruppe_region: str = Form(""),
    zielgruppe_firmengroesse: str = Form(""),
    angebot: str = Form(""), tonalitaet: str = Form(""), absender: str = Form(""),
    follow_up_tag_1: str = Form(""), follow_up_tag_2: str = Form(""),
    test_empfaenger: str = Form(""), sperrliste: str = Form(""),
):
    werte = dict(
        name=name, webseite=webseite,
        zielgruppe_titel=zielgruppe_titel, zielgruppe_region=zielgruppe_region,
        zielgruppe_firmengroesse=zielgruppe_firmengroesse,
        angebot=angebot, tonalitaet=tonalitaet, absender=absender,
        follow_up_tag_1=follow_up_tag_1, follow_up_tag_2=follow_up_tag_2,
        test_empfaenger=test_empfaenger, sperrliste=sperrliste,
    )
    daten = _daten_fuer_load_kunde(werte)
    kunden_dir = _kunden_dir(request.app.state.daten_dir)
    dateiname = _freier_dateiname(kunden_dir, _slug(werte["name"]))
    try:
        _validieren_und_speichern(kunden_dir, dateiname, daten)
    except ValueError as fehler:
        return _formular_antwort(
            request, modus="neu", dateiname=None, werte=werte,
            fehler=str(fehler), status_code=400,
        )
    return RedirectResponse("/kunden", status_code=303)


@router.post("/kunden/{dateiname}/bearbeiten")
async def kunde_bearbeiten_speichern(
    request: Request, dateiname: str,
    name: str = Form(""), webseite: str = Form(""),
    zielgruppe_titel: str = Form(""), zielgruppe_region: str = Form(""),
    zielgruppe_firmengroesse: str = Form(""),
    angebot: str = Form(""), tonalitaet: str = Form(""), absender: str = Form(""),
    follow_up_tag_1: str = Form(""), follow_up_tag_2: str = Form(""),
    test_empfaenger: str = Form(""), sperrliste: str = Form(""),
):
    werte = dict(
        name=name, webseite=webseite,
        zielgruppe_titel=zielgruppe_titel, zielgruppe_region=zielgruppe_region,
        zielgruppe_firmengroesse=zielgruppe_firmengroesse,
        angebot=angebot, tonalitaet=tonalitaet, absender=absender,
        follow_up_tag_1=follow_up_tag_1, follow_up_tag_2=follow_up_tag_2,
        test_empfaenger=test_empfaenger, sperrliste=sperrliste,
    )
    kunden_dir = _kunden_dir(request.app.state.daten_dir)
    # E-Fix 2b: ohne diese Pruefung wuerde ein POST auf einen (noch) nicht
    # existierenden Dateinamen still einen NEUEN Kunden anlegen - ein
    # unbeabsichtigter zweiter Weg, Kunden anzulegen (an /kunden/neu
    # vorbei, ueber eine erratene/veraltete URL). Das GET-Formular gibt in
    # diesem Fall schon 404 (siehe kunde_bearbeiten_formular oben), das
    # POST muss dasselbe tun statt schweigend zu erschaffen.
    if not _gibt_es(kunden_dir, dateiname):
        raise HTTPException(status_code=404, detail="Angebot nicht gefunden.")
    # Nur die UNBEKANNTEN Schluessel aus der bestehenden YAML uebernehmen
    # (z.B. von Hand ergaenzte interne Notizen) - alle bekannten Felder
    # kommen ausschliesslich vom Formular. Sonst wuerde ein im Formular
    # geleertes Pflichtfeld stillschweigend den alten Wert behalten, statt
    # die load_kunde-Pruefung ("Pflichtfelder fehlen") auszuloesen.
    unbekannte_bestandsfelder = {
        k: v for k, v in _bestehende_daten(kunden_dir, dateiname).items()
        if k not in BEKANNTE_FELDER
    }
    daten = {**unbekannte_bestandsfelder, **_daten_fuer_load_kunde(werte)}
    try:
        _validieren_und_speichern(kunden_dir, dateiname, daten)
    except ValueError as fehler:
        return _formular_antwort(
            request, modus="bearbeiten", dateiname=dateiname, werte=werte,
            fehler=str(fehler), status_code=400,
        )
    return RedirectResponse("/kunden", status_code=303)


@router.post("/kunden/neu/ableiten")
# Bewusst KEIN `async def` - IMPORTANT Review-Fund: _ableiten_antwort macht
# ueber fetch_text/draft_offer synchrone, blockierende Netzwerk-/KI-Aufrufe.
# Als Koroutine wuerde das den Event-Loop fuer ALLE gleichzeitigen Nutzer
# blockieren (gleicher Grund wie web/routen/auftraege.py). Als normale
# `def`-Funktion fuehrt FastAPI die Route stattdessen in einem Threadpool
# aus.
def kunde_neu_ableiten(
    request: Request,
    name: str = Form(""), webseite: str = Form(""),
    zielgruppe_titel: str = Form(""), zielgruppe_region: str = Form(""),
    zielgruppe_firmengroesse: str = Form(""),
    angebot: str = Form(""), tonalitaet: str = Form(""), absender: str = Form(""),
    follow_up_tag_1: str = Form(""), follow_up_tag_2: str = Form(""),
    test_empfaenger: str = Form(""), sperrliste: str = Form(""),
):
    werte = dict(
        name=name, webseite=webseite,
        zielgruppe_titel=zielgruppe_titel, zielgruppe_region=zielgruppe_region,
        zielgruppe_firmengroesse=zielgruppe_firmengroesse,
        angebot=angebot, tonalitaet=tonalitaet, absender=absender,
        follow_up_tag_1=follow_up_tag_1, follow_up_tag_2=follow_up_tag_2,
        test_empfaenger=test_empfaenger, sperrliste=sperrliste,
    )
    return _ableiten_antwort(request, modus="neu", dateiname=None, werte=werte)


@router.post("/kunden/{dateiname}/ableiten")
# Bewusst KEIN `async def` - gleicher Grund wie kunde_neu_ableiten oben.
def kunde_bearbeiten_ableiten(
    request: Request, dateiname: str,
    name: str = Form(""), webseite: str = Form(""),
    zielgruppe_titel: str = Form(""), zielgruppe_region: str = Form(""),
    zielgruppe_firmengroesse: str = Form(""),
    angebot: str = Form(""), tonalitaet: str = Form(""), absender: str = Form(""),
    follow_up_tag_1: str = Form(""), follow_up_tag_2: str = Form(""),
    test_empfaenger: str = Form(""), sperrliste: str = Form(""),
):
    werte = dict(
        name=name, webseite=webseite,
        zielgruppe_titel=zielgruppe_titel, zielgruppe_region=zielgruppe_region,
        zielgruppe_firmengroesse=zielgruppe_firmengroesse,
        angebot=angebot, tonalitaet=tonalitaet, absender=absender,
        follow_up_tag_1=follow_up_tag_1, follow_up_tag_2=follow_up_tag_2,
        test_empfaenger=test_empfaenger, sperrliste=sperrliste,
    )
    return _ableiten_antwort(request, modus="bearbeiten", dateiname=dateiname, werte=werte)
