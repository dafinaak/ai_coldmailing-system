"""Olivers Seite: die kampagnenfaehigen Firmen, lesen und herunterladen.

Phase 8 (10.11.2026). Dafina hat drei Dinge entschieden:

    "faqe ne browser me fjalekalim"   - eine Seite, kein Datenbank-Werkzeug
    "vetem ato per fushate"           - nur die kampagnenfaehigen Firmen
                                        (1.336 von 44.825)

## Wo die Mauern stehen

1. **Die Rolle.** Olivers Konto hat `rolle = 'berichte'`. Die Middleware
   in web/auth laesst damit NUR /berichte* und /logout durch - alles
   andere, auch jede spaetere Seite, ist zu, ohne dass jemand daran
   denken muss.
2. **Die Ansicht.** Gelesen wird `public.datawarehouse_kampagne`, und die
   enthaelt ausschliesslich kampagnenfaehige Firmen. Nicht die Seite
   filtert, die Datenbank tut es.
3. **Kein freies SQL.** Die Seite kennt feste Spalten und feste Filter.
   Was hereinkommt, wird als WERT uebergeben, nie als Spaltenname - also
   gibt es hier nichts einzuschleusen.

Die Verbindung laeuft ueber POSTGRES_READ_URL (Rolle coldmail_read).
Die gab es schon, also kommt kein neues Passwort dazu, das auf zwei
Maschinen gepflegt werden muesste.

Pro Anfrage eine Verbindung: eine Berichtsseite mit einem Leser braucht
keinen Pool, und eine Verbindung, die nur so lange lebt wie die Anfrage,
kann auch nicht halb offen haengen bleiben.
"""
from __future__ import annotations

import io
import os
from datetime import date
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter()

ANSICHT = "public.datawarehouse_kampagne"

# Was auf dem Bildschirm steht. Nicht alle 58 - 58 Spalten nebeneinander
# liest niemand. Die ganze Breite gibt es im Download.
SPALTEN_SCHIRM = [
    "Firma", "Branche", "Ort", "PLZ", "Bundesland", "Mitarbeiterzahl",
    "www", "E-Mail (allgemein)", "A) Name", "A) E-Mail",
]

PRO_SEITE = 50


def _verbindung():
    url = os.environ.get("POSTGRES_READ_URL")
    if not url:
        raise RuntimeError(
            "POSTGRES_READ_URL fehlt in der Umgebung. Die Berichtsseite "
            "liest mit der Nur-Lese-Rolle; ohne sie wuerde sie mit einem "
            "Zugang lesen, der mehr darf als noetig. Siehe .env.example.")
    import psycopg
    return psycopg.connect(url)


def _filter(p) -> tuple[str, list]:
    """Baut WHERE aus den Filtern - Werte als Parameter, nie als Text.

    Die Spaltennamen stehen hier als Konstanten im Code. Nur so kann aus
    einem Filter nie ein Spalten- oder Tabellenname werden.
    """
    teile, werte = [], []
    if p.get("suche"):
        teile.append('"Firma" ILIKE %s')
        werte.append(f"%{p['suche']}%")
    if p.get("bundesland"):
        teile.append('"Bundesland" = %s')
        werte.append(p["bundesland"])
    if p.get("plz"):
        # Vorne-Anfang, nicht irgendwo: "40" soll Duesseldorf heissen und
        # nicht jede PLZ, in der eine 40 vorkommt.
        teile.append('"PLZ" LIKE %s')
        werte.append(f"{p['plz']}%")
    if p.get("branche"):
        teile.append('"Branche" ILIKE %s')
        werte.append(f"%{p['branche']}%")
    return (" WHERE " + " AND ".join(teile)) if teile else "", werte


def _gelesene_filter(request: Request) -> dict:
    hole = request.query_params.get
    return {
        "suche": (hole("suche") or "").strip(),
        "bundesland": (hole("bundesland") or "").strip(),
        "plz": "".join(c for c in (hole("plz") or "") if c.isdigit()),
        "branche": (hole("branche") or "").strip(),
    }


@router.get("/berichte")
def berichte(request: Request):
    filter_werte = _gelesene_filter(request)
    try:
        seite = max(1, int(request.query_params.get("seite", "1")))
    except ValueError:
        seite = 1

    wo, werte = _filter(filter_werte)
    spalten = ", ".join(f'"{s}"' for s in SPALTEN_SCHIRM)

    with _verbindung() as db, db.cursor() as c:
        c.execute(f"SELECT count(*) FROM {ANSICHT}{wo}", werte)
        gesamt = c.fetchone()[0]
        seiten = max(1, -(-gesamt // PRO_SEITE))
        seite = min(seite, seiten)
        c.execute(
            f'SELECT {spalten} FROM {ANSICHT}{wo} '
            f'ORDER BY "Firma" LIMIT %s OFFSET %s',
            werte + [PRO_SEITE, (seite - 1) * PRO_SEITE])
        zeilen = c.fetchall()
        # Fuer das Auswahlfeld - aus den Daten, nicht aus einer Liste im
        # Code: kommt ein Bundesland dazu, steht es von selbst drin.
        c.execute(f'SELECT DISTINCT "Bundesland" FROM {ANSICHT} '
                  f'WHERE "Bundesland" <> \'\' ORDER BY 1')
        bundeslaender = [z[0] for z in c.fetchall()]

    # Die Adressen werden HIER gebaut, nicht in der Vorlage. Vorher stand
    # dort ein replace() auf der rohen Abfrage - das ergibt bei
    # "suche=x&seite=2" ein "suche=x&&seite=3" und bricht, sobald ein
    # Filterwert zufaellig "seite=" enthaelt.
    ohne_seite = {k: v for k, v in filter_werte.items() if v}
    def mit_seite(n):
        return "/berichte?" + urlencode({**ohne_seite, "seite": n})

    return request.app.state.templates.TemplateResponse(
        request, "berichte.html",
        {"spalten": SPALTEN_SCHIRM, "zeilen": zeilen, "gesamt": gesamt,
         "seite": seite, "seiten": seiten, "filter": filter_werte,
         "bundeslaender": bundeslaender,
         "hat_filter": bool(ohne_seite),
         "url_export": "/berichte/export?" + urlencode(ohne_seite),
         "url_zurueck": mit_seite(seite - 1) if seite > 1 else None,
         "url_weiter": mit_seite(seite + 1) if seite < seiten else None})


@router.get("/berichte/export")
def export(request: Request):
    """Alle 58 Spalten, gefiltert wie die Seite - als Excel-Datei.

    Excel und nicht CSV, weil Oliver seine Liste schon als Excel bekommt:
    kein Trennzeichen, keine Umlaut-Frage, er macht einen Doppelklick.
    """
    from openpyxl import Workbook

    wo, werte = _filter(_gelesene_filter(request))
    with _verbindung() as db, db.cursor() as c:
        c.execute(f'SELECT * FROM {ANSICHT}{wo} ORDER BY "Firma"', werte)
        kopf = [b.name for b in c.description]
        zeilen = c.fetchall()

    wb = Workbook()
    blatt = wb.active
    blatt.title = "Firmen"
    blatt.append(kopf)
    for z in zeilen:
        # Alles als Text/Zahl, wie es kommt; None wird leer statt "None".
        blatt.append(["" if w is None else w for w in z])
    blatt.freeze_panes = "A2"

    puffer = io.BytesIO()
    wb.save(puffer)
    puffer.seek(0)
    name = f"kampagnenfaehige-firmen-{date.today():%Y-%m-%d}.xlsx"
    return StreamingResponse(
        puffer,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'})
