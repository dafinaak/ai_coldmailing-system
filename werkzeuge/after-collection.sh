#!/bin/bash
# After the collection: Dropcontact -> list per zone -> one list per ten
# zones -> IT firms out -> people of the Prozess lists out of the Beratung
# lists -> duplicates across the profiles.
#
#   ZIELGRUPPE=unternehmensberater ./werkzeuge/after-collection.sh preview
#   ZIELGRUPPE=unternehmensberater ./werkzeuge/after-collection.sh dropcontact
#   ZIELGRUPPE=unternehmensberater ./werkzeuge/after-collection.sh lists
#   ZONAT="85 86" ...                 only these zones (default: all of the group)
#   NO_REFRESH=1 ...                  people whose answer is older than 90 days
#                                     are not asked again now (--no-refresh of
#                                     zona32-dropcontact.py); the refresh comes
#                                     before a campaign is sent
#
# Every Dropcontact run of a zone writes into a folder of its own, dated
# today (--new-folder of zona32-dropcontact.py, 01.12.2026): Dropcontact
# keeps the answers of a batch only for some weeks, and a run in a zone's
# old folder waited on them 15 minutes per zone. The final list joins all
# Dropcontact folders of a zone, so nothing is lost.
#
# Three separate steps on purpose:
#   preview      FREE - who would be asked, who comes free from the register
#                (zona32-dropcontact.py --nur-zeigen); nothing is sent.
#   dropcontact  PAYS credits - starts only when Dafina has said so.
#   lists        free - builds the Excel lists from what Dropcontact found.
#
# The zones run in sorted() order as TEXT, not as numbers: the rule "the
# smaller zone keeps the person" compares that way ("45" < "452" < "46").
# In another order the wrong zone would keep the person.
#
# Used since 22.10.2026 from a temporary folder; moved here on 27.11.2026,
# after that folder was wiped twice together with a closing session.
# Logs: laeufe/vrapime/ (not in git). No email is sent. Instantly is not
# touched.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
LOGS=laeufe/vrapime
mkdir -p "$LOGS"
ZG="${ZIELGRUPPE:-it}"
STEP="${1:?The step is needed: preview, dropcontact or lists}"
PY=.venv/bin/python

ALL=$($PY -I -c "
import sys; sys.path.insert(0, '.')
from pipeline.zonen import ZONEN_JE_ZIELGRUPPE
print(' '.join(sorted(ZONEN_JE_ZIELGRUPPE['$ZG'])))")
[ -z "$ALL" ] && { echo "STOP: no zones for '$ZG'"; exit 2; }
ZONES=$($PY -I -c "import sys; print(' '.join(sorted(sys.argv[1:])))" ${ZONAT:-$ALL})
REFRESH_FLAG=""
if [ "${NO_REFRESH:-}" = "1" ]; then REFRESH_FLAG="--no-refresh"; fi
echo "Group: $ZG | zones: $(echo $ZONES | wc -w | tr -d ' ')" \
     "| old answers: $([ -n "$REFRESH_FLAG" ] && echo 'not refreshed' || echo 'refreshed after 90 days')"

case "$STEP" in
preview)
  LOG="$LOGS/dc-preview-$ZG.log"; : > "$LOG"
  FAILED=""
  for Z in $ZONES; do
    echo "===== ZONE $Z =====" >> "$LOG"
    if ! $PY werkzeuge/zona32-dropcontact.py --zone="$Z" --zielgruppe="$ZG" \
        --nur-zeigen --new-folder $REFRESH_FLAG >> "$LOG" 2>&1; then
      FAILED="$FAILED $Z"
    fi
  done
  echo "asked in round 1   : $(grep -c 'do te pyetej:' "$LOG")"
  echo "old, not refreshed : $(grep -c 'not refreshed now' "$LOG")"
  echo "round 2 (only if 1 : $(grep -c 'raundi 2' "$LOG") - asked only when the first site gives nothing)"
  echo "already paid, free : $(grep -c 'paguar tashme' "$LOG")"
  echo "free from register : $(grep -c 'falas nga' "$LOG")"
  echo "failed:${FAILED:- none} (details: $LOG)"
  ;;
dropcontact)
  OK=0; FAILED=""
  for Z in $ZONES; do
    if $PY werkzeuge/zona32-dropcontact.py --zone="$Z" --zielgruppe="$ZG" \
        --new-folder $REFRESH_FLAG >> "$LOGS/dc-$ZG.log" 2>&1; then
      OK=$((OK+1))
    else
      FAILED="$FAILED $Z"; echo "   ZONE $Z FAILED - see $LOGS/dc-$ZG.log"
    fi
  done
  echo "Dropcontact: $OK fine, failed:${FAILED:- none}"
  ;;
lists)
  OK=0; NOBODY=0; NO_EMAIL=""; FAILED=""; CORNERS=""
  for Z in $ZONES; do
    LOG="$LOGS/list-$ZG-$Z.log"
    if $PY werkzeuge/zona32-itliste-final.py --zone="$Z" --zielgruppe="$ZG" \
        > "$LOG" 2>&1; then
      if grep -q "is a corner of zone" "$LOG"; then
        CORNERS="$CORNERS $Z"       # IT corner: in the list of its main zone
      else
        OK=$((OK+1))
      fi
    elif grep -q "asnje rezultat Dropcontact-i" "$LOG"; then
      NOBODY=$((NOBODY+1))          # nobody to ask in this zone
    elif grep -q "nxori liste te zbrazet" "$LOG"; then
      NO_EMAIL="$NO_EMAIL $Z"       # asked, but no address found
    else
      FAILED="$FAILED $Z"; echo "   ZONE $Z FAILED - see $LOG"
    fi
  done
  echo "Zone lists: $OK with contacts, $NOBODY with nobody to ask, without" \
       "any address:${NO_EMAIL:- none}, failed:${FAILED:- none}" \
       "${CORNERS:+| corners, in the list of their main zone:$CORNERS}"
  echo "--- lists per ten zones ---"
  $PY werkzeuge/zonen-sammelliste.py 30 40 50 60 70 80 --zielgruppe="$ZG"
  # Only for the consultant groups: the IT lists ARE the IT firms, and on
  # them this step would move every row out (seen 01.12.2026: 1,244 of
  # 1,244, before the IT lists ever went through this routine).
  if [ "$ZG" != "it" ]; then
    echo "--- IT firms out ---"
    $PY werkzeuge/it-firmat-jashte.py --zielgruppe="$ZG" --hiq
  fi
  # Dafina, 01.12.2026: a person a Prozess list has leaves the Beratung
  # list (to its sheet "Prozess - hequr"). It runs for every group: a
  # rebuilt Beratung list brings those people back from the zone lists,
  # and a rebuilt Prozess list can bring new ones.
  echo "--- people of the Prozess lists out of the Beratung lists ---"
  $PY werkzeuge/profile-overlap-out.py --hiq
  echo "--- duplicates across the profiles ---"
  $PY werkzeuge/dublikata-mes-profileve.py
  ;;
*) echo "STOP: unknown step '$STEP' (preview | dropcontact | lists)"; exit 2 ;;
esac
echo "===== FINISHED ($STEP, $ZG) ====="
