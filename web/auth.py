"""Anmeldung fuers Team-Interface: Nutzerliste (bcrypt-Hashes; seit 05.11.2026
in Postgres, vorher users.yaml - siehe pipeline/benutzer_speicher.py),
signierte Session-Cookies (itsdangerous) und die Middleware, die alle Routen
ausser /login, /health und /static/* hinter die Anmeldung stellt - so erben
spaetere Pakete den Schutz automatisch, ohne ihn pro Route einzubauen."""
from __future__ import annotations

import os
from pathlib import Path

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from passlib.context import CryptContext
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse

from pipeline import benutzer_speicher

COOKIE_NAME = "poleposition_session"
COOKIE_MAX_AGE = 60 * 60 * 24 * 14  # 14 Tage angemeldet bleiben
SESSION_SALT = "poleposition-session"

# Diese Pfade sind ohne Anmeldung erreichbar. /static/* traegt hier keine
# eigene Route, sondern ein Praefix - Bilder/CSS muessen auch auf der
# Login-Seite laden, bevor jemand angemeldet ist.
OFFENE_PFADE = {"/login", "/health"}
OFFENE_PRAEFIXE = ("/static/",)

# Was ein Konto mit der Rolle 'berichte' erreichen darf - und sonst
# nichts (10.11.2026, Oliver).
#
# Eine Liste des ERLAUBTEN, keine des Verbotenen. Der Unterschied ist
# der ganze Punkt: eine Verbotsliste muesste bei jeder neuen Seite
# gepflegt werden, und die eine, die jemand vergisst, ist offen. So ist
# jede spaetere Seite automatisch zu, bis sie hier bewusst dazukommt.
BERICHTE_PFADE = {"/berichte", "/logout"}
BERICHTE_PRAEFIXE = ("/berichte/",)

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hole_secret() -> str:
    """Liest WEB_SECRET aus der Umgebung. Bricht mit einer klaren deutschen
    Fehlermeldung ab, wenn die Variable fehlt - ohne eigenes Secret koennte
    jeder sich selbst eine gueltige Session faelschen."""
    secret = os.environ.get("WEB_SECRET")
    if not secret:
        raise RuntimeError(
            "Fehlende Umgebungsvariable: WEB_SECRET. Bitte in .env eintragen "
            "(ein zufälliger Text als Wert reicht, z.B. erzeugt mit "
            "`openssl rand -hex 32`)."
        )
    return secret


def lade_nutzer(daten_dir: Path) -> list[dict]:
    """Die Nutzerliste: {name, passwort_hash} je Person.

    Seit dem 05.11.2026 (Phase 6, Schritt 6c) in Postgres, vorher
    users.yaml - welche Ablage gilt, entscheidet pipeline.benutzer_speicher.
    Gibt es noch keine Nutzer, kann sich niemand anmelden, die App startet
    aber trotzdem. Ist die Liste falsch aufgebaut, bricht das mit einer
    klaren deutschen Meldung ab statt spaeter mit einem kryptischen
    AttributeError mitten im Login. Ist Postgres nicht erreichbar, kommt
    benutzer_speicher.NichtErreichbar - NIE eine leere Liste, die als
    "Name oder Passwort stimmt nicht" bei jemandem ankaeme, der beides
    richtig getippt hat."""
    from pipeline import benutzer_speicher

    return benutzer_speicher.laden(daten_dir)


def pruefe_passwort(nutzer: list[dict], name: str, passwort: str) -> bool:
    """Prueft Name und Passwort gegen die geladene Nutzerliste."""
    for eintrag in nutzer:
        if eintrag.get("name") == name:
            return _pwd_context.verify(passwort, eintrag.get("passwort_hash", ""))
    return False


def aktueller_nutzer(request: Request) -> str | None:
    """Liest den Namen aus dem signierten Session-Cookie, falls vorhanden
    und gueltig. None heisst: nicht angemeldet (oder Session abgelaufen/
    manipuliert)."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    serializer: URLSafeTimedSerializer = request.app.state.serializer
    try:
        return serializer.loads(token, max_age=COOKIE_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None


def rolle_von(nutzer: list[dict], name: str) -> str | None:
    """Die Rolle des Kontos - oder None, wenn es den Namen nicht gibt.

    None heisst: das Konto ist weg, obwohl der Cookie noch gueltig ist
    (geloescht, umbenannt). Dann gilt niemand als angemeldet - nicht
    "irgendeine Rolle".
    """
    for eintrag in nutzer:
        if eintrag.get("name") == name:
            return eintrag.get("rolle", benutzer_speicher.ROLLE_STANDARD)
    return None


def darf_berichte_konto(pfad: str) -> bool:
    """Darf ein 'berichte'-Konto diesen Pfad sehen?"""
    return pfad in BERICHTE_PFADE or pfad.startswith(BERICHTE_PRAEFIXE)


def _cookie_secure_default() -> bool:
    """WEB_COOKIE_SECURE steuert das Secure-Attribut des Session-Cookies.
    Default AN (jeder Wert ausser 0/false/nein/leer zaehlt als an) - in
    Produktion laeuft die App hinter HTTPS, ohne Secure koennte der Cookie
    ueber eine unverschluesselte Verbindung mitgelesen werden. Nur lokale
    Entwicklung/Tests ohne HTTPS setzen die Variable explizit auf 0."""
    wert = os.environ.get("WEB_COOKIE_SECURE", "1").strip().lower()
    return wert not in ("0", "false", "nein", "")


def setze_session_cookie(response, request: Request, name: str) -> None:
    """Schreibt den signierten Session-Cookie nach erfolgreichem Login."""
    serializer: URLSafeTimedSerializer = request.app.state.serializer
    response.set_cookie(
        COOKIE_NAME,
        serializer.dumps(name),
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure_default(),
    )


def loesche_session_cookie(response) -> None:
    """Loescht den Session-Cookie beim Abmelden."""
    response.delete_cookie(COOKIE_NAME)


class AnmeldePflicht(BaseHTTPMiddleware):
    """Verlangt fuer jede Route ausser den offenen Pfaden eine gueltige
    Session; sonst Redirect (303) auf /login. Als Middleware statt als
    Dependency pro Route, damit spaetere Pakete den Schutz automatisch
    mitbekommen, sobald sie eine neue Route hinzufuegen."""

    async def dispatch(self, request: Request, call_next):
        pfad = request.url.path
        if pfad in OFFENE_PFADE or pfad.startswith(OFFENE_PRAEFIXE):
            return await call_next(request)
        name = aktueller_nutzer(request)
        if name is None:
            return RedirectResponse("/login", status_code=303)

        # Ab hier die Rolle. Sie wird bei JEDER Anfrage frisch gelesen und
        # steht mit Absicht nicht im Cookie: stuende sie dort, behielte
        # ein bereits angemeldeter Mensch seine alte Rolle bis zu 14 Tage
        # lang - eine Herabstufung waere also 14 Tage wirkungslos, ohne
        # dass es jemand merkt. Die Benutzerliste hat drei Zeilen; das
        # Nachlesen kostet nichts.
        try:
            nutzer = lade_nutzer(request.app.state.daten_dir)
        except Exception:
            # Geschlossen scheitern, nicht offen. Ohne Liste ist die Rolle
            # unbekannt, und unbekannt darf hier nicht "darf alles"
            # heissen. Die Seiten brauchen die Datenbank sowieso.
            return PlainTextResponse(
                "Die Benutzerliste ist gerade nicht lesbar. Bitte in einem "
                "Moment neu laden.", status_code=503)

        rolle = rolle_von(nutzer, name)
        if rolle is None:
            # Konto weg, Cookie noch gueltig: wie abgemeldet behandeln.
            antwort = RedirectResponse("/login", status_code=303)
            loesche_session_cookie(antwort)
            return antwort

        if rolle == "berichte" and not darf_berichte_konto(pfad):
            if request.method in ("GET", "HEAD"):
                # Ein Lesezeichen auf das Dashboard soll nicht in einer
                # Fehlerseite enden, sondern auf der eigenen Seite.
                return RedirectResponse("/berichte", status_code=303)
            # Alles, was etwas AENDERN koennte, wird nicht umgeleitet,
            # sondern abgelehnt. Eine Umleitung sieht hier zu leicht wie
            # Erfolg aus.
            return PlainTextResponse(
                "Dieses Konto darf nur die Berichtsseite sehen.",
                status_code=403)

        return await call_next(request)
