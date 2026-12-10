#!/usr/bin/env python3
"""Zona 32 - Hapi 2: email-i personal me Dropcontact + kolona Anrede.

Leje: Dafina, 21.08.2026 ("gjej si keto qe i ka gjet me emaila personale
njesoj edhe ti bone", me listen IT-Liste-Emails-FERTIG si model).

Cka ben:
  1. Merr kontaktet nga vrapimet e zones 32 - vetem firmat brenda
     profilit IT dhe me automatizim = "no".
  2. Heq gjithcka qe eshte ne sperrliste-global.yaml PARA se te paguhet.
  3. Dropcontact ne nje batch te vetem: emer + domain -> email personale
     e verifikuar (vetem "nominative@pro").
  4. Ndertimin e Anrede-s dhe te Hinweis-it e bene modulet ekzistuese.
  5. Excel ne formatin e IT-Liste-Emails-FERTIG.

SIGURI: request_id shkruhet ne disk SA MENJEHERE te jepet batch-i. Nese
skripti bie, kreditet nuk humbin - merret perseri me te njejtin id.

Paying only for what we can use (Dafina, 29.09.2026): Dropcontact refunds
a person without an address, but charges a catch-all address like a found
one - and our rule throws it away. So:
  - every batch this run already paid for is read first, for free - a
    restart never pays for anyone twice;
  - one person on two websites of the same company goes into round 1
    once; the other website is asked in round 2 (request-id-2.json) only
    when the first gave no usable address and is not a catch-all domain;
  - nobody is asked on a domain the register knows as catch-all;
  - what we paid for but cannot send to is kept in paid-not-sendable.json
    (the final list shows it on a sheet of its own; the register learns
    the catch-all domains from it).

ASNJE email nuk dergohet askujt. Instantly nuk preket fare.
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from pipeline.env import lade_dotenv  # noqa: E402

lade_dotenv(PROJEKT / ".env")

import os  # noqa: E402
from pipeline import zone_chain, zonen  # noqa: E402
from pipeline.anrede_spalte import aus_lauf  # noqa: E402
from pipeline.config import lade_globale_sperrlisten_eintraege  # noqa: E402
from pipeline.dropcontact_register import load_register, person_key  # noqa: E402
from pipeline.lauf_ordner import aufloesen  # noqa: E402
from pipeline.zone_sources import fehlende_quellen  # noqa: E402
from pipeline.zielgruppen import zielgruppe  # noqa: E402
from pipeline.dropcontact_rounds import (  # noqa: E402
    domain_of, is_catch_all, paid_unusable, split_rounds, usable)
from pipeline.sources.dropcontact import (  # noqa: E402
    DropcontactSource, _beste_email, _namens_hinweis, _pruefe_zuordnung,
    _zusatzfelder)

# Zone per --zone umschaltbar, damit derselbe Ablauf fuer 32, 33 ...
# gilt statt fest auf eine Zone verdrahtet zu sein.
# DY burime per cdo zone: Maps dhe Overpass. Gelbe Seiten u hoq me
# 04.09.2026 me urdher te Dafines - shih werkzeuge/zonen-komplett.sh.
#
# "lauf" eshte dosja e vrapimit TE RADHES. Kush eshte paguar ose pyetur
# tashme - ne CDO zone, ne vrapimin e madh ose ne nje fushate - e di
# regjistri (pipeline/dropcontact_register.py, Jira AP-216); keshtu
# asnje njeri s'paguhet dy here.
ZONEN = {
    # Hannover, 21.10.2026 - shih pipeline/zonen.py.
    "30": {"laeufe": ["zona30-hannover-2026-10-21",
                      "zona30-overpass-2026-10-21"],
           "lauf": "zona30-dropcontact-2026-10-21"},
    "32": {"laeufe": ["zona32-herford-2026-08-21",
                      "zona32-overpass-2026-08-21"],
           "lauf": "zona32-dropcontact-2026-09-04"},
    "33": {"laeufe": ["zona33-bielefeld-2026-08-25",
                      "zona33-overpass-2026-09-03"],
           "lauf": "zona33-dropcontact-2026-09-04"},
    "34": {"laeufe": ["zona34-kassel-2026-08-28",
                      "zona34-overpass-2026-09-03"],
           "lauf": "zona34-dropcontact-2026-09-04"},
    "35": {"laeufe": ["zona35-giessen-2026-08-28",
                      "zona35-overpass-2026-09-02"],
           "lauf": "zona35-dropcontact-2026-09-04"},
    "36": {"laeufe": ["zona36-fulda-2026-09-01",
                      "zona36-overpass-2026-09-02"],
           "lauf": "zona36-dropcontact-2026-09-04"},
    "37": {"laeufe": ["zona37-goettingen-2026-09-01",
                      "zona37-overpass-2026-09-02"],
           "lauf": "zona37-dropcontact-2026-09-04"},
    "38": {"laeufe": ["zona38-braunschweig-2026-09-01",
                      "zona38-overpass-2026-09-03"],
           "lauf": "zona38-dropcontact-2026-09-04"},
    "39": {"laeufe": ["zona39-magdeburg-2026-09-01",
                      "zona39-overpass-2026-09-03"],
           "lauf": "zona39-dropcontact-2026-09-04"},
    # The "nachtrag" folder holds the companies that had never been judged
    # against the IT profile rule (29.09.2026). A few of them passed, so the
    # zone is asked again - into a NEW folder, never over the old one: the
    # run excludes its own folder from the register, so writing over it
    # would pay a second time for everyone already found.
    "40": {"laeufe": ["zona40-duesseldorf-2026-09-29",
                      "zona40-overpass-2026-09-29",
                      "zonat40-45-nachtrag-2026-09-29"],
           "lauf": "zona40-dropcontact-nachtrag-2026-09-29"},
    "41": {"laeufe": ["zona41-moenchengladbach-2026-09-29",
                      "zona41-overpass-2026-09-29"],
           "lauf": "zona41-dropcontact-2026-09-29"},
    "42": {"laeufe": ["zona42-wuppertal-2026-09-29",
                      "zona42-overpass-2026-09-29"],
           "lauf": "zona42-dropcontact-2026-09-29"},
    "44": {"laeufe": ["zona44-dortmund-2026-09-29",
                      "zona44-overpass-2026-09-29",
                      "zonat40-45-nachtrag-2026-09-29"],
           "lauf": "zona44-dropcontact-nachtrag-2026-09-29"},
    "45": {"laeufe": ["zona45-essen-2026-09-29",
                      "zona45-overpass-2026-09-29",
                      "zonat40-45-nachtrag-2026-09-29"],
           "lauf": "zona45-dropcontact-nachtrag-2026-09-29"},
    "47": {"laeufe": ["zona47-duisburg-2026-09-29",
                      "zona47-overpass-2026-09-29"],
           "lauf": "zona47-dropcontact-2026-09-29"},
    "48": {"laeufe": ["zona48-muenster-2026-09-30",
                      "zona48-overpass-2026-09-30"],
           "lauf": "zona48-dropcontact-2026-09-30"},
    "49": {"laeufe": ["zona49-osnabrueck-2026-09-30",
                      "zona49-overpass-2026-09-30"],
           "lauf": "zona49-dropcontact-2026-09-30"},
    "50": {"laeufe": ["zona50-koeln-2026-10-07",
                      "zona50-overpass-2026-10-07"],
           "lauf": "zona50-dropcontact-2026-10-07"},
    "51": {"laeufe": ["zona51-koeln-ost-2026-10-07",
                      "zona51-overpass-2026-10-07"],
           "lauf": "zona51-dropcontact-2026-10-07"},
    "52": {"laeufe": ["zona52-aachen-2026-10-07",
                      "zona52-overpass-2026-10-07"],
           "lauf": "zona52-dropcontact-2026-10-07"},
    "53": {"laeufe": ["zona53-bonn-2026-10-07",
                      "zona53-overpass-2026-10-07"],
           "lauf": "zona53-dropcontact-2026-10-07"},
    "55": {"laeufe": ["zona55-mainz-2026-10-07",
                      "zona55-overpass-2026-10-07"],
           "lauf": "zona55-dropcontact-2026-10-07"},
    "60": {"laeufe": ["zona60-frankfurt-2026-10-07",
                      "zona60-overpass-2026-10-07"],
           "lauf": "zona60-dropcontact-2026-10-07"},
    "63": {"laeufe": ["zona63-offenbach-2026-10-07",
                      "zona63-overpass-2026-10-07"],
           "lauf": "zona63-dropcontact-2026-10-07"},
    "64": {"laeufe": ["zona64-darmstadt-2026-10-07",
                      "zona64-overpass-2026-10-07"],
           "lauf": "zona64-dropcontact-2026-10-07"},
    "65": {"laeufe": ["zona65-wiesbaden-2026-10-07",
                      "zona65-overpass-2026-10-07"],
           "lauf": "zona65-dropcontact-2026-10-07"},
    "66": {"laeufe": ["zona66-saarbruecken-2026-10-07",
                      "zona66-overpass-2026-10-07"],
           "lauf": "zona66-dropcontact-2026-10-07"},
    "67": {"laeufe": ["zona67-ludwigshafen-2026-10-07",
                      "zona67-overpass-2026-10-07"],
           "lauf": "zona67-dropcontact-2026-10-07"},
    "68": {"laeufe": ["zona68-mannheim-2026-10-07",
                      "zona68-overpass-2026-10-07"],
           "lauf": "zona68-dropcontact-2026-10-07"},
    "69": {"laeufe": ["zona69-heidelberg-2026-10-07",
                      "zona69-overpass-2026-10-07"],
           "lauf": "zona69-dropcontact-2026-10-07"},
    "70": {"laeufe": ["zona70-stuttgart-2026-10-08",
                      "zona70-overpass-2026-10-08"],
           "lauf": "zona70-dropcontact-2026-10-08"},
    "71": {"laeufe": ["zona71-ludwigsburg-2026-10-08",
                      "zona71-overpass-2026-10-08"],
           "lauf": "zona71-dropcontact-2026-10-08"},
    "72": {"laeufe": ["zona72-tuebingen-2026-10-08",
                      "zona72-overpass-2026-10-09"],
           "lauf": "zona72-dropcontact-2026-10-08"},
    "73": {"laeufe": ["zona73-goeppingen-2026-10-08",
                      "zona73-overpass-2026-10-08"],
           "lauf": "zona73-dropcontact-2026-10-08"},
    "74": {"laeufe": ["zona74-heilbronn-2026-10-08",
                      "zona74-overpass-2026-10-08"],
           "lauf": "zona74-dropcontact-2026-10-08"},
    "75": {"laeufe": ["zona75-pforzheim-2026-10-08",
                      "zona75-overpass-2026-10-08"],
           "lauf": "zona75-dropcontact-2026-10-08"},
    "76": {"laeufe": ["zona76-karlsruhe-2026-10-08",
                      "zona76-overpass-2026-10-08"],
           "lauf": "zona76-dropcontact-2026-10-08"},
    "77": {"laeufe": ["zona77-offenburg-2026-10-08",
                      "zona77-overpass-2026-10-08"],
           "lauf": "zona77-dropcontact-2026-10-08"},
    "78": {"laeufe": ["zona78-konstanz-2026-10-08",
                      "zona78-overpass-2026-10-08"],
           "lauf": "zona78-dropcontact-2026-10-08"},
    "79": {"laeufe": ["zona79-freiburg-2026-10-08",
                      "zona79-overpass-2026-10-08"],
           "lauf": "zona79-dropcontact-2026-10-08"},
    "8": {"laeufe": ["zona8-muenchen-2026-10-08",
                      "zona8-overpass-2026-10-08"],
           "lauf": "zona8-dropcontact-2026-10-08"},
    "83": {"laeufe": ["zona83-rosenheim-2026-10-08",
                      "zona83-overpass-2026-10-09"],
           "lauf": "zona83-dropcontact-2026-10-08"},
    "85": {"laeufe": ["zona85-ingolstadt-2026-10-08",
                      "zona85-overpass-2026-10-09"],
           "lauf": "zona85-dropcontact-2026-10-08"},
    "86": {"laeufe": ["zona86-augsburg-2026-10-08",
                      "zona86-overpass-2026-10-09"],
           "lauf": "zona86-dropcontact-2026-10-08"},
    # Qytetet e mesme, 09.10.2026 - 25 zona, shih pipeline/zonen.py.
    "417": {"laeufe": ["zona417-viersen-2026-10-09",
                      "zona417-overpass-2026-10-09"],
           "lauf": "zona417-dropcontact-2026-10-09"},
    "425": {"laeufe": ["zona425-velbert-2026-10-09",
                      "zona425-overpass-2026-10-09"],
           "lauf": "zona425-dropcontact-2026-10-09"},
    "445": {"laeufe": ["zona445-castrop-rauxel-2026-10-09",
                      "zona445-overpass-2026-10-09"],
           "lauf": "zona445-dropcontact-2026-10-09"},
    "456": {"laeufe": ["zona456-recklinghausen-2026-10-09",
                      "zona456-overpass-2026-10-09"],
           "lauf": "zona456-dropcontact-2026-10-09"},
    "464": {"laeufe": ["zona464-wesel-2026-10-09",
                      "zona464-overpass-2026-10-09"],
           "lauf": "zona464-dropcontact-2026-10-09"},
    "476": {"laeufe": ["zona476-kevelaer-2026-10-09",
                      "zona476-overpass-2026-10-09"],
           "lauf": "zona476-dropcontact-2026-10-09"},
    "523": {"laeufe": ["zona523-duren-2026-10-09",
                      "zona523-overpass-2026-10-09"],
           "lauf": "zona523-dropcontact-2026-10-09"},
    "542": {"laeufe": ["zona542-trier-2026-10-09",
                      "zona542-overpass-2026-10-09"],
           "lauf": "zona542-dropcontact-2026-10-09"},
    "560": {"laeufe": ["zona560-koblenz-2026-10-09",
                      "zona560-overpass-2026-10-09"],
           "lauf": "zona560-dropcontact-2026-10-09"},
    "565": {"laeufe": ["zona565-neuwied-2026-10-09",
                      "zona565-overpass-2026-10-09"],
           "lauf": "zona565-dropcontact-2026-10-09"},
    "570": {"laeufe": ["zona570-siegen-2026-10-09",
                      "zona570-overpass-2026-10-09"],
           "lauf": "zona570-dropcontact-2026-10-09"},
    "58": {"laeufe": ["zona58-hagen-2026-10-09",
                      "zona58-overpass-2026-10-09"],
           "lauf": "zona58-dropcontact-2026-10-09"},
    "585": {"laeufe": ["zona585-ludenscheid-2026-10-09",
                      "zona585-overpass-2026-10-09"],
           "lauf": "zona585-dropcontact-2026-10-09"},
    "586": {"laeufe": ["zona586-iserlohn-2026-10-09",
                      "zona586-overpass-2026-10-09"],
           "lauf": "zona586-dropcontact-2026-10-09"},
    "59": {"laeufe": ["zona59-arnsberg-2026-10-09",
                      "zona59-overpass-2026-10-09"],
           "lauf": "zona59-dropcontact-2026-10-09"},
    "590": {"laeufe": ["zona590-hamm-2026-10-09",
                      "zona590-overpass-2026-10-09"],
           "lauf": "zona590-dropcontact-2026-10-09"},
    "634": {"laeufe": ["zona634-hanau-2026-10-09",
                      "zona634-overpass-2026-10-09"],
           "lauf": "zona634-dropcontact-2026-10-09"},
    "637": {"laeufe": ["zona637-aschaffenburg-2026-10-09",
                      "zona637-overpass-2026-10-09"],
           "lauf": "zona637-dropcontact-2026-10-09"},
    "645": {"laeufe": ["zona645-gro-gerau-2026-10-09",
                      "zona645-overpass-2026-10-09"],
           "lauf": "zona645-dropcontact-2026-10-09"},
    "652": {"laeufe": ["zona652-taunusstein-2026-10-09",
                      "zona652-overpass-2026-10-09"],
           "lauf": "zona652-dropcontact-2026-10-09"},
    "653": {"laeufe": ["zona653-eltville-am-rhein-2026-10-09",
                      "zona653-overpass-2026-10-09"],
           "lauf": "zona653-dropcontact-2026-10-09"},
    "655": {"laeufe": ["zona655-limburg-an-der-lahn-2026-10-09",
                      "zona655-overpass-2026-10-09"],
           "lauf": "zona655-dropcontact-2026-10-09"},
    "675": {"laeufe": ["zona675-worms-2026-10-09",
                      "zona675-overpass-2026-10-09"],
           "lauf": "zona675-dropcontact-2026-10-09"},
    "882": {"laeufe": ["zona882-ravensburg-2026-10-09",
                      "zona882-overpass-2026-10-09"],
           "lauf": "zona882-dropcontact-2026-10-09"},
    "890": {"laeufe": ["zona890-ulm-2026-10-09",
                      "zona890-overpass-2026-10-09"],
           "lauf": "zona890-dropcontact-2026-10-09"},
    # Qytetet e mesme, raundi 2 (09.10.2026) - shih pipeline/zonen.py.
    "4151": {"laeufe": ["zona4151-grevenbroich-2026-10-09",
                      "zona4151-overpass-2026-10-15"],
           "lauf": "zona4151-dropcontact-2026-10-09"},
    "4453": {"laeufe": ["zona4453-lunen-2026-10-09",
                      "zona4453-overpass-2026-10-09"],
           "lauf": "zona4453-dropcontact-2026-10-09"},
    "4552": {"laeufe": ["zona4552-hattingen-2026-10-09",
                      "zona4552-overpass-2026-10-16"],
           "lauf": "zona4552-dropcontact-2026-10-09"},
    "457": {"laeufe": ["zona457-marl-2026-10-09",
                      "zona457-overpass-2026-10-09"],
           "lauf": "zona457-dropcontact-2026-10-09"},
    "4628": {"laeufe": ["zona4628-dorsten-2026-10-09",
                      "zona4628-overpass-2026-10-15"],
           "lauf": "zona4628-dropcontact-2026-10-09"},
    "4639": {"laeufe": ["zona4639-bocholt-2026-10-09",
                      "zona4639-overpass-2026-10-15"],
           "lauf": "zona4639-dropcontact-2026-10-09"},
    "484": {"laeufe": ["zona484-rheine-2026-10-09",
                      "zona484-overpass-2026-10-09"],
           "lauf": "zona484-dropcontact-2026-10-09"},
    "485": {"laeufe": ["zona485-nordhorn-2026-10-09",
                      "zona485-overpass-2026-10-16"],
           "lauf": "zona485-dropcontact-2026-10-09"},
    "4856": {"laeufe": ["zona4856-steinfurt-2026-10-09",
                      "zona4856-overpass-2026-10-16"],
           "lauf": "zona4856-dropcontact-2026-10-09"},
    "501": {"laeufe": ["zona501-kerpen-2026-10-09",
                      "zona501-overpass-2026-10-15"],
           "lauf": "zona501-dropcontact-2026-10-09"},
    "5012": {"laeufe": ["zona5012-bergheim-2026-10-09",
                      "zona5012-overpass-2026-10-15"],
           "lauf": "zona5012-dropcontact-2026-10-09"},
    "5164": {"laeufe": ["zona5164-gummersbach-2026-10-09",
                      "zona5164-overpass-2026-10-16"],
           "lauf": "zona5164-dropcontact-2026-10-09"},
    "5222": {"laeufe": ["zona5222-stolberg-rheinland-2026-10-09",
                      "zona5222-overpass-2026-10-16"],
           "lauf": "zona5222-dropcontact-2026-10-09"},
    "5252": {"laeufe": ["zona5252-heinsberg-2026-10-09",
                      "zona5252-overpass-2026-10-16"],
           "lauf": "zona5252-dropcontact-2026-10-09"},
    "538": {"laeufe": ["zona538-euskirchen-2026-10-09",
                      "zona538-overpass-2026-10-16"],
           "lauf": "zona538-dropcontact-2026-10-09"},
    "5384": {"laeufe": ["zona5384-troisdorf-2026-10-09",
                      "zona5384-overpass-2026-10-15"],
           "lauf": "zona5384-dropcontact-2026-10-09"},
    "5554": {"laeufe": ["zona5554-bad-kreuznach-2026-10-09",
                      "zona5554-overpass-2026-10-16"],
           "lauf": "zona5554-dropcontact-2026-10-09"},
    "574": {"laeufe": ["zona574-olpe-2026-10-09",
                      "zona574-overpass-2026-10-16"],
           "lauf": "zona574-dropcontact-2026-10-09"},
    "5942": {"laeufe": ["zona5942-unna-2026-10-09",
                      "zona5942-overpass-2026-10-16"],
           "lauf": "zona5942-dropcontact-2026-10-09"},
    "665": {"laeufe": ["zona665-neunkirchen-saar-2026-10-09",
                      "zona665-overpass-2026-10-16"],
           "lauf": "zona665-dropcontact-2026-10-09"},
    "6695": {"laeufe": ["zona6695-pirmasens-2026-10-09",
                      "zona6695-overpass-2026-10-16"],
           "lauf": "zona6695-dropcontact-2026-10-09"},
    "6743": {"laeufe": ["zona6743-neustadt-an-der-weinstrae-2026-10-09",
                      "zona6743-overpass-2026-10-16"],
           "lauf": "zona6743-dropcontact-2026-10-09"},
    "711": {"laeufe": ["zona711-boblingen-2026-10-09",
                      "zona711-overpass-2026-10-16"],
           "lauf": "zona711-dropcontact-2026-10-09"},
    "7133": {"laeufe": ["zona7133-waiblingen-2026-10-09",
                      "zona7133-overpass-2026-10-16"],
           "lauf": "zona7133-dropcontact-2026-10-09"},
    "724": {"laeufe": ["zona724-albstadt-2026-10-09",
                      "zona724-overpass-2026-10-16"],
           "lauf": "zona724-dropcontact-2026-10-09"},
    "7248": {"laeufe": ["zona7248-sigmaringen-2026-10-09",
                      "zona7248-overpass-2026-10-16"],
           "lauf": "zona7248-dropcontact-2026-10-09"},
    "7352": {"laeufe": ["zona7352-schwabisch-gmund-2026-10-09",
                      "zona7352-overpass-2026-10-15"],
           "lauf": "zona7352-dropcontact-2026-10-09"},
    "7452": {"laeufe": ["zona7452-schwabisch-hall-2026-10-09",
                      "zona7452-overpass-2026-10-16"],
           "lauf": "zona7452-dropcontact-2026-10-09"},
    "7643": {"laeufe": ["zona7643-rastatt-2026-10-09",
                      "zona7643-overpass-2026-10-16"],
           "lauf": "zona7643-dropcontact-2026-10-09"},
    "7672": {"laeufe": ["zona7672-germersheim-2026-10-09",
                      "zona7672-overpass-2026-10-16"],
           "lauf": "zona7672-dropcontact-2026-10-09"},
    "7931": {"laeufe": ["zona7931-emmendingen-2026-10-09",
                      "zona7931-overpass-2026-10-16"],
           "lauf": "zona7931-dropcontact-2026-10-09"},
    "795": {"laeufe": ["zona795-lorrach-2026-10-09",
                      "zona795-overpass-2026-10-16"],
           "lauf": "zona795-dropcontact-2026-10-09"},
    "8225": {"laeufe": ["zona8225-furstenfeldbruck-2026-10-09",
                      "zona8225-overpass-2026-10-16"],
           "lauf": "zona8225-dropcontact-2026-10-09"},
    "823": {"laeufe": ["zona823-starnberg-2026-10-09",
                      "zona823-overpass-2026-10-16"],
           "lauf": "zona823-dropcontact-2026-10-09"},
    "840": {"laeufe": ["zona840-landshut-2026-10-09",
                      "zona840-overpass-2026-10-15"],
           "lauf": "zona840-dropcontact-2026-10-09"},
    "8527": {"laeufe": ["zona8527-pfaffenhofen-an-der-ilm-2026-10-09",
                      "zona8527-overpass-2026-10-16"],
           "lauf": "zona8527-dropcontact-2026-10-09"},
    "8535": {"laeufe": ["zona8535-freising-2026-10-09",
                      "zona8535-overpass-2026-10-16"],
           "lauf": "zona8535-dropcontact-2026-10-09"},
    "8689": {"laeufe": ["zona8689-landsberg-am-lech-2026-10-09",
                      "zona8689-overpass-2026-10-16"],
           "lauf": "zona8689-dropcontact-2026-10-09"},
    "8743": {"laeufe": ["zona8743-kempten-2026-10-09",
                      "zona8743-overpass-2026-10-15"],
           "lauf": "zona8743-dropcontact-2026-10-09"},
    "88": {"laeufe": ["zona88-biberach-2026-10-09",
                      "zona88-overpass-2026-10-16"],
           "lauf": "zona88-dropcontact-2026-10-09"},
    "8804": {"laeufe": ["zona8804-friedrichshafen-2026-10-09",
                      "zona8804-overpass-2026-10-15"],
           "lauf": "zona8804-dropcontact-2026-10-09"},
    "8931": {"laeufe": ["zona8931-gunzburg-2026-10-09",
                      "zona8931-overpass-2026-10-16"],
           "lauf": "zona8931-dropcontact-2026-10-09"},
    "895": {"laeufe": ["zona895-heidenheim-an-der-brenz-2026-10-09",
                      "zona895-overpass-2026-10-16"],
           "lauf": "zona895-dropcontact-2026-10-09"},
    # The two corners that were never searched (see pipeline/zonen.py).
    # Their results go into a folder named after the real zone, so the
    # final list of zone 41 resp. 45 picks them up on its own.
    "414": {"laeufe": ["zona41-uedesheim-2026-09-30"],
            "lauf": "zona41-dropcontact-cep-2026-09-30"},
    "452": {"laeufe": ["zona45-kettwig-2026-09-30"],
            "lauf": "zona45-dropcontact-cep-2026-09-30"},
}

# Prozessberater, 15.10.2026 (Dafina: "ky eshte jo IT, AMA TNJEJTIN SEN").
# E njejta gjeografi si zonat e IT-se te rajonit 30-39, po dosje te vetat:
# pa ato, dy grupet do te shkruanin ne te njejten dosje dhe firmat e
# njerit do te dilnin ne listen e tjetrit.
ZONEN_PROZESS = {
    "30": {"laeufe": ["zona30-prozess-2026-10-15",
                      "zona30-prozess-overpass-2026-10-21"],
           "lauf": "zona30-prozess-dropcontact-2026-10-21"},
    "32": {"laeufe": ["zona32-prozess-2026-10-15",
                      "zona32-prozess-overpass-2026-10-15"],
           "lauf": "zona32-prozess-dropcontact-2026-10-15"},
    "33": {"laeufe": ["zona33-prozess-2026-10-15",
                      "zona33-prozess-overpass-2026-10-15"],
           "lauf": "zona33-prozess-dropcontact-2026-10-15"},
    "34": {"laeufe": ["zona34-prozess-2026-10-15",
                      "zona34-prozess-overpass-2026-10-15"],
           "lauf": "zona34-prozess-dropcontact-2026-10-15"},
    "35": {"laeufe": ["zona35-prozess-2026-10-15",
                      "zona35-prozess-overpass-2026-10-15"],
           "lauf": "zona35-prozess-dropcontact-2026-10-15"},
    "36": {"laeufe": ["zona36-prozess-2026-10-15",
                      "zona36-prozess-overpass-2026-10-15"],
           "lauf": "zona36-prozess-dropcontact-2026-10-15"},
    "37": {"laeufe": ["zona37-prozess-2026-10-15",
                      "zona37-prozess-overpass-2026-10-15"],
           "lauf": "zona37-prozess-dropcontact-2026-10-15"},
    "38": {"laeufe": ["zona38-prozess-2026-10-15",
                      "zona38-prozess-overpass-2026-10-15"],
           "lauf": "zona38-prozess-dropcontact-2026-10-15"},
    "39": {"laeufe": ["zona39-prozess-2026-10-15",
                      "zona39-prozess-overpass-2026-10-15"],
           "lauf": "zona39-prozess-dropcontact-2026-10-15"},
    # Te gjitha zonat e tjera, 15.10.2026 - konsulentet ne tere rajonin.
    "40": {"laeufe": ["zona40-prozess-2026-10-15",
                      "zona40-prozess-overpass-2026-10-16"],
           "lauf": "zona40-prozess-dropcontact-2026-10-15"},
    "41": {"laeufe": ["zona41-prozess-2026-10-15",
                      "zona41-prozess-overpass-2026-10-19"],
           "lauf": "zona41-prozess-dropcontact-2026-10-15"},
    "414": {"laeufe": ["zona414-prozess-2026-10-15",
                      "zona414-prozess-overpass-2026-10-19"],
           "lauf": "zona414-prozess-dropcontact-2026-10-15"},
    "4151": {"laeufe": ["zona4151-prozess-2026-10-15",
                      "zona4151-prozess-overpass-2026-10-19"],
           "lauf": "zona4151-prozess-dropcontact-2026-10-15"},
    "417": {"laeufe": ["zona417-prozess-2026-10-15",
                      "zona417-prozess-overpass-2026-10-19"],
           "lauf": "zona417-prozess-dropcontact-2026-10-15"},
    "42": {"laeufe": ["zona42-prozess-2026-10-15",
                      "zona42-prozess-overpass-2026-10-16"],
           "lauf": "zona42-prozess-dropcontact-2026-10-15"},
    "425": {"laeufe": ["zona425-prozess-2026-10-15",
                      "zona425-prozess-overpass-2026-10-19"],
           "lauf": "zona425-prozess-dropcontact-2026-10-15"},
    "44": {"laeufe": ["zona44-prozess-2026-10-15",
                      "zona44-prozess-overpass-2026-10-16"],
           "lauf": "zona44-prozess-dropcontact-2026-10-15"},
    "445": {"laeufe": ["zona445-prozess-2026-10-15",
                      "zona445-prozess-overpass-2026-10-19"],
           "lauf": "zona445-prozess-dropcontact-2026-10-15"},
    "4453": {"laeufe": ["zona4453-prozess-2026-10-15",
                      "zona4453-prozess-overpass-2026-10-19"],
           "lauf": "zona4453-prozess-dropcontact-2026-10-15"},
    "45": {"laeufe": ["zona45-prozess-2026-10-15",
                      "zona45-prozess-overpass-2026-10-16"],
           "lauf": "zona45-prozess-dropcontact-2026-10-15"},
    "452": {"laeufe": ["zona452-prozess-2026-10-15",
                      "zona452-prozess-overpass-2026-10-16"],
           "lauf": "zona452-prozess-dropcontact-2026-10-15"},
    "4552": {"laeufe": ["zona4552-prozess-2026-10-15",
                      "zona4552-prozess-overpass-2026-10-19"],
           "lauf": "zona4552-prozess-dropcontact-2026-10-15"},
    "456": {"laeufe": ["zona456-prozess-2026-10-15",
                      "zona456-prozess-overpass-2026-10-19"],
           "lauf": "zona456-prozess-dropcontact-2026-10-15"},
    "457": {"laeufe": ["zona457-prozess-2026-10-15",
                      "zona457-prozess-overpass-2026-10-19"],
           "lauf": "zona457-prozess-dropcontact-2026-10-15"},
    "4628": {"laeufe": ["zona4628-prozess-2026-10-15",
                      "zona4628-prozess-overpass-2026-10-19"],
           "lauf": "zona4628-prozess-dropcontact-2026-10-15"},
    "4639": {"laeufe": ["zona4639-prozess-2026-10-15",
                      "zona4639-prozess-overpass-2026-10-19"],
           "lauf": "zona4639-prozess-dropcontact-2026-10-15"},
    "464": {"laeufe": ["zona464-prozess-2026-10-15",
                      "zona464-prozess-overpass-2026-10-19"],
           "lauf": "zona464-prozess-dropcontact-2026-10-15"},
    "47": {"laeufe": ["zona47-prozess-2026-10-15",
                      "zona47-prozess-overpass-2026-10-16"],
           "lauf": "zona47-prozess-dropcontact-2026-10-15"},
    "476": {"laeufe": ["zona476-prozess-2026-10-15",
                      "zona476-prozess-overpass-2026-10-19"],
           "lauf": "zona476-prozess-dropcontact-2026-10-15"},
    "48": {"laeufe": ["zona48-prozess-2026-10-15",
                      "zona48-prozess-overpass-2026-10-16"],
           "lauf": "zona48-prozess-dropcontact-2026-10-15"},
    "484": {"laeufe": ["zona484-prozess-2026-10-15",
                      "zona484-prozess-overpass-2026-10-19"],
           "lauf": "zona484-prozess-dropcontact-2026-10-15"},
    "485": {"laeufe": ["zona485-prozess-2026-10-15",
                      "zona485-prozess-overpass-2026-10-19"],
           "lauf": "zona485-prozess-dropcontact-2026-10-15"},
    "4856": {"laeufe": ["zona4856-prozess-2026-10-15",
                      "zona4856-prozess-overpass-2026-10-19"],
           "lauf": "zona4856-prozess-dropcontact-2026-10-15"},
    "49": {"laeufe": ["zona49-prozess-2026-10-15",
                      "zona49-prozess-overpass-2026-10-19"],
           "lauf": "zona49-prozess-dropcontact-2026-10-15"},
    "50": {"laeufe": ["zona50-prozess-2026-10-15",
                      "zona50-prozess-overpass-2026-10-16"],
           "lauf": "zona50-prozess-dropcontact-2026-10-15"},
    "501": {"laeufe": ["zona501-prozess-2026-10-15",
                      "zona501-prozess-overpass-2026-10-19"],
           "lauf": "zona501-prozess-dropcontact-2026-10-15"},
    "5012": {"laeufe": ["zona5012-prozess-2026-10-15",
                      "zona5012-prozess-overpass-2026-10-19"],
           "lauf": "zona5012-prozess-dropcontact-2026-10-15"},
    "51": {"laeufe": ["zona51-prozess-2026-10-15",
                      "zona51-prozess-overpass-2026-10-16"],
           "lauf": "zona51-prozess-dropcontact-2026-10-15"},
    "5164": {"laeufe": ["zona5164-prozess-2026-10-15",
                      "zona5164-prozess-overpass-2026-10-19"],
           "lauf": "zona5164-prozess-dropcontact-2026-10-15"},
    "52": {"laeufe": ["zona52-prozess-2026-10-15",
                      "zona52-prozess-overpass-2026-10-19"],
           "lauf": "zona52-prozess-dropcontact-2026-10-15"},
    "5222": {"laeufe": ["zona5222-prozess-2026-10-15",
                      "zona5222-prozess-overpass-2026-10-19"],
           "lauf": "zona5222-prozess-dropcontact-2026-10-15"},
    "523": {"laeufe": ["zona523-prozess-2026-10-15",
                      "zona523-prozess-overpass-2026-10-19"],
           "lauf": "zona523-prozess-dropcontact-2026-10-15"},
    "5252": {"laeufe": ["zona5252-prozess-2026-10-15",
                      "zona5252-prozess-overpass-2026-10-19"],
           "lauf": "zona5252-prozess-dropcontact-2026-10-15"},
    "53": {"laeufe": ["zona53-prozess-2026-10-15",
                      "zona53-prozess-overpass-2026-10-16"],
           "lauf": "zona53-prozess-dropcontact-2026-10-15"},
    "538": {"laeufe": ["zona538-prozess-2026-10-15",
                      "zona538-prozess-overpass-2026-10-19"],
           "lauf": "zona538-prozess-dropcontact-2026-10-15"},
    "5384": {"laeufe": ["zona5384-prozess-2026-10-15",
                      "zona5384-prozess-overpass-2026-10-19"],
           "lauf": "zona5384-prozess-dropcontact-2026-10-15"},
    "542": {"laeufe": ["zona542-prozess-2026-10-15",
                      "zona542-prozess-overpass-2026-10-19"],
           "lauf": "zona542-prozess-dropcontact-2026-10-15"},
    "55": {"laeufe": ["zona55-prozess-2026-10-15",
                      "zona55-prozess-overpass-2026-10-19"],
           "lauf": "zona55-prozess-dropcontact-2026-10-15"},
    "5554": {"laeufe": ["zona5554-prozess-2026-10-15",
                      "zona5554-prozess-overpass-2026-10-19"],
           "lauf": "zona5554-prozess-dropcontact-2026-10-15"},
    "560": {"laeufe": ["zona560-prozess-2026-10-15",
                      "zona560-prozess-overpass-2026-10-19"],
           "lauf": "zona560-prozess-dropcontact-2026-10-15"},
    "565": {"laeufe": ["zona565-prozess-2026-10-15",
                      "zona565-prozess-overpass-2026-10-19"],
           "lauf": "zona565-prozess-dropcontact-2026-10-15"},
    "570": {"laeufe": ["zona570-prozess-2026-10-15",
                      "zona570-prozess-overpass-2026-10-19"],
           "lauf": "zona570-prozess-dropcontact-2026-10-15"},
    "574": {"laeufe": ["zona574-prozess-2026-10-15",
                      "zona574-prozess-overpass-2026-10-19"],
           "lauf": "zona574-prozess-dropcontact-2026-10-15"},
    "58": {"laeufe": ["zona58-prozess-2026-10-15",
                      "zona58-prozess-overpass-2026-10-19"],
           "lauf": "zona58-prozess-dropcontact-2026-10-15"},
    "585": {"laeufe": ["zona585-prozess-2026-10-15",
                      "zona585-prozess-overpass-2026-10-19"],
           "lauf": "zona585-prozess-dropcontact-2026-10-15"},
    "586": {"laeufe": ["zona586-prozess-2026-10-15",
                      "zona586-prozess-overpass-2026-10-19"],
           "lauf": "zona586-prozess-dropcontact-2026-10-15"},
    "59": {"laeufe": ["zona59-prozess-2026-10-15",
                      "zona59-prozess-overpass-2026-10-19"],
           "lauf": "zona59-prozess-dropcontact-2026-10-15"},
    "590": {"laeufe": ["zona590-prozess-2026-10-15",
                      "zona590-prozess-overpass-2026-10-19"],
           "lauf": "zona590-prozess-dropcontact-2026-10-15"},
    "5942": {"laeufe": ["zona5942-prozess-2026-10-15",
                      "zona5942-prozess-overpass-2026-10-19"],
           "lauf": "zona5942-prozess-dropcontact-2026-10-15"},
    "60": {"laeufe": ["zona60-prozess-2026-10-15",
                      "zona60-prozess-overpass-2026-10-16"],
           "lauf": "zona60-prozess-dropcontact-2026-10-15"},
    "63": {"laeufe": ["zona63-prozess-2026-10-15",
                      "zona63-prozess-overpass-2026-10-19"],
           "lauf": "zona63-prozess-dropcontact-2026-10-15"},
    "634": {"laeufe": ["zona634-prozess-2026-10-15",
                      "zona634-prozess-overpass-2026-10-19"],
           "lauf": "zona634-prozess-dropcontact-2026-10-15"},
    "637": {"laeufe": ["zona637-prozess-2026-10-15",
                      "zona637-prozess-overpass-2026-10-19"],
           "lauf": "zona637-prozess-dropcontact-2026-10-15"},
    "64": {"laeufe": ["zona64-prozess-2026-10-15",
                      "zona64-prozess-overpass-2026-10-19"],
           "lauf": "zona64-prozess-dropcontact-2026-10-15"},
    "645": {"laeufe": ["zona645-prozess-2026-10-15",
                      "zona645-prozess-overpass-2026-10-20"],
           "lauf": "zona645-prozess-dropcontact-2026-10-15"},
    "65": {"laeufe": ["zona65-prozess-2026-10-15",
                      "zona65-prozess-overpass-2026-10-19"],
           "lauf": "zona65-prozess-dropcontact-2026-10-15"},
    "652": {"laeufe": ["zona652-prozess-2026-10-15",
                      "zona652-prozess-overpass-2026-10-20"],
           "lauf": "zona652-prozess-dropcontact-2026-10-15"},
    "653": {"laeufe": ["zona653-prozess-2026-10-15",
                      "zona653-prozess-overpass-2026-10-20"],
           "lauf": "zona653-prozess-dropcontact-2026-10-15"},
    "655": {"laeufe": ["zona655-prozess-2026-10-15",
                      "zona655-prozess-overpass-2026-10-20"],
           "lauf": "zona655-prozess-dropcontact-2026-10-15"},
    "66": {"laeufe": ["zona66-prozess-2026-10-15",
                      "zona66-prozess-overpass-2026-10-19"],
           "lauf": "zona66-prozess-dropcontact-2026-10-15"},
    "665": {"laeufe": ["zona665-prozess-2026-10-15",
                      "zona665-prozess-overpass-2026-10-20"],
           "lauf": "zona665-prozess-dropcontact-2026-10-15"},
    "6695": {"laeufe": ["zona6695-prozess-2026-10-15",
                      "zona6695-prozess-overpass-2026-10-20"],
           "lauf": "zona6695-prozess-dropcontact-2026-10-15"},
    "67": {"laeufe": ["zona67-prozess-2026-10-15",
                      "zona67-prozess-overpass-2026-10-19"],
           "lauf": "zona67-prozess-dropcontact-2026-10-15"},
    "6743": {"laeufe": ["zona6743-prozess-2026-10-15",
                      "zona6743-prozess-overpass-2026-10-20"],
           "lauf": "zona6743-prozess-dropcontact-2026-10-15"},
    "675": {"laeufe": ["zona675-prozess-2026-10-15",
                      "zona675-prozess-overpass-2026-10-20"],
           "lauf": "zona675-prozess-dropcontact-2026-10-15"},
    "68": {"laeufe": ["zona68-prozess-2026-10-15",
                      "zona68-prozess-overpass-2026-10-16"],
           "lauf": "zona68-prozess-dropcontact-2026-10-15"},
    "69": {"laeufe": ["zona69-prozess-2026-10-15",
                      "zona69-prozess-overpass-2026-10-19"],
           "lauf": "zona69-prozess-dropcontact-2026-10-15"},
    "70": {"laeufe": ["zona70-prozess-2026-10-15",
                      "zona70-prozess-overpass-2026-10-16"],
           "lauf": "zona70-prozess-dropcontact-2026-10-15"},
    "71": {"laeufe": ["zona71-prozess-2026-10-15",
                      "zona71-prozess-overpass-2026-10-19"],
           "lauf": "zona71-prozess-dropcontact-2026-10-15"},
    "711": {"laeufe": ["zona711-prozess-2026-10-15",
                      "zona711-prozess-overpass-2026-10-20"],
           "lauf": "zona711-prozess-dropcontact-2026-10-15"},
    "7133": {"laeufe": ["zona7133-prozess-2026-10-15",
                      "zona7133-prozess-overpass-2026-10-20"],
           "lauf": "zona7133-prozess-dropcontact-2026-10-15"},
    "72": {"laeufe": ["zona72-prozess-2026-10-15",
                      "zona72-prozess-overpass-2026-10-19"],
           "lauf": "zona72-prozess-dropcontact-2026-10-15"},
    "724": {"laeufe": ["zona724-prozess-2026-10-15",
                      "zona724-prozess-overpass-2026-10-20"],
           "lauf": "zona724-prozess-dropcontact-2026-10-15"},
    "7248": {"laeufe": ["zona7248-prozess-2026-10-15",
                      "zona7248-prozess-overpass-2026-10-20"],
           "lauf": "zona7248-prozess-dropcontact-2026-10-15"},
    "73": {"laeufe": ["zona73-prozess-2026-10-15",
                      "zona73-prozess-overpass-2026-10-19"],
           "lauf": "zona73-prozess-dropcontact-2026-10-15"},
    "7352": {"laeufe": ["zona7352-prozess-2026-10-15",
                      "zona7352-prozess-overpass-2026-10-20"],
           "lauf": "zona7352-prozess-dropcontact-2026-10-15"},
    "74": {"laeufe": ["zona74-prozess-2026-10-15",
                      "zona74-prozess-overpass-2026-10-19"],
           "lauf": "zona74-prozess-dropcontact-2026-10-15"},
    "7452": {"laeufe": ["zona7452-prozess-2026-10-15",
                      "zona7452-prozess-overpass-2026-10-20"],
           "lauf": "zona7452-prozess-dropcontact-2026-10-15"},
    "75": {"laeufe": ["zona75-prozess-2026-10-15",
                      "zona75-prozess-overpass-2026-10-19"],
           "lauf": "zona75-prozess-dropcontact-2026-10-15"},
    "76": {"laeufe": ["zona76-prozess-2026-10-15",
                      "zona76-prozess-overpass-2026-10-19"],
           "lauf": "zona76-prozess-dropcontact-2026-10-15"},
    "7643": {"laeufe": ["zona7643-prozess-2026-10-15",
                      "zona7643-prozess-overpass-2026-10-20"],
           "lauf": "zona7643-prozess-dropcontact-2026-10-15"},
    "7672": {"laeufe": ["zona7672-prozess-2026-10-15",
                      "zona7672-prozess-overpass-2026-10-20"],
           "lauf": "zona7672-prozess-dropcontact-2026-10-15"},
    "77": {"laeufe": ["zona77-prozess-2026-10-15",
                      "zona77-prozess-overpass-2026-10-19"],
           "lauf": "zona77-prozess-dropcontact-2026-10-15"},
    "78": {"laeufe": ["zona78-prozess-2026-10-15",
                      "zona78-prozess-overpass-2026-10-19"],
           "lauf": "zona78-prozess-dropcontact-2026-10-15"},
    "79": {"laeufe": ["zona79-prozess-2026-10-15",
                      "zona79-prozess-overpass-2026-10-19"],
           "lauf": "zona79-prozess-dropcontact-2026-10-15"},
    "7931": {"laeufe": ["zona7931-prozess-2026-10-15",
                      "zona7931-prozess-overpass-2026-10-20"],
           "lauf": "zona7931-prozess-dropcontact-2026-10-15"},
    "795": {"laeufe": ["zona795-prozess-2026-10-15",
                      "zona795-prozess-overpass-2026-10-20"],
           "lauf": "zona795-prozess-dropcontact-2026-10-15"},
    "8": {"laeufe": ["zona8-prozess-2026-10-15",
                      "zona8-prozess-overpass-2026-10-16"],
           "lauf": "zona8-prozess-dropcontact-2026-10-15"},
    "8225": {"laeufe": ["zona8225-prozess-2026-10-15",
                      "zona8225-prozess-overpass-2026-10-20"],
           "lauf": "zona8225-prozess-dropcontact-2026-10-15"},
    "823": {"laeufe": ["zona823-prozess-2026-10-15",
                      "zona823-prozess-overpass-2026-10-20"],
           "lauf": "zona823-prozess-dropcontact-2026-10-15"},
    "83": {"laeufe": ["zona83-prozess-2026-10-15",
                      "zona83-prozess-overpass-2026-10-19"],
           "lauf": "zona83-prozess-dropcontact-2026-10-15"},
    "840": {"laeufe": ["zona840-prozess-2026-10-15",
                      "zona840-prozess-overpass-2026-10-20"],
           "lauf": "zona840-prozess-dropcontact-2026-10-15"},
    "85": {"laeufe": ["zona85-prozess-2026-10-15",
                      "zona85-prozess-overpass-2026-10-19"],
           "lauf": "zona85-prozess-dropcontact-2026-10-15"},
    "8527": {"laeufe": ["zona8527-prozess-2026-10-15",
                      "zona8527-prozess-overpass-2026-10-20"],
           "lauf": "zona8527-prozess-dropcontact-2026-10-15"},
    "8535": {"laeufe": ["zona8535-prozess-2026-10-15",
                      "zona8535-prozess-overpass-2026-10-20"],
           "lauf": "zona8535-prozess-dropcontact-2026-10-15"},
    "86": {"laeufe": ["zona86-prozess-2026-10-15",
                      "zona86-prozess-overpass-2026-10-19"],
           "lauf": "zona86-prozess-dropcontact-2026-10-15"},
    "8689": {"laeufe": ["zona8689-prozess-2026-10-15",
                      "zona8689-prozess-overpass-2026-10-20"],
           "lauf": "zona8689-prozess-dropcontact-2026-10-15"},
    "8743": {"laeufe": ["zona8743-prozess-2026-10-15",
                      "zona8743-prozess-overpass-2026-10-20"],
           "lauf": "zona8743-prozess-dropcontact-2026-10-15"},
    "88": {"laeufe": ["zona88-prozess-2026-10-15",
                      "zona88-prozess-overpass-2026-10-20"],
           "lauf": "zona88-prozess-dropcontact-2026-10-15"},
    "8804": {"laeufe": ["zona8804-prozess-2026-10-15",
                      "zona8804-prozess-overpass-2026-10-20"],
           "lauf": "zona8804-prozess-dropcontact-2026-10-15"},
    "882": {"laeufe": ["zona882-prozess-2026-10-15",
                      "zona882-prozess-overpass-2026-10-20"],
           "lauf": "zona882-prozess-dropcontact-2026-10-15"},
    "890": {"laeufe": ["zona890-prozess-2026-10-15",
                      "zona890-prozess-overpass-2026-10-20"],
           "lauf": "zona890-prozess-dropcontact-2026-10-15"},
    "8931": {"laeufe": ["zona8931-prozess-2026-10-15",
                      "zona8931-prozess-overpass-2026-10-20"],
           "lauf": "zona8931-prozess-dropcontact-2026-10-15"},
    "895": {"laeufe": ["zona895-prozess-2026-10-15",
                      "zona895-prozess-overpass-2026-10-20"],
           "lauf": "zona895-prozess-dropcontact-2026-10-15"},
}

ZONEN_UB = {
    # Unternehmensberater, 21.10.2026 - profili i trete.
    "30": {"laeufe": ["zona30-ub-2026-10-21",
                      "zona30-ub-overpass-2026-10-21"],
           "lauf": "zona30-ub-dropcontact-2026-10-21"},
    "32": {"laeufe": ["zona32-ub-2026-10-21",
                      "zona32-ub-overpass-2026-10-21"],
           "lauf": "zona32-ub-dropcontact-2026-10-21"},
    "33": {"laeufe": ["zona33-ub-2026-10-21",
                      "zona33-ub-overpass-2026-10-21"],
           "lauf": "zona33-ub-dropcontact-2026-10-21"},
    "34": {"laeufe": ["zona34-ub-2026-10-21",
                      "zona34-ub-overpass-2026-10-21"],
           "lauf": "zona34-ub-dropcontact-2026-10-21"},
    "35": {"laeufe": ["zona35-ub-2026-10-21",
                      "zona35-ub-overpass-2026-10-21"],
           "lauf": "zona35-ub-dropcontact-2026-10-21"},
    "36": {"laeufe": ["zona36-ub-2026-10-21",
                      "zona36-ub-overpass-2026-10-21"],
           "lauf": "zona36-ub-dropcontact-2026-10-21"},
    "37": {"laeufe": ["zona37-ub-2026-10-21",
                      "zona37-ub-overpass-2026-10-21"],
           "lauf": "zona37-ub-dropcontact-2026-10-21"},
    "38": {"laeufe": ["zona38-ub-2026-10-21",
                      "zona38-ub-overpass-2026-10-21"],
           "lauf": "zona38-ub-dropcontact-2026-10-21"},
    "39": {"laeufe": ["zona39-ub-2026-10-21",
                      "zona39-ub-overpass-2026-10-21"],
           "lauf": "zona39-ub-dropcontact-2026-10-21"},
    "40": {"laeufe": ["zona40-ub-2026-10-21",
                      "zona40-ub-overpass-2026-10-21"],
           "lauf": "zona40-ub-dropcontact-2026-10-21"},
    "41": {"laeufe": ["zona41-ub-2026-10-21",
                      "zona41-ub-overpass-2026-10-21"],
           "lauf": "zona41-ub-dropcontact-2026-10-21"},
    "414": {"laeufe": ["zona414-ub-2026-10-21",
                      "zona414-ub-overpass-2026-10-21"],
           "lauf": "zona414-ub-dropcontact-2026-10-21"},
    "4151": {"laeufe": ["zona4151-ub-2026-10-21",
                      "zona4151-ub-overpass-2026-10-21"],
           "lauf": "zona4151-ub-dropcontact-2026-10-21"},
    "417": {"laeufe": ["zona417-ub-2026-10-21",
                      "zona417-ub-overpass-2026-10-21"],
           "lauf": "zona417-ub-dropcontact-2026-10-21"},
    "42": {"laeufe": ["zona42-ub-2026-10-21",
                      "zona42-ub-overpass-2026-10-21"],
           "lauf": "zona42-ub-dropcontact-2026-10-21"},
    "425": {"laeufe": ["zona425-ub-2026-10-21",
                      "zona425-ub-overpass-2026-10-21"],
           "lauf": "zona425-ub-dropcontact-2026-10-21"},
    "44": {"laeufe": ["zona44-ub-2026-10-21",
                      "zona44-ub-overpass-2026-10-21"],
           "lauf": "zona44-ub-dropcontact-2026-10-21"},
    "445": {"laeufe": ["zona445-ub-2026-10-21",
                      "zona445-ub-overpass-2026-10-21"],
           "lauf": "zona445-ub-dropcontact-2026-10-21"},
    "4453": {"laeufe": ["zona4453-ub-2026-10-21",
                      "zona4453-ub-overpass-2026-10-21"],
           "lauf": "zona4453-ub-dropcontact-2026-10-21"},
    "45": {"laeufe": ["zona45-ub-2026-10-21",
                      "zona45-ub-overpass-2026-10-21"],
           "lauf": "zona45-ub-dropcontact-2026-10-21"},
    "452": {"laeufe": ["zona452-ub-2026-10-21",
                      "zona452-ub-overpass-2026-10-21"],
           "lauf": "zona452-ub-dropcontact-2026-10-21"},
    "4552": {"laeufe": ["zona4552-ub-2026-10-21",
                      "zona4552-ub-overpass-2026-10-21"],
           "lauf": "zona4552-ub-dropcontact-2026-10-21"},
    "456": {"laeufe": ["zona456-ub-2026-10-21",
                      "zona456-ub-overpass-2026-10-21"],
           "lauf": "zona456-ub-dropcontact-2026-10-21"},
    "457": {"laeufe": ["zona457-ub-2026-10-21",
                      "zona457-ub-overpass-2026-10-21"],
           "lauf": "zona457-ub-dropcontact-2026-10-21"},
    "4628": {"laeufe": ["zona4628-ub-2026-10-21",
                      "zona4628-ub-overpass-2026-10-21"],
           "lauf": "zona4628-ub-dropcontact-2026-10-21"},
    "4639": {"laeufe": ["zona4639-ub-2026-10-21",
                      "zona4639-ub-overpass-2026-10-21"],
           "lauf": "zona4639-ub-dropcontact-2026-10-21"},
    "464": {"laeufe": ["zona464-ub-2026-10-21",
                      "zona464-ub-overpass-2026-10-21"],
           "lauf": "zona464-ub-dropcontact-2026-10-21"},
    "47": {"laeufe": ["zona47-ub-2026-10-21",
                      "zona47-ub-overpass-2026-10-21"],
           "lauf": "zona47-ub-dropcontact-2026-10-21"},
    "476": {"laeufe": ["zona476-ub-2026-10-21",
                      "zona476-ub-overpass-2026-10-21"],
           "lauf": "zona476-ub-dropcontact-2026-10-21"},
    "48": {"laeufe": ["zona48-ub-2026-10-21",
                      "zona48-ub-overpass-2026-10-21"],
           "lauf": "zona48-ub-dropcontact-2026-10-21"},
    "484": {"laeufe": ["zona484-ub-2026-10-21",
                      "zona484-ub-overpass-2026-10-21"],
           "lauf": "zona484-ub-dropcontact-2026-10-21"},
    "485": {"laeufe": ["zona485-ub-2026-10-21",
                      "zona485-ub-overpass-2026-10-21"],
           "lauf": "zona485-ub-dropcontact-2026-10-21"},
    "4856": {"laeufe": ["zona4856-ub-2026-10-21",
                      "zona4856-ub-overpass-2026-10-21"],
           "lauf": "zona4856-ub-dropcontact-2026-10-21"},
    "49": {"laeufe": ["zona49-ub-2026-10-21",
                      "zona49-ub-overpass-2026-10-21"],
           "lauf": "zona49-ub-dropcontact-2026-10-21"},
    "50": {"laeufe": ["zona50-ub-2026-10-21",
                      "zona50-ub-overpass-2026-10-21"],
           "lauf": "zona50-ub-dropcontact-2026-10-21"},
    "501": {"laeufe": ["zona501-ub-2026-10-21",
                      "zona501-ub-overpass-2026-10-21"],
           "lauf": "zona501-ub-dropcontact-2026-10-21"},
    "5012": {"laeufe": ["zona5012-ub-2026-10-21",
                      "zona5012-ub-overpass-2026-10-21"],
           "lauf": "zona5012-ub-dropcontact-2026-10-21"},
    "51": {"laeufe": ["zona51-ub-2026-10-21",
                      "zona51-ub-overpass-2026-10-21"],
           "lauf": "zona51-ub-dropcontact-2026-10-21"},
    "5164": {"laeufe": ["zona5164-ub-2026-10-21",
                      "zona5164-ub-overpass-2026-10-21"],
           "lauf": "zona5164-ub-dropcontact-2026-10-21"},
    "52": {"laeufe": ["zona52-ub-2026-10-21",
                      "zona52-ub-overpass-2026-10-21"],
           "lauf": "zona52-ub-dropcontact-2026-10-21"},
    "5222": {"laeufe": ["zona5222-ub-2026-10-21",
                      "zona5222-ub-overpass-2026-10-21"],
           "lauf": "zona5222-ub-dropcontact-2026-10-21"},
    "523": {"laeufe": ["zona523-ub-2026-10-21",
                      "zona523-ub-overpass-2026-10-21"],
           "lauf": "zona523-ub-dropcontact-2026-10-21"},
    "5252": {"laeufe": ["zona5252-ub-2026-10-21",
                      "zona5252-ub-overpass-2026-10-21"],
           "lauf": "zona5252-ub-dropcontact-2026-10-21"},
    "53": {"laeufe": ["zona53-ub-2026-10-21",
                      "zona53-ub-overpass-2026-10-21"],
           "lauf": "zona53-ub-dropcontact-2026-10-21"},
    "538": {"laeufe": ["zona538-ub-2026-10-21",
                      "zona538-ub-overpass-2026-10-21"],
           "lauf": "zona538-ub-dropcontact-2026-10-21"},
    "5384": {"laeufe": ["zona5384-ub-2026-10-21",
                      "zona5384-ub-overpass-2026-10-21"],
           "lauf": "zona5384-ub-dropcontact-2026-10-21"},
    "542": {"laeufe": ["zona542-ub-2026-10-21",
                      "zona542-ub-overpass-2026-10-21"],
           "lauf": "zona542-ub-dropcontact-2026-10-21"},
    "55": {"laeufe": ["zona55-ub-2026-10-21",
                      "zona55-ub-overpass-2026-10-21"],
           "lauf": "zona55-ub-dropcontact-2026-10-21"},
    "5554": {"laeufe": ["zona5554-ub-2026-10-21",
                      "zona5554-ub-overpass-2026-10-21"],
           "lauf": "zona5554-ub-dropcontact-2026-10-21"},
    "560": {"laeufe": ["zona560-ub-2026-10-21",
                      "zona560-ub-overpass-2026-10-21"],
           "lauf": "zona560-ub-dropcontact-2026-10-21"},
    "565": {"laeufe": ["zona565-ub-2026-10-21",
                      "zona565-ub-overpass-2026-10-21"],
           "lauf": "zona565-ub-dropcontact-2026-10-21"},
    "570": {"laeufe": ["zona570-ub-2026-10-21",
                      "zona570-ub-overpass-2026-10-21"],
           "lauf": "zona570-ub-dropcontact-2026-10-21"},
    "574": {"laeufe": ["zona574-ub-2026-10-21",
                      "zona574-ub-overpass-2026-10-21"],
           "lauf": "zona574-ub-dropcontact-2026-10-21"},
    "58": {"laeufe": ["zona58-ub-2026-10-21",
                      "zona58-ub-overpass-2026-10-21"],
           "lauf": "zona58-ub-dropcontact-2026-10-21"},
    "585": {"laeufe": ["zona585-ub-2026-10-21",
                      "zona585-ub-overpass-2026-10-21"],
           "lauf": "zona585-ub-dropcontact-2026-10-21"},
    "586": {"laeufe": ["zona586-ub-2026-10-21",
                      "zona586-ub-overpass-2026-10-21"],
           "lauf": "zona586-ub-dropcontact-2026-10-21"},
    "59": {"laeufe": ["zona59-ub-2026-10-21",
                      "zona59-ub-overpass-2026-10-21"],
           "lauf": "zona59-ub-dropcontact-2026-10-21"},
    "590": {"laeufe": ["zona590-ub-2026-10-21",
                      "zona590-ub-overpass-2026-10-21"],
           "lauf": "zona590-ub-dropcontact-2026-10-21"},
    "5942": {"laeufe": ["zona5942-ub-2026-10-21",
                      "zona5942-ub-overpass-2026-10-21"],
           "lauf": "zona5942-ub-dropcontact-2026-10-21"},
    "60": {"laeufe": ["zona60-ub-2026-10-21",
                      "zona60-ub-overpass-2026-10-21"],
           "lauf": "zona60-ub-dropcontact-2026-10-21"},
    "63": {"laeufe": ["zona63-ub-2026-10-21",
                      "zona63-ub-overpass-2026-10-21"],
           "lauf": "zona63-ub-dropcontact-2026-10-21"},
    "634": {"laeufe": ["zona634-ub-2026-10-21",
                      "zona634-ub-overpass-2026-10-21"],
           "lauf": "zona634-ub-dropcontact-2026-10-21"},
    "637": {"laeufe": ["zona637-ub-2026-10-21",
                      "zona637-ub-overpass-2026-10-21"],
           "lauf": "zona637-ub-dropcontact-2026-10-21"},
    "64": {"laeufe": ["zona64-ub-2026-10-21",
                      "zona64-ub-overpass-2026-10-21"],
           "lauf": "zona64-ub-dropcontact-2026-10-21"},
    "645": {"laeufe": ["zona645-ub-2026-10-21",
                      "zona645-ub-overpass-2026-10-21"],
           "lauf": "zona645-ub-dropcontact-2026-10-21"},
    "65": {"laeufe": ["zona65-ub-2026-10-21",
                      "zona65-ub-overpass-2026-10-21"],
           "lauf": "zona65-ub-dropcontact-2026-10-21"},
    "652": {"laeufe": ["zona652-ub-2026-10-21",
                      "zona652-ub-overpass-2026-10-21"],
           "lauf": "zona652-ub-dropcontact-2026-10-21"},
    "653": {"laeufe": ["zona653-ub-2026-10-21",
                      "zona653-ub-overpass-2026-10-21"],
           "lauf": "zona653-ub-dropcontact-2026-10-21"},
    "655": {"laeufe": ["zona655-ub-2026-10-21",
                      "zona655-ub-overpass-2026-10-21"],
           "lauf": "zona655-ub-dropcontact-2026-10-21"},
    "66": {"laeufe": ["zona66-ub-2026-10-21",
                      "zona66-ub-overpass-2026-10-21"],
           "lauf": "zona66-ub-dropcontact-2026-10-21"},
    "665": {"laeufe": ["zona665-ub-2026-10-21",
                      "zona665-ub-overpass-2026-10-21"],
           "lauf": "zona665-ub-dropcontact-2026-10-21"},
    "6695": {"laeufe": ["zona6695-ub-2026-10-21",
                      "zona6695-ub-overpass-2026-10-21"],
           "lauf": "zona6695-ub-dropcontact-2026-10-21"},
    "67": {"laeufe": ["zona67-ub-2026-10-21",
                      "zona67-ub-overpass-2026-10-21"],
           "lauf": "zona67-ub-dropcontact-2026-10-21"},
    "6743": {"laeufe": ["zona6743-ub-2026-10-21",
                      "zona6743-ub-overpass-2026-10-21"],
           "lauf": "zona6743-ub-dropcontact-2026-10-21"},
    "675": {"laeufe": ["zona675-ub-2026-10-21",
                      "zona675-ub-overpass-2026-10-21"],
           "lauf": "zona675-ub-dropcontact-2026-10-21"},
    "68": {"laeufe": ["zona68-ub-2026-10-21",
                      "zona68-ub-overpass-2026-10-21"],
           "lauf": "zona68-ub-dropcontact-2026-10-21"},
    "69": {"laeufe": ["zona69-ub-2026-10-21",
                      "zona69-ub-overpass-2026-10-21"],
           "lauf": "zona69-ub-dropcontact-2026-10-21"},
    "70": {"laeufe": ["zona70-ub-2026-10-21",
                      "zona70-ub-overpass-2026-10-21"],
           "lauf": "zona70-ub-dropcontact-2026-10-21"},
    "71": {"laeufe": ["zona71-ub-2026-10-21",
                      "zona71-ub-overpass-2026-10-21"],
           "lauf": "zona71-ub-dropcontact-2026-10-21"},
    "711": {"laeufe": ["zona711-ub-2026-10-21",
                      "zona711-ub-overpass-2026-10-21"],
           "lauf": "zona711-ub-dropcontact-2026-10-21"},
    "7133": {"laeufe": ["zona7133-ub-2026-10-21",
                      "zona7133-ub-overpass-2026-10-21"],
           "lauf": "zona7133-ub-dropcontact-2026-10-21"},
    "72": {"laeufe": ["zona72-ub-2026-10-21",
                      "zona72-ub-overpass-2026-10-21"],
           "lauf": "zona72-ub-dropcontact-2026-10-21"},
    "724": {"laeufe": ["zona724-ub-2026-10-21",
                      "zona724-ub-overpass-2026-10-21"],
           "lauf": "zona724-ub-dropcontact-2026-10-21"},
    "7248": {"laeufe": ["zona7248-ub-2026-10-21",
                      "zona7248-ub-overpass-2026-10-21"],
           "lauf": "zona7248-ub-dropcontact-2026-10-21"},
    "73": {"laeufe": ["zona73-ub-2026-10-21",
                      "zona73-ub-overpass-2026-10-21"],
           "lauf": "zona73-ub-dropcontact-2026-10-21"},
    "7352": {"laeufe": ["zona7352-ub-2026-10-21",
                      "zona7352-ub-overpass-2026-10-21"],
           "lauf": "zona7352-ub-dropcontact-2026-10-21"},
    "74": {"laeufe": ["zona74-ub-2026-10-21",
                      "zona74-ub-overpass-2026-10-21"],
           "lauf": "zona74-ub-dropcontact-2026-10-21"},
    "7452": {"laeufe": ["zona7452-ub-2026-10-21",
                      "zona7452-ub-overpass-2026-10-21"],
           "lauf": "zona7452-ub-dropcontact-2026-10-21"},
    "75": {"laeufe": ["zona75-ub-2026-10-21",
                      "zona75-ub-overpass-2026-10-21"],
           "lauf": "zona75-ub-dropcontact-2026-10-21"},
    "76": {"laeufe": ["zona76-ub-2026-10-21",
                      "zona76-ub-overpass-2026-10-21"],
           "lauf": "zona76-ub-dropcontact-2026-10-21"},
    "7643": {"laeufe": ["zona7643-ub-2026-10-21",
                      "zona7643-ub-overpass-2026-10-21"],
           "lauf": "zona7643-ub-dropcontact-2026-10-21"},
    "7672": {"laeufe": ["zona7672-ub-2026-10-21",
                      "zona7672-ub-overpass-2026-10-21"],
           "lauf": "zona7672-ub-dropcontact-2026-10-21"},
    "77": {"laeufe": ["zona77-ub-2026-10-21",
                      "zona77-ub-overpass-2026-10-21"],
           "lauf": "zona77-ub-dropcontact-2026-10-21"},
    "78": {"laeufe": ["zona78-ub-2026-10-21",
                      "zona78-ub-overpass-2026-10-21"],
           "lauf": "zona78-ub-dropcontact-2026-10-21"},
    "79": {"laeufe": ["zona79-ub-2026-10-21",
                      "zona79-ub-overpass-2026-10-21"],
           "lauf": "zona79-ub-dropcontact-2026-10-21"},
    "7931": {"laeufe": ["zona7931-ub-2026-10-21",
                      "zona7931-ub-overpass-2026-10-21"],
           "lauf": "zona7931-ub-dropcontact-2026-10-21"},
    "795": {"laeufe": ["zona795-ub-2026-10-21",
                      "zona795-ub-overpass-2026-10-21"],
           "lauf": "zona795-ub-dropcontact-2026-10-21"},
    "8": {"laeufe": ["zona8-ub-2026-10-21",
                      "zona8-ub-overpass-2026-10-21"],
           "lauf": "zona8-ub-dropcontact-2026-10-21"},
    "8225": {"laeufe": ["zona8225-ub-2026-10-21",
                      "zona8225-ub-overpass-2026-10-21"],
           "lauf": "zona8225-ub-dropcontact-2026-10-21"},
    "823": {"laeufe": ["zona823-ub-2026-10-21",
                      "zona823-ub-overpass-2026-10-21"],
           "lauf": "zona823-ub-dropcontact-2026-10-21"},
    "83": {"laeufe": ["zona83-ub-2026-10-21",
                      "zona83-ub-overpass-2026-10-21"],
           "lauf": "zona83-ub-dropcontact-2026-10-21"},
    "840": {"laeufe": ["zona840-ub-2026-10-21",
                      "zona840-ub-overpass-2026-10-21"],
           "lauf": "zona840-ub-dropcontact-2026-10-21"},
    "85": {"laeufe": ["zona85-ub-2026-10-21",
                      "zona85-ub-overpass-2026-10-21"],
           "lauf": "zona85-ub-dropcontact-2026-10-21"},
    "8527": {"laeufe": ["zona8527-ub-2026-10-21",
                      "zona8527-ub-overpass-2026-10-21"],
           "lauf": "zona8527-ub-dropcontact-2026-10-21"},
    "8535": {"laeufe": ["zona8535-ub-2026-10-21",
                      "zona8535-ub-overpass-2026-10-21"],
           "lauf": "zona8535-ub-dropcontact-2026-10-21"},
    "86": {"laeufe": ["zona86-ub-2026-10-21",
                      "zona86-ub-overpass-2026-10-21"],
           "lauf": "zona86-ub-dropcontact-2026-10-21"},
    "8689": {"laeufe": ["zona8689-ub-2026-10-21",
                      "zona8689-ub-overpass-2026-10-21"],
           "lauf": "zona8689-ub-dropcontact-2026-10-21"},
    "8743": {"laeufe": ["zona8743-ub-2026-10-21",
                      "zona8743-ub-overpass-2026-10-21"],
           "lauf": "zona8743-ub-dropcontact-2026-10-21"},
    "88": {"laeufe": ["zona88-ub-2026-10-21",
                      "zona88-ub-overpass-2026-10-21"],
           "lauf": "zona88-ub-dropcontact-2026-10-21"},
    "8804": {"laeufe": ["zona8804-ub-2026-10-21",
                      "zona8804-ub-overpass-2026-10-21"],
           "lauf": "zona8804-ub-dropcontact-2026-10-21"},
    "882": {"laeufe": ["zona882-ub-2026-10-21",
                      "zona882-ub-overpass-2026-10-21"],
           "lauf": "zona882-ub-dropcontact-2026-10-21"},
    "890": {"laeufe": ["zona890-ub-2026-10-21",
                      "zona890-ub-overpass-2026-10-21"],
           "lauf": "zona890-ub-dropcontact-2026-10-21"},
    "8931": {"laeufe": ["zona8931-ub-2026-10-21",
                      "zona8931-ub-overpass-2026-10-21"],
           "lauf": "zona8931-ub-dropcontact-2026-10-21"},
    "895": {"laeufe": ["zona895-ub-2026-10-21",
                      "zona895-ub-overpass-2026-10-21"],
           "lauf": "zona895-ub-dropcontact-2026-10-21"},
}

ZONEN_JE_ZIELGRUPPE = {"it": ZONEN, "prozess": ZONEN_PROZESS,
                       "unternehmensberater": ZONEN_UB}

ZONE = "32"
# --nur-zeigen: tregon ke do ta riperdorte, ke do ta kapercente dhe ke
# do ta pyeste - pa dorezuar asgje te Dropcontact-i dhe pa shkruar asgje.
NUR_ZEIGEN = "--nur-zeigen" in sys.argv[1:]
# --nur-bezahlte: rebuild from the batches this run already paid for, and
# stop instead of handing in a new one - a rebuild that can never cost.
NUR_BEZAHLTE = "--nur-bezahlte" in sys.argv[1:]
# --no-refresh (27.11.2026): a person whose answer is older than the 90
# days is NOT asked now - the old answer stays where it is, and the refresh
# happens before a campaign is sent (the purpose of the 90-day rule). Only
# people never asked are paid for. Without it a zone run for a few new
# names paid again for everyone checked more than 90 days ago.
NO_REFRESH = "--no-refresh" in sys.argv[1:]
# Grupi i synimit vendos tabelen e zonave dhe emrin e listave. IT-ja
# mbetet parazgjedhja, qe cdo thirrje e vjeter te punoje si me pare.
ZIELGRUPPE = zielgruppe("it")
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
ZONEN = ZONEN_JE_ZIELGRUPPE[ZIELGRUPPE.schluessel]
if ZONE not in ZONEN:
    sys.exit(f"Unbekannte Zone {ZONE!r} te grupi "
             f"{ZIELGRUPPE.schluessel!r} - bekannt: {', '.join(ZONEN)}")
# Sipas modelit, jo sipas dates - shih pipeline/lauf_ordner.py.
LAEUFE = aufloesen(ZONEN[ZONE]["laeufe"], PROJEKT / "laeufe/leadquellen")
# Nje dosje burimi qe mungon nuk guxon te kapercehet ne heshtje - shih
# pipeline/zone_sources.fehlende_quellen (09.10.2026).
_fehlt = fehlende_quellen(PROJEKT / "laeufe/leadquellen", LAEUFE)
if _fehlt:
    sys.exit(f"Zona {ZONE}: mungojne dosjet e burimit {_fehlt}. Lista do "
             f"te dilte pa ato dhe do te dukej e plote. Ndreqe emrin te "
             f"ZONEN ose rinis mbledhjen.")
# Overture (Dafina, 10.12.2026): the newest judged Overture folder of the
# zone comes after the folders above, found by itself - the table above is
# written by hand and knows no Overture. It brings only firms the folders
# above do not know (kontakte_sammeln), so nobody they know is paid for
# again or judged anew.
LAEUFE, OVERTURE_ORDNER, OVERTURE_NOTES = zone_chain.with_overture(
    LAEUFE, PROJEKT / "laeufe/leadquellen", [ZONE], ZIELGRUPPE.schluessel)
LAUF = PROJEKT / "laeufe/leadquellen" / ZONEN[ZONE]["lauf"]

# --new-folder (01.12.2026): this run writes into a folder of its own - the
# name of the zone's folder with today's date - and leaves the old one as
# it is. Dropcontact keeps the answers of a batch only for some weeks:
# asked on 01.12.2026 for the batches of October, it said "Request not
# ready yet" without end. A run in the OLD folder fetches that folder's
# paid batches again before it asks anyone, so it waited 15 minutes per
# zone and then stopped the zone - 22 of 28 IT zones had such a batch.
# In a new folder the old answers come from the register (they are on
# disk), only new people are asked, and the final list joins every
# Dropcontact folder of the zone. Replacing only the date keeps the
# corners right: "414" stays "zona41-dropcontact-cep-...", in zone 41.
NEW_FOLDER = "--new-folder" in sys.argv[1:]
if NEW_FOLDER:
    _today = datetime.now().strftime("%Y-%m-%d")
    _name, _found = re.subn(r"\d{4}-\d{2}-\d{2}$", _today, LAUF.name)
    if not _found:
        sys.exit(f"--new-folder: the folder name {LAUF.name!r} does not end "
                 f"with a date, so there is no date to replace.")
    LAUF = LAUF.with_name(_name)


def log(*teile):
    print(f"[{datetime.now():%H:%M:%S}]", *teile, flush=True)


def domain_von(wert):
    import re
    ohne = re.sub(r"^https?://", "", str(wert or "").strip().lower())
    return re.sub(r"^www\.", "", ohne).split("/")[0]


def kontakte_sammeln():
    """Nje kontakt per firme: personi me i mire i renditur nga impressum-i."""
    firmen = {}
    for ordner in LAEUFE:
        pfad = PROJEKT / "laeufe/leadquellen" / ordner / "firmen.json"
        if not pfad.exists():
            continue
        for firma in json.loads(pfad.read_text(encoding="utf-8")):
            kennung = (firma.get("domain") or firma.get("name") or "").lower()
            vorher = firmen.get(kennung)
            if vorher is None:
                firmen[kennung] = firma
                continue
            # A firm the other folders know stays as they have it: an
            # Overture copy fills nothing in, so no new person is paid for.
            if ordner in OVERTURE_ORDNER:
                continue
            # Te njejten firme mund ta njohin dy burime. Deri me 03.09.2026
            # i dyti e mbishkruante te parin i tere - dhe nese Overpass-i
            # s'kishte gjetur vendimmarres aty ku Maps kishte gjetur, ai
            # njeri zhdukej pa u vene re. Rregulli i Oliverit vlen edhe
            # ketu: fushat bosh mbushen, te plotat nuk prishen.
            bashke = dict(vorher)
            for feld, wert in firma.items():
                if not bashke.get(feld) and wert:
                    bashke[feld] = wert
            firmen[kennung] = bashke

    # Porta e zones (vendim i Dafines, 10.09.2026): pa kod postar nga
    # lista, firma s'eshte e provuar ne zone dhe lista perfundimtare e
    # hedh jashte - pra as Dropcontact-i s'guxon te paguhet per te.
    kodet = set(zonen.plz_kodes(ZONE))
    kontakte = []
    for firma in firmen.values():
        if (firma.get("plz") or "") not in kodet:
            continue
        if not firma.get("profil_passt"):
            continue
        if firma.get("offers_automation_services") != "no":
            continue
        personen = firma.get("entscheider") or []
        if not personen or not firma.get("website"):
            continue
        person = personen[0]      # tashme i renditur sipas prioritetit
        if not (person.get("vorname") and person.get("nachname")):
            continue
        kontakte.append({"firma": firma, "person": person})
    return kontakte


def register_pruefen(kontakte):
    """Ndan kontaktet sipas regjistrit te Dropcontact-it (Jira AP-216).

    Deri me 10.09.2026 ketu shikoheshin vetem vrapimet e se njejtes zone,
    dhe 19 persona u paguan ne me shume se nje zone - 22 pagesa te
    teperta. Tash shikohet cdo pergjigje qe kemi, ne cdo zone, ne
    vrapimin e madh dhe ne fushata:

      - email i gjetur me pare ne KETE zone -> eshte tashme te rezultatet
        e zones, nuk shkruhet prape;
      - email i gjetur gjetiu, jo me i vjeter se 90 dite -> merret pa
        pagese dhe shkruhet te rezultati i ketij vrapimi me shenjen
        "wiederverwendet_aus";
      - i pyetur me pare pa rezultat -> nuk pyetet prape brenda 90 diteve;
      - te tjeret -> pyeten.

    Dosja e ketij vrapimi (LAUF) mbetet jashte regjistrit: nese vrapimi ra
    pasi pagoi, ai e merr prape batch-in e vet dhe s'guxon t'i kaperceje
    ata qe i pagoi. Kthen (zu_fragen, wiederverwendet), ku wiederverwendet
    eshte [(kontakt, mail)]."""
    register = load_register(PROJEKT, exclude=[LAUF])
    anfragen = [{"first_name": k["person"]["vorname"],
                 "last_name": k["person"]["nachname"],
                 "website": k["firma"].get("website", "")} for k in kontakte]
    beantwortet, offen = register.split(anfragen)
    if NO_REFRESH:
        zu_alt = [nr for nr in offen
                  if register.asked_before(anfragen[nr]["first_name"],
                                           anfragen[nr]["last_name"],
                                           anfragen[nr]["website"])]
        for nr in zu_alt:
            log(f"    older than 90 days, not refreshed now (--no-refresh): "
                f"{kontakte[nr]['person']['vorname']} "
                f"{kontakte[nr]['person']['nachname']} - "
                f"{kontakte[nr]['firma'].get('name')}")
        offen = [nr for nr in offen if nr not in set(zu_alt)]
    eigene_zone = f"zona{ZONE}-dropcontact-"
    wiederverwendet, schon_hier, ohne_ergebnis, catch_all = [], 0, 0, []
    for nr, mail in sorted(beantwortet.items()):
        a = anfragen[nr]
        if mail is None and register.lookup(a["first_name"], a["last_name"],
                                            a["website"]) is None:
            # Never asked - skipped because the domain is catch-all.
            catch_all.append(kontakte[nr])
        elif mail is None:
            ohne_ergebnis += 1
        elif mail["reused_from"].startswith(eigene_zone):
            schon_hier += 1
        else:
            wiederverwendet.append((kontakte[nr], mail))
    log(f"3/6 regjistri: {schon_hier} tashme te kjo zone, "
        f"{len(wiederverwendet)} merren falas nga nje vrapim tjeter, "
        f"{ohne_ergebnis} te pyetur pa rezultat (nuk pyeten prape), "
        f"{len(catch_all)} te nje domain catch-all (nuk pyeten), "
        f"{len(offen)} per t'u pyetur")
    for k in catch_all:
        log(f"    catch-all, s'pyetet: {k['person']['vorname']} "
            f"{k['person']['nachname']} - {k['firma'].get('name')}")
    return [kontakte[nr] for nr in offen], wiederverwendet


def gesperrt_filtern(kontakte):
    """Sperrliste vepron PARA pageses - nje i bllokuar s'guxon te kushtoje."""
    try:
        eintraege = lade_globale_sperrlisten_eintraege(str(PROJEKT))
    except Exception as fehler:      # noqa: BLE001
        log(f"KUJDES: sperrlista s'u lexua dot ({fehler}) - ndalim.")
        raise

    domains = {str(e.get("domain", "")).lower().lstrip("*.")
               for e in eintraege if e.get("domain")}
    frei, blockiert = [], []
    for k in kontakte:
        domain = domain_von(k["firma"].get("website"))
        if any(domain == d or domain.endswith("." + d) for d in domains):
            blockiert.append(k)
        else:
            frei.append(k)
    if blockiert:
        for k in blockiert:
            log(f"    BLLOKUAR: {k['firma'].get('name')} "
                f"({domain_von(k['firma'].get('website'))})")
    log(f"2/6 sperrlista: {len(blockiert)} te bllokuara, {len(frei)} vazhdojne")
    return frei


def nach_namen_zuordnen(dc, request_id, anfragen):
    """Rreshtat e nje batch-i te paguar, lidhur me EMER + domain.

    Perdoret kur lista e sotme s'ka me te njejten gjatesi si atehere -
    p.sh. sepse nje firme ka hyre ne listen e bllokimit ne mes. Lidhja me
    numer rendor do te jepte pergjigjen e njeriut te gabuar; lidhja me
    emer ose gjen te njejtin njeri, ose s'gjen asgje.

    Nuk shpenzohet asnje kredit: batch-i eshte paguar, kjo eshte vetem
    marrje e rezultatit."""
    from pipeline.sources.dropcontact import _beste_email, _zusatzfelder

    def kyc(vorname, nachname, website):
        return (str(vorname or "").strip().casefold(),
                str(nachname or "").strip().casefold(),
                domain_von(website))

    # Dropcontact-i nuk e kthen gjithmone ate qe i derguam: faqen e
    # zevendeson me ate qe gjen vete (updata-systems.de -> innofactory.de)
    # dhe emrin e plotesuar ("Marcel Gustin" -> "Marcel Tom Gustin").
    # Prandaj nje celes i vetem nuk mjafton. Mbiemri mbetet i qendrueshem,
    # dhe brenda nje zone eshte gati gjithmone unik - kur s'eshte, rreshti
    # nuk perdoret fare, se me mire nje kontakt me pak sesa email-i i
    # njeriut te gabuar.
    zeilen, sipas_mbiemri = {}, {}
    for zeile in dc.zeilen_holen(request_id):
        zeilen[kyc(zeile.get("first_name"), zeile.get("last_name"),
                   zeile.get("website"))] = zeile
        mbiemri = str(zeile.get("last_name") or "").strip().casefold()
        if mbiemri:
            sipas_mbiemri[mbiemri] = (None if mbiemri in sipas_mbiemri
                                      else zeile)

    ergebnisse, gjetur, me_mbiemer, dyshim = [], 0, 0, []
    for anfrage in anfragen:
        zeile = zeilen.get(kyc(anfrage.get("first_name"),
                               anfrage.get("last_name"),
                               anfrage.get("website")))
        if zeile is None:
            kandidat = sipas_mbiemri.get(
                str(anfrage.get("last_name") or "").strip().casefold())
            # Emri i pare duhet te perputhet se paku ne fillim, perndryshe
            # dy njerez me te njejtin mbiemer do te ngaterroheshin.
            i_yni = str(anfrage.get("first_name") or "").strip().casefold()
            i_kthyer = str((kandidat or {}).get("first_name") or "").strip().casefold()
            if kandidat and i_yni and i_kthyer and (
                    i_yni.startswith(i_kthyer) or i_kthyer.startswith(i_yni)):
                zeile = kandidat
                me_mbiemer += 1
                if domain_von(anfrage.get("website")) != domain_von(
                        kandidat.get("website")):
                    dyshim.append(
                        f"{anfrage.get('first_name')} {anfrage.get('last_name')}"
                        f" ({domain_von(anfrage.get('website'))} -> "
                        f"{domain_von(kandidat.get('website'))})")
        mail = _beste_email(zeile.get("email", [])) if zeile else None
        if mail:
            mail = {**mail, "felder": _zusatzfelder(zeile)}
            gjetur += 1
        ergebnisse.append(mail)
    log(f"    u lidhen {gjetur} nga {len(anfragen)} kontakte"
        f"{f' ({me_mbiemer} me mbiemer)' if me_mbiemer else ''}")
    for d in dyshim:
        # Emri perputhet por faqja jo: Dropcontact-i e ka zevendesuar me
        # ate qe gjen vete. Shkruhet qe te shihet, jo qe te fshihet.
        log(f"    faqja ndryshoi: {d}")
    return ergebnisse


def dropcontact_laufen(kontakte, dc):
    """Batch i vetem. request_id ruhet menjehere pas dorezimit."""
    LAUF.mkdir(parents=True, exist_ok=True)
    id_datei = LAUF / "request-id.json"

    anfragen = [{
        "first_name": k["person"]["vorname"],
        "last_name": k["person"]["nachname"],
        "website": k["firma"].get("website", ""),
        "company": k["firma"].get("name", ""),
    } for k in kontakte]

    if id_datei.exists():
        gespeichert = json.loads(id_datei.read_text(encoding="utf-8"))
        request_id = gespeichert["request_id"]
        nummern = gespeichert["gesendet_nr"]
        log(f"4/6 batch tashme i paguar, po merret sërish: {request_id}")
        if nummern and max(nummern) >= len(anfragen):
            # Lista e sotme eshte me e shkurter se ajo e batch-it: dicka
            # doli jashte ne mes, zakonisht nga lista e bllokimit (zonat
            # 32/33/34 u bene para se te shtoheshin gjashte firmat me
            # 31.08.2026). Numrat e ruajtur s'vlejne me, prandaj rreshtat
            # e paguar lidhen me EMER + domain. Asnje kredit i ri.
            log(f"    lista ka ndryshuar ({len(anfragen)} sot kunder "
                f"{max(nummern) + 1} atehere) - po lidhet me emer")
            return nach_namen_zuordnen(dc, request_id, anfragen)
        gesendet = [(nr, anfragen[nr]) for nr in nummern]
    else:
        log(f"4/6 po dorezohet batch-i te Dropcontact: {len(anfragen)} persona ...")
        request_id, gesendet = dc.batch_abgeben(anfragen)
        if request_id is None:
            log("    asnje person i vlefshem - ndalim.")
            return [None] * len(anfragen)
        id_datei.write_text(json.dumps({
            "request_id": request_id,
            "gesendet_nr": [nr for nr, _ in gesendet],
            # Edhe EMRAT e te derguarve, jo vetem numrat rendore: keshtu
            # nje vrapim i ardhshem e di kush u pyet tashme, edhe kur
            # Dropcontact-i s'gjeti asgje. Pa kete, me 03.09.2026 u
            # ridërguan 43 njerez qe kishin deshtuar nje here - dhe
            # deshtuan prape, te gjithe.
            "gesendet": [{"first_name": a.get("first_name", ""),
                          "last_name": a.get("last_name", ""),
                          "website": a.get("website", "")}
                         for _, a in gesendet],
            "zeit": datetime.now().isoformat(timespec="seconds"),
            # Gjendja e krediteve kur u dorezua batch-i (Jira AP-216).
            # Kostoja e tij = kjo gjendje minus ajo e dorezimit te radhes;
            # e llogarit pipeline/guthaben.py:verbrauch() me request_id.
            "credits_left": dc.credits_left,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"    request_id u ruajt: {request_id} "
            f"({len(gesendet)} persona te paguar)")

    log("    po pritet rezultati (batch i madh do disa minuta) ...")
    return dc.batch_abholen(request_id, gesendet, len(anfragen))


def _anfrage(kontakt):
    return {"first_name": kontakt["person"]["vorname"],
            "last_name": kontakt["person"]["nachname"],
            "website": kontakt["firma"].get("website", ""),
            "company": kontakt["firma"].get("name", "")}


def _batch_dateien():
    """request-id.json, request-id-2.json ... of this run, oldest first."""
    def nummer(pfad):
        rest = pfad.stem.replace("request-id", "").lstrip("-")
        return int(rest) if rest.isdigit() else 1
    return sorted(LAUF.glob("request-id*.json"), key=nummer)


def bezahlte_zeilen(dc):
    """{person_key: (what we sent, row, time)} for every batch this run
    already paid for - fetched again for free. Each row is matched to the
    name WE sent, in the order Dropcontact answers (checked row by row), so
    a changed list today cannot hand a row to the wrong person."""
    bezahlt = {}
    for datei in _batch_dateien():
        gespeichert = json.loads(datei.read_text(encoding="utf-8"))
        gesendet = gespeichert.get("gesendet")
        if gesendet is None:
            raise RuntimeError(f"{datei.name} s'ka listen e te derguarve")
        zeilen = dc.zeilen_holen(gespeichert["request_id"])
        if len(zeilen) != len(gesendet):
            raise RuntimeError(
                f"{datei.name}: {len(zeilen)} rreshta per {len(gesendet)} "
                f"te derguar - lidhja e pasigurt, ndalim.")
        for anfrage, zeile in zip(gesendet, zeilen):
            _pruefe_zuordnung(anfrage, zeile, gespeichert["request_id"])
            bezahlt[person_key(anfrage.get("first_name"), anfrage.get("last_name"),
                               anfrage.get("website"))] = (
                anfrage, zeile, gespeichert.get("zeit"))
    return bezahlt


def batch_neu(dc, anfragen):
    """A new batch: paid the moment Dropcontact accepts it, so its file is
    written before anything is fetched. Returns the row per request."""
    if NUR_BEZAHLTE:
        raise SystemExit(
            f"--nur-bezahlte: {len(anfragen)} persona do te duhej te pyeteshin "
            f"ne nje batch te ri - ndalim, asgje s'u pagua.")
    nummer = len(_batch_dateien()) + 1
    datei = LAUF / ("request-id.json" if nummer == 1 else f"request-id-{nummer}.json")
    request_id, gesendet = dc.batch_abgeben(anfragen)
    if request_id is None:
        return [None] * len(anfragen)
    zeit = datetime.now().isoformat(timespec="seconds")
    datei.write_text(json.dumps({
        "request_id": request_id,
        "gesendet_nr": [nr for nr, _ in gesendet],
        "gesendet": [{"first_name": a.get("first_name", ""),
                      "last_name": a.get("last_name", ""),
                      "website": a.get("website", "")} for _, a in gesendet],
        "zeit": zeit,
        "credits_left": dc.credits_left,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"    request_id u ruajt: {request_id} ({datei.name}, "
        f"{len(gesendet)} persona)")
    log("    po pritet rezultati (batch i madh do disa minuta) ...")
    dc.batch_abholen(request_id, gesendet, len(anfragen))   # checks every row
    zeilen = [None] * len(anfragen)
    for (nr, _), zeile in zip(gesendet, dc.letzte_zeilen):
        zeilen[nr] = (zeile, zeit)
    return zeilen


def runden_laufen(kontakte, dc):
    """Round 1: every person once. Round 2: the other website of a person,
    only if round 1 found no usable address there and the domain is not
    catch-all. Returns (mails per contact, paid but not sendable)."""
    LAUF.mkdir(parents=True, exist_ok=True)
    anfragen = [_anfrage(k) for k in kontakte]
    schluessel = [person_key(a["first_name"], a["last_name"], a["website"])
                  for a in anfragen]
    bezahlt = bezahlte_zeilen(dc)
    zeilen = [None] * len(kontakte)       # (row, time) per contact

    def fragen(nummern, runde):
        neu = []
        for nr in nummern:
            if schluessel[nr] in bezahlt:
                _, zeile, zeit = bezahlt[schluessel[nr]]
                zeilen[nr] = (zeile, zeit)            # paid before, free now
            else:
                neu.append(nr)
        if neu:
            log(f"4/6 raundi {runde}: po dorezohet batch-i te Dropcontact: "
                f"{len(neu)} persona ...")
            for nr, ergebnis in zip(neu, batch_neu(dc, [anfragen[n] for n in neu])):
                zeilen[nr] = ergebnis
        elif nummern:
            log(f"4/6 raundi {runde}: te gjithe jane te paguar tashme - "
                f"merren serish falas")

    erste, spaeter = split_rounds(anfragen)
    fragen(erste, 1)

    catch_all = set()
    for zeile_zeit in zeilen:
        if zeile_zeit:
            for eintrag in zeile_zeit[0].get("email") or []:
                if is_catch_all(eintrag.get("qualification")):
                    catch_all.add(domain_of(eintrag.get("email")))
    zweite, gespart = [], 0
    for nr, partner in sorted(spaeter.items()):
        if zeilen[partner] and usable(zeilen[partner][0]):
            gespart += 1                 # found on the other website already
        elif domain_of(anfragen[nr]["website"]) in catch_all:
            gespart += 1
        else:
            zweite.append(nr)
    if spaeter:
        log(f"    i njejti person te dy faqe: {len(spaeter)}; {gespart} s'pyeten "
            f"(u gjet te faqja e pare ose domain catch-all), "
            f"{len(zweite)} ne raundin 2")
    fragen(zweite, 2)

    mails = []
    for anfrage, zeile_zeit in zip(anfragen, zeilen):
        zeile = zeile_zeit[0] if zeile_zeit else None
        mail = _beste_email((zeile or {}).get("email", []))
        if mail:
            mail = {**mail, "felder": _zusatzfelder(zeile)}
            hinweis = _namens_hinweis(anfrage, zeile)
            if hinweis:
                mail = {**mail, "hinweis": hinweis}
        mails.append(mail)

    # Everything this run paid for and cannot send to - also for people
    # who are no longer on today's list, since they were paid all the same.
    nach_schluessel = {s: k for s, k in zip(schluessel, kontakte)}
    alle = dict(bezahlt)
    for anfrage, s, zeile_zeit in zip(anfragen, schluessel, zeilen):
        if zeile_zeit and s not in alle:
            alle[s] = (anfrage, zeile_zeit[0], zeile_zeit[1])
    unbrauchbar = []
    for s, (anfrage, zeile, zeit) in alle.items():
        for eintrag in paid_unusable([anfrage], [zeile]):
            firma = (nach_schluessel.get(s) or {}).get("firma") or {}
            person = (nach_schluessel.get(s) or {}).get("person") or {}
            unbrauchbar.append({**eintrag, "firma": firma.get("name", ""),
                                "plz": firma.get("plz", ""),
                                "ort": firma.get("ort", ""),
                                "rolle": person.get("rolle", ""),
                                "zeit": zeit})
    return mails, unbrauchbar


def ergebnisse_bauen(kontakte, mails):
    """Formati qe pret anrede_spalte.aus_lauf(): firma me 'leads'."""
    firmen = []
    for kontakt, mail in zip(kontakte, mails):
        firma, person = kontakt["firma"], kontakt["person"]
        if not mail:
            continue
        notizen = []
        if mail.get("hinweis"):
            notizen.append(mail["hinweis"])
        firmen.append({
            "name": firma.get("name", ""),
            "domain": firma.get("domain", ""),
            "website": firma.get("website", ""),
            "telefon": (person.get("telefon") or firma.get("telefon") or ""),
            "plz": firma.get("plz", ""),
            "ort": firma.get("ort", ""),
            "rolle": person.get("rolle", ""),
            # Gjithcka tjeter qe ktheu Dropcontact-i per kete person:
            # telefoni i tij, LinkedIn, numri i punetoreve, adresa zyrtare.
            # Paguhet me te njejtin kredit si email-i, prandaj hedhja e
            # tyre ishte pagese per te dhena qe i fshinim vete.
            "dropcontact": mail.get("felder") or {},
            "leads": [{
                "first_name": person.get("vorname", ""),
                "last_name": person.get("nachname", ""),
                "email": mail["email"],
                "title": person.get("rolle", ""),
                "source": "dropcontact",
                "notizen": notizen,
            }],
        })
    return firmen


def wiederverwendet_bauen(wiederverwendet):
    """Te njejtat rreshta si ergebnisse_bauen(), per email-et e marra nga
    regjistri - me shenjen nga cili vrapim erdhen, qe raporti i zones t'i
    numeroje si falas dhe askush te mos i lexoje si pagese e re."""
    firmen = ergebnisse_bauen([k for k, _ in wiederverwendet],
                              [m for _, m in wiederverwendet])
    for firma, (_, mail) in zip(firmen, wiederverwendet):
        firma["wiederverwendet_aus"] = {"lauf": mail["reused_from"],
                                        "datum": mail["reused_date"]}
    return firmen


def main():
    log("=" * 62)
    log(f"ZONA {ZONE} - Hapi 2: Dropcontact + Anrede")
    log("Asnje email nuk dergohet. Instantly i paprekur.")
    log("=" * 62)
    for note in OVERTURE_NOTES:
        log(f"Overture: {note}")

    kontakte = kontakte_sammeln()
    log(f"1/6 kontakte te pranueshme: {len(kontakte)}")
    kontakte = gesperrt_filtern(kontakte)
    kontakte, wiederverwendet = register_pruefen(kontakte)

    if NUR_ZEIGEN:
        for k, mail in wiederverwendet:
            log(f"    falas nga {mail['reused_from']} ({mail['reused_date']}): "
                f"{k['person']['vorname']} {k['person']['nachname']} - "
                f"{k['firma'].get('name')}")
        anfragen = [_anfrage(k) for k in kontakte]
        # Who this run already paid for: read from its request files only,
        # no call to Dropcontact.
        bezahlt = set()
        for datei in _batch_dateien():
            for a in json.loads(datei.read_text(encoding="utf-8")).get("gesendet") or []:
                bezahlt.add(person_key(a.get("first_name"), a.get("last_name"),
                                       a.get("website")))
        erste, spaeter = split_rounds(anfragen)
        for nr in erste:
            k, a = kontakte[nr], anfragen[nr]
            schon = person_key(a["first_name"], a["last_name"], a["website"]) in bezahlt
            log(f"    {'paguar tashme, merret falas' if schon else 'do te pyetej'}: "
                f"{k['person']['vorname']} {k['person']['nachname']} - "
                f"{k['firma'].get('name')}")
        for nr, partner in sorted(spaeter.items()):
            k = kontakte[nr]
            log(f"    raundi 2, vetem nese faqja tjeter s'jep email: "
                f"{k['person']['vorname']} {k['person']['nachname']} - "
                f"{k['firma'].get('name')} ({k['firma'].get('website')})")
        log("--nur-zeigen: asgje nuk u dorezua, asgje nuk u shkrua.")
        return

    mails, unbrauchbar = [], []
    if kontakte:
        dc = DropcontactSource(os.environ["DROPCONTACT_API_KEY"])
        if _batch_dateien() and "gesendet" not in json.loads(
                _batch_dateien()[0].read_text(encoding="utf-8")):
            # A run from before 03.09.2026: its request file lacks the
            # names, so it keeps the old single-batch way.
            mails = dropcontact_laufen(kontakte, dc)
        else:
            mails, unbrauchbar = runden_laufen(kontakte, dc)
    gefunden = sum(1 for m in mails if m)
    log(f"5/6 email personale te verifikuara: {gefunden} nga {len(kontakte)} "
        f"({100*gefunden/max(1,len(kontakte)):.0f}%), falas nga regjistri: "
        f"{len(wiederverwendet)}")
    if unbrauchbar:
        log(f"    te paguara po jo per dergim: {len(unbrauchbar)} "
            f"({sum(1 for u in unbrauchbar if is_catch_all(u['qualification']))}"
            f" catch-all) - ruhen te paid-not-sendable.json")

    firmen = (ergebnisse_bauen(kontakte, mails)
              + wiederverwendet_bauen(wiederverwendet))
    LAUF.mkdir(parents=True, exist_ok=True)
    ergebnis_datei = LAUF / "ergebnisse.json"
    ergebnis_datei.write_text(
        json.dumps(firmen, ensure_ascii=False, indent=1), encoding="utf-8")
    (LAUF / "paid-not-sendable.json").write_text(
        json.dumps(unbrauchbar, ensure_ascii=False, indent=1), encoding="utf-8")

    stempel = datetime.now().strftime("%Y%m%d-%H%M")
    ziel = (PROJEKT /
            f"{ZIELGRUPPE.listen_prefix}Zona{ZONE}-{stempel}.xlsx")
    aus_lauf(ergebnis_datei, ziel)
    log("=" * 62)
    log(f"DOSJA: {ziel}")
    log("=" * 62)


if __name__ == "__main__":
    main()
