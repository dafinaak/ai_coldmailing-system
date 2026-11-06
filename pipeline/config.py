from dataclasses import dataclass, field
from pathlib import Path
import yaml

PFLICHTFELDER = ["name", "zielgruppe", "angebot", "tonalitaet",
                 "absender", "follow_up_tage", "test_empfaenger"]

@dataclass
class Kunde:
    name: str
    zielgruppe: dict
    angebot: str
    tonalitaet: str
    absender: str
    follow_up_tage: list
    test_empfaenger: list
    sperrliste: list = field(default_factory=list)  # Domains, nie anschreiben
    webseite: str = ""  # Firmen-Webseite, Basis fuer die Angebots-Ableitung im Web-Interface
    # Kern-Umbau (3-stufige Lead-Beschaffung, siehe pipeline.sourcing): beide
    # Felder sind hier bewusst OPTIONAL, damit alte Kunden-Dateien weiter
    # laden - "zielgruppe" bleibt als Feld erhalten, wird vom neuen Ablauf
    # aber nicht mehr genutzt. Fehlen sie, wenn der neue Ablauf tatsaechlich
    # laeuft, wirft pipeline.sourcing.source_leads() den klaren deutschen
    # Fehler (nicht hier - load_kunde() muss alte Dateien ohne diese Felder
    # weiter einlesen koennen).
    maps_suche: str = ""  # Google-Maps-Suchbegriff, z.B. "IT-Dienstleister Hannover"
    kontakt_rollen: list = field(default_factory=list)  # gewuenschte Jobtitel, z.B. [Geschäftsführer, IT-Leiter]
    # Lead-Qualitaets-Fix: Apollo liefert pro Firma teils mehrere Kontakte in
    # derselben/aehnlichen Rolle (im Probe-Lauf: 5x "Managing Director" bei
    # einer kleinen Firma) - so viele Leute in einer Firma anzuschreiben
    # verbrennt Budget und wirkt unseriös. Deckelt, wie viele Entscheider
    # PRO FIRMA maximal zu Leads werden (siehe pipeline.sourcing._entscheider_kontakte).
    # Default 1: standardmäßig genau EIN Entscheider pro Firma, damit nicht
    # mehrere Personen derselben kleinen Firma angeschrieben werden. Optional,
    # damit alte Kunden-Dateien ohne dieses Feld weiter laden.
    max_kontakte_pro_firma: int = 1
    # Kaskade (Chef-Vorgabe 23.07.2026): Reihenfolge der Anbieter-Stufen fuer
    # die Entscheider-Suche, z.B. ["prospeo", "hunter_dropcontact"] - Stufe 2
    # versucht nur die Firmen, bei denen Stufe 1 leer ausging; ganz am Ende
    # greift immer die info@-Regel. Leer = Standard (nur "hunter_dropcontact",
    # bis der Anbieter-Vergleich die Reihenfolge festgelegt hat). Gueltige
    # Stufennamen prueft pipeline.sourcing.source_leads() mit klarem Fehler.
    anbieter_reihenfolge: list = field(default_factory=list)
    # Olivers Regel (19.08.2026): Firmen, die SELBST Automatisierung
    # anbieten, sind Wettbewerber und duerfen in keine Kampagne. Der Lauf
    # prueft jede Firma VOR jedem bezahlten Schritt (Webseiten-Text + KI,
    # siehe pipeline.branchen_filter) und schliesst Treffer aus -
    # gespeichert bleiben sie trotzdem.
    #
    # Standard seit 21.08.2026 TRUE (Dafinas Auftrag). Vorher stand hier
    # false "damit alte Kundendateien ihr Verhalten behalten" - und genau
    # das war das Leck: keine einzige der 17 Kundendateien hatte die
    # Zeile, also lief die Pruefung dort nie. Ein abgeschaltetes false
    # hebelt die Pruefung heute nicht mehr aus: dann gilt JEDE Firma als
    # unsicher und damit als nicht kampagnenfaehig (pipeline.sourcing).
    wettbewerber_pruefung: bool = True
    # Versand-Einstellungen (14.08.2026). Vorher fragte das Formular in
    # Schritt 5 nach Postfach, Tageslimit, Zeitfenster und Wochentagen -
    # und KEINE dieser Antworten kam je bei Instantly an: die Kampagne
    # wurde ohne Absender-Postfach angelegt (konnte also gar nicht
    # senden), mit fest eingebautem Zeitplan. Die Felder stehen deshalb
    # jetzt in der Kundendatei und werden bei der Uebergabe mitgegeben.
    #
    # Alle optional mit sicheren Vorgaben, damit bestehende Kundendateien
    # unveraendert weiterladen (gleiches Prinzip wie die Felder darueber).
    versand_postfach: str = ""      # Absender-Postfach in Instantly (email_list)
    tageslimit: int = 20            # Mails pro Tag, Kampagnen-Ebene
    zeit_von: str = "08:00"
    zeit_bis: str = "19:00"
    # Kuerzel wie in der Oberflaeche: mo di mi do fr sa so.
    wochentage: list = field(default_factory=lambda: ["mo", "di", "mi", "do", "fr"])
    signatur: str = ""
    # "test": nur an test_empfaenger senden (Vorgabe, siehe
    # pipeline.__main__._versand_ausfuehren). "echt": an die gefundenen
    # Empfaenger. Fehlt das Feld, gilt "test" - eine alte Kundendatei darf
    # durch das blosse Vorhandensein dieses Codes nicht scharf werden.
    versand_modus: str = "test"

# Wochentag-Kuerzel -> Instantly-Tagesnummer (0=Sonntag ... 6=Samstag,
# live verifiziert, siehe pipeline.senders.instantly).
WOCHENTAG_NUMMER = {"so": "0", "mo": "1", "di": "2", "mi": "3",
                    "do": "4", "fr": "5", "sa": "6"}

VERSAND_MODI = ("test", "echt")


def load_kunde(path) -> Kunde:
    """Einen Kunden laden - ueber seinen Dateinamen.

    Seit dem 05.11.2026 (Phase 6, Schritt 8) liegt hinter
    "kunden/<name>.yaml" im Betrieb eine Zeile in Postgres
    (pipeline/kunden_speicher.py). Der Bezeichner bleibt derselbe, darum
    merkt kein Aufrufer etwas davon. Jeder andere Pfad (eine Probe-Datei,
    eine temporaere Datei zum Pruefen) wird wie bisher als Datei gelesen.
    """
    from pipeline import kunden_speicher

    name = kunden_speicher.name_aus_pfad(path)
    if name is not None:
        daten = kunden_speicher.roh_laden(None, name, datei=Path(path))
        if daten is None:
            raise FileNotFoundError(f"Kunde nicht gefunden: {path}")
    else:
        with open(path, encoding="utf-8") as f:
            daten = yaml.safe_load(f) or {}
    return kunde_aus_daten(daten, path)


def kunde_aus_daten(daten, path="dem Kunden") -> Kunde:
    """Die Pruefungen von load_kunde, auf schon gelesene Felder - fuer
    jeden, der einen Kunden speichern will, ohne erst eine Datei zu
    schreiben (web/routen/kunden.py)."""
    if not isinstance(daten, dict):
        raise ValueError(f"{path} ist falsch aufgebaut: erwartet wird eine "
                         f"Zuordnung von Feldern")
    fehlend = [k for k in PFLICHTFELDER if k not in daten]
    if fehlend:
        raise ValueError(f"Pflichtfelder fehlen in {path}: {', '.join(fehlend)}")

    tage = daten["follow_up_tage"]
    if (not isinstance(tage, list) or len(tage) < 2
            or not all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in tage)):
        raise ValueError(
            f"follow_up_tage in {path} muss eine Liste aus mindestens zwei Zahlen sein "
            f"(z.B. [3, 7]), gefunden: {tage!r}")
    if not all(tage[i] < tage[i + 1] for i in range(len(tage) - 1)):
        raise ValueError(
            f"follow_up_tage in {path} muss aufsteigend sortiert sein, jeder Tag also "
            f"später als der vorherige (z.B. [3, 7], nicht [7, 3] oder [3, 3]) - "
            f"gefunden: {tage!r}. Grund: Instantly zählt den Abstand jeweils zum "
            f"vorherigen Schritt, aus [a, b] wird also 'Follow-up 1 nach a Tagen, "
            f"Follow-up 2 nach (b - a) weiteren Tagen'.")

    empfaenger = daten["test_empfaenger"]
    if (not isinstance(empfaenger, list) or not empfaenger
            or not all(isinstance(e, str) for e in empfaenger)):
        raise ValueError(
            f"test_empfaenger in {path} muss eine nicht-leere Liste aus E-Mail-Adressen "
            f"(Strings) sein, gefunden: {empfaenger!r}")

    if "sperrliste" in daten and daten["sperrliste"] is not None:
        if not isinstance(daten["sperrliste"], list):
            raise ValueError(
                f"sperrliste in {path} muss, wenn vorhanden, eine Liste sein, "
                f"gefunden: {daten['sperrliste']!r}")

    modus = str(daten.get("versand_modus") or "test").strip().lower()
    if modus not in VERSAND_MODI:
        raise ValueError(
            f"versand_modus in {path} muss '{VERSAND_MODI[0]}' oder "
            f"'{VERSAND_MODI[1]}' sein, gefunden: {daten.get('versand_modus')!r}. "
            f"'test' schickt nur an test_empfaenger, 'echt' an die gefundenen "
            f"Empfaenger.")

    tage = daten.get("wochentage")
    if tage is not None:
        if not isinstance(tage, list) or not tage:
            raise ValueError(
                f"wochentage in {path} muss, wenn vorhanden, eine nicht-leere "
                f"Liste sein, gefunden: {tage!r}")
        unbekannt = [t for t in tage if str(t).strip().lower() not in WOCHENTAG_NUMMER]
        if unbekannt:
            raise ValueError(
                f"wochentage in {path} kennt nur {', '.join(WOCHENTAG_NUMMER)} - "
                f"unbekannt: {unbekannt!r}")

    return Kunde(**{k: daten[k] for k in PFLICHTFELDER},
                 sperrliste=daten.get("sperrliste") or [],
                 webseite=daten.get("webseite") or "",
                 maps_suche=daten.get("maps_suche") or "",
                 kontakt_rollen=daten.get("kontakt_rollen") or [],
                 max_kontakte_pro_firma=daten.get("max_kontakte_pro_firma") or 1,
                 anbieter_reihenfolge=daten.get("anbieter_reihenfolge") or [],
                 versand_postfach=daten.get("versand_postfach") or "",
                 tageslimit=int(daten.get("tageslimit") or 20),
                 zeit_von=str(daten.get("zeit_von") or "08:00"),
                 zeit_bis=str(daten.get("zeit_bis") or "19:00"),
                 wochentage=[str(t).strip().lower() for t in (tage or
                             ["mo", "di", "mi", "do", "fr"])],
                 signatur=daten.get("signatur") or "",
                 versand_modus=modus)

def lade_globale_sperrlisten_eintraege(daten_dir) -> list[dict]:
    """Liest alte Zeichenketten und neue strukturierte Sperrlisten-Eintraege.

    Dazu kommen die Widersprueche aus historie.db - ohne YAML-Datei sind
    sie die einzige Quelle, deshalb wird hier nicht mehr frueh mit einer
    leeren Liste abgebrochen.
    """
    # WO die Liste liegt, entscheidet pipeline/sperrliste_speicher - seit
    # dem 05.11.2026 (Phase 6, Schritt 6a) ist das Postgres.
    #
    # Hier stand vorher ein direkter Griff auf sperrliste-global.yaml,
    # waehrend die Widerspruch-Haelfte darunter schon aus Postgres kam.
    # Die Liste, an der haengt WEM NICHT GESCHRIEBEN WIRD, lag damit in
    # zwei Buechern - genau das, wovor der Kommentar unten seit dem
    # 28.08.2026 warnt. Der Riss ist bei Schritt 2 entstanden.
    #
    # Nichts wird abgefangen: ein Fehler beim Lesen muss durchschlagen.
    # Eine leere Liste sieht aus wie "niemand ist gesperrt", und unter
    # dieser Annahme wird versendet.
    from pipeline.sperrliste_speicher import laden as _sperrliste_laden

    inhalt = _sperrliste_laden(daten_dir)
    if not inhalt:
        return _opt_outs_aus_historie(daten_dir)
    pfad = Path(daten_dir) / "sperrliste-global.yaml"
    ergebnis = []
    for eintrag in inhalt:
        if isinstance(eintrag, str):
            ergebnis.append({
                "domain": eintrag, "email": "", "reason": "", "comment": "",
                "legacy": True,
            })
            continue
        # Seit 21.08.2026 gibt es zwei Arten: "domain" sperrt die ganze
        # Firma, "email" genau eine Adresse. Anlass war der Widerspruch
        # zweier Betroffener - eine Person muss sperrbar sein, ohne dass
        # man raten muss, welche Domain gerade gilt.
        hat_domain = isinstance((eintrag or {}).get("domain"), str)
        hat_email = isinstance((eintrag or {}).get("email"), str)
        if not isinstance(eintrag, dict) or not (hat_domain or hat_email):
            raise ValueError(
                f"Ein Sperrlisten-Eintrag in {pfad} ist falsch aufgebaut: "
                f"er braucht entweder 'domain:' oder 'email:'."
            )
        reason = eintrag.get("reason") or ""
        comment = eintrag.get("comment") or ""
        if not isinstance(reason, str) or not isinstance(comment, str):
            raise ValueError(
                f"Ein Sperrlisten-Eintrag in {pfad} ist falsch aufgebaut."
            )
        ergebnis.append({
            "domain": eintrag.get("domain") if hat_domain else "",
            "email": eintrag.get("email") if hat_email else "",
            "reason": reason, "comment": comment, "legacy": False,
        })
    ergebnis.extend(_opt_outs_aus_historie(daten_dir))
    return ergebnis


def _opt_outs_aus_historie(daten_dir) -> list[dict]:
    """Widersprueche aus der Historie kommen ueber denselben Weg zur
    Wirkung wie die YAML-Eintraege.

    Seit 28.08.2026 (Weg A) wird ein Opt-Out festgehalten, damit es einen
    Neubau von master.db ueberlebt. Es darf aber KEINEN zweiten,
    parallelen Schutz geben - sonst haengt es davon ab, welchen von
    beiden eine Stelle im Code gerade fragt. Deshalb liefert diese
    Funktion sie hier mit ein, und alle bisherigen Aufrufer wirken
    unveraendert weiter.

    Seit 03.11.2026 (Phase 6, Schritt 2) liegt die Historie in Postgres.
    WO sie liegt, entscheidet pipeline/historie_speicher - eine Stelle
    fuer alle, aus demselben Grund wie oben.

    Nichts wird hier abgefangen. Ein Fehler beim Lesen der Widersprueche
    muss durchschlagen: eine leere Liste sieht aus wie "niemand hat
    widersprochen", und unter dieser Annahme wird versendet.
    """
    from pipeline.historie_speicher import modul

    eintraege = modul().opt_outs(daten_dir)
    return [{"domain": e["domain"], "email": e["email"],
             "reason": "opt-out",
             "comment": f"Widerspruch vom {e['datum']}"
                        + (f" ({e['weg']})" if e["weg"] else ""),
             "legacy": False}
            for e in eintraege]


def lade_globale_sperrliste(daten_dir) -> list[str]:
    """Gibt fuer Pipeline und Deduplizierung weiterhin nur Domain-Muster aus."""
    return [e["domain"] for e in lade_globale_sperrlisten_eintraege(daten_dir)
            if e.get("domain")]


def lade_gesperrte_adressen(daten_dir) -> list[str]:
    """Die einzeln gesperrten E-Mail-Adressen (klein geschrieben)."""
    return [e["email"].strip().lower()
            for e in lade_globale_sperrlisten_eintraege(daten_dir)
            if e.get("email")]
