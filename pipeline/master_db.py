"""Company master database - a regenerable read model over the run files.

Oliver's spec (19.08.2026) asks for a durable, reusable company master
with provenance, decision-makers, automation classification, campaign
eligibility, completeness and an A-E export. The SAFEST migration for
this codebase is NOT to replace the proven file storage (collections and
run folders are crash-safe, append-only, and covered by the whole test
suite) but to COMPILE it: this module builds `daten/master.db` (SQLite)
from everything on disk. Delete the file - nothing is lost; the next
build recreates it. The files stay the source of truth for runs; the
master is the source of truth for questions ("which companies, how
complete, which are campaign-eligible, and where does each fact come
from").

Tables:
  companies        one row per unique company (domain, else name)
  company_sources  provenance: one row per company and source/run,
                   with the raw record as JSON evidence
  decision_makers  every found leader, priority-sorted, personal and
                   general emails kept apart

Campaign eligibility is STRICT on purpose (spec 16): it requires the
automation check to have run and said "no", a decision-maker, and a
verified personal address. Everything else stays stored with an honest
`ineligibility_reason` - excluded is not deleted.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from pipeline.bereich import aus_rolle as bereich_aus_rolle
from pipeline.bundesland import (nachschlagen as bundesland_nachschlagen,
                                 speicher_lesen as bundesland_speicher)
from pipeline import stamm_db
from pipeline.decision_maker import rank_role
from pipeline.firmen_filter import stadt
from pipeline.lauf_ordner import profile_of_folder
from pipeline.zielgruppen import STANDARD

DB_NAME = "daten/master.db"

_SCHEMA = """
DROP TABLE IF EXISTS companies;
DROP TABLE IF EXISTS company_sources;
DROP TABLE IF EXISTS decision_makers;
CREATE TABLE companies (
    id INTEGER PRIMARY KEY,
    -- `id` is a row number: it shifts as soon as a company is added,
    -- dropped or sorted differently. `firma_uid` comes from stamm.db
    -- and never moves - that is the id an outside system may keep
    -- (Entscheidung Dafina 08.09.2026, Phase 2).
    firma_uid TEXT NOT NULL,
    kennung TEXT UNIQUE NOT NULL,
    name TEXT, domain TEXT, website TEXT,
    strasse TEXT, plz TEXT, ort TEXT, bundesland TEXT,
    land TEXT DEFAULT 'Deutschland',
    telefon TEXT, email_allgemein TEXT,
    sektor TEXT, keywords TEXT, beschreibung TEXT, mitarbeiter TEXT,
    ceo_owner TEXT,
    offers_automation_services TEXT DEFAULT 'not_checked',
    automation_check_reason TEXT, automation_checked_at TEXT,
    -- Das IT-Profil-Urteil (Regel vom 31.08.2026, AGENTS.md): yes/no/
    -- not_checked. Es stand bisher nur in den Lauf-Dateien, weshalb die
    -- Datenbank Firmen als kampagnenfaehig fuehrte, die unsere eigene
    -- Regel ablehnt (23.09.2026: 110 Stueck).
    it_profil TEXT DEFAULT 'not_checked', it_profil_grund TEXT,
    campaign_eligible INTEGER, ineligibility_reason TEXT,
    completeness INTEGER,
    created_at TEXT, updated_at TEXT, last_enriched_at TEXT
);
CREATE TABLE company_sources (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    provider TEXT, herkunft TEXT, collected_at TEXT,
    felder TEXT
);
CREATE TABLE decision_makers (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    name TEXT, vorname TEXT, nachname TEXT, rolle TEXT,
    email TEXT, email_art TEXT, telefon TEXT, linkedin TEXT,
    quelle TEXT, status TEXT, bereich TEXT, created_at TEXT
);
CREATE INDEX idx_companies_firma_uid ON companies(firma_uid);
"""

# "Rolandstr. 2-3, 30161 Hannover" -> "Rolandstr. 2-3"
_PLZ_SCHWANZ = re.compile(r",?\s*\b\d{5}\b.*$")


def _strasse(adresse: object) -> str:
    text = str(adresse or "").strip()
    return _PLZ_SCHWANZ.sub("", text).strip(" ,") if text else ""


def _kennung(firma: dict) -> str:
    return (firma.get("domain") or firma.get("name") or "").lower()


def _zeit(pfad: Path) -> str:
    try:
        return datetime.fromtimestamp(pfad.stat().st_mtime).isoformat(
            timespec="seconds")
    except OSError:
        return ""


def _sammlungen(daten_dir: Path):
    wurzel = daten_dir / "laeufe" / "leadquellen"
    for pfad in sorted(wurzel.glob("*/firmen.json")) if wurzel.exists() else []:
        yield pfad.parent.name, pfad


def _lauf_ordner(daten_dir: Path):
    wurzel = daten_dir / "laeufe"
    for pfad in sorted(wurzel.glob("*/*/firmen.json")) if wurzel.exists() else []:
        if "leadquellen" in pfad.parts:
            continue
        yield f"{pfad.parent.parent.name}/{pfad.parent.name}", pfad


def _json_liste(pfad: Path) -> list:
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return daten if isinstance(daten, list) else []


def _eintraege_zusammenfuehren(alt, neu, schluessel) -> list:
    """Two lists into one: same key means the same entry, empty fields
    are filled, filled ones stay. Order: what was there first stays first.
    """
    zusammen: dict = {}
    for eintrag in list(alt or []) + list(neu or []):
        kennzeichen = schluessel(eintrag)
        if not kennzeichen:
            continue
        if kennzeichen not in zusammen:
            zusammen[kennzeichen] = dict(eintrag)
            continue
        for feld, wert in eintrag.items():
            if not zusammen[kennzeichen].get(feld) and wert:
                zusammen[kennzeichen][feld] = wert
    return list(zusammen.values())


def _personen_zusammenfuehren(alt, neu) -> list:
    """Entscheider zweier Laeufe - niemand faellt raus (Jira AP-221)."""
    return _eintraege_zusammenfuehren(
        alt, neu, lambda p: str(p.get("name") or "").strip().casefold())


def _leads_zusammenfuehren(alt, neu) -> list:
    """Lead-Listen zweier Laeufe. Schluessel ist die Adresse; ein Lead
    ohne Adresse wird ueber den Namen gehalten, damit er nicht still
    verschwindet."""
    def schluessel(lead):
        adresse = str(lead.get("email") or "").strip().casefold()
        if adresse:
            return adresse
        name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}"
        return f"name:{name.strip().casefold()}" if name.strip() else ""
    return _eintraege_zusammenfuehren(alt, neu, schluessel)


def _firma_uebernehmen(bekannt: dict, neu: dict) -> None:
    """Leere Felder auffuellen - nie ueberschreiben (Olivers Regel)."""
    for feld in ("name", "website", "domain", "address", "plz", "ort",
                 "telefon", "vorhandene_email", "gf_name_liste",
                 # Ohne diese drei ginge die Anreicherung wieder verloren,
                 # sobald dieselbe Firma in zwei Laeufen steht.
                 "mitarbeiter", "rechtsform", "beschreibung"):
        if not bekannt.get(feld) and neu.get(feld):
            bekannt[feld] = neu[feld]
    for kat in neu.get("categories") or []:
        if kat not in bekannt.setdefault("categories", []):
            bekannt["categories"].append(kat)
    # Menschen und ihre Adressen werden ZUSAMMENGEFUEHRT, nicht ersetzt
    # (Olivers Regel, Jira AP-221): findet ein neuerer Lauf jemanden nicht
    # mehr, verschwindet er sonst samt bezahlter Adresse aus der Datenbank.
    for feld, zusammen in (("entscheider", _personen_zusammenfuehren),
                           ("leads", _leads_zusammenfuehren)):
        gemischt = zusammen(bekannt.get(feld), neu.get(feld))
        if gemischt:
            bekannt[feld] = gemischt
    # Der primaere Entscheider ist eine abgeleitete Angabe: nur setzen,
    # wenn noch keine da ist - sonst wuerde die neuere Meinung die
    # aeltere ueberschreiben.
    if not bekannt.get("entscheider_primaer") and neu.get("entscheider_primaer"):
        bekannt["entscheider_primaer"] = neu["entscheider_primaer"]
    # Das IT-Profil-Urteil kommt NICHT hier herein, sondern ueber
    # _it_urteil_uebernehmen() - nur aus IT-Ordnern (16.12.2026).
    # Urteile (Automatisierung, Ausgang): hier gewinnt der NEUERE Lauf -
    # er ist der aktuellere Wissensstand. Nur GEFUELLTE Werte gewinnen;
    # ein Lauf ohne Befund loescht keinen alten.
    for feld in ("offers_automation_services", "automation_check_reason",
                 "automation_checked_at", "campaign_ineligibility_reason",
                 "ausgang"):
        if neu.get(feld):
            bekannt[feld] = neu[feld]


def _it_urteil_uebernehmen(bekannt: dict, neu: dict, stand: tuple) -> None:
    """The IT profile judgement of one IT folder (16.12.2026).

    Only IT folders judge the IT profile; bauen() asks the folder's name
    (lauf_ordner.profile_of_folder). Until 16.12.2026 every folder did,
    the one read last winning: in zone 30 the consultants' folder comes
    after the IT folder, and its "no" covered the IT "yes".

    Of two IT judgements the newer wins - a judgement again by the rule
    of 31.08.2026 is the newer knowledge. stand is (time of the folder's
    file, folder name): a folder judged again keeps its old name, only
    its file gets newer, so the name only decides within one second.

    Checked explicitly for "no judgement", because the important answer
    is "no" - and False looks like an empty field in Python.
    """
    if neu.get("profil_passt") is None:
        return
    if stand < bekannt.get("_it_urteil_stand", ("", "")):
        return
    bekannt["profil_passt"] = neu["profil_passt"]
    bekannt["profil_typ"] = neu.get("profil_typ", "")
    bekannt["profil_grund"] = neu.get("profil_grund", "")
    bekannt["_it_urteil_stand"] = stand


def _zonen_dropcontact_leads(daten_dir: Path) -> dict:
    """The addresses a zone run paid for, read from its own result file.

    Dropcontact answers a zone into
    laeufe/leadquellen/<zone>-dropcontact-*/ergebnisse.json. Until
    23.09.2026 the database saw those answers only when somebody ran the
    write-back tool by hand, and that had only been done for zones 32 to
    34: 154 paid addresses were missing, 137 of them from zones 35 to 39.
    Reading the files here makes the step impossible to forget - the
    rebuild takes everything the files hold (Weg A).

    Returns {kennung: [lead, ...]} in the shape _entscheider_zeilen()
    already knows, plus the fields Dropcontact sent with the address
    (the person's number, the LinkedIn profile) - they were paid for in
    the same row.
    """
    wurzel = daten_dir / "laeufe" / "leadquellen"
    leads: dict = {}
    pfade = sorted(wurzel.glob("*-dropcontact-*/ergebnisse.json")) \
        if wurzel.exists() else []
    for pfad in pfade:
        for firma in _json_liste(pfad):
            kennung = _kennung(firma)
            felder = firma.get("dropcontact") or {}
            for lead in firma.get("leads") or []:
                if not (kennung and lead.get("email")):
                    continue
                leads.setdefault(kennung, []).append({
                    "first_name": lead.get("first_name", ""),
                    "last_name": lead.get("last_name", ""),
                    "email": lead.get("email", ""),
                    "title": lead.get("title") or firma.get("rolle", ""),
                    "source": lead.get("source") or "dropcontact",
                    "phone": felder.get("phone", ""),
                    "linkedin": felder.get("linkedin", ""),
                })
    return leads


def _leads_je_firma(lauf_pfad: Path) -> dict:
    """E-Mails aus leads.json des Laufs, nach Firmen-Domain gruppiert."""
    daten = {}
    pfad = lauf_pfad.parent / "leads.json"
    try:
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return daten
    eintraege = inhalt.get("leads") if isinstance(inhalt, dict) else inhalt
    for lead in eintraege or []:
        domain = str(lead.get("email", "")).split("@")[-1].lower()
        daten.setdefault(domain, []).append(lead)
    return daten


# Wer zaehlt als "CEO/Inhaber"? ROLE_GROUPS in pipeline/decision_maker.py
# ist nach Rang sortiert: 0 Inhaber, 1 CEO, 2 Geschaeftsfuehrer, 3
# Gruender - das ist die Eigentuemer-/Leitungsebene. Rang 4 (Leiter,
# Prokurist, Head of, Partner) gehoert NICHT dazu: ein Abteilungsleiter
# ist Entscheider, aber nicht der Inhaber der Firma.
CHEF_RANG = 3

# Der Vorstand einer AG/SE leitet die Firma - er steht in ROLE_GROUPS aber
# in derselben Gruppe wie "Leiter" und "Prokurist" und faellt sonst raus.
CHEF_EXTRA = ("vorstand",)

# Der Aufsichtsrat kontrolliert den Vorstand, er leitet nicht. "Aufsichts-
# ratvorsitzender" enthaelt "vorstand" nicht, "Vorstandvorsitzender" aber
# schon - deshalb wird hier ausdruecklich ausgeschlossen.
KEIN_CHEF = ("aufsichtsrat", "beirat")

# "Vertreten durch: Max Mueller" im Impressum benennt den gesetzlichen
# Vertreter - das IST in der Praxis die Geschaeftsfuehrung. Die Person
# zaehlt also als Chef, die Formel selbst ist aber kein Titel: der Name
# bleibt, die Formel faellt weg.
VERTRETUNG = ("vertreten durch", "vertretungsberechtigt")

# Diese Formeln sagen dagegen NICHTS ueber die Leitung: wer nach §55 RStV
# fuer den Inhalt der Webseite verantwortlich ist, kann jede beliebige
# Person im Haus sein. Kein Titel und kein Beleg fuer Fuehrung.
NUR_INHALT = ("inhaltlich", "verantwortlich f", "dienstanbieter",
              "veranwortlich")

KEINE_ROLLE = VERTRETUNG + NUR_INHALT


def _ist_chef(rolle: object) -> bool:
    """Leitet diese Person die Firma?"""
    text = str(rolle or "").casefold()
    if any(k in text for k in KEIN_CHEF):
        return False
    if any(k in text for k in CHEF_EXTRA + VERTRETUNG):
        return True
    return rank_role(rolle) <= CHEF_RANG


def _rolle_oder_leer(rolle: object) -> str:
    """Rechtsformeln sind keine Funktionsbezeichnung - dann lieber nichts."""
    text = str(rolle or "").strip()
    return "" if any(k in text.casefold() for k in KEINE_ROLLE) else text


def _ceo_owner(firma: dict, personen: list) -> str:
    """Olivers Feld "CEO/Inhaber".

    Bisher wurde nur "entscheider_primaer" gelesen - das steht selten in
    den Dateien, deshalb war das Feld zu 91% leer. Die Angabe steckt aber
    meist schon in den Entscheidern.

    Es wird NICHTS erfunden: wer keine Fuehrungsrolle im Impressum stehen
    hat, kommt hier auch nicht hinein, und eine Rechtsformel wie
    "Vertreten durch" wird nicht als Position ausgegeben.
    """
    def eintrag(name, rolle):
        return " - ".join(t for t in (name, _rolle_oder_leer(rolle)) if t)

    primaer = firma.get("entscheider_primaer") or {}
    if primaer.get("name") and not any(
            k in str(primaer.get("rolle") or "").casefold() for k in KEIN_CHEF):
        return eintrag(primaer.get("name"), primaer.get("rolle"))

    chefs = [p for p in personen if _ist_chef(p.get("rolle"))]
    if chefs:
        return eintrag(chefs[0].get("name"), chefs[0].get("rolle"))
    return firma.get("gf_name_liste", "")


def _entscheider_zeilen(firma: dict, leads: list) -> list:
    """Alle Personen einer Firma - aus dem Firmensatz plus Lauf-Leads."""
    zeilen = []
    gesehen = set()
    for person in firma.get("entscheider") or []:
        name = person.get("name") or ""
        if not name or name.lower() in gesehen:
            continue
        gesehen.add(name.lower())
        zeilen.append({
            "name": name, "vorname": person.get("vorname", ""),
            "nachname": person.get("nachname", ""),
            "rolle": person.get("rolle", ""),
            "email": person.get("email", ""),
            "email_art": "persoenlich" if person.get("email") else "",
            "telefon": person.get("telefon", ""),
            "linkedin": person.get("linkedin"),
            "quelle": person.get("quelle", ""),
            "status": person.get("status", "")})
    for lead in leads:
        name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip()
        if lead.get("source") == "info@" or not name:
            continue      # info@ ist keine Person - steht als email_allgemein
        if name.lower() in gesehen:
            for zeile in zeilen:
                if zeile["name"].lower() != name.lower():
                    continue
                if not zeile["email"] and lead.get("email"):
                    zeile["email"] = lead["email"]
                    zeile["email_art"] = "persoenlich"
                    zeile["status"] = zeile["status"] or "mail_geprueft"
                # Was Dropcontact mit der Adresse mitgeschickt hat, fuellt
                # nur LEERE Felder: eine vorhandene Nummer aus dem
                # Impressum bleibt stehen (Olivers Regel, nichts wird
                # ueberschrieben).
                if not zeile.get("telefon") and lead.get("phone"):
                    zeile["telefon"] = lead["phone"]
                if not zeile.get("linkedin") and lead.get("linkedin"):
                    zeile["linkedin"] = lead["linkedin"]
            continue
        gesehen.add(name.lower())
        zeilen.append({"name": name, "vorname": lead.get("first_name", ""),
                       "nachname": lead.get("last_name", ""),
                       "rolle": lead.get("title", ""),
                       "email": lead.get("email", ""),
                       "email_art": "persoenlich",
                       "telefon": lead.get("phone", ""),
                       "linkedin": lead.get("linkedin") or None,
                       "quelle": lead.get("source", ""),
                       "status": "mail_geprueft"})
    zeilen.sort(key=lambda z: rank_role(z.get("rolle")))
    return zeilen


def _it_profil(firma: dict) -> tuple:
    """(yes/no/not_checked, Grund) - das IT-Profil-Urteil einer Firma.

    Geurteilt wird in den Laeufen anhand der Firmen-Webseite (Regel vom
    31.08.2026, AGENTS.md: eigene Software, Branchenprodukt, Partner
    fremder Produkte und Sicherheits-Haeuser gehoeren nicht dazu). Wer
    kein Urteil hat, bleibt "not_checked" - genau wie bei der
    Automatisierungs-Pruefung wird nichts geraten.
    """
    passt = firma.get("profil_passt")
    if passt is None:
        return "not_checked", ""
    grund = firma.get("profil_grund") or firma.get("profil_typ") or ""
    return ("yes" if passt else "no"), grund


def _eligibility(firma: dict, personen: list, profil=None,
                 schluessel: str = STANDARD) -> tuple:
    """(campaign_eligible, grund) - streng nach Olivers Auftrag Punkt 16.

    profil: the judgement (yes / no / not_checked) of the profile the
    campaign is for, schluessel its key. Left out, it is the IT one - the
    database's campaign column is the IT campaign's (16.12.2026). The zone
    export of another profile passes that profile's own judgement.
    """
    automation = firma.get("offers_automation_services") or "not_checked"
    if automation == "yes":
        return 0, "automation_provider"
    if automation == "uncertain":
        return 0, "automation_uncertain"
    if automation == "not_checked":
        return 0, "automation_not_checked"
    # Das IT-Profil zaehlt hier genauso streng (Jira AP-221, 23.09.2026):
    # die Zonen-Listen filtern es laengst, die Datenbank tat es nicht.
    if profil is None:
        profil, _ = _it_profil(firma)
    if profil == "no":
        return 0, f"{schluessel}_profile_no"
    if profil == "not_checked":
        return 0, f"{schluessel}_profile_not_checked"
    if not personen:
        return 0, "no_decision_maker"
    if not any(p.get("email") and p.get("status") == "mail_geprueft"
               for p in personen):
        return 0, "personal_decision_maker_email_missing"
    return 1, ""


def campaign_eligibility(firma: dict, personen: list, profil: str,
                         schluessel: str) -> tuple:
    """The campaign gate for one profile's campaign, with that profile's
    judgement - for the zone export of a profile other than IT."""
    return _eligibility(firma, personen, profil, schluessel)


def _completeness(firma: dict, personen: list) -> int:
    punkte = (
        bool(firma.get("name")),
        bool(firma.get("plz") or firma.get("ort") or firma.get("address")),
        bool(firma.get("website")),
        bool(firma.get("categories")),
        bool(personen),
        any(p.get("email") for p in personen),
        (firma.get("offers_automation_services") or "not_checked")
        != "not_checked",
    )
    return round(100 * sum(punkte) / len(punkte))


def bauen(daten_dir=".") -> dict:
    """Master-Datenbank frisch aus den Dateien bauen. Gibt Zahlen zurueck."""
    daten_dir = Path(daten_dir)
    firmen: dict = {}
    herkuenfte: dict = {}
    # Nur nachgeschlagen, nie abgefragt: ein Neubau darf nicht an einem
    # fremden Dienst haengen. Gefuellt wird der Speicher getrennt mit
    # werkzeuge/bundesland-fuellen.py.
    plz_speicher = bundesland_speicher(daten_dir)

    for ordner, pfad in _sammlungen(daten_dir):
        zeit = _zeit(pfad)
        it_ordner = profile_of_folder(ordner) == STANDARD
        for firma in _json_liste(pfad):
            kennung = _kennung(firma)
            if not kennung:
                continue
            satz = firmen.setdefault(kennung, {"categories": []})
            _firma_uebernehmen(satz, firma)
            if it_ordner:
                _it_urteil_uebernehmen(satz, firma, (zeit, ordner))
            quellen = firma.get("quellen") or (
                [firma["quelle"]] if firma.get("quelle") else ["?"])
            for quelle in quellen:
                herkuenfte.setdefault(kennung, []).append(
                    (str(quelle).split("+")[0], f"sammlung:{ordner}", zeit,
                     firma))

    for lauf, pfad in _lauf_ordner(daten_dir):
        zeit = _zeit(pfad)
        leads = _leads_je_firma(pfad)
        it_ordner = profile_of_folder(lauf) == STANDARD
        for firma in _json_liste(pfad):
            kennung = _kennung(firma)
            if not kennung:
                continue
            satz = firmen.setdefault(kennung, {"categories": []})
            firmen_leads = leads.get(str(firma.get("domain") or "").lower(), [])
            _firma_uebernehmen(satz, {**firma, "leads": firmen_leads})
            if it_ordner:
                _it_urteil_uebernehmen(satz, firma, (zeit, lauf))
            herkuenfte.setdefault(kennung, []).append(
                ("lauf", f"lauf:{lauf}", zeit, firma))

    # Pool-Klassifikation (Phase 2, 20.08.2026) einmischen: das dort
    # gespeicherte Automatisierungs-Urteil gilt fuer jede Firma, die aus
    # keinem Lauf ein eigenes (neueres) Urteil mitbringt.
    from pipeline.automation_klassifikation import laden as _klass_laden
    for kennung, urteil in _klass_laden(daten_dir).items():
        satz = firmen.get(kennung)
        if satz is not None and not satz.get("offers_automation_services"):
            for feld in ("offers_automation_services",
                         "automation_check_reason", "automation_checked_at"):
                satz[feld] = urteil.get(feld, "")

    # Die bleibenden Firmen-IDs. Der Stamm wird dabei NICHT neu gebaut -
    # er ueberlebt jeden Neubau, genau wie die Historie. Zusammengefasst
    # wird hier nichts: eine kennung = eine firma_uid, ein Zusammenlegen
    # passiert nur von Hand ueber set_alias().
    #
    # WO der Stamm liegt, entscheidet pipeline/stamm_speicher - seit dem
    # 03.11.2026 (Phase 6, Schritt 3) ist das Postgres.
    #
    # Hier steht der Umschalter und bei der Historie (oben) nicht, und
    # das hat einen Grund: diese Stelle ERZEUGT Nummern, die andere liest
    # nur Anzeige-Spalten. Schriebe bauen() weiter nach stamm.db, waehrend
    # Postgres die Wahrheit ist, dann entstuenden Nummern in zwei
    # Buechern - und das faellt niemandem auf, weil beide dieselbe Formel
    # benutzen. Erst eine von Hand gemachte Zusammenlegung wuerde fehlen,
    # und genau die laesst sich nicht nachrechnen.
    #
    # Preis, bewusst bezahlt: ein Neubau braucht ab jetzt ein laufendes
    # Postgres. Ab Schritt 4 braucht er es sowieso, weil die Firmen dann
    # dort landen - der Preis kommt also nur einen Schritt frueher.
    from pipeline.stamm_speicher import modul as _stamm
    uids = _stamm().uids_fuer(daten_dir, firmen.keys())

    # Seit dem 05.11.2026 (Phase 6, Schritt 4b) legt nicht diese Funktion
    # ab, sondern pipeline/firmen_schreiben - und WOHIN entscheidet
    # pipeline/firmen_speicher, dieselbe Stelle, die auch das Lesen
    # waehlt. Zwei Schalter koennten auseinanderlaufen, und dann kaeme
    # die Liste fuer Oliver vom vorletzten Bau, ohne Fehlermeldung.
    #
    # Die 743 Zeilen Geschaeftsregeln darueber sind unberuehrt: hier
    # wechselt nur, wer die fertigen Zeilen ablegt.
    #
    # `jetzt` ist zugleich der Stempel dieses Baus. In Postgres koennen
    # Firmen nicht geloescht werden (die Historie zeigt mit ON DELETE
    # RESTRICT auf sie), also merkt sich jede Zeile, welcher Bau sie
    # geschrieben hat, und der Export nimmt nur den letzten. Ohne das
    # wuerde eine herausgefallene Firma im Export wieder auftauchen.
    from pipeline import firmen_schreiben

    jetzt = datetime.now().isoformat(timespec="seconds")
    schreiber = firmen_schreiben.oeffnen(jetzt, daten_dir)

    # Die bezahlten Adressen der Zonen-Laeufe kommen aus ihren eigenen
    # Ergebnisdateien (siehe _zonen_dropcontact_leads) - kein Werkzeug von
    # Hand mehr dazwischen.
    zonen_leads = _zonen_dropcontact_leads(daten_dir)

    for kennung, firma in firmen.items():
        personen = _entscheider_zeilen(
            firma, (firma.get("leads") or []) + zonen_leads.get(kennung, []))
        eligible, grund = _eligibility(firma, personen)
        ceo_owner = _ceo_owner(firma, personen)
        allgemein = firma.get("vorhandene_email", "")
        for lead in firma.get("leads") or []:
            if lead.get("source") == "info@":
                allgemein = allgemein or lead.get("email", "")
        it_profil, it_profil_grund = _it_profil(firma)
        uid = uids[kennung]
        schreiber.firma({
            "firma_uid": uid,
            "kennung": kennung,
            "name": firma.get("name", ""),
            "domain": firma.get("domain", ""),
            "website": firma.get("website", ""),
            "strasse": _strasse(firma.get("address")),
            "plz": firma.get("plz", ""),
            "ort": stadt(firma),
            "bundesland": bundesland_nachschlagen(firma.get("plz"),
                                                  plz_speicher),
            "telefon": firma.get("telefon", ""),
            "email_allgemein": allgemein,
            "sektor": ", ".join(
                str(k) for k in (firma.get("categories") or [])[:5]),
            "keywords": ", ".join(
                str(k) for k in firma.get("categories") or []),
            "beschreibung": firma.get("beschreibung", ""),
            "mitarbeiter": firma.get("mitarbeiter", ""),
            "ceo_owner": ceo_owner,
            "offers_automation_services":
                firma.get("offers_automation_services") or "not_checked",
            "automation_check_reason":
                firma.get("automation_check_reason", ""),
            "automation_checked_at": firma.get("automation_checked_at", ""),
            "it_profil": it_profil,
            "it_profil_grund": it_profil_grund,
            "campaign_eligible": eligible,
            "ineligibility_reason": grund,
            "completeness": _completeness(firma, personen),
            "created_at": jetzt,
            "updated_at": jetzt,
            "last_enriched_at": firma.get("automation_checked_at") or "",
        })
        for provider, herkunft, zeit, roh in herkuenfte.get(kennung, []):
            schreiber.quelle(uid, {
                "provider": provider, "herkunft": herkunft,
                "collected_at": zeit,
                "felder": json.dumps(roh, ensure_ascii=False)})
        for person in personen:
            schreiber.person(uid, {
                "name": person["name"], "vorname": person["vorname"],
                "nachname": person["nachname"], "rolle": person["rolle"],
                "email": person["email"], "email_art": person["email_art"],
                "telefon": person.get("telefon", "") or "",
                "linkedin": person["linkedin"], "quelle": person["quelle"],
                "status": person["status"],
                "bereich": bereich_aus_rolle(person["rolle"]),
                "created_at": jetzt})

    return schreiber.fertig()


# ------------------------------------------------------------------ Export

KOPF_FIRMEN = [
    # Olivers Liste faengt mit "ID" an. Ohne sie im Export wuerde die
    # ID nur in der Datenbank stehen, und die zwei Uebergabewege
    # (Excel heute, Postgres spaeter) sagten Verschiedenes ueber
    # dieselbe Firma - genau das Auseinanderlaufen, gegen das firma_uid
    # gebaut wurde (Entscheidung Dafina 08.09.2026).
    "ID",
    # "Branche" und "www" statt "Sektor" und "Webseite": Olivers eigene
    # Bezeichnungen aus seiner Feldliste (Entscheidung Dafina 08.09.2026,
    # Variante 3 - nur die echten Abweichungen werden uebernommen,
    # Schreibweisen wie Straße/Strasse bleiben wie sie sind).
    # Nur der Spaltenname aendert sich, der Inhalt kommt unveraendert
    # aus companies.sektor bzw. companies.website.
    "Daten-Ursprung (woher/von wem, wann)", "Branche", "Firma",
    "Kurzbeschreibung",
    "Selektions-Keywords", "Mitarbeiterzahl", "CEO/Inhaber", "Straße",
    "Ort", "PLZ", "Bundesland", "Land", "Tel", "E-Mail (allgemein)",
    "www",
]
_AE = ("A", "B", "C", "D", "E")

# Olivers Liste sieht Entscheider A-E vor, also fuenf Spalten. Gespeichert
# werden trotzdem alle - es gibt Firmen mit acht Personen. Wird jemand
# nicht mehr exportiert, sagt "Weitere Entscheider" wie viele es sind,
# damit niemand die Liste fuer vollstaendig haelt.
KOPF_WEITERE = ["Weitere Entscheider"]

# Die drei Gruppen aus historie.db. Sie stehen bewusst NICHT in der
# companies-Tabelle: die wird bei jedem Lauf neu gebaut, diese Angaben
# duerfen das ueberleben (Entscheidung Dafina 28.08.2026, Weg A).
KOPF_HISTORIE = [
    "Rausgegeben an (Name, Art, Datum)",
    "1. Kontakt", "2. Kontakt", "3. Kontakt",
    "Opt-Out (Datum, Weg)",
]

KOPF_SYSTEM = ["Automatisierungs-Anbieter", "IT-Profil", "Kampagnenfähig",
               "Ausschlussgrund", "Vollständigkeit %",
               "Zuletzt angereichert"]


def _kontakt_text(kontakt: dict) -> str:
    """Olivers "1./2./3. Kontakt" als ein lesbares Feld."""
    teile = [kontakt.get("produkt"), kontakt.get("durch_wen"),
             kontakt.get("weg"), kontakt.get("resultat"),
             kontakt.get("datum"), kontakt.get("absender_email")]
    return ", ".join(str(t) for t in teile if t)


def _historie_spalten(eintrag: dict) -> list:
    """Fuenf Spalten je Firma - leer, solange nichts passiert ist."""
    eintrag = eintrag or {}
    uebergaben = "; ".join(
        ", ".join(str(t) for t in (u.get("name"), u.get("art_der_person"),
                                   u.get("datum")) if t)
        for u in eintrag.get("uebergaben") or [])

    nach_nummer = {k.get("nummer"): k for k in eintrag.get("kontakte") or []}
    kontakte = [_kontakt_text(nach_nummer[n]) if n in nach_nummer else ""
                for n in (1, 2, 3)]

    opt_out = eintrag.get("opt_out") or {}
    opt_text = ", ".join(str(t) for t in (opt_out.get("datum"),
                                          opt_out.get("weg")) if t)
    return [uebergaben] + kontakte + [opt_text]


def export_excel(daten_dir=".", ziel=None):
    """Ein Blatt, eine Zeile je Firma, Entscheider A-E (Olivers Spalten)."""
    import openpyxl

    from pipeline import firmen_lesen

    daten_dir = Path(daten_dir)
    bauen(daten_dir)
    # Seit dem 05.11.2026 (Phase 6, Schritt 4a) entscheidet
    # pipeline/firmen_lesen, aus welcher Ablage gelesen wird - dieselben
    # Zeilen, dieselbe Reihenfolge, nur eine Stelle fuer die Wahl.
    # Vorher stand hier ein sqlite3.connect auf master.db, und daneben
    # drei weitere in den Zonen-Werkzeugen: vier Stellen, die alle
    # dasselbe fragten und alle einzeln haetten umgestellt werden
    # muessen.
    firmen = firmen_lesen.oeffnen(daten_dir)

    wb = openpyxl.Workbook()
    blatt = wb.active
    blatt.title = "Firmen-Master"
    kopf = list(KOPF_FIRMEN)
    for buchstabe in _AE:
        # Olivers eigene Bezeichnungen (Dafina 08.09.2026). NUR die
        # Ueberschrift aendert sich. "(fuer welches Produkt)" ist Teil
        # SEINES Feldnamens - geliefert wird weiterhin genau das, was
        # bisher unter "Bereich" stand: der Bereich der Person aus ihrer
        # Rolle (pipeline/bereich.py). Ein Produkt wird nicht erfunden.
        kopf += [f"{buchstabe}) Entscheider-Bereich (für welches Produkt)",
                 f"{buchstabe}) Name",
                 f"{buchstabe}) Entscheider-Position", f"{buchstabe}) Tel",
                 f"{buchstabe}) E-Mail"]
    kopf += KOPF_WEITERE + KOPF_HISTORIE + KOPF_SYSTEM
    blatt.append(kopf)

    # BEWUSST noch historie_db (SQLite), nicht historie_speicher wie in
    # pipeline/config.py. Entscheidung vom 03.11.2026 (Phase 6, Schritt 2):
    #
    #   bauen() laeuft an 76 Stellen in den Tests und in vier Werkzeugen
    #   (jeder Zonen-Export). Ein Pflicht-Postgres hier hiesse: kein
    #   Listen-Bau mehr ohne laufende Datenbank. Das ist Schritt 4, wo
    #   master.db ganz verschwindet - nicht dieser Schritt. Dafina:
    #   "bone kadal hap pas hapi".
    #
    # Der SCHUTZ haengt nicht hieran. Gesperrt wird ueber
    # pipeline/config.py, und das liest Postgres. Diese Spalten hier sind
    # Olivers Anzeige - und seine Ansicht public.datawarehouse rechnet
    # sie in Postgres selbst aus, aus denselben Zeilen.
    #
    # Festgehalten von
    # tests/test_historie_db.py::test_master_db_liest_die_historie_noch_aus_sqlite,
    # damit das eine Entscheidung bleibt und nicht zu einem Versehen wird.
    from pipeline.historie_db import historie as _historie
    verlauf = _historie(daten_dir)

    for firma in firmen.alle(firmen_lesen.NAME):
        quellen = firmen.quellen(firma)
        datenquelle = "; ".join(
            f"{q['provider']} ({q['herkunft']}, {q['collected_at'] or '?'})"
            for q in quellen[:4]) + (" …" if len(quellen) > 4 else "")
        personen = firmen.personen(firma)
        zeile = [
            firma["firma_uid"],
            datenquelle, firma["sektor"], firma["name"],
            firma["beschreibung"] or "", firma["keywords"],
            firma["mitarbeiter"] or "", firma["ceo_owner"], firma["strasse"],
            firma["ort"], firma["plz"], firma["bundesland"] or "",
            firma["land"], firma["telefon"], firma["email_allgemein"],
            firma["website"],
        ]
        for nummer in range(len(_AE)):
            if nummer < len(personen):
                p = personen[nummer]
                zeile += [p["bereich"] or "", p["name"], p["rolle"],
                          p["telefon"] or "", p["email"]]
            else:
                zeile += ["", "", "", "", ""]
        zusatz = len(personen) - len(_AE)
        zeile += [str(zusatz) if zusatz > 0 else ""]
        zeile += _historie_spalten(verlauf.get(firma["kennung"]))
        zeile += [firma["offers_automation_services"],
                  firma["it_profil"],
                  "ja" if firma["campaign_eligible"] else "nein",
                  firma["ineligibility_reason"],
                  firma["completeness"], firma["last_enriched_at"]]
        blatt.append(zeile)

    firmen.schliessen()
    ziel = Path(ziel) if ziel else daten_dir / "firmen-master.xlsx"
    wb.save(ziel)
    return ziel
