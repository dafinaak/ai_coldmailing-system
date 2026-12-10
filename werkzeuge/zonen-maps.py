#!/usr/bin/env python3
"""Hapi 0 per cdo zone: gjetja e firmave me Google Maps (Apify).

Pse duhet: vrapimi i paguar me 21.08.2026 perdori nje rreth rreth
Bielefeldit dhe mbuloi vetem zonat 32 e 33. Cdo zone tjeter bie jashte tij
- ne dataset-in e vjeter kishte VETEM 3 firma me kod 34xxx - prandaj i
duhet nje vrapim i vetin.

Perdorimi:
    python werkzeuge/zonen-maps.py --zone=35   # kufiri nga konfigurimi (110)
    python werkzeuge/zonen-maps.py --zone=35 --kufi=70   # buxhet i ngushte
    python werkzeuge/zonen-maps.py --zone=41 --max-usd=2.40
        # A money cap for the whole run (Apify "maxTotalChargeUsd"). When the
        # run reaches it, it stops early - the zone may then be incomplete,
        # so the tool exits with an error and the chain does not go on.

Leje: Dafina, 28.08.2026 ("po beje c" per zonen 34).

KOSTO: aktori paguhet per vend te gjetur. Tarifa e llogarise sone
(BRONZE) eshte 0.003 USD/vend. Kufiri per kerkim e mban shpenzimin brenda
buxhetit qe ka mbetur - shih KUFI_PER_KERKIM me poshte.

SIGURI: run_id shkruhet ne disk SA MENJEHERE te niset vrapimi. Nese
skripti bie, rezultatet e paguara merren perseri me te njejtin id.

ASNJE email nuk dergohet. Instantly nuk preket fare.
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.env import lade_dotenv  # noqa: E402

lade_dotenv(PROJEKT / ".env")

import os  # noqa: E402
import requests  # noqa: E402

from pipeline import zone_chain, zonen  # noqa: E402
from pipeline.zielgruppen import zielgruppe  # noqa: E402

ACTOR = "compass~crawler-google-places"

# Qendrat, rrezet dhe listat postare rrijne tash te pipeline/zonen.py, qe
# Overpass-i dhe Gelbe Seiten-i te punojne me te njejtin rreth. Tri kopje
# te te njejtit numer jane rruga ne te cilen nje zone mblidhet heshtazi me
# rrethin e gabuar.
ZONEN = zonen.ZONEN

# Te njejtat fjale kerkimi si me 21.08.2026, qe cdo zone te mblidhet me te
# njejtin kriter - perndryshe listat s'do te ishin te krahasueshme. Rrijne
# te pipeline/zonen.py, sepse Gelbe Seiten-i i perdor po ato.
# Fjalet e kerkimit vijne nga grupi i synimit (--zielgruppe),
# jo nga nje liste e vetme: nga 15.10.2026 ka edhe
# konsulentet e procesit, me 21 fjale te tyre.
ZIELGRUPPE = "it"
SUCHBEGRIFFE = zonen.SUCHBEGRIFFE

# Sa vende lejohen per cdo fjale kerkimi. Ky numer eshte freni i kostos:
# 10 fjale x KUFI = maksimumi i vendeve, dhe cdo vend kushton PREIS_PRO_ORT.
# Vendoset me --kufi= kur buxheti i mbetur eshte i ngushte. Pa --kufi,
# main() e merr nga konfigurimi (kufi_bestimmen, nga 10.12.2026); numri
# ketu vlen vetem kur funksionet thirren pa main().
KUFI_PER_KERKIM = 140
# Tarifa varet nga plani i llogarise dhe duhet lexuar, jo hamendesuar:
# me 01.09.2026 llogaria ishte FREE (0.004 USD/vend), me 02.09.2026 u
# pagua plani STARTER dhe tarifa ra ne BRONZE (0.003 USD/vend).
PREIS_PRO_ORT = 0.003          # tarifa BRONZE (plani STARTER, nga 02.09.2026)


def log(*teile):
    print(f"[{datetime.now():%H:%M:%S}]", *teile, flush=True)


def eingabe(nummer):
    return {
        "searchStringsArray": list(SUCHBEGRIFFE),
        # One polygon for a zone of one circle (32-40, unchanged), a
        # MultiPolygon for a zone of several towns (pipeline/zonen.py).
        "customGeolocation": zonen.suchgebiet(nummer, ZIELGRUPPE),
        "maxCrawledPlacesPerSearch": KUFI_PER_KERKIM,
        "language": "de",
        "searchMatching": "all",
        "website": "allPlaces",
        "skipClosedPlaces": False,
        # Cdo gje me poshte kushton pa na sjelle asgje: detajet, kontaktet,
        # vleresimet dhe fotot i lexojme vete nga faqja e firmes.
        "scrapePlaceDetailPage": False,
        "scrapeContacts": False,
        "includeWebResults": False,
        "scrapeDirectories": False,
        "maxQuestions": 0,
        "maxReviews": 0,
        "maxImages": 0,
        "maximumLeadsEnrichmentRecords": 0,
        "enableCompetitorAnalysis": False,
    }


def lauf_starten(token, nummer, zone, max_usd=None):
    lauf_ordner = PROJEKT / "laeufe/leadquellen" / zone["lauf"]
    lauf_ordner.mkdir(parents=True, exist_ok=True)
    id_datei = lauf_ordner / "apify-run-id.json"
    if id_datei.exists():
        gespeichert = json.loads(id_datei.read_text(encoding="utf-8"))
        log(f"vrapimi tashme i paguar, po merret serish: "
            f"{gespeichert['run_id']}")
        return gespeichert["run_id"]

    log(f"po niset Apify: {len(SUCHBEGRIFFE)} fjale x {KUFI_PER_KERKIM} "
        f"vende = max {len(SUCHBEGRIFFE) * KUFI_PER_KERKIM} "
        f"(~{len(SUCHBEGRIFFE) * KUFI_PER_KERKIM * PREIS_PRO_ORT:.2f} USD)")
    url = f"https://api.apify.com/v2/acts/{ACTOR}/runs"
    if max_usd:
        url += f"?maxTotalChargeUsd={max_usd}"
        log(f"    kufiri i parave per kete vrapim: {max_usd} USD")
    daten = None
    for numer in range(1, VERSUCHE_START + 1):
        try:
            antwort = requests.post(url, json=eingabe(nummer),
                                    headers=kopf(token), timeout=60)
        except (requests.Timeout, requests.ConnectionError) as gabim:
            stoerung = type(gabim).__name__
        else:
            if antwort.ok:
                daten = antwort.json()["data"]
                break
            if antwort.status_code not in STOERUNGEN:
                # Apify says why in the body (a limit, a disabled feature
                # ...). The status line alone told nothing on 29.09.2026
                # (zone 44: 403). Eine Absage wird NICHT wiederholt.
                sys.exit(f"Apify e refuzoi nisjen: HTTP "
                         f"{antwort.status_code} - {antwort.text[:500]}")
            stoerung = f"HTTP {antwort.status_code}"
        # Stoerung, keine Absage: der Lauf kann trotzdem entstanden sein.
        schon = laufender_lauf(token)
        if schon:
            log(f"    {stoerung} te nisja, po vrapimi u krijua: "
                f"{schon['id']} - po merret ai")
            daten = schon
            break
        if numer == VERSUCHE_START:
            sys.exit(f"Apify nuk e nisi vrapimin pas {numer} provash: "
                     f"{stoerung}")
        pritje = 10 * numer
        log(f"    {stoerung} te nisja - prove {numer}/{VERSUCHE_START}, "
            f"po pres {pritje}s")
        time.sleep(pritje)
    id_datei.write_text(json.dumps({
        "run_id": daten["id"],
        "dataset_id": daten["defaultDatasetId"],
        "zeit": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"    run_id u ruajt: {daten['id']}")
    return daten["id"]


STOERUNGEN = (500, 502, 503, 504)
VERSUCHE_START = 4


def laufender_lauf(token):
    """Nje vrapim i gjalle i ketij aktori, nese ka.

    Vrapimet e ketij projekti nisen nje nga nje, prandaj nje vrapim qe
    tash eshte READY ose RUNNING eshte ai qe POST-i i yne e krijoi - edhe
    kur pergjigjja humbi rrugen. Pa kete pyetje, rimarrja do te nisej
    vrapim te dyte dhe i njejti qytet do te paguhej dy here.
    """
    try:
        antwort = requests.get(
            f"https://api.apify.com/v2/acts/{ACTOR}/runs?limit=5&desc=1",
            headers=kopf(token), timeout=60)
    except Exception:
        return None
    if not antwort.ok:
        return None
    for lauf in antwort.json().get("data", {}).get("items", []):
        if lauf.get("status") in ("READY", "RUNNING"):
            return lauf
    return None


def kopf(token):
    """The token goes in a header, not in the URL: an error message prints
    the URL, and on 29.09.2026 one printed the whole key into the log."""
    return {"Authorization": f"Bearer {token}"}


def mit_wiederholung(was, url, timeout, token, versuche=5):
    """Nje kerkese qe nuk e humb nje vrapim TE PAGUAR per shkak te rrjetit.

    Me 02.09.2026 vrapimi i zones 35 perfundoi mire te Apify, por skripti
    ra me ReadTimeout duke pyetur per statusin - vrapimi ishte paguar dhe
    dalja u hodh. Prandaj: cdo gabim rrjeti provohet perseri, me pritje
    qe rritet. Vetem nese s'ia del as pas `versuche` heresh, ndalet."""
    for numer in range(1, versuche + 1):
        try:
            antwort = requests.get(url, headers=kopf(token), timeout=timeout)
            antwort.raise_for_status()
            return antwort.json()
        except (requests.Timeout, requests.ConnectionError) as gabim:
            if numer == versuche:
                raise
            pritje = 10 * numer
            log(f"    rrjeti ra te {was} ({type(gabim).__name__}) - "
                f"provë {numer}/{versuche}, po pres {pritje}s")
            time.sleep(pritje)


def warten(token, run_id):
    while True:
        daten = mit_wiederholung(
            "statusi", f"https://api.apify.com/v2/actor-runs/{run_id}",
            timeout=60, token=token)["data"]
        if daten["status"] not in ("READY", "RUNNING"):
            return daten
        log(f"    ende duke vrapuar ... ({daten['status']})")
        time.sleep(20)


def holen(token, dataset_id):
    return mit_wiederholung(
        "dataset",
        f"https://api.apify.com/v2/datasets/{dataset_id}/items"
        f"?clean=true&format=json", timeout=300, token=token)


def kufi_bestimmen(kufi_arg, nummer):
    """Kufiri per kete zone dhe grup (10.12.2026, Pjesa C3).

    Pa --kufi vlen konfigurimi (pipeline/zone_chain.maps_limit: zona, pastaj
    profili, parazgjedhja 110). Deri me 10.12.2026 thirrja direkte merrte
    140, kurse zinxhiri 110 - dy numra per te njejten gje. 0 do te thote
    "Maps nuk perdoret" dhe Apify-t s'i dergohet kurre: s'e di askush si e
    lexon aktori 0-n (mund te jete "pa kufi")."""
    if kufi_arg is not None:
        try:
            kufi = int(kufi_arg)
        except ValueError:
            sys.exit(f"--kufi={kufi_arg}: duhet numer i plote")
        if kufi < 1:
            sys.exit(f"--kufi={kufi_arg}: kufiri duhet te jete se paku 1. "
                     f"Per zone pa Maps vendose 0 te konfigurimi "
                     f"(maps_kufi) - Apify-t 0 s'i dergohet.")
        return kufi
    kufi = zone_chain.maps_limit(nummer, ZIELGRUPPE)
    if kufi == 0:
        sys.exit(f"Maps nuk perdoret per zonen {nummer}, grupi "
                 f"{ZIELGRUPPE!r}: maps_kufi = 0 te konfigurimi. Asgje nuk "
                 f"u dergua te Apify.")
    return kufi


def main():
    global KUFI_PER_KERKIM, SUCHBEGRIFFE, ZIELGRUPPE
    nummer = None
    max_usd = None
    kufi_arg = None
    for arg in sys.argv[1:]:
        if arg.startswith("--zone="):
            nummer = arg.split("=", 1)[1]
        elif arg.startswith("--kufi="):
            kufi_arg = arg.split("=", 1)[1]
        elif arg.startswith("--max-usd="):
            max_usd = float(arg.split("=", 1)[1])
        elif arg.startswith("--zielgruppe="):
            ZIELGRUPPE = arg.split("=", 1)[1]
    zg = zielgruppe(ZIELGRUPPE)
    SUCHBEGRIFFE = zg.suchbegriffe
    tabelle = zonen.zonen_tabelle(ZIELGRUPPE)
    if nummer not in tabelle:
        sys.exit(f"Duhet --zone= nga: {', '.join(tabelle)} "
                 f"(grupi {ZIELGRUPPE!r})")
    zone = tabelle[nummer]
    KUFI_PER_KERKIM = kufi_bestimmen(kufi_arg, nummer)
    log(f"grupi i synimit: {zg.name} ({len(SUCHBEGRIFFE)} fjale), "
        f"kufiri {KUFI_PER_KERKIM} vende per fjale")

    token = os.environ["APIFY_API_KEY"]
    log("=" * 62)
    log(f"ZONA {nummer} - Hapi 0: gjetja e firmave me Google Maps")
    log("=" * 62)

    run_id = lauf_starten(token, nummer, zone, max_usd)
    lauf = warten(token, run_id)
    log(f"statusi: {lauf['status']} - {lauf.get('statusMessage')}")

    eintraege = holen(token, lauf["defaultDatasetId"])
    ziel = (PROJEKT / "laeufe/leadquellen"
            / f"apify-ds-{lauf['defaultDatasetId']}.json")
    ziel.write_text(json.dumps(eintraege, ensure_ascii=False),
                    encoding="utf-8")

    kodet = {r.strip() for r in
             (PROJEKT / "laeufe/leadquellen" / zone["plz"])
             .read_text(encoding="utf-8").splitlines()
             if r.strip().isdigit() and len(r.strip()) == 5}
    in_zone = sum(1 for e in eintraege
                  if str(e.get("postalCode") or "").strip() in kodet)

    log("=" * 62)
    log(f"Vende gjithsej:     {len(eintraege)}")
    log(f"Brenda zones {nummer}:    {in_zone}")
    log(f"Kosto e vertete:    {lauf.get('usageTotalUsd')} USD")
    log(f"Dataset:            {ziel.name}")
    log("=" * 62)

    # A run that reached its money cap stopped early: some search words were
    # not finished, and a list built on it would look complete while it is
    # not. The places stay saved (paid), but the chain stops here.
    # The saved run id is renamed, so the next start does not pick the cut
    # run up again as if it were complete, but asks Apify for a full one.
    kosto = float(lauf.get("usageTotalUsd") or 0)
    if max_usd and kosto >= max_usd * 0.97:
        ordner = PROJEKT / "laeufe/leadquellen" / zone["lauf"]
        (ordner / "apify-run-id.json").rename(ordner / "apify-run-id-e-paplote.json")
        log(f"KUJDES: vrapimi arriti kufirin e parave ({kosto:.2f} nga "
            f"{max_usd} USD) - zona mund te jete e paplote. Zinxhiri ndalet.")
        log(f"    Vendet e paguara mbeten te {ziel.name}; nisja e radhes "
            f"ben nje vrapim te plote.")
        sys.exit(2)


if __name__ == "__main__":
    main()
