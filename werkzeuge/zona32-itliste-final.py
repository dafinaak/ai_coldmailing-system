#!/usr/bin/env python3
"""Lista perfundimtare e Zones 32 ne formatin IT-Liste-Emails-FERTIG,
plus kolonat qe i kerkoi Dafina: Position, lokacioni dhe burimi per
cdo fushe.

Merr rezultatin e gatshem te Dropcontact-it (ergebnisse.json) dhe
Anrede-n nga dosja qe e ndertoi anrede_spalte.aus_lauf(), qe teksti i
pershendetjes te jete saktesisht i njejti si te lista e vjeter.
"""
import glob
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline import zone_chain, zonen  # noqa: E402
from pipeline.lauf_ordner import aufloesen  # noqa: E402
from pipeline.zone_sources import fehlende_quellen  # noqa: E402
from pipeline.anrede_spalte import baue_anrede  # noqa: E402
from pipeline.config import lade_globale_sperrlisten_eintraege  # noqa: E402
from pipeline.sperrliste_pruefung import (  # noqa: E402
    gesperrte_domains, ist_gesperrt)
from pipeline.zielgruppen import zielgruppe  # noqa: E402
from pipeline.zone_lists import dekaden_glob  # noqa: E402

# Grupi i synimit vendos emrin e listave. IT-ja mbetet
# parazgjedhja, qe cdo thirrje e vjeter te punoje si me pare
# (nga 15.10.2026, kur hyne konsulentet e procesit).
ZIELGRUPPE = zielgruppe("it")

# "quellen" jane dosjet e mbledhjes nga vijne kodi postar, qyteti dhe
# telefonat. DY burime per zone: Maps dhe Overpass. Gelbe Seiten u hoq me
# 04.09.2026 me urdher te Dafines (zero kontakte mbi te teta zonat).
# "lauf" nuk perdoret me per lexim - lista i bashkon VETE te gjitha
# dosjet "zona<NR>-dropcontact-*" te zones.
ZONEN = {
    # Hannover, 21.10.2026 - shih pipeline/zonen.py.
    "30": {"lauf": "zona30-dropcontact-2026-10-21",
           "quellen": ["zona30-hannover-2026-10-21",
                       "zona30-overpass-2026-10-21"]},
    "32": {"lauf": "zona32-dropcontact-2026-08-21",
           "quellen": ["zona32-herford-2026-08-21",
                       "zona32-overpass-2026-08-21"]},
    "33": {"lauf": "zona33-dropcontact-2026-08-28",
           "quellen": ["zona33-bielefeld-2026-08-25",
                       "zona33-overpass-2026-09-03"]},
    "34": {"lauf": "zona34-dropcontact-2026-08-28",
           "quellen": ["zona34-kassel-2026-08-28",
                       "zona34-overpass-2026-09-03"]},
    "35": {"lauf": "zona35-dropcontact-2026-09-02",
           "quellen": ["zona35-giessen-2026-08-28",
                       "zona35-overpass-2026-09-02"]},
    "36": {"lauf": "zona36-dropcontact-2026-09-02",
           "quellen": ["zona36-fulda-2026-09-01",
                       "zona36-overpass-2026-09-02"]},
    "37": {"lauf": "zona37-dropcontact-2026-09-02",
           "quellen": ["zona37-goettingen-2026-09-01",
                       "zona37-overpass-2026-09-02"]},
    "38": {"lauf": "zona38-dropcontact-2026-09-03",
           "quellen": ["zona38-braunschweig-2026-09-01",
                       "zona38-overpass-2026-09-03"]},
    "39": {"lauf": "zona39-dropcontact-2026-09-03",
           "quellen": ["zona39-magdeburg-2026-09-01",
                       "zona39-overpass-2026-09-03"]},
    # "zonat40-45-nachtrag-..." holds the companies that had never been
    # judged against the IT profile rule (29.09.2026); the few that passed
    # belong to zones 40, 44 and 45 and need their postal code from there.
    "40": {"lauf": "zona40-dropcontact-2026-09-29",
           "quellen": ["zona40-duesseldorf-2026-09-29",
                       "zona40-overpass-2026-09-29",
                       "zonat40-45-nachtrag-2026-09-29"]},
    "41": {"lauf": "zona41-dropcontact-2026-09-29",
           "quellen": ["zona41-moenchengladbach-2026-09-29",
                       "zona41-overpass-2026-09-29",
                       "zona41-uedesheim-2026-09-30"]},
    "42": {"lauf": "zona42-dropcontact-2026-09-29",
           "quellen": ["zona42-wuppertal-2026-09-29",
                       "zona42-overpass-2026-09-29"]},
    "44": {"lauf": "zona44-dropcontact-2026-09-29",
           "quellen": ["zona44-dortmund-2026-09-29",
                       "zona44-overpass-2026-09-29",
                       "zonat40-45-nachtrag-2026-09-29"]},
    "45": {"lauf": "zona45-dropcontact-2026-09-29",
           "quellen": ["zona45-essen-2026-09-29",
                       "zona45-overpass-2026-09-29",
                       "zonat40-45-nachtrag-2026-09-29",
                       "zona45-kettwig-2026-09-30"]},
    "47": {"lauf": "zona47-dropcontact-2026-09-29",
           "quellen": ["zona47-duisburg-2026-09-29",
                       "zona47-overpass-2026-09-29"]},
    "48": {"lauf": "zona48-dropcontact-2026-09-30",
           "quellen": ["zona48-muenster-2026-09-30",
                       "zona48-overpass-2026-09-30"]},
    "49": {"lauf": "zona49-dropcontact-2026-09-30",
           "quellen": ["zona49-osnabrueck-2026-09-30",
                       "zona49-overpass-2026-09-30"]},
    "50": {"lauf": "zona50-dropcontact-2026-10-07",
           "quellen": ["zona50-koeln-2026-10-07",
                       "zona50-overpass-2026-10-07"]},
    "51": {"lauf": "zona51-dropcontact-2026-10-07",
           "quellen": ["zona51-koeln-ost-2026-10-07",
                       "zona51-overpass-2026-10-07"]},
    "52": {"lauf": "zona52-dropcontact-2026-10-07",
           "quellen": ["zona52-aachen-2026-10-07",
                       "zona52-overpass-2026-10-07"]},
    "53": {"lauf": "zona53-dropcontact-2026-10-07",
           "quellen": ["zona53-bonn-2026-10-07",
                       "zona53-overpass-2026-10-07"]},
    "55": {"lauf": "zona55-dropcontact-2026-10-07",
           "quellen": ["zona55-mainz-2026-10-07",
                       "zona55-overpass-2026-10-07"]},
    "60": {"lauf": "zona60-dropcontact-2026-10-07",
           "quellen": ["zona60-frankfurt-2026-10-07",
                       "zona60-overpass-2026-10-07"]},
    "63": {"lauf": "zona63-dropcontact-2026-10-07",
           "quellen": ["zona63-offenbach-2026-10-07",
                       "zona63-overpass-2026-10-07"]},
    "64": {"lauf": "zona64-dropcontact-2026-10-07",
           "quellen": ["zona64-darmstadt-2026-10-07",
                       "zona64-overpass-2026-10-07"]},
    "65": {"lauf": "zona65-dropcontact-2026-10-07",
           "quellen": ["zona65-wiesbaden-2026-10-07",
                       "zona65-overpass-2026-10-07"]},
    "66": {"lauf": "zona66-dropcontact-2026-10-07",
           "quellen": ["zona66-saarbruecken-2026-10-07",
                       "zona66-overpass-2026-10-07"]},
    "67": {"lauf": "zona67-dropcontact-2026-10-07",
           "quellen": ["zona67-ludwigshafen-2026-10-07",
                       "zona67-overpass-2026-10-07"]},
    "68": {"lauf": "zona68-dropcontact-2026-10-07",
           "quellen": ["zona68-mannheim-2026-10-07",
                       "zona68-overpass-2026-10-07"]},
    "69": {"lauf": "zona69-dropcontact-2026-10-07",
           "quellen": ["zona69-heidelberg-2026-10-07",
                       "zona69-overpass-2026-10-07"]},
    "70": {"lauf": "zona70-dropcontact-2026-10-08",
           "quellen": ["zona70-stuttgart-2026-10-08",
                       "zona70-overpass-2026-10-08"]},
    "71": {"lauf": "zona71-dropcontact-2026-10-08",
           "quellen": ["zona71-ludwigsburg-2026-10-08",
                       "zona71-overpass-2026-10-08"]},
    "72": {"lauf": "zona72-dropcontact-2026-10-08",
           "quellen": ["zona72-tuebingen-2026-10-08",
                       "zona72-overpass-2026-10-09"]},
    "73": {"lauf": "zona73-dropcontact-2026-10-08",
           "quellen": ["zona73-goeppingen-2026-10-08",
                       "zona73-overpass-2026-10-08"]},
    "74": {"lauf": "zona74-dropcontact-2026-10-08",
           "quellen": ["zona74-heilbronn-2026-10-08",
                       "zona74-overpass-2026-10-08"]},
    "75": {"lauf": "zona75-dropcontact-2026-10-08",
           "quellen": ["zona75-pforzheim-2026-10-08",
                       "zona75-overpass-2026-10-08"]},
    "76": {"lauf": "zona76-dropcontact-2026-10-08",
           "quellen": ["zona76-karlsruhe-2026-10-08",
                       "zona76-overpass-2026-10-08"]},
    "77": {"lauf": "zona77-dropcontact-2026-10-08",
           "quellen": ["zona77-offenburg-2026-10-08",
                       "zona77-overpass-2026-10-08"]},
    "78": {"lauf": "zona78-dropcontact-2026-10-08",
           "quellen": ["zona78-konstanz-2026-10-08",
                       "zona78-overpass-2026-10-08"]},
    "79": {"lauf": "zona79-dropcontact-2026-10-08",
           "quellen": ["zona79-freiburg-2026-10-08",
                       "zona79-overpass-2026-10-08"]},
    "8": {"lauf": "zona8-dropcontact-2026-10-08",
           "quellen": ["zona8-muenchen-2026-10-08",
                       "zona8-overpass-2026-10-08"]},
    "83": {"lauf": "zona83-dropcontact-2026-10-08",
           "quellen": ["zona83-rosenheim-2026-10-08",
                       "zona83-overpass-2026-10-09"]},
    "85": {"lauf": "zona85-dropcontact-2026-10-08",
           "quellen": ["zona85-ingolstadt-2026-10-08",
                       "zona85-overpass-2026-10-09"]},
    "86": {"lauf": "zona86-dropcontact-2026-10-08",
           "quellen": ["zona86-augsburg-2026-10-08",
                       "zona86-overpass-2026-10-09"]},
    # Qytetet e mesme, 09.10.2026 - 25 zona, shih pipeline/zonen.py.
    "417": {"lauf": "zona417-dropcontact-2026-10-09",
           "quellen": ["zona417-viersen-2026-10-09",
                       "zona417-overpass-2026-10-09"]},
    "425": {"lauf": "zona425-dropcontact-2026-10-09",
           "quellen": ["zona425-velbert-2026-10-09",
                       "zona425-overpass-2026-10-09"]},
    "445": {"lauf": "zona445-dropcontact-2026-10-09",
           "quellen": ["zona445-castrop-rauxel-2026-10-09",
                       "zona445-overpass-2026-10-09"]},
    "456": {"lauf": "zona456-dropcontact-2026-10-09",
           "quellen": ["zona456-recklinghausen-2026-10-09",
                       "zona456-overpass-2026-10-09"]},
    "464": {"lauf": "zona464-dropcontact-2026-10-09",
           "quellen": ["zona464-wesel-2026-10-09",
                       "zona464-overpass-2026-10-09"]},
    "476": {"lauf": "zona476-dropcontact-2026-10-09",
           "quellen": ["zona476-kevelaer-2026-10-09",
                       "zona476-overpass-2026-10-09"]},
    "523": {"lauf": "zona523-dropcontact-2026-10-09",
           "quellen": ["zona523-duren-2026-10-09",
                       "zona523-overpass-2026-10-09"]},
    "542": {"lauf": "zona542-dropcontact-2026-10-09",
           "quellen": ["zona542-trier-2026-10-09",
                       "zona542-overpass-2026-10-09"]},
    "560": {"lauf": "zona560-dropcontact-2026-10-09",
           "quellen": ["zona560-koblenz-2026-10-09",
                       "zona560-overpass-2026-10-09"]},
    "565": {"lauf": "zona565-dropcontact-2026-10-09",
           "quellen": ["zona565-neuwied-2026-10-09",
                       "zona565-overpass-2026-10-09"]},
    "570": {"lauf": "zona570-dropcontact-2026-10-09",
           "quellen": ["zona570-siegen-2026-10-09",
                       "zona570-overpass-2026-10-09"]},
    "58": {"lauf": "zona58-dropcontact-2026-10-09",
           "quellen": ["zona58-hagen-2026-10-09",
                       "zona58-overpass-2026-10-09"]},
    "585": {"lauf": "zona585-dropcontact-2026-10-09",
           "quellen": ["zona585-ludenscheid-2026-10-09",
                       "zona585-overpass-2026-10-09"]},
    "586": {"lauf": "zona586-dropcontact-2026-10-09",
           "quellen": ["zona586-iserlohn-2026-10-09",
                       "zona586-overpass-2026-10-09"]},
    "59": {"lauf": "zona59-dropcontact-2026-10-09",
           "quellen": ["zona59-arnsberg-2026-10-09",
                       "zona59-overpass-2026-10-09"]},
    "590": {"lauf": "zona590-dropcontact-2026-10-09",
           "quellen": ["zona590-hamm-2026-10-09",
                       "zona590-overpass-2026-10-09"]},
    "634": {"lauf": "zona634-dropcontact-2026-10-09",
           "quellen": ["zona634-hanau-2026-10-09",
                       "zona634-overpass-2026-10-09"]},
    "637": {"lauf": "zona637-dropcontact-2026-10-09",
           "quellen": ["zona637-aschaffenburg-2026-10-09",
                       "zona637-overpass-2026-10-09"]},
    "645": {"lauf": "zona645-dropcontact-2026-10-09",
           "quellen": ["zona645-gro-gerau-2026-10-09",
                       "zona645-overpass-2026-10-09"]},
    "652": {"lauf": "zona652-dropcontact-2026-10-09",
           "quellen": ["zona652-taunusstein-2026-10-09",
                       "zona652-overpass-2026-10-09"]},
    "653": {"lauf": "zona653-dropcontact-2026-10-09",
           "quellen": ["zona653-eltville-am-rhein-2026-10-09",
                       "zona653-overpass-2026-10-09"]},
    "655": {"lauf": "zona655-dropcontact-2026-10-09",
           "quellen": ["zona655-limburg-an-der-lahn-2026-10-09",
                       "zona655-overpass-2026-10-09"]},
    "675": {"lauf": "zona675-dropcontact-2026-10-09",
           "quellen": ["zona675-worms-2026-10-09",
                       "zona675-overpass-2026-10-09"]},
    "882": {"lauf": "zona882-dropcontact-2026-10-09",
           "quellen": ["zona882-ravensburg-2026-10-09",
                       "zona882-overpass-2026-10-09"]},
    "890": {"lauf": "zona890-dropcontact-2026-10-09",
           "quellen": ["zona890-ulm-2026-10-09",
                       "zona890-overpass-2026-10-09"]},
    # Qytetet e mesme, raundi 2 (09.10.2026) - shih pipeline/zonen.py.
    "4151": {"lauf": "zona4151-dropcontact-2026-10-09",
           "quellen": ["zona4151-grevenbroich-2026-10-09",
                       "zona4151-overpass-2026-10-15"]},
    "4453": {"lauf": "zona4453-dropcontact-2026-10-09",
           "quellen": ["zona4453-lunen-2026-10-09",
                       "zona4453-overpass-2026-10-09"]},
    "4552": {"lauf": "zona4552-dropcontact-2026-10-09",
           "quellen": ["zona4552-hattingen-2026-10-09",
                       "zona4552-overpass-2026-10-16"]},
    "457": {"lauf": "zona457-dropcontact-2026-10-09",
           "quellen": ["zona457-marl-2026-10-09",
                       "zona457-overpass-2026-10-09"]},
    "4628": {"lauf": "zona4628-dropcontact-2026-10-09",
           "quellen": ["zona4628-dorsten-2026-10-09",
                       "zona4628-overpass-2026-10-15"]},
    "4639": {"lauf": "zona4639-dropcontact-2026-10-09",
           "quellen": ["zona4639-bocholt-2026-10-09",
                       "zona4639-overpass-2026-10-15"]},
    "484": {"lauf": "zona484-dropcontact-2026-10-09",
           "quellen": ["zona484-rheine-2026-10-09",
                       "zona484-overpass-2026-10-09"]},
    "485": {"lauf": "zona485-dropcontact-2026-10-09",
           "quellen": ["zona485-nordhorn-2026-10-09",
                       "zona485-overpass-2026-10-16"]},
    "4856": {"lauf": "zona4856-dropcontact-2026-10-09",
           "quellen": ["zona4856-steinfurt-2026-10-09",
                       "zona4856-overpass-2026-10-16"]},
    "501": {"lauf": "zona501-dropcontact-2026-10-09",
           "quellen": ["zona501-kerpen-2026-10-09",
                       "zona501-overpass-2026-10-15"]},
    "5012": {"lauf": "zona5012-dropcontact-2026-10-09",
           "quellen": ["zona5012-bergheim-2026-10-09",
                       "zona5012-overpass-2026-10-15"]},
    "5164": {"lauf": "zona5164-dropcontact-2026-10-09",
           "quellen": ["zona5164-gummersbach-2026-10-09",
                       "zona5164-overpass-2026-10-16"]},
    "5222": {"lauf": "zona5222-dropcontact-2026-10-09",
           "quellen": ["zona5222-stolberg-rheinland-2026-10-09",
                       "zona5222-overpass-2026-10-16"]},
    "5252": {"lauf": "zona5252-dropcontact-2026-10-09",
           "quellen": ["zona5252-heinsberg-2026-10-09",
                       "zona5252-overpass-2026-10-16"]},
    "538": {"lauf": "zona538-dropcontact-2026-10-09",
           "quellen": ["zona538-euskirchen-2026-10-09",
                       "zona538-overpass-2026-10-16"]},
    "5384": {"lauf": "zona5384-dropcontact-2026-10-09",
           "quellen": ["zona5384-troisdorf-2026-10-09",
                       "zona5384-overpass-2026-10-15"]},
    "5554": {"lauf": "zona5554-dropcontact-2026-10-09",
           "quellen": ["zona5554-bad-kreuznach-2026-10-09",
                       "zona5554-overpass-2026-10-16"]},
    "574": {"lauf": "zona574-dropcontact-2026-10-09",
           "quellen": ["zona574-olpe-2026-10-09",
                       "zona574-overpass-2026-10-16"]},
    "5942": {"lauf": "zona5942-dropcontact-2026-10-09",
           "quellen": ["zona5942-unna-2026-10-09",
                       "zona5942-overpass-2026-10-16"]},
    "665": {"lauf": "zona665-dropcontact-2026-10-09",
           "quellen": ["zona665-neunkirchen-saar-2026-10-09",
                       "zona665-overpass-2026-10-16"]},
    "6695": {"lauf": "zona6695-dropcontact-2026-10-09",
           "quellen": ["zona6695-pirmasens-2026-10-09",
                       "zona6695-overpass-2026-10-16"]},
    "6743": {"lauf": "zona6743-dropcontact-2026-10-09",
           "quellen": ["zona6743-neustadt-an-der-weinstrae-2026-10-09",
                       "zona6743-overpass-2026-10-16"]},
    "711": {"lauf": "zona711-dropcontact-2026-10-09",
           "quellen": ["zona711-boblingen-2026-10-09",
                       "zona711-overpass-2026-10-16"]},
    "7133": {"lauf": "zona7133-dropcontact-2026-10-09",
           "quellen": ["zona7133-waiblingen-2026-10-09",
                       "zona7133-overpass-2026-10-16"]},
    "724": {"lauf": "zona724-dropcontact-2026-10-09",
           "quellen": ["zona724-albstadt-2026-10-09",
                       "zona724-overpass-2026-10-16"]},
    "7248": {"lauf": "zona7248-dropcontact-2026-10-09",
           "quellen": ["zona7248-sigmaringen-2026-10-09",
                       "zona7248-overpass-2026-10-16"]},
    "7352": {"lauf": "zona7352-dropcontact-2026-10-09",
           "quellen": ["zona7352-schwabisch-gmund-2026-10-09",
                       "zona7352-overpass-2026-10-15"]},
    "7452": {"lauf": "zona7452-dropcontact-2026-10-09",
           "quellen": ["zona7452-schwabisch-hall-2026-10-09",
                       "zona7452-overpass-2026-10-16"]},
    "7643": {"lauf": "zona7643-dropcontact-2026-10-09",
           "quellen": ["zona7643-rastatt-2026-10-09",
                       "zona7643-overpass-2026-10-16"]},
    "7672": {"lauf": "zona7672-dropcontact-2026-10-09",
           "quellen": ["zona7672-germersheim-2026-10-09",
                       "zona7672-overpass-2026-10-16"]},
    "7931": {"lauf": "zona7931-dropcontact-2026-10-09",
           "quellen": ["zona7931-emmendingen-2026-10-09",
                       "zona7931-overpass-2026-10-16"]},
    "795": {"lauf": "zona795-dropcontact-2026-10-09",
           "quellen": ["zona795-lorrach-2026-10-09",
                       "zona795-overpass-2026-10-16"]},
    "8225": {"lauf": "zona8225-dropcontact-2026-10-09",
           "quellen": ["zona8225-furstenfeldbruck-2026-10-09",
                       "zona8225-overpass-2026-10-16"]},
    "823": {"lauf": "zona823-dropcontact-2026-10-09",
           "quellen": ["zona823-starnberg-2026-10-09",
                       "zona823-overpass-2026-10-16"]},
    "840": {"lauf": "zona840-dropcontact-2026-10-09",
           "quellen": ["zona840-landshut-2026-10-09",
                       "zona840-overpass-2026-10-15"]},
    "8527": {"lauf": "zona8527-dropcontact-2026-10-09",
           "quellen": ["zona8527-pfaffenhofen-an-der-ilm-2026-10-09",
                       "zona8527-overpass-2026-10-16"]},
    "8535": {"lauf": "zona8535-dropcontact-2026-10-09",
           "quellen": ["zona8535-freising-2026-10-09",
                       "zona8535-overpass-2026-10-16"]},
    "8689": {"lauf": "zona8689-dropcontact-2026-10-09",
           "quellen": ["zona8689-landsberg-am-lech-2026-10-09",
                       "zona8689-overpass-2026-10-16"]},
    "8743": {"lauf": "zona8743-dropcontact-2026-10-09",
           "quellen": ["zona8743-kempten-2026-10-09",
                       "zona8743-overpass-2026-10-15"]},
    "88": {"lauf": "zona88-dropcontact-2026-10-09",
           "quellen": ["zona88-biberach-2026-10-09",
                       "zona88-overpass-2026-10-16"]},
    "8804": {"lauf": "zona8804-dropcontact-2026-10-09",
           "quellen": ["zona8804-friedrichshafen-2026-10-09",
                       "zona8804-overpass-2026-10-15"]},
    "8931": {"lauf": "zona8931-dropcontact-2026-10-09",
           "quellen": ["zona8931-gunzburg-2026-10-09",
                       "zona8931-overpass-2026-10-16"]},
    "895": {"lauf": "zona895-dropcontact-2026-10-09",
           "quellen": ["zona895-heidenheim-an-der-brenz-2026-10-09",
                       "zona895-overpass-2026-10-16"]},
}

# Nga cili mjet erdhi vertet secili vrapim. Kjo shkruhet ne kolonen
# "Quelle - Firma", prandaj duhet te jete e sakte per cdo vrapim - jo e
# hamendesuar nga emri i zones.
QUELLE_FIRMA = {
    # Qytetet e mesme, raundi 2, 09.10.2026.
    "zona4151-grevenbroich-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4151-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona4453-lunen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4453-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona4552-hattingen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4552-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona457-marl-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona457-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona4628-dorsten-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4628-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona4639-bocholt-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4639-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona484-rheine-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona484-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona485-nordhorn-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona485-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona4856-steinfurt-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona4856-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona501-kerpen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona501-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona5012-bergheim-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5012-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona5164-gummersbach-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5164-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona5222-stolberg-rheinland-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5222-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona5252-heinsberg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5252-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona538-euskirchen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona538-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona5384-troisdorf-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5384-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona5554-bad-kreuznach-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5554-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona574-olpe-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona574-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona5942-unna-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona5942-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona665-neunkirchen-saar-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona665-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona6695-pirmasens-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona6695-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona6743-neustadt-an-der-weinstrae-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona6743-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona711-boblingen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona711-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7133-waiblingen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7133-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona724-albstadt-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona724-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7248-sigmaringen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7248-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7352-schwabisch-gmund-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7352-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona7452-schwabisch-hall-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7452-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7643-rastatt-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7643-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7672-germersheim-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7672-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona7931-emmendingen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona7931-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona795-lorrach-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona795-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona8225-furstenfeldbruck-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8225-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona823-starnberg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona823-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona840-landshut-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona840-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona8527-pfaffenhofen-an-der-ilm-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8527-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona8535-freising-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8535-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona8689-landsberg-am-lech-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8689-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona8743-kempten-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8743-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona88-biberach-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona88-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona8804-friedrichshafen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8804-overpass-2026-10-15": "Overpass/OSM (09.10.2026)",
    "zona8931-gunzburg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona8931-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    "zona895-heidenheim-an-der-brenz-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona895-overpass-2026-10-16": "Overpass/OSM (09.10.2026)",
    # Qytetet e mesme, 09.10.2026.
    "zona417-viersen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona417-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona425-velbert-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona425-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona445-castrop-rauxel-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona445-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona456-recklinghausen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona456-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona464-wesel-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona464-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona476-kevelaer-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona476-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona523-duren-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona523-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona542-trier-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona542-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona560-koblenz-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona560-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona565-neuwied-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona565-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona570-siegen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona570-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona58-hagen-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona58-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona585-ludenscheid-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona585-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona586-iserlohn-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona586-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona59-arnsberg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona59-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona590-hamm-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona590-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona634-hanau-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona634-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona637-aschaffenburg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona637-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona645-gro-gerau-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona645-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona652-taunusstein-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona652-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona653-eltville-am-rhein-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona653-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona655-limburg-an-der-lahn-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona655-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona675-worms-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona675-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona882-ravensburg-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona882-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona890-ulm-2026-10-09": "Google Maps (Apify, 09.10.2026)",
    "zona890-overpass-2026-10-09": "Overpass/OSM (09.10.2026)",
    "zona32-herford-2026-08-21": "Google Maps (Apify, 21.08.2026)",
    "zona32-overpass-2026-08-21": "Overpass/OSM (21.08.2026)",
    "zona33-bielefeld-2026-08-25": "Google Maps (Apify, 21.08.2026)",
    "zona34-kassel-2026-08-28": "Google Maps (Apify, 28.08.2026)",
    "zona33-overpass-2026-09-03": "Overpass/OSM (03.09.2026)",
    "zona34-overpass-2026-09-03": "Overpass/OSM (03.09.2026)",
    "zona35-giessen-2026-08-28": "Google Maps (Apify, 02.09.2026)",
    "zona35-overpass-2026-09-02": "Overpass/OSM (02.09.2026)",
    "zona36-fulda-2026-09-01": "Google Maps (Apify, 02.09.2026)",
    "zona36-overpass-2026-09-02": "Overpass/OSM (02.09.2026)",
    "zona37-goettingen-2026-09-01": "Google Maps (Apify, 02.09.2026)",
    "zona37-overpass-2026-09-02": "Overpass/OSM (02.09.2026)",
    "zona38-braunschweig-2026-09-01": "Google Maps (Apify, 02.09.2026)",
    "zona38-overpass-2026-09-03": "Overpass/OSM (03.09.2026)",
    "zona39-magdeburg-2026-09-01": "Google Maps (Apify, 02.09.2026)",
    "zona39-overpass-2026-09-03": "Overpass/OSM (03.09.2026)",
    "zona40-duesseldorf-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona40-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    # Zone 41 reads its own Maps run and, through "maps_dazu", the places
    # the zone 40 run found in Neuss, Kaarst and Dormagen - same day.
    "zona41-moenchengladbach-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona41-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    # Zone 42 reads its own run and the zone 40 run's places in Solingen
    # and west Wuppertal - same day.
    "zona42-wuppertal-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona42-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    "zona44-dortmund-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona44-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    "zona45-essen-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona45-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    "zona47-duisburg-2026-09-29": "Google Maps (Apify, 29.09.2026)",
    "zona47-overpass-2026-09-29": "Overpass/OSM (29.09.2026)",
    "zona48-muenster-2026-09-30": "Google Maps (Apify, 30.09.2026)",
    "zona48-overpass-2026-09-30": "Overpass/OSM (30.09.2026)",
    "zona49-osnabrueck-2026-09-30": "Google Maps (Apify, 30.09.2026)",
    "zona49-overpass-2026-09-30": "Overpass/OSM (30.09.2026)",
    "zona50-koeln-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona50-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona51-koeln-ost-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona51-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona52-aachen-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona52-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona53-bonn-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona53-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona55-mainz-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona60-frankfurt-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona60-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona63-offenbach-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona63-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona64-darmstadt-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona64-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona65-wiesbaden-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona65-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona66-saarbruecken-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona66-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona67-ludwigshafen-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona67-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona68-mannheim-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona68-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona69-heidelberg-2026-10-07": "Google Maps (Apify, 07.10.2026)",
    "zona69-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona70-stuttgart-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona70-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona71-ludwigsburg-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona71-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona72-tuebingen-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona72-overpass-2026-10-09": "Overpass/OSM (08.10.2026)",
    "zona73-goeppingen-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona73-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona74-heilbronn-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona74-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona75-pforzheim-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona75-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona76-karlsruhe-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona76-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona77-offenburg-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona77-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona78-konstanz-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona78-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona79-freiburg-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona79-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona8-muenchen-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona8-overpass-2026-10-08": "Overpass/OSM (08.10.2026)",
    "zona83-rosenheim-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona83-overpass-2026-10-09": "Overpass/OSM (08.10.2026)",
    "zona85-ingolstadt-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona85-overpass-2026-10-09": "Overpass/OSM (08.10.2026)",
    "zona86-augsburg-2026-10-08": "Google Maps (Apify, 08.10.2026)",
    "zona86-overpass-2026-10-09": "Overpass/OSM (08.10.2026)",
    "zona55-overpass-2026-10-07": "Overpass/OSM (07.10.2026)",
    "zona41-uedesheim-2026-09-30": "Google Maps (Apify, 30.09.2026)",
    "zona45-kettwig-2026-09-30": "Google Maps (Apify, 30.09.2026)",
    # These companies were collected earlier by Gelbe Seiten and only
    # judged against the IT profile rule on 29.09.2026.
    "zonat40-45-nachtrag-2026-09-29": "Gelbe Seiten (mbledhje e vjeter, "
                                      "gjykuar 29.09.2026)",
}

# Prozessberater, 15.10.2026 (Dafina: "ky eshte jo IT, AMA TNJEJTIN SEN").
# E njejta gjeografi si zonat e IT-se te rajonit 30-39, po dosje te vetat:
# pa ato, dy grupet do te shkruanin ne te njejten dosje dhe firmat e
# njerit do te dilnin ne listen e tjetrit.
ZONEN_PROZESS = {
    "30": {"lauf": "zona30-prozess-dropcontact-2026-10-21",
           "quellen": ["zona30-prozess-2026-10-15",
                       "zona30-prozess-overpass-2026-10-21"]},
    "32": {"lauf": "zona32-prozess-dropcontact-2026-10-15",
           "quellen": ["zona32-prozess-2026-10-15",
                       "zona32-prozess-overpass-2026-10-15"]},
    "33": {"lauf": "zona33-prozess-dropcontact-2026-10-15",
           "quellen": ["zona33-prozess-2026-10-15",
                       "zona33-prozess-overpass-2026-10-15"]},
    "34": {"lauf": "zona34-prozess-dropcontact-2026-10-15",
           "quellen": ["zona34-prozess-2026-10-15",
                       "zona34-prozess-overpass-2026-10-15"]},
    "35": {"lauf": "zona35-prozess-dropcontact-2026-10-15",
           "quellen": ["zona35-prozess-2026-10-15",
                       "zona35-prozess-overpass-2026-10-15"]},
    "36": {"lauf": "zona36-prozess-dropcontact-2026-10-15",
           "quellen": ["zona36-prozess-2026-10-15",
                       "zona36-prozess-overpass-2026-10-15"]},
    "37": {"lauf": "zona37-prozess-dropcontact-2026-10-15",
           "quellen": ["zona37-prozess-2026-10-15",
                       "zona37-prozess-overpass-2026-10-15"]},
    "38": {"lauf": "zona38-prozess-dropcontact-2026-10-15",
           "quellen": ["zona38-prozess-2026-10-15",
                       "zona38-prozess-overpass-2026-10-15"]},
    "39": {"lauf": "zona39-prozess-dropcontact-2026-10-15",
           "quellen": ["zona39-prozess-2026-10-15",
                       "zona39-prozess-overpass-2026-10-15"]},
    # Te gjitha zonat e tjera, 15.10.2026 - konsulentet ne tere rajonin.
    "40": {"lauf": "zona40-prozess-dropcontact-2026-10-15",
           "quellen": ["zona40-prozess-2026-10-15",
                       "zona40-prozess-overpass-2026-10-16"]},
    "41": {"lauf": "zona41-prozess-dropcontact-2026-10-15",
           "quellen": ["zona41-prozess-2026-10-15",
                       "zona41-prozess-overpass-2026-10-19"]},
    "414": {"lauf": "zona414-prozess-dropcontact-2026-10-15",
           "quellen": ["zona414-prozess-2026-10-15",
                       "zona414-prozess-overpass-2026-10-19"]},
    "4151": {"lauf": "zona4151-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4151-prozess-2026-10-15",
                       "zona4151-prozess-overpass-2026-10-19"]},
    "417": {"lauf": "zona417-prozess-dropcontact-2026-10-15",
           "quellen": ["zona417-prozess-2026-10-15",
                       "zona417-prozess-overpass-2026-10-19"]},
    "42": {"lauf": "zona42-prozess-dropcontact-2026-10-15",
           "quellen": ["zona42-prozess-2026-10-15",
                       "zona42-prozess-overpass-2026-10-16"]},
    "425": {"lauf": "zona425-prozess-dropcontact-2026-10-15",
           "quellen": ["zona425-prozess-2026-10-15",
                       "zona425-prozess-overpass-2026-10-19"]},
    "44": {"lauf": "zona44-prozess-dropcontact-2026-10-15",
           "quellen": ["zona44-prozess-2026-10-15",
                       "zona44-prozess-overpass-2026-10-16"]},
    "445": {"lauf": "zona445-prozess-dropcontact-2026-10-15",
           "quellen": ["zona445-prozess-2026-10-15",
                       "zona445-prozess-overpass-2026-10-19"]},
    "4453": {"lauf": "zona4453-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4453-prozess-2026-10-15",
                       "zona4453-prozess-overpass-2026-10-19"]},
    "45": {"lauf": "zona45-prozess-dropcontact-2026-10-15",
           "quellen": ["zona45-prozess-2026-10-15",
                       "zona45-prozess-overpass-2026-10-16"]},
    "452": {"lauf": "zona452-prozess-dropcontact-2026-10-15",
           "quellen": ["zona452-prozess-2026-10-15",
                       "zona452-prozess-overpass-2026-10-16"]},
    "4552": {"lauf": "zona4552-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4552-prozess-2026-10-15",
                       "zona4552-prozess-overpass-2026-10-19"]},
    "456": {"lauf": "zona456-prozess-dropcontact-2026-10-15",
           "quellen": ["zona456-prozess-2026-10-15",
                       "zona456-prozess-overpass-2026-10-19"]},
    "457": {"lauf": "zona457-prozess-dropcontact-2026-10-15",
           "quellen": ["zona457-prozess-2026-10-15",
                       "zona457-prozess-overpass-2026-10-19"]},
    "4628": {"lauf": "zona4628-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4628-prozess-2026-10-15",
                       "zona4628-prozess-overpass-2026-10-19"]},
    "4639": {"lauf": "zona4639-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4639-prozess-2026-10-15",
                       "zona4639-prozess-overpass-2026-10-19"]},
    "464": {"lauf": "zona464-prozess-dropcontact-2026-10-15",
           "quellen": ["zona464-prozess-2026-10-15",
                       "zona464-prozess-overpass-2026-10-19"]},
    "47": {"lauf": "zona47-prozess-dropcontact-2026-10-15",
           "quellen": ["zona47-prozess-2026-10-15",
                       "zona47-prozess-overpass-2026-10-16"]},
    "476": {"lauf": "zona476-prozess-dropcontact-2026-10-15",
           "quellen": ["zona476-prozess-2026-10-15",
                       "zona476-prozess-overpass-2026-10-19"]},
    "48": {"lauf": "zona48-prozess-dropcontact-2026-10-15",
           "quellen": ["zona48-prozess-2026-10-15",
                       "zona48-prozess-overpass-2026-10-16"]},
    "484": {"lauf": "zona484-prozess-dropcontact-2026-10-15",
           "quellen": ["zona484-prozess-2026-10-15",
                       "zona484-prozess-overpass-2026-10-19"]},
    "485": {"lauf": "zona485-prozess-dropcontact-2026-10-15",
           "quellen": ["zona485-prozess-2026-10-15",
                       "zona485-prozess-overpass-2026-10-19"]},
    "4856": {"lauf": "zona4856-prozess-dropcontact-2026-10-15",
           "quellen": ["zona4856-prozess-2026-10-15",
                       "zona4856-prozess-overpass-2026-10-19"]},
    "49": {"lauf": "zona49-prozess-dropcontact-2026-10-15",
           "quellen": ["zona49-prozess-2026-10-15",
                       "zona49-prozess-overpass-2026-10-19"]},
    "50": {"lauf": "zona50-prozess-dropcontact-2026-10-15",
           "quellen": ["zona50-prozess-2026-10-15",
                       "zona50-prozess-overpass-2026-10-16"]},
    "501": {"lauf": "zona501-prozess-dropcontact-2026-10-15",
           "quellen": ["zona501-prozess-2026-10-15",
                       "zona501-prozess-overpass-2026-10-19"]},
    "5012": {"lauf": "zona5012-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5012-prozess-2026-10-15",
                       "zona5012-prozess-overpass-2026-10-19"]},
    "51": {"lauf": "zona51-prozess-dropcontact-2026-10-15",
           "quellen": ["zona51-prozess-2026-10-15",
                       "zona51-prozess-overpass-2026-10-16"]},
    "5164": {"lauf": "zona5164-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5164-prozess-2026-10-15",
                       "zona5164-prozess-overpass-2026-10-19"]},
    "52": {"lauf": "zona52-prozess-dropcontact-2026-10-15",
           "quellen": ["zona52-prozess-2026-10-15",
                       "zona52-prozess-overpass-2026-10-19"]},
    "5222": {"lauf": "zona5222-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5222-prozess-2026-10-15",
                       "zona5222-prozess-overpass-2026-10-19"]},
    "523": {"lauf": "zona523-prozess-dropcontact-2026-10-15",
           "quellen": ["zona523-prozess-2026-10-15",
                       "zona523-prozess-overpass-2026-10-19"]},
    "5252": {"lauf": "zona5252-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5252-prozess-2026-10-15",
                       "zona5252-prozess-overpass-2026-10-19"]},
    "53": {"lauf": "zona53-prozess-dropcontact-2026-10-15",
           "quellen": ["zona53-prozess-2026-10-15",
                       "zona53-prozess-overpass-2026-10-16"]},
    "538": {"lauf": "zona538-prozess-dropcontact-2026-10-15",
           "quellen": ["zona538-prozess-2026-10-15",
                       "zona538-prozess-overpass-2026-10-19"]},
    "5384": {"lauf": "zona5384-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5384-prozess-2026-10-15",
                       "zona5384-prozess-overpass-2026-10-19"]},
    "542": {"lauf": "zona542-prozess-dropcontact-2026-10-15",
           "quellen": ["zona542-prozess-2026-10-15",
                       "zona542-prozess-overpass-2026-10-19"]},
    "55": {"lauf": "zona55-prozess-dropcontact-2026-10-15",
           "quellen": ["zona55-prozess-2026-10-15",
                       "zona55-prozess-overpass-2026-10-19"]},
    "5554": {"lauf": "zona5554-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5554-prozess-2026-10-15",
                       "zona5554-prozess-overpass-2026-10-19"]},
    "560": {"lauf": "zona560-prozess-dropcontact-2026-10-15",
           "quellen": ["zona560-prozess-2026-10-15",
                       "zona560-prozess-overpass-2026-10-19"]},
    "565": {"lauf": "zona565-prozess-dropcontact-2026-10-15",
           "quellen": ["zona565-prozess-2026-10-15",
                       "zona565-prozess-overpass-2026-10-19"]},
    "570": {"lauf": "zona570-prozess-dropcontact-2026-10-15",
           "quellen": ["zona570-prozess-2026-10-15",
                       "zona570-prozess-overpass-2026-10-19"]},
    "574": {"lauf": "zona574-prozess-dropcontact-2026-10-15",
           "quellen": ["zona574-prozess-2026-10-15",
                       "zona574-prozess-overpass-2026-10-19"]},
    "58": {"lauf": "zona58-prozess-dropcontact-2026-10-15",
           "quellen": ["zona58-prozess-2026-10-15",
                       "zona58-prozess-overpass-2026-10-19"]},
    "585": {"lauf": "zona585-prozess-dropcontact-2026-10-15",
           "quellen": ["zona585-prozess-2026-10-15",
                       "zona585-prozess-overpass-2026-10-19"]},
    "586": {"lauf": "zona586-prozess-dropcontact-2026-10-15",
           "quellen": ["zona586-prozess-2026-10-15",
                       "zona586-prozess-overpass-2026-10-19"]},
    "59": {"lauf": "zona59-prozess-dropcontact-2026-10-15",
           "quellen": ["zona59-prozess-2026-10-15",
                       "zona59-prozess-overpass-2026-10-19"]},
    "590": {"lauf": "zona590-prozess-dropcontact-2026-10-15",
           "quellen": ["zona590-prozess-2026-10-15",
                       "zona590-prozess-overpass-2026-10-19"]},
    "5942": {"lauf": "zona5942-prozess-dropcontact-2026-10-15",
           "quellen": ["zona5942-prozess-2026-10-15",
                       "zona5942-prozess-overpass-2026-10-19"]},
    "60": {"lauf": "zona60-prozess-dropcontact-2026-10-15",
           "quellen": ["zona60-prozess-2026-10-15",
                       "zona60-prozess-overpass-2026-10-16"]},
    "63": {"lauf": "zona63-prozess-dropcontact-2026-10-15",
           "quellen": ["zona63-prozess-2026-10-15",
                       "zona63-prozess-overpass-2026-10-19"]},
    "634": {"lauf": "zona634-prozess-dropcontact-2026-10-15",
           "quellen": ["zona634-prozess-2026-10-15",
                       "zona634-prozess-overpass-2026-10-19"]},
    "637": {"lauf": "zona637-prozess-dropcontact-2026-10-15",
           "quellen": ["zona637-prozess-2026-10-15",
                       "zona637-prozess-overpass-2026-10-19"]},
    "64": {"lauf": "zona64-prozess-dropcontact-2026-10-15",
           "quellen": ["zona64-prozess-2026-10-15",
                       "zona64-prozess-overpass-2026-10-19"]},
    "645": {"lauf": "zona645-prozess-dropcontact-2026-10-15",
           "quellen": ["zona645-prozess-2026-10-15",
                       "zona645-prozess-overpass-2026-10-20"]},
    "65": {"lauf": "zona65-prozess-dropcontact-2026-10-15",
           "quellen": ["zona65-prozess-2026-10-15",
                       "zona65-prozess-overpass-2026-10-19"]},
    "652": {"lauf": "zona652-prozess-dropcontact-2026-10-15",
           "quellen": ["zona652-prozess-2026-10-15",
                       "zona652-prozess-overpass-2026-10-20"]},
    "653": {"lauf": "zona653-prozess-dropcontact-2026-10-15",
           "quellen": ["zona653-prozess-2026-10-15",
                       "zona653-prozess-overpass-2026-10-20"]},
    "655": {"lauf": "zona655-prozess-dropcontact-2026-10-15",
           "quellen": ["zona655-prozess-2026-10-15",
                       "zona655-prozess-overpass-2026-10-20"]},
    "66": {"lauf": "zona66-prozess-dropcontact-2026-10-15",
           "quellen": ["zona66-prozess-2026-10-15",
                       "zona66-prozess-overpass-2026-10-19"]},
    "665": {"lauf": "zona665-prozess-dropcontact-2026-10-15",
           "quellen": ["zona665-prozess-2026-10-15",
                       "zona665-prozess-overpass-2026-10-20"]},
    "6695": {"lauf": "zona6695-prozess-dropcontact-2026-10-15",
           "quellen": ["zona6695-prozess-2026-10-15",
                       "zona6695-prozess-overpass-2026-10-20"]},
    "67": {"lauf": "zona67-prozess-dropcontact-2026-10-15",
           "quellen": ["zona67-prozess-2026-10-15",
                       "zona67-prozess-overpass-2026-10-19"]},
    "6743": {"lauf": "zona6743-prozess-dropcontact-2026-10-15",
           "quellen": ["zona6743-prozess-2026-10-15",
                       "zona6743-prozess-overpass-2026-10-20"]},
    "675": {"lauf": "zona675-prozess-dropcontact-2026-10-15",
           "quellen": ["zona675-prozess-2026-10-15",
                       "zona675-prozess-overpass-2026-10-20"]},
    "68": {"lauf": "zona68-prozess-dropcontact-2026-10-15",
           "quellen": ["zona68-prozess-2026-10-15",
                       "zona68-prozess-overpass-2026-10-16"]},
    "69": {"lauf": "zona69-prozess-dropcontact-2026-10-15",
           "quellen": ["zona69-prozess-2026-10-15",
                       "zona69-prozess-overpass-2026-10-19"]},
    "70": {"lauf": "zona70-prozess-dropcontact-2026-10-15",
           "quellen": ["zona70-prozess-2026-10-15",
                       "zona70-prozess-overpass-2026-10-16"]},
    "71": {"lauf": "zona71-prozess-dropcontact-2026-10-15",
           "quellen": ["zona71-prozess-2026-10-15",
                       "zona71-prozess-overpass-2026-10-19"]},
    "711": {"lauf": "zona711-prozess-dropcontact-2026-10-15",
           "quellen": ["zona711-prozess-2026-10-15",
                       "zona711-prozess-overpass-2026-10-20"]},
    "7133": {"lauf": "zona7133-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7133-prozess-2026-10-15",
                       "zona7133-prozess-overpass-2026-10-20"]},
    "72": {"lauf": "zona72-prozess-dropcontact-2026-10-15",
           "quellen": ["zona72-prozess-2026-10-15",
                       "zona72-prozess-overpass-2026-10-19"]},
    "724": {"lauf": "zona724-prozess-dropcontact-2026-10-15",
           "quellen": ["zona724-prozess-2026-10-15",
                       "zona724-prozess-overpass-2026-10-20"]},
    "7248": {"lauf": "zona7248-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7248-prozess-2026-10-15",
                       "zona7248-prozess-overpass-2026-10-20"]},
    "73": {"lauf": "zona73-prozess-dropcontact-2026-10-15",
           "quellen": ["zona73-prozess-2026-10-15",
                       "zona73-prozess-overpass-2026-10-19"]},
    "7352": {"lauf": "zona7352-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7352-prozess-2026-10-15",
                       "zona7352-prozess-overpass-2026-10-20"]},
    "74": {"lauf": "zona74-prozess-dropcontact-2026-10-15",
           "quellen": ["zona74-prozess-2026-10-15",
                       "zona74-prozess-overpass-2026-10-19"]},
    "7452": {"lauf": "zona7452-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7452-prozess-2026-10-15",
                       "zona7452-prozess-overpass-2026-10-20"]},
    "75": {"lauf": "zona75-prozess-dropcontact-2026-10-15",
           "quellen": ["zona75-prozess-2026-10-15",
                       "zona75-prozess-overpass-2026-10-19"]},
    "76": {"lauf": "zona76-prozess-dropcontact-2026-10-15",
           "quellen": ["zona76-prozess-2026-10-15",
                       "zona76-prozess-overpass-2026-10-19"]},
    "7643": {"lauf": "zona7643-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7643-prozess-2026-10-15",
                       "zona7643-prozess-overpass-2026-10-20"]},
    "7672": {"lauf": "zona7672-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7672-prozess-2026-10-15",
                       "zona7672-prozess-overpass-2026-10-20"]},
    "77": {"lauf": "zona77-prozess-dropcontact-2026-10-15",
           "quellen": ["zona77-prozess-2026-10-15",
                       "zona77-prozess-overpass-2026-10-19"]},
    "78": {"lauf": "zona78-prozess-dropcontact-2026-10-15",
           "quellen": ["zona78-prozess-2026-10-15",
                       "zona78-prozess-overpass-2026-10-19"]},
    "79": {"lauf": "zona79-prozess-dropcontact-2026-10-15",
           "quellen": ["zona79-prozess-2026-10-15",
                       "zona79-prozess-overpass-2026-10-19"]},
    "7931": {"lauf": "zona7931-prozess-dropcontact-2026-10-15",
           "quellen": ["zona7931-prozess-2026-10-15",
                       "zona7931-prozess-overpass-2026-10-20"]},
    "795": {"lauf": "zona795-prozess-dropcontact-2026-10-15",
           "quellen": ["zona795-prozess-2026-10-15",
                       "zona795-prozess-overpass-2026-10-20"]},
    "8": {"lauf": "zona8-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8-prozess-2026-10-15",
                       "zona8-prozess-overpass-2026-10-16"]},
    "8225": {"lauf": "zona8225-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8225-prozess-2026-10-15",
                       "zona8225-prozess-overpass-2026-10-20"]},
    "823": {"lauf": "zona823-prozess-dropcontact-2026-10-15",
           "quellen": ["zona823-prozess-2026-10-15",
                       "zona823-prozess-overpass-2026-10-20"]},
    "83": {"lauf": "zona83-prozess-dropcontact-2026-10-15",
           "quellen": ["zona83-prozess-2026-10-15",
                       "zona83-prozess-overpass-2026-10-19"]},
    "840": {"lauf": "zona840-prozess-dropcontact-2026-10-15",
           "quellen": ["zona840-prozess-2026-10-15",
                       "zona840-prozess-overpass-2026-10-20"]},
    "85": {"lauf": "zona85-prozess-dropcontact-2026-10-15",
           "quellen": ["zona85-prozess-2026-10-15",
                       "zona85-prozess-overpass-2026-10-19"]},
    "8527": {"lauf": "zona8527-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8527-prozess-2026-10-15",
                       "zona8527-prozess-overpass-2026-10-20"]},
    "8535": {"lauf": "zona8535-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8535-prozess-2026-10-15",
                       "zona8535-prozess-overpass-2026-10-20"]},
    "86": {"lauf": "zona86-prozess-dropcontact-2026-10-15",
           "quellen": ["zona86-prozess-2026-10-15",
                       "zona86-prozess-overpass-2026-10-19"]},
    "8689": {"lauf": "zona8689-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8689-prozess-2026-10-15",
                       "zona8689-prozess-overpass-2026-10-20"]},
    "8743": {"lauf": "zona8743-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8743-prozess-2026-10-15",
                       "zona8743-prozess-overpass-2026-10-20"]},
    "88": {"lauf": "zona88-prozess-dropcontact-2026-10-15",
           "quellen": ["zona88-prozess-2026-10-15",
                       "zona88-prozess-overpass-2026-10-20"]},
    "8804": {"lauf": "zona8804-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8804-prozess-2026-10-15",
                       "zona8804-prozess-overpass-2026-10-20"]},
    "882": {"lauf": "zona882-prozess-dropcontact-2026-10-15",
           "quellen": ["zona882-prozess-2026-10-15",
                       "zona882-prozess-overpass-2026-10-20"]},
    "890": {"lauf": "zona890-prozess-dropcontact-2026-10-15",
           "quellen": ["zona890-prozess-2026-10-15",
                       "zona890-prozess-overpass-2026-10-20"]},
    "8931": {"lauf": "zona8931-prozess-dropcontact-2026-10-15",
           "quellen": ["zona8931-prozess-2026-10-15",
                       "zona8931-prozess-overpass-2026-10-20"]},
    "895": {"lauf": "zona895-prozess-dropcontact-2026-10-15",
           "quellen": ["zona895-prozess-2026-10-15",
                       "zona895-prozess-overpass-2026-10-20"]},
}

ZONEN_UB = {
    # Unternehmensberater, 21.10.2026 - profili i trete.
    "30": {"lauf": "zona30-ub-dropcontact-2026-10-21",
           "quellen": ["zona30-ub-2026-10-21",
                       "zona30-ub-overpass-2026-10-21"]},
    "32": {"lauf": "zona32-ub-dropcontact-2026-10-21",
           "quellen": ["zona32-ub-2026-10-21",
                       "zona32-ub-overpass-2026-10-21"]},
    "33": {"lauf": "zona33-ub-dropcontact-2026-10-21",
           "quellen": ["zona33-ub-2026-10-21",
                       "zona33-ub-overpass-2026-10-21"]},
    "34": {"lauf": "zona34-ub-dropcontact-2026-10-21",
           "quellen": ["zona34-ub-2026-10-21",
                       "zona34-ub-overpass-2026-10-21"]},
    "35": {"lauf": "zona35-ub-dropcontact-2026-10-21",
           "quellen": ["zona35-ub-2026-10-21",
                       "zona35-ub-overpass-2026-10-21"]},
    "36": {"lauf": "zona36-ub-dropcontact-2026-10-21",
           "quellen": ["zona36-ub-2026-10-21",
                       "zona36-ub-overpass-2026-10-21"]},
    "37": {"lauf": "zona37-ub-dropcontact-2026-10-21",
           "quellen": ["zona37-ub-2026-10-21",
                       "zona37-ub-overpass-2026-10-21"]},
    "38": {"lauf": "zona38-ub-dropcontact-2026-10-21",
           "quellen": ["zona38-ub-2026-10-21",
                       "zona38-ub-overpass-2026-10-21"]},
    "39": {"lauf": "zona39-ub-dropcontact-2026-10-21",
           "quellen": ["zona39-ub-2026-10-21",
                       "zona39-ub-overpass-2026-10-21"]},
    "40": {"lauf": "zona40-ub-dropcontact-2026-10-21",
           "quellen": ["zona40-ub-2026-10-21",
                       "zona40-ub-overpass-2026-10-21"]},
    "41": {"lauf": "zona41-ub-dropcontact-2026-10-21",
           "quellen": ["zona41-ub-2026-10-21",
                       "zona41-ub-overpass-2026-10-21"]},
    "414": {"lauf": "zona414-ub-dropcontact-2026-10-21",
           "quellen": ["zona414-ub-2026-10-21",
                       "zona414-ub-overpass-2026-10-21"]},
    "4151": {"lauf": "zona4151-ub-dropcontact-2026-10-21",
           "quellen": ["zona4151-ub-2026-10-21",
                       "zona4151-ub-overpass-2026-10-21"]},
    "417": {"lauf": "zona417-ub-dropcontact-2026-10-21",
           "quellen": ["zona417-ub-2026-10-21",
                       "zona417-ub-overpass-2026-10-21"]},
    "42": {"lauf": "zona42-ub-dropcontact-2026-10-21",
           "quellen": ["zona42-ub-2026-10-21",
                       "zona42-ub-overpass-2026-10-21"]},
    "425": {"lauf": "zona425-ub-dropcontact-2026-10-21",
           "quellen": ["zona425-ub-2026-10-21",
                       "zona425-ub-overpass-2026-10-21"]},
    "44": {"lauf": "zona44-ub-dropcontact-2026-10-21",
           "quellen": ["zona44-ub-2026-10-21",
                       "zona44-ub-overpass-2026-10-21"]},
    "445": {"lauf": "zona445-ub-dropcontact-2026-10-21",
           "quellen": ["zona445-ub-2026-10-21",
                       "zona445-ub-overpass-2026-10-21"]},
    "4453": {"lauf": "zona4453-ub-dropcontact-2026-10-21",
           "quellen": ["zona4453-ub-2026-10-21",
                       "zona4453-ub-overpass-2026-10-21"]},
    "45": {"lauf": "zona45-ub-dropcontact-2026-10-21",
           "quellen": ["zona45-ub-2026-10-21",
                       "zona45-ub-overpass-2026-10-21"]},
    "452": {"lauf": "zona452-ub-dropcontact-2026-10-21",
           "quellen": ["zona452-ub-2026-10-21",
                       "zona452-ub-overpass-2026-10-21"]},
    "4552": {"lauf": "zona4552-ub-dropcontact-2026-10-21",
           "quellen": ["zona4552-ub-2026-10-21",
                       "zona4552-ub-overpass-2026-10-21"]},
    "456": {"lauf": "zona456-ub-dropcontact-2026-10-21",
           "quellen": ["zona456-ub-2026-10-21",
                       "zona456-ub-overpass-2026-10-21"]},
    "457": {"lauf": "zona457-ub-dropcontact-2026-10-21",
           "quellen": ["zona457-ub-2026-10-21",
                       "zona457-ub-overpass-2026-10-21"]},
    "4628": {"lauf": "zona4628-ub-dropcontact-2026-10-21",
           "quellen": ["zona4628-ub-2026-10-21",
                       "zona4628-ub-overpass-2026-10-21"]},
    "4639": {"lauf": "zona4639-ub-dropcontact-2026-10-21",
           "quellen": ["zona4639-ub-2026-10-21",
                       "zona4639-ub-overpass-2026-10-21"]},
    "464": {"lauf": "zona464-ub-dropcontact-2026-10-21",
           "quellen": ["zona464-ub-2026-10-21",
                       "zona464-ub-overpass-2026-10-21"]},
    "47": {"lauf": "zona47-ub-dropcontact-2026-10-21",
           "quellen": ["zona47-ub-2026-10-21",
                       "zona47-ub-overpass-2026-10-21"]},
    "476": {"lauf": "zona476-ub-dropcontact-2026-10-21",
           "quellen": ["zona476-ub-2026-10-21",
                       "zona476-ub-overpass-2026-10-21"]},
    "48": {"lauf": "zona48-ub-dropcontact-2026-10-21",
           "quellen": ["zona48-ub-2026-10-21",
                       "zona48-ub-overpass-2026-10-21"]},
    "484": {"lauf": "zona484-ub-dropcontact-2026-10-21",
           "quellen": ["zona484-ub-2026-10-21",
                       "zona484-ub-overpass-2026-10-21"]},
    "485": {"lauf": "zona485-ub-dropcontact-2026-10-21",
           "quellen": ["zona485-ub-2026-10-21",
                       "zona485-ub-overpass-2026-10-21"]},
    "4856": {"lauf": "zona4856-ub-dropcontact-2026-10-21",
           "quellen": ["zona4856-ub-2026-10-21",
                       "zona4856-ub-overpass-2026-10-21"]},
    "49": {"lauf": "zona49-ub-dropcontact-2026-10-21",
           "quellen": ["zona49-ub-2026-10-21",
                       "zona49-ub-overpass-2026-10-21"]},
    "50": {"lauf": "zona50-ub-dropcontact-2026-10-21",
           "quellen": ["zona50-ub-2026-10-21",
                       "zona50-ub-overpass-2026-10-21"]},
    "501": {"lauf": "zona501-ub-dropcontact-2026-10-21",
           "quellen": ["zona501-ub-2026-10-21",
                       "zona501-ub-overpass-2026-10-21"]},
    "5012": {"lauf": "zona5012-ub-dropcontact-2026-10-21",
           "quellen": ["zona5012-ub-2026-10-21",
                       "zona5012-ub-overpass-2026-10-21"]},
    "51": {"lauf": "zona51-ub-dropcontact-2026-10-21",
           "quellen": ["zona51-ub-2026-10-21",
                       "zona51-ub-overpass-2026-10-21"]},
    "5164": {"lauf": "zona5164-ub-dropcontact-2026-10-21",
           "quellen": ["zona5164-ub-2026-10-21",
                       "zona5164-ub-overpass-2026-10-21"]},
    "52": {"lauf": "zona52-ub-dropcontact-2026-10-21",
           "quellen": ["zona52-ub-2026-10-21",
                       "zona52-ub-overpass-2026-10-21"]},
    "5222": {"lauf": "zona5222-ub-dropcontact-2026-10-21",
           "quellen": ["zona5222-ub-2026-10-21",
                       "zona5222-ub-overpass-2026-10-21"]},
    "523": {"lauf": "zona523-ub-dropcontact-2026-10-21",
           "quellen": ["zona523-ub-2026-10-21",
                       "zona523-ub-overpass-2026-10-21"]},
    "5252": {"lauf": "zona5252-ub-dropcontact-2026-10-21",
           "quellen": ["zona5252-ub-2026-10-21",
                       "zona5252-ub-overpass-2026-10-21"]},
    "53": {"lauf": "zona53-ub-dropcontact-2026-10-21",
           "quellen": ["zona53-ub-2026-10-21",
                       "zona53-ub-overpass-2026-10-21"]},
    "538": {"lauf": "zona538-ub-dropcontact-2026-10-21",
           "quellen": ["zona538-ub-2026-10-21",
                       "zona538-ub-overpass-2026-10-21"]},
    "5384": {"lauf": "zona5384-ub-dropcontact-2026-10-21",
           "quellen": ["zona5384-ub-2026-10-21",
                       "zona5384-ub-overpass-2026-10-21"]},
    "542": {"lauf": "zona542-ub-dropcontact-2026-10-21",
           "quellen": ["zona542-ub-2026-10-21",
                       "zona542-ub-overpass-2026-10-21"]},
    "55": {"lauf": "zona55-ub-dropcontact-2026-10-21",
           "quellen": ["zona55-ub-2026-10-21",
                       "zona55-ub-overpass-2026-10-21"]},
    "5554": {"lauf": "zona5554-ub-dropcontact-2026-10-21",
           "quellen": ["zona5554-ub-2026-10-21",
                       "zona5554-ub-overpass-2026-10-21"]},
    "560": {"lauf": "zona560-ub-dropcontact-2026-10-21",
           "quellen": ["zona560-ub-2026-10-21",
                       "zona560-ub-overpass-2026-10-21"]},
    "565": {"lauf": "zona565-ub-dropcontact-2026-10-21",
           "quellen": ["zona565-ub-2026-10-21",
                       "zona565-ub-overpass-2026-10-21"]},
    "570": {"lauf": "zona570-ub-dropcontact-2026-10-21",
           "quellen": ["zona570-ub-2026-10-21",
                       "zona570-ub-overpass-2026-10-21"]},
    "574": {"lauf": "zona574-ub-dropcontact-2026-10-21",
           "quellen": ["zona574-ub-2026-10-21",
                       "zona574-ub-overpass-2026-10-21"]},
    "58": {"lauf": "zona58-ub-dropcontact-2026-10-21",
           "quellen": ["zona58-ub-2026-10-21",
                       "zona58-ub-overpass-2026-10-21"]},
    "585": {"lauf": "zona585-ub-dropcontact-2026-10-21",
           "quellen": ["zona585-ub-2026-10-21",
                       "zona585-ub-overpass-2026-10-21"]},
    "586": {"lauf": "zona586-ub-dropcontact-2026-10-21",
           "quellen": ["zona586-ub-2026-10-21",
                       "zona586-ub-overpass-2026-10-21"]},
    "59": {"lauf": "zona59-ub-dropcontact-2026-10-21",
           "quellen": ["zona59-ub-2026-10-21",
                       "zona59-ub-overpass-2026-10-21"]},
    "590": {"lauf": "zona590-ub-dropcontact-2026-10-21",
           "quellen": ["zona590-ub-2026-10-21",
                       "zona590-ub-overpass-2026-10-21"]},
    "5942": {"lauf": "zona5942-ub-dropcontact-2026-10-21",
           "quellen": ["zona5942-ub-2026-10-21",
                       "zona5942-ub-overpass-2026-10-21"]},
    "60": {"lauf": "zona60-ub-dropcontact-2026-10-21",
           "quellen": ["zona60-ub-2026-10-21",
                       "zona60-ub-overpass-2026-10-21"]},
    "63": {"lauf": "zona63-ub-dropcontact-2026-10-21",
           "quellen": ["zona63-ub-2026-10-21",
                       "zona63-ub-overpass-2026-10-21"]},
    "634": {"lauf": "zona634-ub-dropcontact-2026-10-21",
           "quellen": ["zona634-ub-2026-10-21",
                       "zona634-ub-overpass-2026-10-21"]},
    "637": {"lauf": "zona637-ub-dropcontact-2026-10-21",
           "quellen": ["zona637-ub-2026-10-21",
                       "zona637-ub-overpass-2026-10-21"]},
    "64": {"lauf": "zona64-ub-dropcontact-2026-10-21",
           "quellen": ["zona64-ub-2026-10-21",
                       "zona64-ub-overpass-2026-10-21"]},
    "645": {"lauf": "zona645-ub-dropcontact-2026-10-21",
           "quellen": ["zona645-ub-2026-10-21",
                       "zona645-ub-overpass-2026-10-21"]},
    "65": {"lauf": "zona65-ub-dropcontact-2026-10-21",
           "quellen": ["zona65-ub-2026-10-21",
                       "zona65-ub-overpass-2026-10-21"]},
    "652": {"lauf": "zona652-ub-dropcontact-2026-10-21",
           "quellen": ["zona652-ub-2026-10-21",
                       "zona652-ub-overpass-2026-10-21"]},
    "653": {"lauf": "zona653-ub-dropcontact-2026-10-21",
           "quellen": ["zona653-ub-2026-10-21",
                       "zona653-ub-overpass-2026-10-21"]},
    "655": {"lauf": "zona655-ub-dropcontact-2026-10-21",
           "quellen": ["zona655-ub-2026-10-21",
                       "zona655-ub-overpass-2026-10-21"]},
    "66": {"lauf": "zona66-ub-dropcontact-2026-10-21",
           "quellen": ["zona66-ub-2026-10-21",
                       "zona66-ub-overpass-2026-10-21"]},
    "665": {"lauf": "zona665-ub-dropcontact-2026-10-21",
           "quellen": ["zona665-ub-2026-10-21",
                       "zona665-ub-overpass-2026-10-21"]},
    "6695": {"lauf": "zona6695-ub-dropcontact-2026-10-21",
           "quellen": ["zona6695-ub-2026-10-21",
                       "zona6695-ub-overpass-2026-10-21"]},
    "67": {"lauf": "zona67-ub-dropcontact-2026-10-21",
           "quellen": ["zona67-ub-2026-10-21",
                       "zona67-ub-overpass-2026-10-21"]},
    "6743": {"lauf": "zona6743-ub-dropcontact-2026-10-21",
           "quellen": ["zona6743-ub-2026-10-21",
                       "zona6743-ub-overpass-2026-10-21"]},
    "675": {"lauf": "zona675-ub-dropcontact-2026-10-21",
           "quellen": ["zona675-ub-2026-10-21",
                       "zona675-ub-overpass-2026-10-21"]},
    "68": {"lauf": "zona68-ub-dropcontact-2026-10-21",
           "quellen": ["zona68-ub-2026-10-21",
                       "zona68-ub-overpass-2026-10-21"]},
    "69": {"lauf": "zona69-ub-dropcontact-2026-10-21",
           "quellen": ["zona69-ub-2026-10-21",
                       "zona69-ub-overpass-2026-10-21"]},
    "70": {"lauf": "zona70-ub-dropcontact-2026-10-21",
           "quellen": ["zona70-ub-2026-10-21",
                       "zona70-ub-overpass-2026-10-21"]},
    "71": {"lauf": "zona71-ub-dropcontact-2026-10-21",
           "quellen": ["zona71-ub-2026-10-21",
                       "zona71-ub-overpass-2026-10-21"]},
    "711": {"lauf": "zona711-ub-dropcontact-2026-10-21",
           "quellen": ["zona711-ub-2026-10-21",
                       "zona711-ub-overpass-2026-10-21"]},
    "7133": {"lauf": "zona7133-ub-dropcontact-2026-10-21",
           "quellen": ["zona7133-ub-2026-10-21",
                       "zona7133-ub-overpass-2026-10-21"]},
    "72": {"lauf": "zona72-ub-dropcontact-2026-10-21",
           "quellen": ["zona72-ub-2026-10-21",
                       "zona72-ub-overpass-2026-10-21"]},
    "724": {"lauf": "zona724-ub-dropcontact-2026-10-21",
           "quellen": ["zona724-ub-2026-10-21",
                       "zona724-ub-overpass-2026-10-21"]},
    "7248": {"lauf": "zona7248-ub-dropcontact-2026-10-21",
           "quellen": ["zona7248-ub-2026-10-21",
                       "zona7248-ub-overpass-2026-10-21"]},
    "73": {"lauf": "zona73-ub-dropcontact-2026-10-21",
           "quellen": ["zona73-ub-2026-10-21",
                       "zona73-ub-overpass-2026-10-21"]},
    "7352": {"lauf": "zona7352-ub-dropcontact-2026-10-21",
           "quellen": ["zona7352-ub-2026-10-21",
                       "zona7352-ub-overpass-2026-10-21"]},
    "74": {"lauf": "zona74-ub-dropcontact-2026-10-21",
           "quellen": ["zona74-ub-2026-10-21",
                       "zona74-ub-overpass-2026-10-21"]},
    "7452": {"lauf": "zona7452-ub-dropcontact-2026-10-21",
           "quellen": ["zona7452-ub-2026-10-21",
                       "zona7452-ub-overpass-2026-10-21"]},
    "75": {"lauf": "zona75-ub-dropcontact-2026-10-21",
           "quellen": ["zona75-ub-2026-10-21",
                       "zona75-ub-overpass-2026-10-21"]},
    "76": {"lauf": "zona76-ub-dropcontact-2026-10-21",
           "quellen": ["zona76-ub-2026-10-21",
                       "zona76-ub-overpass-2026-10-21"]},
    "7643": {"lauf": "zona7643-ub-dropcontact-2026-10-21",
           "quellen": ["zona7643-ub-2026-10-21",
                       "zona7643-ub-overpass-2026-10-21"]},
    "7672": {"lauf": "zona7672-ub-dropcontact-2026-10-21",
           "quellen": ["zona7672-ub-2026-10-21",
                       "zona7672-ub-overpass-2026-10-21"]},
    "77": {"lauf": "zona77-ub-dropcontact-2026-10-21",
           "quellen": ["zona77-ub-2026-10-21",
                       "zona77-ub-overpass-2026-10-21"]},
    "78": {"lauf": "zona78-ub-dropcontact-2026-10-21",
           "quellen": ["zona78-ub-2026-10-21",
                       "zona78-ub-overpass-2026-10-21"]},
    "79": {"lauf": "zona79-ub-dropcontact-2026-10-21",
           "quellen": ["zona79-ub-2026-10-21",
                       "zona79-ub-overpass-2026-10-21"]},
    "7931": {"lauf": "zona7931-ub-dropcontact-2026-10-21",
           "quellen": ["zona7931-ub-2026-10-21",
                       "zona7931-ub-overpass-2026-10-21"]},
    "795": {"lauf": "zona795-ub-dropcontact-2026-10-21",
           "quellen": ["zona795-ub-2026-10-21",
                       "zona795-ub-overpass-2026-10-21"]},
    "8": {"lauf": "zona8-ub-dropcontact-2026-10-21",
           "quellen": ["zona8-ub-2026-10-21",
                       "zona8-ub-overpass-2026-10-21"]},
    "8225": {"lauf": "zona8225-ub-dropcontact-2026-10-21",
           "quellen": ["zona8225-ub-2026-10-21",
                       "zona8225-ub-overpass-2026-10-21"]},
    "823": {"lauf": "zona823-ub-dropcontact-2026-10-21",
           "quellen": ["zona823-ub-2026-10-21",
                       "zona823-ub-overpass-2026-10-21"]},
    "83": {"lauf": "zona83-ub-dropcontact-2026-10-21",
           "quellen": ["zona83-ub-2026-10-21",
                       "zona83-ub-overpass-2026-10-21"]},
    "840": {"lauf": "zona840-ub-dropcontact-2026-10-21",
           "quellen": ["zona840-ub-2026-10-21",
                       "zona840-ub-overpass-2026-10-21"]},
    "85": {"lauf": "zona85-ub-dropcontact-2026-10-21",
           "quellen": ["zona85-ub-2026-10-21",
                       "zona85-ub-overpass-2026-10-21"]},
    "8527": {"lauf": "zona8527-ub-dropcontact-2026-10-21",
           "quellen": ["zona8527-ub-2026-10-21",
                       "zona8527-ub-overpass-2026-10-21"]},
    "8535": {"lauf": "zona8535-ub-dropcontact-2026-10-21",
           "quellen": ["zona8535-ub-2026-10-21",
                       "zona8535-ub-overpass-2026-10-21"]},
    "86": {"lauf": "zona86-ub-dropcontact-2026-10-21",
           "quellen": ["zona86-ub-2026-10-21",
                       "zona86-ub-overpass-2026-10-21"]},
    "8689": {"lauf": "zona8689-ub-dropcontact-2026-10-21",
           "quellen": ["zona8689-ub-2026-10-21",
                       "zona8689-ub-overpass-2026-10-21"]},
    "8743": {"lauf": "zona8743-ub-dropcontact-2026-10-21",
           "quellen": ["zona8743-ub-2026-10-21",
                       "zona8743-ub-overpass-2026-10-21"]},
    "88": {"lauf": "zona88-ub-dropcontact-2026-10-21",
           "quellen": ["zona88-ub-2026-10-21",
                       "zona88-ub-overpass-2026-10-21"]},
    "8804": {"lauf": "zona8804-ub-dropcontact-2026-10-21",
           "quellen": ["zona8804-ub-2026-10-21",
                       "zona8804-ub-overpass-2026-10-21"]},
    "882": {"lauf": "zona882-ub-dropcontact-2026-10-21",
           "quellen": ["zona882-ub-2026-10-21",
                       "zona882-ub-overpass-2026-10-21"]},
    "890": {"lauf": "zona890-ub-dropcontact-2026-10-21",
           "quellen": ["zona890-ub-2026-10-21",
                       "zona890-ub-overpass-2026-10-21"]},
    "8931": {"lauf": "zona8931-ub-dropcontact-2026-10-21",
           "quellen": ["zona8931-ub-2026-10-21",
                       "zona8931-ub-overpass-2026-10-21"]},
    "895": {"lauf": "zona895-ub-dropcontact-2026-10-21",
           "quellen": ["zona895-ub-2026-10-21",
                       "zona895-ub-overpass-2026-10-21"]},
}

ZONEN_JE_ZIELGRUPPE = {"it": ZONEN, "prozess": ZONEN_PROZESS,
                       "unternehmensberater": ZONEN_UB}

ZONE = "32"
for _a in sys.argv[1:]:
    if _a.startswith("--zielgruppe="):
        ZIELGRUPPE = zielgruppe(_a.split("=", 1)[1])
    elif _a.startswith("--zone="):
        ZONE = _a.split("=", 1)[1]
    elif _a.isdigit() and len(_a) <= 5:
        # Vetem shifra = dikush e shkroi zonen pa "--zone=". Pa kete
        # ndalje, `... 417` vraponte ne heshtje si zona 32: me 09.10.2026
        # keshtu shkuan 21 kredite Dropcontact per Herfordin, qe ishte
        # kryer ne gusht, dhe listat e 25 qyteteve te re nuk u bene fare.
        #
        # Vetem shifra, se veglat ngarkohen edhe brenda testeve, dhe atje
        # sys.argv mban rruget e pytest-it: te gjitha do te ndalonin.
        sys.exit(f"Argument {_a!r} pa '--zone=': zonat shkruhen "
                 f"--zone={_a}, perndryshe vegla vrapon si zona {ZONE!r}.")
# A zone is unknown only when NO group has it. Until 27.11.2026 this line
# asked the IT table alone, so a zone that only the consultant groups have
# ("414" Neuss-Uedesheim, "452" Essen-Kettwig) stopped here as unknown -
# after Dropcontact had already been paid for it. That is how the
# consultant lists of 27.11 first came out without those two zones, and the
# process consultant list of 20.10 without zone 452. Whether the zone
# belongs to the chosen group is the next check.
if not any(ZONE in tabelle for tabelle in ZONEN_JE_ZIELGRUPPE.values()):
    sys.exit(f"Unbekannte Zone {ZONE!r}")
# For IT, "414" and "452" are corners collected on 30.09.2026 with circles of
# their own; zona32-dropcontact.py writes their contacts into the folders of
# zones 41 and 45, whose lists take them in ("quellen" of 41 and 45 above).
# They have no list of their own - said here plainly, so that a routine over
# all zones does not count them as failed, while a zone missing from a
# table by mistake still stops below.
CORNER_OF = {"it": {"414": "41", "452": "45"}}
_main_zone = CORNER_OF.get(ZIELGRUPPE.schluessel, {}).get(ZONE)
if _main_zone:
    print(f"Zone {ZONE} ({ZIELGRUPPE.name}) is a corner of zone "
          f"{_main_zone}: its contacts are in the list of zone "
          f"{_main_zone}, it has no list of its own.")
    sys.exit(0)
ZONEN = ZONEN_JE_ZIELGRUPPE[ZIELGRUPPE.schluessel]
if ZONE not in ZONEN:
    sys.exit(f"Zona {ZONE!r} nuk rri te grupi {ZIELGRUPPE.schluessel!r}")
# Emri i dosjes mban nje date, dhe mbledhja mund te kaloje mesnaten.
# Prandaj zgjidhet sipas modelit, jo sipas dates (21.10.2026).
QUELLEN = aufloesen(ZONEN[ZONE]["quellen"], PROJEKT / "laeufe/leadquellen")
_fehlt = fehlende_quellen(PROJEKT / "laeufe/leadquellen",
                          QUELLEN)
if _fehlt:
    sys.exit(f"Zona {ZONE}: mungojne dosjet e burimit {_fehlt}. Lista do "
             f"te dilte pa ato dhe do te dukej e plote. Ndreqe emrin te "
             f"ZONEN ose rinis mbledhjen.")
# Overture (Dafina, 10.12.2026): the newest judged Overture folder of the
# zone - and of its corners, whose contacts this list holds - comes after
# the folders above, found by itself. It brings only firms they do not
# know (firmen_index): their judgement, people and source stay as they are.
_CORNERS = [corner for corner, main_zone
            in CORNER_OF.get(ZIELGRUPPE.schluessel, {}).items()
            if main_zone == ZONE]
QUELLEN, OVERTURE_ORDNER, OVERTURE_NOTES = zone_chain.with_overture(
    QUELLEN, PROJEKT / "laeufe/leadquellen", [ZONE, *_CORNERS],
    ZIELGRUPPE.schluessel)
LAUF = PROJEKT / "laeufe/leadquellen" / ZONEN[ZONE]["lauf"]

# Kolonat 1-17 jane saktesisht ato te IT-Liste-Emails-Zona32-FERTIG, qe
# lista te lexohet si me pare. Pas tyre vijne te dhenat qe Dropcontact-i
# i kthen me te njejtin kredit si email-in (vendim i Dafines, 03.09.2026:
# "gjithcka qe kthen") - deri me 03.09 hidheshin poshte pa i pare askush.
KOPF = [
    "Nr", "Firma", "Person", "Position", "E-Mail", "Anrede", "Hinweis",
    "Telefon (Person)", "Telefon (Firma)", "Webseite", "PLZ", "Ort",
    "Quelle - Firma", "Quelle - Person", "Quelle - Position",
    "Quelle - E-Mail", "Quelle - Telefon",
    "LinkedIn (Person)", "LinkedIn (Firma)", "Mitarbeiter",
    "Adresse (Handelsregister)", "PLZ (HR)", "Ort (HR)", "Land",
]

KOPF_FUELL = "FF1F3A56"
GELB = "FFF8ECD6"
GRUEN = "FFDFF0E8"

# Etiketa qe s'jane tituj pune, por fraza ligjore te impressum-it.
NICHT_TITEL = ("vertreten durch", "vertretungsberechtigt", "inhaltlich",
               "verantwortlich f", "dienstanbieter", "veranwortlich")
AUFSICHT = ("aufsichtsrat",)


def rolle_saeubern(rohe_rolle):
    """Kthen (position_e_paster, shenim). Asgje nuk shpiket: nese teksti
    s'eshte titull pune, kolona mbetet bosh dhe arsyeja shkon te Hinweis."""
    text = (rohe_rolle or "").strip()
    niedrig = text.casefold()
    if not text:
        return "", "Position nicht im Impressum genannt"
    if any(a in niedrig for a in AUFSICHT):
        return "", f"Aufsichtsrat ('{text}') - kein Einkaufsentscheider"
    if any(n in niedrig for n in NICHT_TITEL):
        return "", (f"Impressum sagt nur '{text}' - rechtliche Formel, "
                    f"keine Funktionsbezeichnung")
    return text, ""


def nummer_normal(text):
    """Vetem shifrat, pa prefiksin e shtetit dhe pa zeron e pare - qe
    '0641 350 99 48 0' dhe '+49 641 35099480' te njihen si i njejti
    numer. Pa kete, i njejti numer i shkruar ndryshe do te dukej si dy
    linja te ndryshme."""
    ziffern = re.sub(r"\D", "", text or "")
    if ziffern.startswith("00"):
        ziffern = ziffern[2:]
    if ziffern.startswith("49"):
        ziffern = ziffern[2:]
    return ziffern.lstrip("0")


def telefone_waehlen(impressum, firma):
    """Kthen (telefon_person, telefon_firma).

    Ne te dhenat tona NUK ka numer personal: te pipeline-i cdo person i
    te njejtit impressum merr te njejtin numer, ate te faqes. Pra kemi
    nje numer per firme nga DY burime - impressum-i dhe Google Maps.

    Prandaj kolona e personit mbushet vetem kur numri i impressum-it
    eshte VERTET nje numer tjeter (vendim i Dafines, 03.09.2026) - pra
    kur ka gjasa te jete nje linje e dyte. Perjashtohen:
      - numrat e cunguar nga nxjerrja (p.sh. '+49 (0) 5703' - vetem
        prefiksi i qytetit, jo numer per t'u thirrur);
      - rastet ku njeri eshte fillimi i tjetrit (mungon vetem
        prapashtesa: '45775' kunder '45775-0').
    Kur s'ka numer te dyte, kolona e personit rri bosh dhe numri i
    vetem qe kemi shkon te kolona e firmes - aty ku i takon."""
    imp_n, firma_n = nummer_normal(impressum), nummer_normal(firma)
    imp_ok = len(imp_n) >= 7
    if imp_ok and firma_n and imp_n != firma_n \
            and not imp_n.startswith(firma_n) and not firma_n.startswith(imp_n):
        return impressum, firma
    if firma:
        return "", firma
    return "", (impressum if imp_ok else "")


def kontakte_kleinerer_zonen(zone: str) -> set:
    """{("email", ...), ("person", ...)} nga zonat me numer me te vogel.

    Nje firme me dy zyra bie ne dy lista, dhe personi i saj do te merrte
    dy email nga e njejta fushate - gabimi i 17.08.2026, tash mes zonave.
    Rregulli: zona me numrin me te vogel e mban.

    Lexohen DY formate, sepse te dyja perdoren:
      - listat per zone (`...ZonaNN-FERTIG-...`);
      - listat e dhjetesheve (`...Zonat-30-39-...`), qe nga 07.10.2026
        jane te vetmet qe mbahen.

    Pa te dytat kjo porte mbeti bosh pikerisht me 07.10.2026, pasi listat
    per zone u fshine: dekada 60-69 doli me shtate njerez qe rrinin
    tashme te 30-39 ose 40-49, dhe asgje nuk u ankua.
    """
    import openpyxl

    def zona_e_kodit(plz: str) -> str:
        """Zona e ketij kodi postar - emri me i gjate qe i rri ne fillim.

        Dy shifrat e para nuk mjaftojne qe nga 09.10.2026: ne te njejten
        dhjeteshe rrijne Hagen "58", Luedenscheid "585", Iserlohn "586",
        Arnsberg "59" dhe Hamm "590". Me dy shifra, per Hamm-in edhe
        rreshtat e vet ("59" < "590") dilnin zone me e vogel - pra
        kontaktet e Hamm-it fshihen nga lista e Hamm-it, ne heshtje.

        Kodi qe nuk i takon asnje zone mbetet si me pare, me dy shifrat
        e para: me mire nje rresht i dyfishte qe njeriu e shikon, se nje
        kontakt i humbur pa zhurme.
        """
        kandidate = [z for z in ZONEN if plz.startswith(z)]
        return max(kandidate, key=len) if kandidate else plz[:2]

    gjetur = set()

    def lexo(pfad, vetem_me_te_vogla=False):
        ws = openpyxl.load_workbook(pfad).active
        for r in range(2, ws.max_row + 1):
            if vetem_me_te_vogla:
                # Dhjeteshja permban edhe zonen tone: vendos kodi postar i
                # rreshtit, jo emri i skedarit, qe zona te mos i fshije
                # rreshtat e vet.
                plz = str(ws.cell(r, 11).value or "").strip()
                if len(plz) < 2 or not (zona_e_kodit(plz) < zone):
                    continue
            email = str(ws.cell(r, 5).value or "").strip().casefold()
            person = str(ws.cell(r, 3).value or "").strip().casefold()
            if email:
                gjetur.add(("email", email))
            if person:
                gjetur.add(("person", person))

    for z_tjeter in sorted(ZONEN):
        if z_tjeter >= zone:
            break
        fs = sorted(glob.glob(str(
            PROJEKT / f"{ZIELGRUPPE.listen_prefix}Zona{z_tjeter}-FERTIG-*.xlsx")),
                    key=os.path.getmtime)
        if fs:
            lexo(fs[-1])

    # Dhjeteshet, nje e fundit per dekade. Edhe dekada jone lexohet, po
    # rresht per rresht sipas kodit postar - shih `lexo`.
    per_dekade = {}
    for f in glob.glob(str(PROJEKT / dekaden_glob(
            ZIELGRUPPE.listen_prefix))):
        teile = os.path.basename(f).split("-")
        nga = teile[4]
        if nga > zone:
            continue
        if nga not in per_dekade or os.path.getmtime(f) > os.path.getmtime(per_dekade[nga]):
            per_dekade[nga] = f
    for f in per_dekade.values():
        lexo(f, vetem_me_te_vogla=True)

    return gjetur


def person_schluessel(firma):
    """Emri i personit, i njejte sido qe te jete shkruar."""
    lead = (firma.get("leads") or [None])[0] or {}
    return (f"{lead.get('first_name','')} "
            f"{lead.get('last_name','')}").strip().casefold()


def ohne_doppelte_personen(daten):
    """Nje person, nje rresht. Kthen (te mbajturit, te hequrit).

    I njejti njeri te dy firma motra do te merrte DY email nga e njejta
    fushate - pikerisht gabimi qe u ndal me 17.08.2026. Mbahet rreshti me
    pozite te shkruar, perndryshe i pari i lexuar.

    Zgjedhja mbahet me identitet, jo me vlere. Me 29.09.2026 zonat 44 e 45
    u pyeten nje here te dyte ne nje dosje te vet, dhe te njejtit rreshta
    dolen ne te dyja dosjet; nje filter `f in beste.values()` i krahason
    me `==`, keshtu qe te dy rreshtat e njejte e kalonin porten.
    """
    beste, doppelte = {}, []
    for firma in daten:
        if not (firma.get("leads") or [None])[0]:
            continue
        schluessel = person_schluessel(firma)
        if not schluessel:
            continue
        hat_position = bool(rolle_saeubern(firma.get("rolle"))[0])
        vorher = beste.get(schluessel)
        if vorher is None:
            beste[schluessel] = firma
        elif hat_position and not bool(rolle_saeubern(vorher.get("rolle"))[0]):
            doppelte.append(vorher)
            beste[schluessel] = firma
        else:
            doppelte.append(firma)
    behalten = {id(f) for f in beste.values()}
    return [f for f in daten if id(f) in behalten], doppelte


def firmen_index():
    """Kodi postar, qyteti, pozita DHE telefonat vijne nga vrapimet e
    mbledhjes.

    Telefonat jane dy gjera te ndryshme dhe duhen mbajtur ndare:
    "telefon" i firmes eshte centralja (Maps ose impressum), kurse
    telefoni i personit eshte ai qe qendron te impressum-i pikerisht
    ne rreshtin e atij njeriu. Deri me 02.09.2026 lista i shkruante te
    dyja kolonat nga e njejta fushe, prandaj dilnin gjithmone identike -
    dhe centralja dukej si linje direkte e personit."""
    index = {}
    for ordner in QUELLEN:
        pfad = PROJEKT / "laeufe/leadquellen" / ordner / "firmen.json"
        if not pfad.exists():
            continue
        for firma in json.loads(pfad.read_text(encoding="utf-8")):
            kennung = (firma.get("domain") or firma.get("name") or "").lower()
            # Overture adds firms; one the other folders know stays as
            # they have it (judgement, people, source).
            if ordner in OVERTURE_ORDNER and kennung in index:
                continue
            # Fushat bosh mbushen nga burimi tjeter, te plotat nuk prishen:
            # OSM shpesh s'e ka kodin postar, kurse Maps po - dhe anasjelltas
            # per telefonin. Mbishkrimi i thjeshte i humbte te dyja radhazi.
            vjeter = index.get(kennung, {})
            index[kennung] = {
                # E verteta e profilit, si qendron SOT ne dosjen e
                # mbledhjes. Nese nje rigjykim e ka nxjerre firmen jashte,
                # lista duhet ta dije - rezultati i Dropcontact-it nuk e
                # mban kete informacion.
                "profil_passt": (bool(firma.get("profil_passt"))
                                 if "profil_passt" in firma
                                 else vjeter.get("profil_passt", True)),
                "profil_typ": firma.get("profil_typ") or vjeter.get("profil_typ", ""),
                "plz": firma.get("plz") or vjeter.get("plz") or "",
                "ort": firma.get("ort") or vjeter.get("ort") or "",
                "telefon_firma": (firma.get("telefon")
                                  or vjeter.get("telefon_firma") or ""),
                # Cdo vendimmarres me numrin e vet, i gjetur me emer -
                # jo thjesht i pari i listes, se Dropcontact-i mund te
                # kete kthyer nje tjeter person te se njejtes firme.
                "personen": {**vjeter.get("personen", {}),
                             **{f"{p.get('vorname','')} "
                                f"{p.get('nachname','')}".strip().lower():
                                p.get("telefon") or ""
                                for p in (firma.get("entscheider") or [])}},
                # Burimi i pare qe e njohu firmen mbetet burimi i saj.
                "lauf": vjeter.get("lauf") or ordner,
            }
    return index


def bauen():
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    # Nje zone mund te kete disa vrapime Dropcontact-i: zonat 33 e 34 u
    # plotesuan me 03.09.2026 me burimin Overpass, dhe ata kontakte te
    # rinj shkuan ne dosje te vet qe te vjetrit te mos paguheshin serish.
    # Lista i mbledh te gjitha - perndryshe gjysma e punes s'do te dukej.
    daten = []
    dosjet = sorted((PROJEKT / "laeufe/leadquellen").glob(
        ZIELGRUPPE.lauf_glob(ZONE, "dropcontact") + "/ergebnisse.json"))
    for pfad in dosjet:
        daten.extend(json.loads(pfad.read_text(encoding="utf-8")))
    if not daten:
        sys.exit(f"Zona {ZONE}: asnje rezultat Dropcontact-i. "
                 f"Nis se pari werkzeuge/zona32-dropcontact.py --zone={ZONE}")
    if len(dosjet) > 1:
        print(f"U bashkuan {len(dosjet)} vrapime Dropcontact-i: "
              f"{', '.join(p.parent.name for p in dosjet)}")
    for note in OVERTURE_NOTES:
        print(f"Overture: {note}")
    index = firmen_index()

    wb = openpyxl.Workbook()
    blatt = wb.active
    blatt.title = "Versandfertig"
    blatt.append(KOPF)

    daten, doppelte = ohne_doppelte_personen(daten)
    if doppelte:
        print(f"Persona te dyfishte te hequr: {len(doppelte)}")
        for firma in doppelte:
            print(f"    hequr: {firma.get('name')} "
                  f"({(firma.get('leads') or [{}])[0].get('email')})")

    # Porta e fundit para se lista te shkoje kund. Bllokimi vlen edhe per
    # rezultate te vjetra: batch-et e zonave 32/33/34 rrodhen me 21 e 28
    # gusht, kurse gjashte firmat u bllokuan me 31.08.2026 - pa kete
    # kontroll ato dilnin ne liste sikur asgje te mos kishte ndodhur.
    domains = gesperrte_domains(lade_globale_sperrlisten_eintraege(str(PROJEKT)))
    frei = [f for f in daten if not ist_gesperrt(f.get("website"), domains)]
    if len(frei) != len(daten):
        print(f"Lista e bllokimit hoqi {len(daten) - len(frei)} firma:")
        for f in daten:
            if ist_gesperrt(f.get("website"), domains):
                print(f"    bllokuar: {f.get('name')} ({f.get('website')})")
    daten = frei

    # Porta e dyte e fundit: profili IT si qendron SOT. Rezultati i
    # Dropcontact-it u be kur firma kalonte filtrin; nese me vone nje
    # rigjykim me rregullin e ri (AGENTS.md, 31.08.2026) e nxori jashte,
    # ai njeri s'guxon te dale ne liste vetem se email-i i tij u pagua.
    def profil_sot(f):
        e = index.get((f.get("domain") or f.get("name") or "").lower(), {})
        return e.get("profil_passt", True)
    frei = [f for f in daten if profil_sot(f)]
    if len(frei) != len(daten):
        print(f"Profili IT (rigjykuar) hoqi {len(daten) - len(frei)} firma:")
        for f in daten:
            if not profil_sot(f):
                e = index.get((f.get("domain") or f.get("name") or "").lower(), {})
                print(f"    jashte profilit: {f.get('name')} - {e.get('profil_typ', '')}")
    daten = frei

    # Porta e zones: firma hyn vetem me kod postar nga lista e zones.
    # OSM kerkon ne katrorin e tere rajonit postar (zona 35: rreze 120 km,
    # kurse zona ka 48), dhe firmat e tij pa kod postar hynin si "brenda
    # zones". Me 04.09.2026 dolen keshtu 23 rreshta ne listat e gatshme
    # qe s'ishin te provuar ne zonen e vet - tre prej tyre Maps i njeh ne
    # nje zone tjeter. Vendim i Dafines, 10.09.2026: pa kod postar nga
    # lista, jashte. Kodi i Handelsregister-it nuk vlen si prove: ai eshte
    # selia, jo zyra qe kerkuam.
    kodet = set(zonen.plz_kodes(ZONE))

    def ne_zone(f):
        e = index.get((f.get("domain") or f.get("name") or "").lower(), {})
        return e.get("plz", "") in kodet
    frei = [f for f in daten if ne_zone(f)]
    if len(frei) != len(daten):
        print(f"Porta e zones hoqi {len(daten) - len(frei)} firma "
              f"pa kod postar nga lista:")
        for f in daten:
            if not ne_zone(f):
                print(f"    jashte zones: {f.get('name')} ({f.get('website')})")
    daten = frei

    # Porta e trete: i njejti njeri ne DY zona - shih
    # kontakte_kleinerer_zonen(). Kontrolli i 03.09.2026 gjeti 22 te
    # tille; me 07.10.2026 kjo porte mbeti bosh per dekaden 60-69 sepse
    # lexonte vetem listat per zone, dhe ato ishin fshire.
    tjeter = kontakte_kleinerer_zonen(ZONE)
    if tjeter:
        para = len(daten)
        mbetur = []
        for f in daten:
            lead = (f.get("leads") or [{}])[0]
            email = str(lead.get("email") or "").strip().casefold()
            person = person_schluessel(f)
            if ("email", email) in tjeter or ("person", person) in tjeter:
                print(f"    tashme ne nje zone me te vogel: {person} ({email})")
            else:
                mbetur.append(f)
        if len(mbetur) != para:
            print(f"Dublikata mes zonave hoqi {para - len(mbetur)} persona.")
        daten = mbetur

    kontrolle = []
    nummer = 0
    ohne_position = 0
    for firma in daten:
        lead = (firma.get("leads") or [None])[0]
        if not lead:
            continue
        nummer += 1
        person = f"{lead.get('first_name','')} {lead.get('last_name','')}".strip()
        # Cka ktheu Dropcontact-i per kete person, pervec email-it. Vjen me
        # te njejtin kredit; deri me 03.09.2026 hidhej poshte.
        dc = firma.get("dropcontact") or {}
        anrede, grund = baue_anrede(person, civility=dc.get("civility"))

        position, positions_hinweis = rolle_saeubern(firma.get("rolle"))
        if not position:
            ohne_position += 1

        hinweise = []
        if grund != "maennlich":
            hinweise.append(grund)
        if positions_hinweis:
            hinweise.append(positions_hinweis)
        for notiz in lead.get("notizen") or []:
            hinweise.append(str(notiz))
        hinweis = " | ".join(hinweise)
        if hinweise:
            kontrolle.append((firma.get("name", ""), person, hinweis))

        ort_daten = index.get(
            (firma.get("domain") or firma.get("name") or "").lower(), {})
        quelle_firma = QUELLE_FIRMA.get(ort_daten.get("lauf", ""), "?")

        # Telefoni i personit merret me emrin e tij; nese ai njeri s'ka
        # numer te vetin te impressum-i, kolona mbetet BOSH. Me pare aty
        # binte centralja e firmes, dhe nje qendrore dukej si linje
        # direkte - lexuesi s'kishte si ta dallonte.
        telefon_person, telefon_firma = telefone_waehlen(
            ort_daten.get("personen", {}).get(person.lower(), ""),
            ort_daten.get("telefon_firma", "") or firma.get("telefon", ""))

        # Numri i Dropcontact-it eshte i lidhur me kete person konkret,
        # kurse ai i impressum-it eshte numri i faqes. Prandaj i pari ka
        # perparesi te kolona e personit.
        if dc.get("phone"):
            telefon_person = dc["phone"]
            quelle_telefon = "Dropcontact"
        elif telefon_person:
            quelle_telefon = "Impressum"
        elif telefon_firma:
            quelle_telefon = "Firma (Maps/Impressum)"
        else:
            quelle_telefon = "—"

        blatt.append([
            nummer, firma.get("name", ""), person, position,
            lead.get("email", ""), anrede, hinweis,
            telefon_person, telefon_firma,
            firma.get("website", ""),
            # Pas portes se zones cdo firme e ka kodin postar nga lista.
            # Deri me 10.09.2026 ketu binte kodi i Handelsregister-it kur
            # OSM s'kishte kod - keshtu dolen kode nga Wuppertal e Mainz.
            # Selia zyrtare mbetet te kolonat e veta "... (HR)".
            ort_daten.get("plz", ""),
            ort_daten.get("ort") or dc.get("siret_city", ""),
            quelle_firma, "Impressum + KI",
            "Impressum (wörtlich)" if position else "—",
            "Dropcontact (gebaut + verifiziert)",
            quelle_telefon,
            # Fushat e Dropcontact-it, te paguara me te njejtin kredit.
            dc.get("linkedin", ""), dc.get("company_linkedin", ""),
            dc.get("nb_employees", ""),
            dc.get("siret_address", ""), dc.get("siret_zip", ""),
            dc.get("siret_city", ""), dc.get("country", ""),
        ])

    for zelle in blatt[1]:
        zelle.font = Font(bold=True, color="FFFFFFFF", size=10)
        zelle.fill = PatternFill("solid", fgColor=KOPF_FUELL)
        zelle.alignment = Alignment(vertical="center", wrap_text=True)
    blatt.row_dimensions[1].height = 30
    blatt.freeze_panes = "A2"
    blatt.auto_filter.ref = blatt.dimensions

    breiten = [5, 36, 24, 26, 36, 22, 46, 20, 20, 34, 8, 18,
               30, 18, 22, 32, 14,
               40, 40, 12, 34, 10, 18, 8]
    for spalte, breite in enumerate(breiten, 1):
        blatt.column_dimensions[get_column_letter(spalte)].width = breite

    for rreshti in range(2, blatt.max_row + 1):
        zelle = blatt.cell(rreshti, 4)          # Position
        zelle.fill = PatternFill(
            "solid", fgColor=GRUEN if zelle.value else GELB)

    kb = wb.create_sheet("Zur Kontrolle")
    kb.append(["Firma", "Person", "Warum auf dieser Liste"])
    for reihe in kontrolle:
        kb.append(list(reihe))
    for zelle in kb[1]:
        zelle.font = Font(bold=True, color="FFFFFFFF", size=10)
        zelle.fill = PatternFill("solid", fgColor=KOPF_FUELL)
    for spalte, breite in zip("ABC", [36, 26, 90]):
        kb.column_dimensions[spalte].width = breite

    # What Dropcontact charged for but we cannot send to (Dafina,
    # 29.09.2026). A catch-all address cannot be checked, so it stays off
    # the sheet above - but it was paid for, so it is kept here, apart.
    # Someone who has a checked address above (found on another website of
    # the same company) is not repeated, and the blocklist applies here too.
    auf_liste = {str(blatt.cell(r, 3).value or "").strip().casefold()
                 for r in range(2, blatt.max_row + 1)}
    nicht_versand = []
    for pfad in sorted((PROJEKT / "laeufe/leadquellen").glob(
            ZIELGRUPPE.lauf_glob(ZONE, "dropcontact")
            + "/paid-not-sendable.json")):
        for eintrag in json.loads(pfad.read_text(encoding="utf-8")):
            person = (f"{eintrag.get('first_name', '')} "
                      f"{eintrag.get('last_name', '')}").strip()
            if person.casefold() in auf_liste or ist_gesperrt(
                    eintrag.get("website"), domains):
                continue
            nicht_versand.append((person, eintrag))
    nb = wb.create_sheet("Bezahlt, nicht versandfähig")
    nb.append(["Nr", "Firma", "Person", "Position", "E-Mail", "Art", "Hinweis",
               "Webseite", "PLZ", "Ort"])
    for nr, (person, eintrag) in enumerate(nicht_versand, 1):
        art, warum = NICHT_VERSAND.get(
            str(eintrag.get("qualification") or "").split("@")[0],
            (eintrag.get("qualification", ""), "Nicht für den Versand."))
        if str(eintrag.get("qualification") or "").endswith("@perso"):
            art, warum = NICHT_VERSAND["perso"]
        nb.append([nr, eintrag.get("firma", ""), person,
                   rolle_saeubern(eintrag.get("rolle"))[0],
                   eintrag.get("email", ""), art, warum,
                   eintrag.get("website", ""), eintrag.get("plz", ""),
                   eintrag.get("ort", "")])
    for zelle in nb[1]:
        zelle.font = Font(bold=True, color="FFFFFFFF", size=10)
        zelle.fill = PatternFill("solid", fgColor=KOPF_FUELL)
    for spalte, breite in enumerate([5, 36, 24, 26, 36, 22, 70, 34, 8, 18], 1):
        nb.column_dimensions[get_column_letter(spalte)].width = breite

    stempel = datetime.now().strftime("%Y%m%d-%H%M")
    ziel = (PROJEKT /
            f"{ZIELGRUPPE.listen_prefix}Zona{ZONE}-FERTIG-{stempel}.xlsx")
    wb.save(ziel)
    return ziel, nummer, ohne_position, len(kontrolle), len(nicht_versand)


# Sheet "Bezahlt, nicht versandfähig": what each kind of address means,
# by the part before "@" in Dropcontact's qualification.
NICHT_VERSAND = {
    "catch-all": ("Catch-all – nicht prüfbar",
                  "Die Domain nimmt jede Adresse an. Ob sie diese Person "
                  "erreicht, lässt sich nicht prüfen – nicht für den Versand."),
    "generic": ("Allgemeine Adresse",
                "Keine persönliche Adresse (info@ o. ä.) – nicht für den Versand."),
    "perso": ("Private Adresse",
              "Private Adresse (gmail o. ä.) – nicht für den Versand."),
}
NICHT_VERSAND["catch_all"] = NICHT_VERSAND["catch-all"]


if __name__ == "__main__":
    ziel, rreshta, pa_pozite, kontrolle, nicht_versand = bauen()
    print(f"DOSJA:            {ziel}")
    print(f"Rreshta:          {rreshta}")
    print(f"Me pozite:        {rreshta - pa_pozite}")
    print(f"Pa pozite:        {pa_pozite}")
    print(f"Zur Kontrolle:    {kontrolle}")
    print(f"Paguar, jo per dergim: {nicht_versand}")
    # Nje liste e zbrazet nuk guxon te dale ne heshtje. Me 15.10.2026
    # pikerisht kjo ndodhi: modeli i dosjes nuk mbante grupin, vegla
    # lexoi dosjen e IT-se, i hodhi te gjitha firmat si "jashte zones"
    # dhe shkroi tete skedare me zero rreshta - pa asnje ankese, edhe pse
    # Dropcontact-i kishte gjetur 39 email.
    if rreshta == 0 and kontrolle == 0 and nicht_versand == 0:
        sys.exit(
            f"NDALIM: zona {ZONE} ({ZIELGRUPPE.name}) nxori liste te "
            f"zbrazet. Dropcontact-i dha rezultate, po asnje rresht nuk "
            f"mbeti - shiko 'jashte zones' me lart: ka gjasa qe jane "
            f"lexuar dosjet e nje grupi tjeter.")
