#!/bin/bash
# Re-judge zones that are ALREADY collected: only step 3 of
# werkzeuge/zonen-komplett.sh (profile, automation, Impressum) for the Maps
# folder and every OSM folder of the zone. Built on 26.11.2026, when Dafina
# decided that the whole third profile gets one judge (Claude Haiku 5.5).
#
#   ZONAT="8 30 ..." ZIELGRUPPE=unternehmensberater ./werkzeuge/zones-rejudge.sh
#
# First remove the judgments with werkzeuge/rigjykim-pergatit.py; this run
# then judges only what is missing.
#
# The firms come from the saved 00-firmen-roh.json: Apify is not asked at
# all (the runs of 21.10 may be deleted there by now), nor is Overpass.
# Steps 4-6 (zone Excel - it rebuilds the WHOLE database each time -,
# source report, server) do not run per zone: the database is rebuilt once
# at the end, and the server is not touched.
#
# zona32-lauf.py writes firmen.json anew. A folder whose firmen.json holds
# data the chain does not write (descriptions, employee counts, legal form,
# re-judgments - the 17 old IT folders of zones 32-39) is REFUSED: there the
# rebuild would erase that data without a sound. For those folders use
# werkzeuge/impressum-rilexo.py.
#
# When the AI stops (credit, key, limit), the whole run stops - and so it
# does when the local Postgres does not answer: the automation step reads
# its pool there (27.11.2026: Docker was down after a night).
# Logs: laeufe/vrapime/rz<zone><part>.log (not in git).
# No email is sent. Instantly is not touched.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
LOGS=laeufe/vrapime
mkdir -p "$LOGS"
ZG="${ZIELGRUPPE:-it}"
PY=.venv/bin/python
L=laeufe/leadquellen
ZONAT="${ZONAT:?ZONAT is needed, e.g. ZONAT=\"8 30\"}"
PART=$($PY -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.zielgruppen import zielgruppe
print(zielgruppe('$ZG').ordner_teil)")

# Exit 1 when a firmen.json holds fields only other tools write.
foreign_fields() {
  $PY -I -c "
import json, sys
try:
    firms = json.load(open(sys.argv[1], encoding='utf-8'))
except (OSError, ValueError):
    sys.exit(0)
foreign = {'beschreibung', 'mitarbeiter', 'rechtsform', 'profil_alt',
           'profil_quelle'}
found = sorted({k for f in firms if isinstance(f, dict) for k in f} & foreign)
if found:
    print(', '.join(found)); sys.exit(1)
" "$1"
}

OK=0; FAILED=""
for Z in $ZONAT; do
  if ! $PY -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.automation_klassifikation import laden
laden('.')" > /dev/null 2>&1; then
    echo "STOP: the local Postgres does not answer (is Docker running?)"
    exit 4
  fi
  LOG="$LOGS/rz$Z$PART.log"
  PLZ=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$Z','$ZG')['plz'])")
  LAUF_MAPS=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(zonen.zone('$Z','$ZG')['lauf'])")
  if [ ! -f "$L/$LAUF_MAPS/00-firmen-roh.json" ]; then
    echo "   ZONE $Z: $LAUF_MAPS/00-firmen-roh.json is missing - skipped"
    FAILED="$FAILED $Z"; continue
  fi
  REFUSED=""
  for D in "$L/$LAUF_MAPS" "$L/zona$Z$PART-overpass-"*; do
    [ -d "$D" ] || continue
    if ! WHAT=$(foreign_fields "$D/firmen.json"); then
      REFUSED="$REFUSED $(basename "$D") ($WHAT)"
    fi
  done
  if [ -n "$REFUSED" ]; then
    echo "   ZONE $Z REFUSED - firmen.json holds data a rebuild would erase:$REFUSED"
    FAILED="$FAILED $Z"; continue
  fi
  # As in the chain: the zone's own dataset plus the neighbour's places
  # (maps_dazu). Used ONLY when the saved list is empty - then the local
  # copy apify-ds-*.json is read, not Apify.
  DSID=$($PY -c "import json;print(json.load(open('$L/$LAUF_MAPS/apify-run-id.json'))['dataset_id'])" 2>/dev/null || true)
  DATASETS="${DSID:+apify-ds-$DSID.json}"
  DAZU=$($PY -c "import sys;sys.path.insert(0,'.');from pipeline import zonen;print(','.join(zonen.zone('$Z','$ZG').get('maps_dazu', [])))")
  if [ -n "$DAZU" ]; then DATASETS="${DATASETS:+$DATASETS,}$DAZU"; fi

  echo "===== ZONE $Z ($ZG) =====" >> "$LOG"
  ZONE_OK=1
  if ! $PY werkzeuge/zona32-lauf.py --lauf="$LAUF_MAPS" --plz="$PLZ" \
      --zielgruppe="$ZG" ${DATASETS:+--dataset="$DATASETS"} >> "$LOG" 2>&1; then
    ZONE_OK=0
  fi
  for OVP in "$L/zona$Z$PART-overpass-"*; do
    [ -d "$OVP" ] && [ -f "$OVP/firmen.json" ] || continue
    if ! $PY werkzeuge/zona32-lauf.py --lauf="$(basename "$OVP")" --plz="$PLZ" \
        --zielgruppe="$ZG" --firmen="$OVP/firmen.json" >> "$LOG" 2>&1; then
      ZONE_OK=0
    fi
  done
  if tail -60 "$LOG" | grep -q -E "KI nicht nutzbar|AI not usable"; then
    echo "STOP: the AI does not work in zone $Z - see $LOG"
    exit 3
  fi
  if [ "$ZONE_OK" = 1 ]; then
    OK=$((OK+1)); echo "   ZONE $Z done"
  else
    FAILED="$FAILED $Z"; echo "   ZONE $Z FAILED - see $LOG"
  fi
done
echo "===== FINISHED ($ZG): $OK done, failed:${FAILED:- none} ====="
