#!/usr/bin/env python3
"""Eksport Excel per Zonen 32 (Herford) - Hapi 1.

Nje rresht per kontakt. Firmat pa vendimmarres marrin nje rresht me
fushat e personit bosh, qe asnje firma te mos zhduket nga pamja.

Kolonat jane ato qe i kerkoi Dafina me 21.08.2026, plus fushat e tjera
qe i kemi. Emri i dosjes mban vulen e kohes - asnje eksport i vjeter nuk
mbishkruhet.

Perdorimi:
    python werkzeuge/zona32-export.py            # vetem zona 32
    python werkzeuge/zona32-export.py --zone=30 --zielgruppe=unternehmensberater
    python werkzeuge/zona32-export.py --alle     # e gjithe baza

Per profile, with Overture (Overture plan, C4, 10.12.2026): --zielgruppe
(it, prozess, unternehmensberater; IT if left out) picks the profile's own
folders and puts the profile in the file name. The last column "Found By"
and the sheet "Sources" come from pipeline/zone_sources.py.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import zone_chain, zone_sources  # noqa: E402
from pipeline.dateiname import sicherer_teil  # noqa: E402
from pipeline.lauf_ordner import dated_runs, gehoert_zu  # noqa: E402
from pipeline.zielgruppen import ZIELGRUPPEN, zielgruppe  # noqa: E402

LEADQUELLEN = PROJEKT / "laeufe/leadquellen"

# Welche Zone exportiert wird - per --zone umschaltbar, damit derselbe
# Export fuer 32, 33 ... funktioniert statt fest verdrahtet zu sein.
ZONEN = {
    "32": {"plz": "plz-liste-oliver-zona32.txt",
           "laeufe": ["zona32-herford-2026-08-21",
                      "zona32-overpass-2026-08-21"],
           "name": "zona32-herford"},
    # Shtesa e MailCom-it eshte vrapim i vecante, por i kaloi te njejtat
    # kontrolle - prandaj hyn ketu, ndryshe do te dukej "not_checked".
    "33": {"plz": "plz-liste-oliver-zona33.txt",
           "laeufe": ["zona33-bielefeld-2026-08-25",
                      "zona33-mailcom-2026-08-28"],
           "name": "zona33-bielefeld"},
    "34": {"plz": "plz-liste-oliver-zona34.txt",
           "laeufe": ["zona34-kassel-2026-08-28",
                      "zona34-mailcom-2026-08-28"],
           "name": "zona34-kassel"},
}
ZONE = "32"
ZIELGRUPPE = zielgruppe("it")
for _a in sys.argv[1:]:
    if _a.startswith("--zone="):
        ZONE = _a.split("=", 1)[1]
    elif _a.startswith("--zielgruppe="):
        _schluessel = _a.split("=", 1)[1]
        if _schluessel not in ZIELGRUPPEN:
            sys.exit(f"Unknown profile {_schluessel!r} - known: "
                     f"{', '.join(ZIELGRUPPEN)}")
        ZIELGRUPPE = zielgruppe(_schluessel)

# Zonat 32-34 rrijne te shkruara me dore me siper, qe eksportet e vjetra
# te dalin saktesisht si me pare. Per zonat e reja (35 e tutje) dosjet
# gjenden vete: cdo vrapim i zones quhet "zona<NR>-<burimi>-<data>", pra
# nje burim i ri (Overpass, Gelbe Seiten) hyn ne eksport pa e prekur kete
# skedar. Ndryshe do te harrohej nje dosje dhe firmat e saj do te dilnin
# heshtazi si "not_checked".
if ZONE in ZONEN and ZIELGRUPPE.schluessel == "it":
    PLZ_LISTE = LEADQUELLEN / ZONEN[ZONE]["plz"]
    LAEUFE = [LEADQUELLEN / o for o in ZONEN[ZONE]["laeufe"]]
    NAME = ZONEN[ZONE]["name"]
else:
    from pipeline import zonen as _zonen
    try:
        _zone = _zonen.zone(ZONE, ZIELGRUPPE.schluessel)
    except KeyError as _gabim:
        sys.exit(str(_gabim))
    PLZ_LISTE = _zonen.plz_datei(ZONE, ZIELGRUPPE.schluessel)
    # Gelbe Seiten mbetet JASHTE (vendim i Dafines, 04.09.2026): u provua
    # mbi te teta zonat dhe dha zero kontakte. Dosjet e saj rrijne te
    # gelbeseiten-arkiv/ jashte laeufe/, prandaj as ky glob as ndertimi i
    # master.db nuk i sheh; kontrolli ketu eshte fre i dyte, per rastin
    # kur dikush i kthen brenda pa e ditur pse dolen.
    #
    # Only the profile's own folders (lauf_ordner.gehoert_zu). Until
    # 10.12.2026 "zona<NR>-*" took all three profiles of the zone, and the
    # judgement read last won - in zone 30's IT Excel a consultant's.
    LAEUFE = sorted(
        o for o in LEADQUELLEN.glob(f"zona{ZONE}-*")
        if (o / "firmen.json").exists() and "-gelbeseiten-" not in o.name
        and gehoert_zu(o.name, ZONE, ZIELGRUPPE.schluessel))
    if not LAEUFE:
        sys.exit(f"Zona {ZONE} ({ZIELGRUPPE.name}): asnje dosje vrapimi me "
                 f"firmen.json - nis se pari mbledhjen (zonen-maps.py / "
                 f"zonen-overpass.py / zonen-overture.py).")
    # Emri i dosjes pa shkronja te veçanta: "Gießen" -> "giessen",
    # "Göttingen" -> "goettingen". Nje "ö" ne emrin e skedarit del i
    # koduar ndryshe ne sisteme te ndryshme dhe skedari nuk gjendet me -
    # pikerisht ashtu si emertohen edhe dosjet e vrapimeve.
    _stadt = _zone["stadt"].lower()
    for _nga, _ne in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        _stadt = _stadt.replace(_nga, _ne)
    NAME = f"zona{ZONE}{ZIELGRUPPE.ordner_teil}-{_stadt}"
    ZONEN[ZONE] = {"plz": PLZ_LISTE.name,
                   "laeufe": [o.name for o in LAEUFE], "name": NAME}

# Overture (C4, 10.12.2026): of the zone's Overture folders only the newest
# judged one is read - the one the Dropcontact step and the final list take
# (zone_chain.with_overture). A folder whose profile filter has not run
# carries no judgement; read after the others it would turn their firms
# into "not_checked". It adds firms: one the other folders know keeps their
# judgement (profil_daten). The zones written by hand get it the same way.
_OVERTURE = set(dated_runs(LEADQUELLEN, ZONE, ZIELGRUPPE.schluessel,
                           "overture"))
_NAMEN, OVERTURE_ORDNER, OVERTURE_NOTES = zone_chain.with_overture(
    [o.name for o in LAEUFE if o.name not in _OVERTURE], LEADQUELLEN,
    [ZONE], ZIELGRUPPE.schluessel)
LAEUFE = [LEADQUELLEN / name for name in _NAMEN]

KOPF = [
    "Nr",
    "Company", "Website", "PLZ", "PLZ Confirmed", "City", "Street", "Country",
    "Company Phone", "Email (general)",
    "Decision Maker", "Position", "Personal Email",
    "Direct Phone", "Mobile Phone",
    "Source - Company", "Source - Decision Maker", "Source - Email",
    "Source - Phone",
    "Automation Status", "Automation Reason",
    "IT Profile", "IT Profile Reason",
    "Campaign Eligibility", "Ineligibility Reason",
    "Sector", "Categories", "Completeness %", "Checked At",
    # Which sources found the firm in this zone and profile, e.g.
    # "maps+overture"; "—" when none of its folders has it (C4, 10.12.2026).
    # Last, so that every column before it keeps its place.
    "Found By",
]

# Ngjyrat: koke e erret, rreshta te alternuar, gjelber/kuq per statusin.
KOPF_FUELL = "FF1F3A56"
GRUEN = "FFDFF0E8"
ROT = "FFF8E3E0"
GELB = "FFF8ECD6"


def plz_der_zone():
    return {r.strip() for r in PLZ_LISTE.read_text(encoding="utf-8").splitlines()
            if r.strip().isdigit() and len(r.strip()) == 5}


def profil_daten():
    """Gjykimi i profilit IT nga dosjet e vrapimeve - nuk ruhet ne baze.
    Kthen edhe listen e firmave qe i takojne zones, qe eksporti te mos
    varet vetem nga kodi postar (OSM shpesh s'e ka fare)."""
    daten = {}
    for lauf in LAEUFE:
        pfad = lauf / "firmen.json"
        if not pfad.exists():
            continue
        for firma in json.loads(pfad.read_text(encoding="utf-8")):
            schluessel = (firma.get("domain") or firma.get("name") or "").lower()
            # Overture adds firms; one the other folders know keeps theirs.
            if lauf.name in OVERTURE_ORDNER and schluessel in daten:
                continue
            daten[schluessel] = {
                "passt": firma.get("profil_passt"),
                "grund": firma.get("profil_grund", ""),
                "typ": firma.get("profil_typ", ""),
                "impressum_grund": firma.get("impressum_grund", ""),
                # Mungon vetem te vrapimi i pare (Maps) - aty cdo firme e
                # kishte kodin, prandaj parazgjedhja True.
                "plz_bestaetigt": firma.get("plz_bestaetigt", True),
                "lauf": lauf.name,
            }
    return daten


def quellen_blatt(wb, fett):
    """Sheet "Sources" (C4, 10.12.2026): what each source found in the zone
    and profile, whom it shares its firms with, each combination of sources,
    and the contacts of the zone's newest final list with the sources of
    their firm. The numbers are those of pipeline/zone_sources.py, the same
    as werkzeuge/zone-source-report.py prints."""
    blatt = wb.create_sheet("Sources")
    profil = ZIELGRUPPE.schluessel
    try:
        report = zone_sources.zone_source_report(ZONE, LEADQUELLEN,
                                                 profile=profil)
    except zone_sources.NoFolders as gabim:
        blatt.append([str(gabim)])
        return
    kontakte = zone_sources.final_contacts(ZONE, LEADQUELLEN, profile=profil,
                                           lists_dir=PROJEKT)

    def titel(*werte):
        blatt.append(list(werte))
        for zelle in blatt[blatt.max_row]:
            zelle.font = fett

    titel(f"Zone {ZONE} ({ZIELGRUPPE.name}): {report['companies']} companies "
          f"proven in the zone - {report['new']} new, "
          f"{report['known_before']} known before")
    blatt.append(["Folders: " + ", ".join(report["folders"])])
    blatt.append([f"Left out - no postal code, so not proven in the zone: "
                  f"{report['left_out_no_postal_code']}"])
    blatt.append([])
    namen = list(report["sources"])
    titel("Source", "Found", "Only this source", "Only this source, new",
          *[f"Also found by {name}" for name in namen],
          "Found by 2+ other sources")
    for quelle, zahl in report["sources"].items():
        geteilt = report["shared_with"].get(quelle, {})
        blatt.append([quelle, zahl["found"], zahl["only_this_source"],
                      zahl["new_only_this_source"],
                      *["" if name == quelle else geteilt.get(name, 0)
                        for name in namen],
                      report["with_two_or_more_others"].get(quelle, 0)])
    blatt.append([])
    titel("Source combination", "Companies", "Final contacts")
    for kombination in sorted(set(report["combinations"])
                              | set(kontakte["by_combination"])):
        blatt.append([kombination,
                      report["combinations"].get(kombination, 0),
                      kontakte["by_combination"].get(kombination, 0)])
    titel("Total", report["companies"],
          sum(kontakte["by_combination"].values()))
    blatt.append([])
    if kontakte["list"] is None:
        blatt.append(["Final contacts: no final list of this zone and "
                      "profile yet"])
        return
    zeile = (f"Final contacts: {kontakte['list']} - "
             f"{len(kontakte['contacts'])} contacts")
    if kontakte["unmatched"]:
        zeile += (f", not matched to a firm of the zone: "
                  f"{len(kontakte['unmatched'])}")
    blatt.append([zeile])
    titel("Company", "Person", "E-Mail", "Found By")
    for kontakt in kontakte["contacts"]:
        blatt.append([kontakt["firma"], kontakt["person"], kontakt["email"],
                      kontakt["found_by"] or "not matched"])
    for spalte, breite in zip("ABCDEFGH", (34, 22, 30, 22, 22, 22, 22, 24)):
        blatt.column_dimensions[spalte].width = breite


def bauen(nur_zone=True):
    from pipeline import master_db

    zahlen = master_db.bauen(str(PROJEKT))
    print(f"Baza u rindertua: {zahlen}")
    for note in OVERTURE_NOTES:
        print(f"Overture: {note}")

    # Seit dem 05.11.2026 (Phase 6, Schritt 4a) entscheidet
    # pipeline/firmen_lesen, aus welcher Ablage gelesen wird.
    from pipeline import firmen_lesen
    db = firmen_lesen.oeffnen(PROJEKT)
    zone = plz_der_zone()
    profile = profil_daten()
    # Who found each firm in this zone and profile - every folder of it,
    # also one not judged yet: finding is not judging.
    found_by = {}
    if nur_zone:
        try:
            found_by = zone_sources.firm_sources(ZONE, LEADQUELLEN,
                                                 ZIELGRUPPE.schluessel)
        except zone_sources.NoFolders:
            found_by = {}

    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    blatt = wb.active
    blatt.title = f"Zona {ZONE} - Hapi 1"
    blatt.append(KOPF)

    zeilen = firmen = mit_person = 0
    for firma in db.alle(firmen_lesen.PLZ_NAME):
        schluessel_firma = (firma["domain"] or firma["name"] or "").lower()
        in_zone = ((firma["plz"] or "") in zone
                   or schluessel_firma in profile)
        if nur_zone and not in_zone:
            continue
        firmen += 1
        quellen = db.quellen(firma)
        quelle_firma = "; ".join(
            f"{q['provider']} ({q['herkunft']}, {(q['collected_at'] or '?')[:10]})"
            for q in quellen[:3]) or "?"

        personen = db.personen(firma)
        profil = profile.get(schluessel_firma, {})
        if profil.get("passt") is True:
            profil_text = "yes"
        elif profil.get("passt") is False:
            profil_text = "no"
        else:
            profil_text = "not_checked"

        if (firma["plz"] or "") in zone:
            plz_ok = "yes"
        elif profil.get("plz_bestaetigt") is False:
            plz_ok = "no (OSM bbox)"
        else:
            plz_ok = "other branch"

        basis = [
            firmen,
            firma["name"], firma["website"], firma["plz"], plz_ok,
            firma["ort"], firma["strasse"], firma["land"],
            firma["telefon"], firma["email_allgemein"],
        ]
        # The database's campaign column is the IT campaign's (16.12.2026).
        # Another profile's Excel takes its own judgement for the same gate.
        if ZIELGRUPPE.schluessel == "it":
            gati = bool(firma["campaign_eligible"])
            pse = firma["ineligibility_reason"] or ""
        else:
            gati, pse = master_db.campaign_eligibility(
                firma, personen, profil_text, ZIELGRUPPE.schluessel)
        schwanz = [
            firma["offers_automation_services"],
            (firma["automation_check_reason"] or "")[:300],
            profil_text, (profil.get("grund") or "")[:300],
            "yes" if gati else "no",
            pse,
            firma["sektor"], firma["keywords"],
            firma["completeness"], (firma["automation_checked_at"] or "")[:19],
            found_by.get(schluessel_firma) or "—",
        ]

        if personen:
            mit_person += 1
            for person in personen:
                blatt.append(basis + [
                    person["name"], person["rolle"] or "",
                    person["email"] or "",
                    person["telefon"] or "", "",
                    quelle_firma, person["quelle"] or "",
                    "dropcontact (ende nuk eshte ekzekutuar)"
                    if not person["email"] else person["quelle"],
                    "impressum" if person["telefon"] else "",
                ] + schwanz)
                zeilen += 1
        else:
            blatt.append(basis + [
                "", "", "", "", "",
                quelle_firma, "",
                "", "",
            ] + schwanz)
            zeilen += 1

    # ---------------------------------------------------------- pamja
    koke_fuell = PatternFill("solid", fgColor=KOPF_FUELL)
    for zelle in blatt[1]:
        zelle.font = Font(bold=True, color="FFFFFFFF", size=10)
        zelle.fill = koke_fuell
        zelle.alignment = Alignment(vertical="center", wrap_text=True)
    blatt.row_dimensions[1].height = 30
    blatt.freeze_panes = "A2"
    blatt.auto_filter.ref = blatt.dimensions

    breiten = [5, 34, 32, 8, 14, 16, 26, 12, 18, 26, 22, 22, 26, 18,
               14, 40, 18, 30, 14, 14, 46, 11, 46, 12, 34, 26, 30, 8, 18, 24]
    for nummer, breite in enumerate(breiten[:len(KOPF)], 1):
        blatt.column_dimensions[get_column_letter(nummer)].width = breite

    auto_spalte = KOPF.index("Automation Status") + 1
    eig_spalte = KOPF.index("Campaign Eligibility") + 1
    for nummer in range(2, blatt.max_row + 1):
        wert = blatt.cell(nummer, auto_spalte).value
        farbe = {"no": GRUEN, "yes": ROT, "uncertain": GELB}.get(wert)
        if farbe:
            blatt.cell(nummer, auto_spalte).fill = PatternFill(
                "solid", fgColor=farbe)
        if blatt.cell(nummer, eig_spalte).value == "yes":
            blatt.cell(nummer, eig_spalte).fill = PatternFill(
                "solid", fgColor=GRUEN)
    for nummer in range(1, blatt.max_column + 1):
        blatt.cell(1, nummer).alignment = Alignment(
            vertical="center", wrap_text=True)
        get_column_letter(nummer)

    if nur_zone:
        quellen_blatt(wb, Font(bold=True))

    stempel = datetime.now().strftime("%Y%m%d-%H%M")
    name = (ZONEN[ZONE]["name"] if nur_zone else "master-komplett")
    # Emri i qytetit mund te kete "/" - zona 665 quhet
    # "Neunkirchen/Saar". Pa kete, vija behet ndares dosjesh dhe
    # shkrimi deshton me FileNotFoundError (16.10.2026).
    ziel = PROJEKT / f"{sicherer_teil(name)}-hapi1-{stempel}.xlsx"
    db.schliessen()
    wb.save(ziel)
    return ziel, zeilen, firmen, mit_person


if __name__ == "__main__":
    nur_zone = "--alle" not in sys.argv[1:]
    ziel, zeilen, firmen, mit_person = bauen(nur_zone)
    print()
    print(f"DOSJA:            {ziel}")
    print(f"Rreshta:          {zeilen}")
    print(f"Firma:            {firmen}")
    print(f"Firma me person:  {mit_person}")
