#!/bin/bash
# Nje zone e tere, nga mbledhja deri te Excel-i.
#
# Perdorimi:  ./werkzeuge/zonen-komplett.sh 36
#             DRY_RUN=1 ./werkzeuge/zonen-komplett.sh 36   # vetem tregon
#
# TRE BURIME, me kete radhe (Dafina, 10.12.2026):
#   Overpass/OSM (falas) -> Overture Maps (falas) -> Google Maps (paguhet).
# Burimet falas vijne te parat, qe Maps-i me vone te mund te ngushtohet
# aty ku ato mjaftojne - pa ndryshuar kodin (maps_kufi te konfigurimi).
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
#   1. Overpass/OSM (falas)     - kapercehet nese ekziston tashme
#   2. Overture Maps (falas)    - kapercehet nese ekziston tashme
#                                 (werkzeuge/zonen-overture.py)
#   3. Google Maps (paguhet)    - kufiri vjen nga konfigurimi (maps_kufi:
#                                 profili, pastaj zona; parazgjedhja 110).
#                                 0 = Maps nuk perdoret, hapi kapercehet.
#                                 Vrapimi i paguar qe eshte shkarkuar
#                                 tashme merret nga disku, pa Apify.
#   4. Filtri i profilit per cdo dosje qe s'eshte gjykuar ende. Firma e
#      gjykuar ne nje dosje tjeter te zones e merr gjykimin gati
#      (--judged-in, pa AI). Dosja e gjykuar S'PREKET: filtri e shkruan
#      firmen.json nga e para, dhe rigjykimet e mevonshme
#      (listen-nachpruefung.py, impressum-rilexo.py) do te zhdukeshin.
#   5. Eksporti Excel i zones, per grupin
#   6. Raporti i burimeve (vetem lexim): sa solli secili burim, sa vetem
#      ai, sa bashke - pipeline/zone_sources.py
#   7. Te dhenat te serveri
#
# DRY_RUN=1: asnje hap nuk niset - pa Apify, pa AI, pa shkrim. Skripti
# vetem tregon cka do te nisej, sipas dosjeve ashtu si jane tani.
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
# Vendimet e zinxhirit (pipeline/zone_chain.py) - te testuara pa e nisur
# kete skript, sepse ky e thirr Apify-n.
KETTE="$PY -m pipeline.zone_chain"

# Cdo hap qe ben dicka kalon nga ketu. Me DRY_RUN=1 vetem shkruhet.
run() {
  if [ "${DRY_RUN:-}" = "1" ]; then
    echo "DRY_RUN: $*"
  else
    "$@"
  fi
}

echo "########## ZONA $ZONA - 1/7 Overpass/OSM (falas) ##########"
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
  run $PY werkzeuge/zonen-overpass.py --zone="$ZONA" \
      --zielgruppe="$ZIELGRUPPE"
  OVP="$L/zona$ZONA$OVP_PJESA-overpass-$SOT"
fi

echo "########## ZONA $ZONA - 2/7 Overture Maps (falas) ##########"
# Vegla e kapercen vete zonen kur dosja ekziston, dhe grupin pa kategori
# Overture (me nje shenim) - prandaj thirret gjithmone.
run $PY werkzeuge/zonen-overture.py --zone="$ZONA" \
    --zielgruppe="$ZIELGRUPPE"
OVT=$($KETTE newest "$ZONA" "$ZIELGRUPPE" overture)
if [ -z "$OVT" ] && [ "${DRY_RUN:-}" = "1" ]; then
  OVT=$($KETTE run-folder "$ZONA" "$ZIELGRUPPE" overture "$SOT")
fi

echo "########## ZONA $ZONA - 3/7 Google Maps (Apify, paguhet) ##########"
# Kufiri: vende per cdo fjale kerkimi. Deri me 10.12.2026 rrinte ketu si
# --kufi=110; tash vjen nga konfigurimi (pipeline/zone_chain.maps_limit).
KUFI=$($KETTE maps-limit "$ZONA" "$ZIELGRUPPE")
LAUF_MAPS=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$ZONA','$ZIELGRUPPE')['lauf'])")
DATASETS=""
if [ "$KUFI" = "0" ]; then
  # Apify-t 0 s'i dergohet kurre: s'e di askush si e lexon aktori
  # (mund te jete "pa kufi").
  echo "Maps nuk perdoret per zonen $ZONA, grupi $ZIELGRUPPE (maps_kufi = 0)"
  echo "- hapi kapercehet, asgje nuk shkon te Apify"
  LAUF_MAPS=""
elif DATASETS=$($KETTE maps-datasets "$ZONA" "$ZIELGRUPPE"); then
  echo "vrapimi i paguar eshte tashme ketu ($DATASETS) - pa thirrje te Apify"
else
  # MAX_USD (optional): a money cap for the Maps run, e.g.
  #   MAX_USD=2.40 ./werkzeuge/zonen-komplett.sh 41
  # If the run reaches it, zonen-maps.py stops the chain - see there.
  run $PY werkzeuge/zonen-maps.py --zone="$ZONA" --kufi="$KUFI" \
      --zielgruppe="$ZIELGRUPPE" ${MAX_USD:+--max-usd=$MAX_USD}
  # Emri i dataset-it del nga run-id-ja e ruajtur, jo nga hamendja.
  # Places a neighbour's paid Maps run already found inside this zone
  # ("maps_dazu" in pipeline/zonen.py) are read after the zone's own run.
  DATASETS=$($KETTE maps-datasets "$ZONA" "$ZIELGRUPPE" || true)
  if [ -z "$DATASETS" ] && [ "${DRY_RUN:-}" != "1" ]; then
    echo "NDALIM: vrapimi i Maps-it mbaroi, po te dhenat e tij s'gjenden"
    echo "        te $L (apify-run-id.json / apify-ds-*.json)."
    exit 1
  fi
fi

echo "########## ZONA $ZONA - 4/7 filtri i profilit ($ZIELGRUPPE) ##########"
PLZ=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$ZONA','$ZIELGRUPPE')['plz'])")

# $1 = dosja; pjesa tjeter = nga vijne firmat (--firmen= ose --dataset=).
filtro() {
  local DOSJA="$1"
  shift
  if $KETTE judged "$L/$DOSJA"; then
    echo "--- $DOSJA: u gjykua tashme - s'preket ---"
    return 0
  fi
  local NGA
  NGA=$($KETTE judged-in "$ZONA" "$ZIELGRUPPE" "$DOSJA")
  echo "--- $DOSJA ---"
  if [ -n "$NGA" ]; then
    echo "    gjykimi gati per firmat e njohura nga: $NGA"
  fi
  run $PY werkzeuge/zona32-lauf.py --lauf="$DOSJA" --plz="$PLZ" \
      --zielgruppe="$ZIELGRUPPE" "$@" ${NGA:+--judged-in=$NGA}
}

if [ -n "$OVP" ] && { [ -f "$OVP/firmen.json" ] || [ "${DRY_RUN:-}" = "1" ]; }; then
  filtro "$(basename "$OVP")" --firmen="$OVP/firmen.json"
fi
if [ -n "$OVT" ]; then
  filtro "$OVT" --firmen="$L/$OVT/firmen.json"
fi
if [ -n "$LAUF_MAPS" ]; then
  filtro "$LAUF_MAPS" --dataset="${DATASETS:-<dataset-i i hapit 3>}"
fi

echo "########## ZONA $ZONA - 5/7 Excel ##########"
run $PY werkzeuge/zona32-export.py --zone="$ZONA" --zielgruppe="$ZIELGRUPPE"

echo "########## ZONA $ZONA - 6/7 raporti i burimeve ##########"
run $PY werkzeuge/zone-source-report.py --zone="$ZONA" \
    --zielgruppe="$ZIELGRUPPE"

# ---------------------------------------------------------------------
# 7/7: te dhenat e reja shkojne te serveri - vete.
#
# Dafina, 06.11.2026: "cdo e dhene qe ruhen lokalisht ne postgres te
# ruhet automatikisht edhe te serveri vet pa pas nevoj me shtu na me
# tunel gjithmone". Hapi 5 tashme i shkruan firmat te Postgres-i lokal;
# ky hap i con tutje.
#
# Nuk e rrezon zonen nese deshton: mbledhja u krye dhe te dhenat jane
# te sigurta ketu. Nje server i fikur ose rrjet i keq nuk duhet ta beje
# te dukshme si te deshtuar nje pune qe u krye - po duhet thene qarte,
# qe te mos mbetet i heshtur dhe serveri te rrije prapa pa e ditur
# njeri. Pastaj vrapohet me dore: werkzeuge/ne-server.py
if [ "${PA_SERVER:-}" = "1" ]; then
  echo "########## ZONA $ZONA - 7/7 serveri: u kapercye (PA_SERVER=1) ##########"
else
  echo "########## ZONA $ZONA - 7/7 te dhenat te serveri ##########"
  if ! run $PY werkzeuge/ne-server.py; then
    echo ""
    echo "KUJDES: zona u krye dhe te dhenat jane te sigurta KETU, po te"
    echo "        serveri NUK shkuan. Vrapo me vone:"
    echo "            .venv/bin/python werkzeuge/ne-server.py"
    echo ""
  fi
fi
