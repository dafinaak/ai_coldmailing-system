"""Die Rolle 'berichte': was Olivers Konto darf, und vor allem was nicht.

Phase 8 (10.11.2026). Vorher hatte `betrieb.benutzer` keine Rolle - wer
sich anmeldete, kam ueberall hin, auch an die Kampagnen und den Versand.
Ein Konto fuer Oliver haette ihm das mitgegeben, und das steht gegen die
Regel, die ueber allem steht: keine Kampagne startet ohne Dafinas Wort.

Durchgesetzt wird es in der Middleware (web/auth), nicht pro Route. Das
ist der Grund fuer den vielleicht wichtigsten Test hier:
test_eine_seite_die_es_noch_nicht_gibt_ist_schon_zu.
"""
from fastapi.testclient import TestClient
from passlib.context import CryptContext
import pytest
import yaml

from web.app import create_app

PWD = CryptContext(schemes=["bcrypt"], deprecated="auto")
GEHEIM = "richtig123"


class _FakeInstantlyLeser:
    def kampagnen_stand(self, campaign_ids):
        return {cid: {"erreichbar": False, "status": None, "name": None,
                      "versendet": None, "antworten": None, "schritte": [],
                      "stand": None} for cid in campaign_ids}

    def postfaecher(self):
        return {"postfaecher": [], "erreichbar": True, "stand": None}


def _welt(tmp_path, monkeypatch, nutzer):
    monkeypatch.setenv("WEB_SECRET", "test-geheimnis-nur-fuer-tests")
    monkeypatch.setenv("WEB_COOKIE_SECURE", "0")
    (tmp_path / "users.yaml").write_text(
        yaml.safe_dump(nutzer, allow_unicode=True), encoding="utf-8")
    app = create_app(tmp_path)
    app.state.instantly_leser = _FakeInstantlyLeser()
    return TestClient(app)


def _angemeldet(client, name):
    antwort = client.post("/login", data={"name": name, "passwort": GEHEIM},
                          follow_redirects=False)
    assert antwort.status_code in (200, 302, 303), antwort.status_code
    return client


@pytest.fixture
def oliver(tmp_path, monkeypatch):
    return _angemeldet(_welt(tmp_path, monkeypatch, [
        {"name": "Oliver", "passwort_hash": PWD.hash(GEHEIM),
         "rolle": "berichte"},
    ]), "Oliver")


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _angemeldet(_welt(tmp_path, monkeypatch, [
        {"name": "Keti", "passwort_hash": PWD.hash(GEHEIM), "rolle": "team"},
    ]), "Keti")


# --------------------------------------------------- was Oliver nicht darf

@pytest.mark.parametrize("pfad", ["/", "/kampagnen", "/domains", "/crm",
                                  "/postfaecher", "/kunden", "/kontakte"])
def test_ein_berichte_konto_kommt_an_keine_team_seite(oliver, pfad):
    """Lesen bleibt freundlich: Umleitung auf die eigene Seite.

    Ein Lesezeichen auf das Dashboard soll nicht in einer Fehlerseite
    enden - aber eben auch nicht im Dashboard.
    """
    antwort = oliver.get(pfad, follow_redirects=False)
    assert antwort.status_code == 303, pfad
    assert antwort.headers["location"] == "/berichte", pfad


@pytest.mark.parametrize("pfad", ["/domains", "/kampagnen", "/kunden"])
def test_ein_berichte_konto_darf_nichts_abschicken(oliver, pfad):
    """Was etwas AENDERN koennte, wird abgelehnt - nicht umgeleitet.

    Eine Umleitung auf 303 sieht fuer ein abschickendes Formular zu
    leicht wie Erfolg aus. Hier soll klar 403 stehen.
    """
    antwort = oliver.post(pfad, data={"irgendwas": "x"},
                          follow_redirects=False)
    assert antwort.status_code == 403, pfad
    assert "nur die Berichtsseite" in antwort.text


def test_eine_seite_die_es_noch_nicht_gibt_ist_schon_zu(oliver, team):
    """Der Kern der Entscheidung: eine Liste des ERLAUBTEN.

    Eine Verbotsliste muesste bei jeder neuen Seite gepflegt werden, und
    die eine, die jemand vergisst, waere offen. Darum steht in web/auth
    eine Liste dessen, was ein 'berichte'-Konto SEHEN darf - und alles
    andere ist zu, auch ein Pfad, den es heute noch gar nicht gibt.

    Fuer das Team ist derselbe Pfad schlicht 404. Der Unterschied ist der
    Beweis: Olivers Anfrage kommt am Router nicht mehr an.
    """
    neu = "/eine-seite-die-im-november-noch-nicht-existiert"

    assert oliver.get(neu, follow_redirects=False).status_code == 303
    assert team.get(neu, follow_redirects=False).status_code == 404


# ------------------------------------------------------ was sich nicht aendert

# /crm fehlt hier mit Absicht: die Seite braucht Postgres und weitere
# Attrappen, die dieser schlanke Aufbau nicht stellt - das hat mit der
# Rolle nichts zu tun. Fuer Olivers Konto steht /crm oben trotzdem in der
# Liste, denn dort kommt die Anfrage am Router gar nicht erst an.
@pytest.mark.parametrize("pfad", ["/", "/kampagnen", "/domains", "/kunden"])
def test_fuer_ein_team_konto_aendert_sich_nichts(team, pfad):
    """Die vorhandenen Konten haben 'team' als Default - fuer sie darf die
    neue Rolle nicht zu spueren sein.

    Geprueft wird nicht "200": `/` leitet bei einem frischen Stand ohne
    Kampagne selbst auf die Einfuehrung um (303), und das ist richtig so.
    Geprueft wird die Eigenschaft, um die es hier geht - die neue Rolle
    schiebt niemanden auf Olivers Seite.
    """
    antwort = team.get(pfad, follow_redirects=False)
    assert antwort.status_code in (200, 303), f"{pfad}: {antwort.status_code}"
    assert antwort.headers.get("location") != "/berichte", pfad


# ------------------------------------------------- wenn etwas schiefgeht

def test_ohne_benutzerliste_wird_zugemacht_nicht_aufgemacht(oliver,
                                                            monkeypatch):
    """Geschlossen scheitern. Ohne Liste ist die Rolle unbekannt, und
    unbekannt darf hier nicht "darf alles" heissen."""
    from web import auth

    def kaputt(*a, **k):
        raise RuntimeError("Postgres ist weg")

    monkeypatch.setattr(auth, "lade_nutzer", kaputt)
    antwort = oliver.get("/berichte", follow_redirects=False)
    assert antwort.status_code == 503
    assert "nicht lesbar" in antwort.text


def test_eine_rolle_mit_tippfehler_oeffnet_nichts(tmp_path, monkeypatch):
    """'bericht' statt 'berichte' geht nicht als unbekannte Rolle durch.

    Die Liste laesst sich dann gar nicht laden: der Fehler fliegt, und
    niemand kommt herein - auch nicht die Team-Konten in derselben Datei.
    Laut und zu, nicht still und offen. Die Meldung nennt den falschen
    Wert, damit klar ist, was zu reparieren ist.
    """
    client = _welt(tmp_path, monkeypatch, [
        {"name": "Oliver", "passwort_hash": PWD.hash(GEHEIM),
         "rolle": "bericht"},
    ])
    with pytest.raises(RuntimeError) as fehler:
        client.post("/login", data={"name": "Oliver", "passwort": GEHEIM},
                    follow_redirects=False)
    assert "'bericht'" in str(fehler.value)
    assert "team, berichte" in str(fehler.value)


def test_konto_geloescht_aber_cookie_noch_gueltig(oliver, tmp_path):
    """Der Cookie haelt 14 Tage. Wird das Konto geloescht, gilt niemand
    als angemeldet - nicht "irgendeine Rolle"."""
    (tmp_path / "users.yaml").write_text(yaml.safe_dump([]),
                                         encoding="utf-8")
    antwort = oliver.get("/berichte", follow_redirects=False)
    assert antwort.status_code == 303
    assert antwort.headers["location"] == "/login"


# ---------------------------------------------- die Rolle bleibt bestehen

def test_ein_passwortwechsel_nimmt_die_rolle_nicht_weg(tmp_path):
    """Die Falle, die beim Bauen fast zugeschlagen haette.

    `benutzer_speicher.speichern` loescht die ganze Liste und schreibt
    sie neu, und werkzeuge/passwort-setzen.py ruft genau das auf. Bis
    zum 10.11.2026 ueberlebten dabei zwei Felder. Ohne `rolle` in dieser
    Liste waere Oliver nach dem ersten Passwortwechsel still wieder
    Team-Mitglied gewesen - mit Zugang zu den Kampagnen.
    """
    from pipeline import benutzer_speicher

    (tmp_path / "users.yaml").write_text(yaml.safe_dump([
        {"name": "Oliver", "passwort_hash": "alt", "rolle": "berichte"},
        {"name": "Keti", "passwort_hash": "alt", "rolle": "team"},
    ], allow_unicode=True), encoding="utf-8")

    nutzer = benutzer_speicher.laden(tmp_path)
    for e in nutzer:
        if e["name"] == "Oliver":
            e["passwort_hash"] = "neu"
    benutzer_speicher.speichern(tmp_path, nutzer)

    danach = {e["name"]: e for e in benutzer_speicher.laden(tmp_path)}
    assert danach["Oliver"]["passwort_hash"] == "neu"
    assert danach["Oliver"]["rolle"] == "berichte"
    assert danach["Keti"]["rolle"] == "team"


def test_ohne_rolle_in_der_datei_gilt_team(tmp_path):
    """users.yaml von vor dem 10.11.2026 hat kein Feld 'rolle'. Diese
    Konten sind Team - sonst waere nach dem Update niemand mehr drin."""
    from pipeline import benutzer_speicher

    (tmp_path / "users.yaml").write_text(yaml.safe_dump([
        {"name": "Keti", "passwort_hash": "x"},
    ], allow_unicode=True), encoding="utf-8")

    assert benutzer_speicher.laden(tmp_path)[0]["rolle"] == "team"
