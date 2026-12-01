#!/bin/bash
# Run zones one by one, with a money brake and an AI brake.
#
#   ZONAT="51 50 ..." [ZIELGRUPPE=unternehmensberater] [PRAG=8] \
#       ./werkzeuge/zones-run.sh
#
# Before every zone the Apify room is read (werkzeuge/apify-balance.py);
# below PRAG $ the run stops by itself, so that no Maps run hits the limit
# half-way and is wasted. Every zone goes through werkzeuge/zonen-komplett.sh
# up to three times: the Overpass step stops loudly when OSM fails, and the
# broken OSM folder is removed before the next attempt. Maps is never paid
# twice - the paid run is taken back from apify-run-id.json.
#
# Used since 22.10.2026 from a temporary folder; moved here on 27.11.2026,
# after that folder was wiped twice together with a closing session.
# Changes since 26.11.2026:
#   - PA_SERVER=1: step 6 of the chain (sending to the server, added on
#     06.11.2026) does not run. The server changes only with Dafina's word.
#   - When the AI stops (credit, key, limit), the whole run stops. Without
#     that, the next zone would pay Maps for firms nobody can judge.
#   - Before every zone the local Postgres must answer (27.11.2026: Docker
#     was down after a night, and every zone failed at the automation step
#     - whose pool lives in Postgres - after Maps had been paid).
#
# Logs: laeufe/vrapime/z<zone><part>.log (not in git).
# No email is sent. Instantly is not touched.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
LOGS=laeufe/vrapime
mkdir -p "$LOGS"
ZG="${ZIELGRUPPE:-it}"
PRAG="${PRAG:-8}"
PY=./.venv/bin/python
PART=$($PY -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.zielgruppen import zielgruppe
print(zielgruppe('$ZG').ordner_teil)")
ZONAT="${ZONAT:?ZONAT is needed, e.g. ZONAT=\"58 59\"}"

for Z in $ZONAT; do
  if ! $PY -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.automation_klassifikation import laden
laden('.')" > /dev/null 2>&1; then
    echo "STOP: the local Postgres does not answer (is Docker running?)"
    break
  fi
  ROOM=$($PY -I werkzeuge/apify-balance.py --room | tail -1)
  if [ -z "$ROOM" ]; then
    echo "STOP: Apify state not read - stopping to be safe"; break
  fi
  echo "===== ZONE $Z ($ZG) | room $ROOM \$ ====="
  if awk -v h="$ROOM" -v p="$PRAG" 'BEGIN{exit !(h < p)}'; then
    echo "STOP: room below $PRAG \$ - the remaining zones wait for the next cycle"
    break
  fi
  DONE=0; AI_STOP=0
  for ATTEMPT in 1 2 3; do
    if ZIELGRUPPE="$ZG" MAX_USD=2 PA_SERVER=1 ./werkzeuge/zonen-komplett.sh "$Z" \
        >> "$LOGS/z$Z$PART.log" 2>&1; then
      DONE=1; break
    fi
    if tail -60 "$LOGS/z$Z$PART.log" | grep -q -E "KI nicht nutzbar|AI not usable"; then
      AI_STOP=1; break
    fi
    if $PY -I werkzeuge/osm-broken.py "$Z" "$ZG" > /dev/null 2>&1; then
      echo "   ZONE $Z FAILED outside OSM (attempt $ATTEMPT)"
    else
      echo "   ZONE $Z: OSM broken, attempt $ATTEMPT"
      rm -rf laeufe/leadquellen/zona"$Z""$PART"-overpass-*
    fi
  done
  if [ "$AI_STOP" = 1 ]; then
    echo "STOP: the AI does not work in zone $Z - see $LOGS/z$Z$PART.log"
    break
  fi
  if [ "$DONE" = 1 ]; then echo "   ZONE $Z done"
  else echo "   ZONE $Z LEFT UNFINISHED after three attempts"; fi
done
echo "===== FINISHED ($ZG) ====="
$PY -I werkzeuge/apify-balance.py
