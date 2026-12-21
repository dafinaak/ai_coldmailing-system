"""The profiles a firm is judged against, as data (phase 5, 21.12.2026).

Plan: docs/lead-engine-faza5-plan-2026-12-21.md, V5, approved by Dafina on
21.12.2026.

A profile is a row of the table industry_profile: its name, the OSM tags
and Overture categories that bring a firm to it, the words that say "no" by
themselves, the question for the AI, and the description the first stage's
language model compares a home page with. Every version is a row of its
own; a version is never changed once it was written. A new rule is a new
version, and the judgments of the older one stay (profile_result keeps the
version it was made with).

Version 1 is the old chain's profiles, copied word for word:

- the question of each profile: SYSTEM_PROMPT (IT) of pipeline/
  branchen_filter.py, PROZESS_SYSTEM_PROMPT and BERATUNG_SYSTEM_PROMPT of
  pipeline/zielgruppen.py; the automation check: WETTBEWERBER_SYSTEM;
- the hard rules of branchen_filter.harter_ausschluss (a branch in the
  name; a foreign trade in the name or the categories) and the hint for
  firms a directory lists as software makers (software_hinweis);
- the OSM tags and Overture categories of pipeline/zielgruppen.py.

They are copies, not imports: the Lead Engine's image has no pipeline/, and
a profile is data. tests/test_lead_engine_profiles.py compares the copies
with the old chain: when the old chain changes, the test fails, and Dafina
decides whether the Lead Engine takes the change as a new version.

The automation check is a profile of its own, not_automation_provider: its
"yes" means the firm does NOT sell automation itself, the name phase 2 gave
the old chain's judgments (lead_engine/history_import.py). Only "yes" may
go into a campaign.

The description for the language model (first stage, V7) is new: the old
chain had no such stage. Its threshold is empty until it was measured on
the old judgments (classify.measure); set_threshold() sets it, with the
model it was measured with, and moves no judgment already made.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from typing import Optional

from sqlalchemy import text

AUTOMATION = "not_automation_provider"
INDUSTRY = ("it", "prozess", "unternehmensberater")
KEYS = (*INDUSTRY, AUTOMATION)
# The fields that make a version; a stored row must have exactly these.
DEFINING = ("kind", "name", "osm_tags", "overture_categories",
            "overture_exclude", "rules", "ai_question", "description",
            "automation_check")


class ProfileRefused(RuntimeError):
    """A profile that is not as its version says, or not known."""


@dataclass(frozen=True)
class Profile:
    key: str
    version: int
    kind: str
    name: str
    ai_question: str
    description: str
    osm_tags: list = field(default_factory=list)
    overture_categories: list = field(default_factory=list)
    overture_exclude: list = field(default_factory=list)
    rules: dict = field(default_factory=dict)
    automation_check: bool = False
    # Set in the database once measured; not part of the version.
    embedding_model: Optional[str] = None
    embedding_threshold: Optional[float] = None
    threshold_set_at: Optional[datetime] = None
    threshold_note: Optional[str] = None

    def defining(self) -> dict:
        found = asdict(self)
        return {name: found[name] for name in DEFINING}


# ----------------------------------------------------- version 1: copies

# branchen_filter._NIEDERLASSUNG: Oliver's "only the head office".
BRANCH_WORDS = ["niederlassung", "filiale", "zweigstelle",
                "zweigniederlassung", "standort"]

# branchen_filter._FREMD: a firm whose name or categories hold one of these
# is not judged by the AI (from the real list of errors, 30.07.2026).
FOREIGN_WORDS = [
    "zeitarbeit", "personaldienst", "personalmanagement", "immobilien",
    "lebensmittel", "biomarkt", "supermarkt", "spielwaren", "spielzeug",
    "möbel", "verlag", "buchhandlung", "reinigung", "gebäudeservice",
    "baufinanzier", "finanzberat", "versicherung", "steuerberat",
    "buchhaltungs", "coworking", "arzt", "ärzt", "klinik", "augenlaser",
    "zahn", "apotheke", "restaurant", "café", "hotel", "friseur",
    "fitness", "schule", "kindergarten", "bäckerei", "metzger",
    "autohaus", "kfz", "reifen", "grosshändler", "großhändler",
    "einzelhandel", "baumarkt", "garten", "veranstaltungsservice",
    "eventmanagement", "reisebüro", "logistik", "spedition",
]

# branchen_filter._EIGENE_SOFTWARE: categories that give the AI the hint
# below - a hint, not a judgment (Dafina, 03.09.2026: the page decides).
SOFTWARE_CATEGORY_WORDS = [
    "softwareentwickl", "softwarehersteller", "software-hersteller",
    "softwareanbieter", "software-anbieter", "softwarehaus",
    "softwarevertrieb", "software-vertrieb", "software publisher",
    "software development", "schulungsinstitut für software",
]

SOFTWARE_HINT = (
    "Hinweis: Das Verzeichnis führt die Firma als Softwareentwickler/"
    "-hersteller. Prüfe am Webseitentext besonders, ob sie EIGENE "
    "Software oder Softwareentwicklung anbietet - dann passt = false, "
    "auch mit Support. Zeigt die Webseite nur klassische IT-Betreuung "
    "ohne eigenes Produkt, gilt die Webseite.")

# branchen_filter.firma_bewerten: the page's text, cut at this many
# characters, as the old chain sends it.
TEXT_CHARS = 3500

IT_QUESTION = """Du prüfst, ob eine Firma zum Zielprofil einer
B2B-Kampagne passt. Antworte AUSSCHLIESSLICH mit einem JSON-Objekt:
{"passt": true|false, "typ": "<kurze Einordnung>", "grund": "<ein Satz>"}

ZIELPROFIL (passt = true), nur wenn die Firma als Dienstleister die IT
ihrer Geschäftskunden betreut:
- IT-Dienstleister, IT-Systemhaus, IT-Service, IT-Support
- typische Merkmale: Betreuung/Wartung von IT-Infrastruktur, Netzwerke,
  Server, Arbeitsplätze, Managed Services, IT-Betreuung für Firmen

AUSSCHLÜSSE (passt = false), auch wenn "IT" im Namen steht:
- reiner Computerhandel: Verkauf von Hardware oder Software als Ware
- Firmen mit EIGENER Software oder mit Software-Entwicklung als
  Angebot: Entwickler, Hersteller, Anbieter eines eigenen Produkts,
  ebenso Auftrags-/Individualentwicklung für Kunden - AUCH dann, wenn
  sie zusätzlich Support, Wartung oder Schulung anbieten
- Anbieter eines Branchen-/Nischenprodukts (Software für Steuerkanzleien,
  Kirchen, Arztpraxen, CAD, Logistik und Ähnliches)
- Beratungs- und Vertriebspartner eines FREMDEN Produkts (Salesforce-,
  SAP-, DATEV-Partner, ERP-/CRM-Einführung): das ist Projektgeschäft am
  Produkt, keine laufende IT-Betreuung
- Firmen, deren Angebot im Kern IT-Sicherheit ist (Security-Beratung,
  Pentest, Schwachstellenscan, ISMS/ISO 27001, NIS-2, externer ISB/CISO)
  - auch wenn "Managed IT" als Nebenpunkt daneben steht
- Rechenzentren, Colocation
- reine Elektro-/Leitungs-Installationsunternehmen
- Hoster, Webhosting, Internet-Provider, Internet-Dienstleister
- Firmen, die SELBST Automationen anbieten (Prozessautomatisierung,
  Workflow-Automation, RPA, Systemintegration als Automations-Angebot,
  KI-Automatisierung) - das sind Wettbewerber
- Webdesign-/Marketing-/Werbeagenturen ohne IT-Betreuung
- alles Branchenfremde (Handel, Handwerk, Beratung, Medizin, Bildung ...)

AUSDRÜCKLICH DRIN, damit die Regeln oben keine echten Systemhäuser
mitreißen:
- laufende Betreuung von Microsoft 365, Cloud-Arbeitsplätzen, Servern,
  Netzwerken und Endgeräten - das ist normales IT-Betreuungsgeschäft,
  auch wenn dabei fremde Produkte eingerichtet und gepflegt werden

Im Zweifel passt = false. Sei streng: Nur klar erkennbare
IT-Dienstleister mit Betreuungsgeschäft bekommen true."""

PROZESS_QUESTION = """Du prüfst, ob eine Firma zum Zielprofil einer
B2B-Kampagne passt. Antworte AUSSCHLIESSLICH mit einem JSON-Objekt:
{"passt": true|false, "typ": "<kurze Einordnung>", "grund": "<ein Satz>"}

ZIELPROFIL (passt = true), nur wenn die Firma andere Unternehmen zu
ihren Arbeitsabläufen berät:
- Prozessberatung, Prozessoptimierung, Prozessmanagement
- Organisationsberatung, Aufbau- und Ablauforganisation
- Geschäftsprozessanalyse, Prozessaufnahme, Prozessdokumentation
- REFA-Beratung, Arbeitsstudium, Zeitwirtschaft, Arbeitsplatzgestaltung
- Lean-, Kaizen- und KVP-Beratung, Wertstromanalyse
- typische Merkmale: Analyse und Verbesserung der Abläufe BEIM KUNDEN,
  als Beratungsleistung

AUSSCHLÜSSE (passt = false), auch wenn "Prozess" im Namen steht:
- reine Schulung und Weiterbildung: Seminare, Trainings, Zertifikate,
  Coaching-Angebote ohne Beratung im Betrieb
- reine Strategie-, Management- oder Nachfolgeberatung ohne Arbeit an
  den Abläufen
- Firmen mit EIGENER Software oder Software-Entwicklung als Angebot:
  Prozess-/Workflow-/BPM-Software, Hersteller, Anbieter eines eigenen
  Produkts - AUCH dann, wenn sie zusätzlich beraten
- Beratungs- und Vertriebspartner eines FREMDEN Produkts (SAP-, Signavio-,
  Camunda-Partner und Ähnliches): das ist Projektgeschäft am Produkt
- Firmen, die SELBST Automationen anbieten (Prozessautomatisierung,
  Workflow-Automation, RPA, KI-Automatisierung) - das sind Wettbewerber
- Personalberatung, Zeitarbeit, Recruiting
- Steuerberatung, Wirtschaftsprüfung, Rechtsberatung
- Qualitätsmanagement allein als Zertifizierung (ISO-Audit, Zertifizierer)
- Marketing-, Werbe- und Webagenturen
- alles Branchenfremde (Handel, Handwerk, Medizin, Bildung ...)

AUSDRÜCKLICH DRIN, damit die Regeln oben keine echten Prozessberater
mitreißen:
- Beratung, die neben den Abläufen auch die Organisation, die Kennzahlen
  oder die Einführung von Standards begleitet - solange die Arbeit an den
  Abläufen des Kunden der Kern bleibt
- Einzelberater und kleine Büros: Größe entscheidet nicht

Im Zweifel passt = false. Sei streng: Nur klar erkennbare
Prozess- und Organisationsberatung bekommt true."""

BERATUNG_QUESTION = """Du prüfst, ob eine Firma zum Zielprofil einer
B2B-Kampagne passt. Antworte AUSSCHLIESSLICH mit einem JSON-Objekt:
{"passt": true|false, "typ": "<kurze Einordnung>", "grund": "<ein Satz>"}

ZIELPROFIL (passt = true), nur wenn die Firma andere Unternehmen zu
ihrem Geschäft berät:
- Unternehmensberatung, Managementberatung, Strategieberatung
- Organisations- und Prozessberatung, Restrukturierung, Sanierung
- Nachfolge- und Unternehmensnachfolgeberatung
- Vertriebs-, Marketing- und Wachstumsberatung FÜR Unternehmen
- Controlling- und Finanzberatung FÜR Unternehmen (nicht für Private)
- typische Merkmale: Beratung als Dienstleistung, Kunden sind Firmen

AUSSCHLÜSSE (passt = false), auch wenn "Beratung" im Namen steht:
- Rechtsberatung, Anwaltskanzlei, Notariat
- Steuerberatung, Wirtschaftsprüfung, Buchhaltung
- Personalberatung, Recruiting, Zeitarbeit, Headhunting
- Finanzberatung oder Versicherungsvermittlung FÜR PRIVATKUNDEN:
  Vermögensanlage, Altersvorsorge, Baufinanzierung, Versicherungen
- reine Schulung und Weiterbildung: Seminare, Trainings, Zertifikate
- Coaching für Privatpersonen, Lebens- und Karriereberatung
- Firmen mit EIGENER Software oder Software-Entwicklung als Angebot
- IT-Dienstleister, IT-Beratung, Systemhäuser
- Firmen, die SELBST Automationen anbieten (Prozessautomatisierung,
  Workflow-Automation, RPA, KI-Automatisierung) - das sind Wettbewerber
- Marketing-, Werbe- und Webagenturen ohne Unternehmensberatung
- Immobilien-, Energie- und Reiseberatung
- Vertriebspartner oder Franchise-Systeme (Amway und Ähnliches)
- alles Branchenfremde (Handel, Handwerk, Medizin, Bildung ...)

Im Zweifel passt = false. Sei streng: Nur klar erkennbare
Unternehmensberatung für Firmenkunden bekommt true."""

AUTOMATION_QUESTION = """Du prüfst EINE Frage: Bietet diese Firma selbst
Geschäftsprozess-Automatisierung oder KI-Lösungen als LEISTUNG für
Kunden an?

"automation" NUR, wenn die Firma solche Leistungen erkennbar ANBIETET:
- Prozessautomatisierung, Workflow-Automatisierung, Geschäftsprozess-
  Automatisierung, RPA, Hyperautomation
- KI-Lösungen, KI-Beratung, KI-Implementierung als Dienstleistung,
  KI-Agenten, Chatbots, "Prozesse intelligent automatisieren"
- Automatisierungs-Beratung oder -Umsetzung für Kunden (z.B. mit n8n,
  Make, Zapier, Power Automate)
- Digitalisierungs-Projekte mit ausdrücklichem Automatisierungs-Angebot
  ("Abläufe automatisieren", "Papierlose Prozesse", Workflow-Systeme)
- Geschäftsprozess-Integration/EDI-Orchestrierung NUR, wenn die Firma
  sie selbst ausdrücklich als (Business Process) Automation vermarktet -
  gewöhnliche Systemintegration ohne dieses Versprechen zählt NICHT

"keine_automation" bei:
- reiner IT-Betreuung: Managed Services, Support, Wartung, Netzwerk/
  Server-Betrieb, Hardware, Security-Betrieb, Backup, Cloud-Migration
- INDUSTRIE-Automatisierung: Steuerungstechnik, SPS/PLC, Maschinen-,
  Fertigungs- oder Gebäudeautomation - andere Branche, kein Wettbewerber
- Software-PRODUKTEN, die Automatisierungs-/KI-Funktionen nur ENTHALTEN
  (z.B. ein CAD-, Logistik- oder Branchenprodukt "mit KI") - solange die
  Firma keine Automatisierungs-DIENSTLEISTUNG verkauft
- blossen Erwähnungen wie "automatisierte Backups", "automatisches
  Monitoring" oder intern genutzter Automatisierung

"unsicher" bei zu wenig oder mehrdeutiger Information. Rate NICHT.

Antworte AUSSCHLIESSLICH mit:
{"einstufung": "automation" | "keine_automation" | "unsicher",
 "belege": "<Zitat/Stichwort von der Seite oder leer>"}"""

# The first stage's language model compares a home page with these (new in
# phase 5; the old chain had no such stage). Short, in the words a firm of
# the profile uses on its own page.
IT_DESCRIPTION = (
    "IT-Dienstleister und IT-Systemhaus: Betreuung und Wartung der IT von "
    "Unternehmen, Netzwerke, Server, Arbeitsplätze, Microsoft 365, Cloud, "
    "Managed Services, IT-Support und Helpdesk für Geschäftskunden.")
PROZESS_DESCRIPTION = (
    "Prozessberatung und Organisationsberatung für Unternehmen: Abläufe "
    "analysieren und verbessern, Prozessoptimierung, Prozessmanagement, "
    "Lean, KVP, REFA, Wertstromanalyse, Aufbau- und Ablauforganisation.")
BERATUNG_DESCRIPTION = (
    "Unternehmensberatung für Firmenkunden: Strategie, Management, "
    "Organisation, Restrukturierung, Nachfolge, Vertrieb, Controlling und "
    "Wachstum von Unternehmen.")
AUTOMATION_DESCRIPTION = (
    "Automatisierung von Geschäftsprozessen als Dienstleistung: Workflow-"
    "Automatisierung, RPA, KI-Lösungen und KI-Agenten für Kunden.")

_HARD_RULES = {"branch_words": BRANCH_WORDS, "foreign_words": FOREIGN_WORDS,
               "software_category_words": SOFTWARE_CATEGORY_WORDS,
               "software_hint": SOFTWARE_HINT, "text_chars": TEXT_CHARS}

VERSION_1 = (
    Profile(key="it", version=1, kind="industry", name="IT-Dienstleister",
            ai_question=IT_QUESTION, description=IT_DESCRIPTION,
            osm_tags=[["office", "it"]],
            overture_categories=["information_technology_company",
                                 "it_service_and_computer_repair",
                                 "software_development", "it_consultant"],
            overture_exclude=["mobile_phone_repair"],
            rules=_HARD_RULES, automation_check=True),
    Profile(key="prozess", version=1, kind="industry",
            name="Prozess- und Organisationsberater",
            ai_question=PROZESS_QUESTION, description=PROZESS_DESCRIPTION,
            osm_tags=[["office", "consulting"]],
            overture_categories=["business_consulting",
                                 "b2b_business_management_service"],
            overture_exclude=["b2b_executive_search_consultants",
                              "b2b_secretarial_service"],
            rules=_HARD_RULES, automation_check=True),
    Profile(key="unternehmensberater", version=1, kind="industry",
            name="Unternehmensberater",
            ai_question=BERATUNG_QUESTION, description=BERATUNG_DESCRIPTION,
            osm_tags=[["office", "consulting"]],
            overture_categories=["business_consulting",
                                 "b2b_business_management_service"],
            overture_exclude=["b2b_executive_search_consultants",
                              "b2b_secretarial_service"],
            rules=_HARD_RULES, automation_check=True),
    Profile(key=AUTOMATION, version=1, kind="automation",
            name="Kein Anbieter von Automatisierung (Wettbewerber-Prüfung)",
            ai_question=AUTOMATION_QUESTION,
            description=AUTOMATION_DESCRIPTION,
            rules={"text_chars": TEXT_CHARS}),
)

# Every version the code knows; a new version is added here, never
# changed in place.
DEFINED = {(profile.key, profile.version): profile for profile in VERSION_1}


# --------------------------------------------------------- the database

_COLUMNS = ("key, version, kind, name, osm_tags, overture_categories, "
            "overture_exclude, rules, ai_question, description, "
            "automation_check, embedding_model, embedding_threshold, "
            "threshold_set_at, threshold_note")


def _profile(row) -> Profile:
    return Profile(**row._asdict())


def ensure(connection) -> dict:
    """Every version the code knows is in the database, as the code has it.
    A missing one is written; one that is there and differs is refused: a
    version is never changed - a change is a new version. Returns how many
    were written and how many were there."""
    numbers = {"written": 0, "there": 0}
    for (key, version), profile in sorted(DEFINED.items()):
        row = connection.execute(text(
            f"SELECT {_COLUMNS} FROM industry_profile "
            "WHERE key = :key AND version = :version"),
            {"key": key, "version": version}).first()
        if row is None:
            values = profile.defining()
            connection.execute(text(
                "INSERT INTO industry_profile (key, version, kind, name, "
                "osm_tags, overture_categories, overture_exclude, rules, "
                "ai_question, description, automation_check) VALUES (:key, "
                ":version, :kind, :name, CAST(:osm_tags AS jsonb), "
                "CAST(:overture_categories AS jsonb), "
                "CAST(:overture_exclude AS jsonb), CAST(:rules AS jsonb), "
                ":ai_question, :description, :automation_check) "
                "ON CONFLICT (key, version) DO NOTHING"), {
                    **values, "key": key, "version": version,
                    **{name: json.dumps(values[name], ensure_ascii=False)
                       for name in ("osm_tags", "overture_categories",
                                    "overture_exclude", "rules")}})
            numbers["written"] += 1
            continue
        stored = _profile(row).defining()
        differs = sorted(name for name in DEFINING
                         if stored[name] != profile.defining()[name])
        if differs:
            raise ProfileRefused(
                f"profile {key} version {version} in the database differs "
                f"from the code in {', '.join(differs)}: a version is never "
                f"changed; a change of the rules is a new version")
        numbers["there"] += 1
    return numbers


def current(connection) -> dict:
    """{key: the newest version of each profile in the database}."""
    rows = connection.execute(text(
        f"SELECT DISTINCT ON (key) {_COLUMNS} FROM industry_profile "
        "ORDER BY key, version DESC")).all()
    return {row.key: _profile(row) for row in rows}


def load(connection, key, version) -> Profile:
    row = connection.execute(text(
        f"SELECT {_COLUMNS} FROM industry_profile WHERE key = :key "
        "AND version = :version"), {"key": key, "version": version}).first()
    if row is None:
        raise ProfileRefused(f"no profile {key} version {version}")
    return _profile(row)


def set_threshold(connection, key, version, model, threshold, note) -> None:
    """The first stage's threshold, measured with this model (Dafina's
    decision after classify.measure). Judgments made before stay as they
    are; the threshold only decides the judgments that come."""
    if not 0 < threshold < 1:
        raise ProfileRefused(f"a threshold lies between 0 and 1, not "
                             f"{threshold}")
    done = connection.execute(text(
        "UPDATE industry_profile SET embedding_model = :model, "
        "embedding_threshold = :threshold, threshold_set_at = :now, "
        "threshold_note = :note WHERE key = :key AND version = :version "
        "RETURNING id"), {"model": model, "threshold": threshold,
                          "now": datetime.now(timezone.utc), "note": note,
                          "key": key, "version": version}).first()
    if done is None:
        raise ProfileRefused(f"no profile {key} version {version}")
