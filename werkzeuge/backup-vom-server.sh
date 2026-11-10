#!/bin/sh
# Holt die Kopien vom Server auf diesen Mac. Laeuft HIER, nicht dort.
#
# Die zweite Haelfte der Entscheidung von Dafina (10.11.2026): auf dem
# Server liegen 14 Tage, und was dort liegt, holt sich der Mac. Eine
# Kopie auf derselben Platte schuetzt gegen eine falsche Loeschung, aber
# nicht gegen den Verlust des Servers.
#
#     ./werkzeuge/backup-vom-server.sh
#
# Bedingung: der ssh-Schluessel muss im Agenten sein
# (ssh-add --apple-use-keychain ~/.ssh/id_ed25519). Ohne ihn bricht das
# Werkzeug ab und sagt es - es tut nicht so, als waere nichts gewesen.
#
# Die Dateien landen BEWUSST nicht im Projektordner: 14 Dumps sind ueber
# 200 MB, und sie gehoeren nicht in git.

set -eu

SERVER=${COLDMAIL_SERVER:-admin@178.104.175.42}
FERN=${BACKUP_FERN:-/opt/coldmailing/backups}
HIER=${BACKUP_LOKAL:-$HOME/coldmail-backups}
TAGE=${BACKUP_TAGE:-14}
LOG="$HIER/geholt.log"

mkdir -p "$HIER"
sagen() { echo "$(date '+%Y-%m-%d %H:%M:%S')  $*" | tee -a "$LOG"; }

# 1. Kommt man ueberhaupt hin? Lieber hier abbrechen als mit einem
#    halben rsync.
if ! ssh -o BatchMode=yes -o ConnectTimeout=15 "$SERVER" true 2>/dev/null; then
    sagen "FEHLER: kein ssh zum Server. Schluessel im Agenten?"
    sagen "        ssh-add --apple-use-keychain ~/.ssh/id_ed25519"
    exit 1
fi

# 2. Holen. --ignore-existing, weil ein fertiger Dump sich nie mehr
#    aendert: es kommt nur dazu, was hier fehlt. *.unfertig bleibt
#    drueben - das ist ein Abbruch, kein Backup.
VORHER=$(find "$HIER" -maxdepth 1 -name 'coldmail-*.dump' | wc -l | tr -d ' ')
rsync -a --ignore-existing \
      --include='coldmail-*.dump' --exclude='*' \
      "$SERVER:$FERN/" "$HIER/" >>"$LOG" 2>&1
NACHHER=$(find "$HIER" -maxdepth 1 -name 'coldmail-*.dump' | wc -l | tr -d ' ')

NEU=$((NACHHER - VORHER))
if [ "$NEU" -eq 0 ] && [ "$NACHHER" -eq 0 ]; then
    sagen "FEHLER: drueben liegt keine einzige Kopie - laeuft der cron dort?"
    exit 1
fi

# 3. Lesen, was neu dazukam. Eine Datei, die hier nicht zu oeffnen ist,
#    ist unterwegs kaputt gegangen - das soll man JETZT erfahren.
NEUESTE=$(ls -t "$HIER"/coldmail-*.dump | head -1)
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^coldmail-postgres$'; then
    TABELLEN=$(docker exec -i coldmail-postgres pg_restore --list \
               < "$NEUESTE" 2>/dev/null | grep -c 'TABLE DATA' || true)
    if [ "${TABELLEN:-0}" -lt 10 ]; then
        sagen "FEHLER: $(basename "$NEUESTE") laesst sich hier nicht lesen"
        exit 1
    fi
    sagen "gelesen: $(basename "$NEUESTE")  $TABELLEN Tabellen"
else
    sagen "Hinweis: Postgres laeuft hier nicht - Kopie nicht geprueft"
fi

sagen "$NEU neu, $NACHHER im Ordner $HIER"

# 4. Aufraeumen, nach derselben Regel wie drueben.
find "$HIER" -maxdepth 1 -name 'coldmail-*.dump' -type f \
     -mtime "+$TAGE" -print -delete | while read -r weg; do
    sagen "alt, weg: $(basename "$weg")"
done
