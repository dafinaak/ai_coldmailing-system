#!/bin/bash
# Nje zone e tere, nga mbledhja deri te Excel-i.
#
# Perdorimi:  ./werkzeuge/zonen-komplett.sh 36
#
# DY BURIME: Google Maps dhe Overpass/OSM.
#
# Gelbe Seiten U HOQ me 04.09.2026 me urdher te Dafines ("nuk na kryen
# pune"). U provua mbi te teta zonat me 03.09: ~$2 te Apify-t, rreth 560
# firma te reja - dhe ZERO kontakte ne listat finale. Thuajse asnje
# s'kalonte profilin IT (te zona 35: 9 nga 68), dhe ato pak qe kalonin
# Dropcontact-i s'ua gjeti email-in. Vegla mbetet e ndertuar
# (werkzeuge/zonen-gelbeseiten.py) nese ndonjehere provohet ne rajone
# tjera, por nuk hyn me ne kete zinxhir.
#
# Cka ben, me radhe:
#   1. Google Maps (Apify, paguhet)   - nese vrapimi eshte nisur me pare,
#                                       merret ai i paguari, pa kosto te re
#   2. Overpass/OSM (falas)           - kapercehet nese ekziston tashme
#   3. Filtri i profilit IT mbi te DY burimet veç e veç
#      (pa kete hap firmat dalin ne Excel si "not_checked")
#   4. Eksporti Excel i zones
#   5. Raporti i burimeve (vetem lexim): sa solli Maps, sa OSM, sa i
#      kishim me pare - Jira AP-215, pipeline/zone_sources.py
#
# Ndalet me heren e pare qe nje hap deshton - qe te mos vazhdohet mbi
# nje mbledhje gjysmake dhe te dale nje Excel qe duket i plote por s'eshte.
#
# ASNJE email nuk dergohet. Instantly nuk preket fare.
set -euo pipefail

ZONA="${1:?Duhet numri i zones, p.sh.: ./werkzeuge/zonen-komplett.sh 36}"
# Grupi i synimit (nga 15.10.2026). IT-ja mbetet parazgjedhja, pra cdo
# thirrje e vjeter punon si me pare. Konsulentet e procesit:
#   ZIELGRUPPE=prozess ./werkzeuge/zonen-komplett.sh 32
ZIELGRUPPE="${ZIELGRUPPE:-it}"
cd "$(dirname "$0")/.."
PY=.venv/bin/python
L=laeufe/leadquellen
SOT=$(date +%Y-%m-%d)

echo "########## ZONA $ZONA - 1/5 Google Maps ##########"
# MAX_USD (optional): a money cap for the Maps run, e.g.
#   MAX_USD=2.40 ./werkzeuge/zonen-komplett.sh 41
# If the run reaches it, zonen-maps.py stops the chain - see there.
$PY werkzeuge/zonen-maps.py --zone="$ZONA" --kufi=110 \
    --zielgruppe="$ZIELGRUPPE" ${MAX_USD:+--max-usd=$MAX_USD}

# Emri i dataset-it del nga run-id-ja e ruajtur, jo nga hamendja.
LAUF_MAPS=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$ZONA','$ZIELGRUPPE')['lauf'])")
DSID=$($PY -c "import json;print(json.load(open('$L/$LAUF_MAPS/apify-run-id.json'))['dataset_id'])")
# Places a neighbour's paid Maps run already found inside this zone
# ("maps_dazu" in pipeline/zonen.py) are read after the zone's own run.
DATASETS="apify-ds-$DSID.json"
DAZU=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(','.join(zonen.zone('$ZONA','$ZIELGRUPPE').get('maps_dazu', [])))")
if [ -n "$DAZU" ]; then
  DATASETS="$DATASETS,$DAZU"
fi

echo "########## ZONA $ZONA - 2/5 Overpass/OSM (falas) ##########"
# Kontrollohet CDO dosje Overpass e zones, jo vetem ajo e sotme. Me
# vetem daten e sotme, nje rinisje te nesermen krijonte nje dosje te
# dyte me te njejtat firma: baza i merrte te dyja dhe ato te padala
# neper filtrin e profilit dilnin ne Excel si "not_checked".
# Pjesa e emrit vjen nga grupi (`ordner_teil`), jo nga celesi: te
# "unternehmensberater" te dyja ndryshojne (-ub kundrejt celesit).
OVP_PJESA=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline.zielgruppen import zielgruppe;print(zielgruppe('$ZIELGRUPPE').ordner_teil)")
OVP=$(ls -d "$L/zona$ZONA$OVP_PJESA-overpass-"* 2>/dev/null | head -1 || true)
# Nje dosje me firmen.json nuk do te thote mbledhje e kryer: Overpass
# kthen 500/504 me ZERO firma dhe e shkruan gabimin vetem te
# `quellen_fehler`. Deri me 09.10.2026 ajo dosje kapercehej si "u be
# tashme", dhe zona mbetej pergjithmone me nje burim ne vend te dyve -
# keshtu hyne zonat 72 dhe 85 gjysmake te listat 70-79 e 80-89.
if [ -n "$OVP" ] && $PY -c "
import sys; sys.path.insert(0, '.')
from pipeline.zone_sources import wiederverwendbar
sys.exit(0 if wiederverwendbar('$OVP') else 1)"; then
  echo "u be tashme ($(basename "$OVP")) - po kapercehet"
else
  $PY werkzeuge/zonen-overpass.py --zone="$ZONA" \
      --zielgruppe="$ZIELGRUPPE"
  OVP="$L/zona$ZONA$OVP_PJESA-overpass-$SOT"
fi

echo "########## ZONA $ZONA - 3/5 filtri i profilit ($ZIELGRUPPE) ##########"
PLZ=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$ZONA','$ZIELGRUPPE')['plz'])")

echo "--- Maps ---"
$PY werkzeuge/zona32-lauf.py --lauf="$LAUF_MAPS" --plz="$PLZ" \
    --zielgruppe="$ZIELGRUPPE" --dataset="$DATASETS"

if [ -n "$OVP" ] && [ -f "$OVP/firmen.json" ]; then
  echo "--- $(basename "$OVP") ---"
  $PY werkzeuge/zona32-lauf.py --lauf="$(basename "$OVP")" --plz="$PLZ" \
      --zielgruppe="$ZIELGRUPPE" --firmen="$OVP/firmen.json"
fi

echo "########## ZONA $ZONA - 4/5 Excel ##########"
$PY werkzeuge/zona32-export.py --zone="$ZONA"

echo "########## ZONA $ZONA - 5/6 raporti i burimeve ##########"
$PY werkzeuge/zone-source-report.py --zone="$ZONA"

# ---------------------------------------------------------------------
# 6/6: te dhenat e reja shkojne te serveri - vete.
#
# Dafina, 06.11.2026: "cdo e dhene qe ruhen lokalisht ne postgres te
# ruhet automatikisht edhe te serveri vet pa pas nevoj me shtu na me
# tunel gjithmone". Hapi 4 tashme i shkruan firmat te Postgres-i lokal;
# ky hap i con tutje.
#
# Nuk e rrezon zonen nese deshton: mbledhja u krye dhe te dhenat jane
# te sigurta ketu. Nje server i fikur ose rrjet i keq nuk duhet ta beje
# te dukshme si te deshtuar nje pune qe u krye - po duhet thene qarte,
# qe te mos mbetet i heshtur dhe serveri te rrije prapa pa e ditur
# njeri. Pastaj vrapohet me dore: werkzeuge/ne-server.py
if [ "${PA_SERVER:-}" = "1" ]; then
  echo "########## ZONA $ZONA - 6/6 serveri: u kapercye (PA_SERVER=1) ##########"
else
  echo "########## ZONA $ZONA - 6/6 te dhenat te serveri ##########"
  if ! $PY werkzeuge/ne-server.py; then
    echo ""
    echo "KUJDES: zona u krye dhe te dhenat jane te sigurta KETU, po te"
    echo "        serveri NUK shkuan. Vrapo me vone:"
    echo "            .venv/bin/python werkzeuge/ne-server.py"
    echo ""
  fi
fi
