"""FastAPI-Fabrik fuers Team-Interface. `create_app(daten_dir)` baut eine
App fuer genau ein Datenverzeichnis - dort liegen users.yaml, kunden/,
laeufe/ und sperrliste-global.yaml (letztere drei kommen erst in spaeteren
Paketen dazu, dieses Paket legt nur das Geruest mit Anmeldung an)."""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from itsdangerous import URLSafeTimedSerializer

from . import auth
from pipeline.firmen_filter import ort_mit_plz, stadt
from .nav import NAV_BEREICHE, nav_kontext
from .routen import assistent as assistent_routen
from .routen import berichte as berichte_routen
from .routen import auftraege as auftraege_routen
from .routen import dashboard as dashboard_routen
from .routen import freigabe as freigabe_routen
from .routen import kampagnen as kampagnen_routen
from .routen import intro as intro_routen
from .routen import kontakte as kontakte_routen
from .routen import crm as crm_routen
from .routen import kunden as kunden_routen
from .routen import postfach as postfach_routen
from .routen import postfaecher as postfaecher_routen
from .routen import sperrliste as sperrliste_routen
from .routen import lead_engine as lead_engine_routen

BASIS = Path(__file__).resolve().parent

# NAV_BEREICHE (siehe web/nav.py) listet alle sieben Bereiche - solange das
# zugehoerige Paket zu einem Bereich noch nicht gebaut ist, zeigt er nur
# eine Platzhalterseite, damit die Navigation nie ins Leere (404) laeuft.
# Bereiche mit eigenem Routen-Modul werden unten aus dieser Liste
# ausgenommen, sobald ihre echte Route registriert ist.
BEREICHE_MIT_EIGENER_ROUTE = {"dashboard", "domains", "kunden", "pruefen", "kampagnen", "kontakte", "crm",
                               "postfach", "postfaecher", "so-funktionierts"}


def stil_version(pfad=None) -> str:
    """Kurze Kennung des Stylesheet-Inhalts fuer die Cache-Umgehung.
    Fehlt die Datei, wird eine feste Ersatz-Kennung geliefert (die Seite
    soll deswegen nicht abstuerzen)."""
    pfad = Path(pfad) if pfad else BASIS / "static" / "stil.css"
    try:
        return hashlib.sha256(pfad.read_bytes()).hexdigest()[:10]
    except OSError:
        return "0000000000"


# Adresse einer Kampagne in der Instantly-Oberflaeche. Die Endung
# "/analytics" gehoert dazu - ohne sie antwortet Instantly mit 404 (am
# 17.08.2026 an einer echten Kampagne nachgesehen; vorher stand die Adresse
# ohne diese Endung an ZWEI Stellen im Code und war an beiden falsch, weil
# sie aus der Design-Skizze uebernommen und nie geoeffnet worden war).
#
# Bewusst nur EINE Definition, die beide Vorlagen benutzen: zwei Kopien
# waren genau der Grund, warum der Fehler doppelt dastand.
INSTANTLY_KAMPAGNE_BASIS = "https://app.instantly.ai/app/campaign"


def instantly_kampagne_url(campaign_id) -> str:
    return f"{INSTANTLY_KAMPAGNE_BASIS}/{campaign_id}/analytics"


def create_app(daten_dir: Path) -> FastAPI:
    daten_dir = Path(daten_dir)
    daten_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI()
    app.state.daten_dir = daten_dir
    app.state.secret = auth.hole_secret()
    app.state.serializer = URLSafeTimedSerializer(app.state.secret, salt=auth.SESSION_SALT)

    # IMPORTANT Review-Fund: EIN InstantlyLeser fuer die ganze App-Laufzeit
    # (statt einem frischen pro Request) - sonst ist der 60s-Cache in
    # web.instantly_leser.InstantlyLeser nie wirksam. app.state.instantly_
    # leser bleibt None, wenn INSTANTLY_API_KEY hier noch fehlt (dann baut
    # web.instantly_leser.geteilten_leser ihn beim ersten Bedarf, siehe
    # dort) - Tests setzen app.state.instantly_leser weiterhin selbst
    # (gewinnt in _hole_leser vor allem anderen, unveraendertes Muster).
    # CRM-Speicher (Phase 6 Schritt 1, 03.11.2026): die Kontakte liegen
    # jetzt in Postgres (crm.kontakt), nicht mehr in kontakte.db. None
    # heisst "beim ersten Bedarf aus der Umgebung bauen" - siehe
    # web.crm_speicher_pg.geteilten_speicher, dort steht auch, warum
    # nicht schon hier. Tests setzen app.state.crm_speicher selbst und
    # arbeiten damit weiter gegen SQLite; dasselbe Muster wie beim
    # instantly_leser darunter.
    app.state.crm_speicher = None
    app.state.instantly_leser = None
    app.state._instantly_leser_lock = threading.Lock()
    app.state.instantly_antworter = None
    app.state._instantly_antworter_lock = threading.Lock()
    # The Lead Engine's database (phase 7): built at the first page of the
    # Lead Engine, and only with LEAD_ENGINE_PAGES=1 (see web/nav.py). Tests
    # set their own.
    app.state.lead_engine = None
    if os.environ.get("INSTANTLY_API_KEY"):
        from .instantly_leser import InstantlyLeser
        from .instantly_antworter import InstantlyAntworter

        app.state.instantly_leser = InstantlyLeser(os.environ["INSTANTLY_API_KEY"])
        app.state.instantly_antworter = InstantlyAntworter(
            os.environ["INSTANTLY_API_KEY"]
        )

    app.mount("/static", StaticFiles(directory=str(BASIS / "static")), name="static")
    templates = Jinja2Templates(directory=str(BASIS / "templates"))
    # Cache-Busting (Fund 30.07.2026): Cloudflare lieferte das alte
    # stil.css nach einem Deployment noch Stunden weiter aus. Die
    # Versions-Kennung haengt am Datei-Inhalt - neue Datei, neue Adresse.
    templates.env.globals["stil_version"] = stil_version()
    templates.env.globals["instantly_kampagne_url"] = instantly_kampagne_url
    # PLZ und Ort getrennt (Olivers Vorgabe 19.08.2026); den Ortsnamen
    # holt sich die Anzeige aus dem "ort"-Feld oder der Adresszeile
    # (siehe pipeline.firmen_filter). ort_mit_plz bleibt fuer Altseiten.
    templates.env.globals["ort_mit_plz"] = ort_mit_plz
    templates.env.globals["stadt"] = stadt
    lead_engine_routen.add_filters(templates.env)
    app.state.templates = templates

    app.add_middleware(auth.AnmeldePflicht)

    app.include_router(berichte_routen.router)
    app.include_router(sperrliste_routen.router)
    app.include_router(kunden_routen.router)
    app.include_router(assistent_routen.router)
    app.include_router(auftraege_routen.router)
    app.include_router(freigabe_routen.router)
    app.include_router(kampagnen_routen.router)
    app.include_router(kontakte_routen.router)
    app.include_router(crm_routen.router)
    app.include_router(postfach_routen.router)
    app.include_router(postfaecher_routen.router)
    app.include_router(dashboard_routen.router)
    app.include_router(intro_routen.router)
    app.include_router(lead_engine_routen.router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/login")
    async def login_form(request: Request):
        if auth.aktueller_nutzer(request) is not None:
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(request, "login.html", {"fehler": None})

    @app.post("/login")
    async def login_absenden(
        request: Request, name: str = Form(...), passwort: str = Form(...)
    ):
        from pipeline.benutzer_speicher import NichtErreichbar

        try:
            nutzer = auth.lade_nutzer(daten_dir)
        except NichtErreichbar:
            # Nicht "Name oder Passwort stimmt nicht": das waere falsch,
            # und wer es liest, probiert sein Passwort so lange, bis er
            # glaubt, es vergessen zu haben.
            return templates.TemplateResponse(
                request,
                "login.html",
                {"fehler": "Anmeldung gerade nicht möglich: die Datenbank "
                           "antwortet nicht. Bitte später erneut versuchen."},
                status_code=503,
            )
        if not auth.pruefe_passwort(nutzer, name, passwort):
            return templates.TemplateResponse(
                request,
                "login.html",
                {"fehler": "Name oder Passwort stimmt nicht."},
                status_code=401,
            )
        antwort = RedirectResponse("/", status_code=303)
        auth.setze_session_cookie(antwort, request, name)
        return antwort

    @app.post("/logout")
    async def logout(request: Request):
        antwort = RedirectResponse("/login", status_code=303)
        auth.loesche_session_cookie(antwort)
        return antwort

    def mache_platzhalter_route(label: str):
        async def route(request: Request):
            return templates.TemplateResponse(
                request,
                "platzhalter.html",
                {
                    "titel": label,
                    "nutzer": auth.aktueller_nutzer(request),
                    "nav": nav_kontext(request),
                },
            )

        return route

    for key, url, label in NAV_BEREICHE:
        if key in BEREICHE_MIT_EIGENER_ROUTE:
            continue
        app.add_api_route(url, mache_platzhalter_route(label), methods=["GET"])

    return app
